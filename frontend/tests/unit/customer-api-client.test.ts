import { describe, expect, it, vi } from "vitest";
import { CustomerApiClient, CustomerApiError } from "@/lib/customer-chat/api-client";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("CustomerApiClient", () => {
  it("exchanges a one-time token with credentials: include", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(
      jsonResponse({
        conversation_id: "conv_123",
        expires_at: "2026-12-26T00:00:00Z",
        request_id: "req_1",
      }),
    );

    const client = new CustomerApiClient({
      baseUrl: "https://api.relayx.test/",
      fetchImpl: fetchMock,
    });

    const result = await client.exchangeSession({ token: "one-time-tok" });
    expect(result.conversation_id).toBe("conv_123");
    expect(fetchMock).toHaveBeenCalledWith("https://api.relayx.test/api/v1/customer/session/exchange", {
      method: "POST",
      body: JSON.stringify({ token: "one-time-tok" }),
      credentials: "include",
      headers: { "Content-Type": "application/json" },
    });
  });

  it("reads the session-bound CSRF token without sending it to browser storage", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(
      jsonResponse({
        conversation_id: "conv_1",
        expires_at: "2026-12-26T00:00:00Z",
        csrf_token: "csrf-in-memory",
        request_id: "req_session",
      }),
    );

    const client = new CustomerApiClient({ baseUrl: "", fetchImpl: fetchMock });
    const result = await client.getSession();

    expect(result.csrf_token).toBe("csrf-in-memory");
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/customer/session", {
      method: "GET",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
    });
  });

  it("fetches the conversation through the session-bound singular route", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(
      jsonResponse({
        conversation: {
          id: "conv_1",
          status: "ACTIVE",
          language: "en",
          script: "LATIN",
          started_at: "2026-12-25T00:00:00Z",
          last_message_at: null,
          opted_out: false,
          pending_prompt: null,
        },
        messages: [],
        request_id: "req_2",
      }),
    );

    const client = new CustomerApiClient({ baseUrl: "", fetchImpl: fetchMock });
    const result = await client.getConversation();

    expect(result.conversation.id).toBe("conv_1");
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/customer/conversation", {
      method: "GET",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
    });
  });

  it("submits a customer message with idempotency and CSRF headers", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(
      jsonResponse({
        message_id: "msg_1",
        status: "QUEUED",
        request_id: "req_3",
      }, 202),
    );

    const client = new CustomerApiClient({ baseUrl: "", fetchImpl: fetchMock });
    const result = await client.submitMessage(
      { text: "afternoon", language_hint: "en" },
      "request-key-001",
      "csrf-token-001",
    );

    expect(result).toEqual({ message_id: "msg_1", status: "QUEUED", request_id: "req_3" });
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/customer/conversation/messages", {
      method: "POST",
      body: JSON.stringify({ text: "afternoon", language_hint: "en" }),
      credentials: "include",
      headers: {
        "Content-Type": "application/json",
        "Idempotency-Key": "request-key-001",
        "X-CSRF-Token": "csrf-token-001",
      },
    });
  });

  it("rejects message submissions without idempotency and CSRF proof", async () => {
    const fetchMock = vi.fn<typeof fetch>();
    const client = new CustomerApiClient({ baseUrl: "", fetchImpl: fetchMock });

    await expect(client.submitMessage({ text: "hello" }, "", "csrf")).rejects.toThrow(
      "An Idempotency-Key is required.",
    );
    await expect(client.submitMessage({ text: "hello" }, "key", "")).rejects.toThrow(
      "An X-CSRF-Token is required.",
    );
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("parses structured CustomerApiErrorEnvelope responses", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(
      jsonResponse(
        {
          error: {
            code: "SESSION_EXPIRED",
            message: "This link has expired.",
            retryable: false,
            request_id: "req_err_1",
          },
        },
        410,
      ),
    );

    const client = new CustomerApiClient({ baseUrl: "", fetchImpl: fetchMock });
    await expect(client.exchangeSession({ token: "expired" })).rejects.toMatchObject({
      name: "CustomerApiError",
      code: "SESSION_EXPIRED",
      status: 410,
      retryable: false,
      requestId: "req_err_1",
    } satisfies Partial<CustomerApiError>);
  });

  it("falls back to HTTP status error when response body is not JSON", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(
      new Response("Service Unavailable", { status: 503 }),
    );

    const client = new CustomerApiClient({ baseUrl: "", fetchImpl: fetchMock });
    await expect(client.getConversation()).rejects.toMatchObject({
      name: "CustomerApiError",
      code: "HTTP_503",
      status: 503,
      retryable: true,
    } satisfies Partial<CustomerApiError>);
  });
});
