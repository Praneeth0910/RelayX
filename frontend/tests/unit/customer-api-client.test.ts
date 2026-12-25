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
    const client = new CustomerApiClient({ baseUrl: "https://api.relayx.test/", fetchImpl: fetchMock });
    const result = await client.exchangeSession({ token: "one-time-tok" });

    expect(result.conversation_id).toBe("conv_123");
    expect(fetchMock).toHaveBeenCalledWith(
      "https://api.relayx.test/api/v1/customer/session/exchange",
      {
        method: "POST",
        body: JSON.stringify({ token: "one-time-tok" }),
        credentials: "include",
        headers: { "Content-Type": "application/json" },
      },
    );
  });

  it("reads the authenticated session and CSRF token with the HttpOnly cookie", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(
      jsonResponse({
        conversation_id: "conv_123",
        expires_at: "2026-12-26T00:00:00Z",
        csrf_token: "csrf-in-memory",
        request_id: "req_session",
      }),
    );
    const client = new CustomerApiClient({ baseUrl: "", fetchImpl: fetchMock });

    const session = await client.getSession();

    expect(session.csrf_token).toBe("csrf-in-memory");
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/customer/session", {
      method: "GET",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
    });
  });

  it("reads the conversation from the cookie-bound singular route without a client conversation ID", async () => {
    const payload = {
      conversation: {
        id: "conv_123", status: "ACTIVE" as const, language: "en" as const, script: "LATIN" as const,
        started_at: "2026-12-25T00:00:00Z", last_message_at: null, opted_out: false, pending_prompt: null,
      },
      messages: [],
      request_id: "req_2",
    };
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(jsonResponse(payload));
    const client = new CustomerApiClient({ baseUrl: "", fetchImpl: fetchMock });

    const result = await client.getConversation();

    expect(result.conversation.id).toBe("conv_123");
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/customer/conversation", {
      method: "GET",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
    });
  });

  it("submits the agreed body with idempotency and CSRF headers and returns immutable QUEUED acceptance", async () => {
    const accepted = { message_id: "msg_1", status: "QUEUED" as const, request_id: "req_3" };
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(jsonResponse(accepted, 202));
    const client = new CustomerApiClient({ baseUrl: "", fetchImpl: fetchMock });
    const body = { text: "Please try tomorrow afternoon.", language_hint: "en" as const };

    const result = await client.submitMessage(body, {
      idempotencyKey: "msg-request-1",
      csrfToken: "csrf-test-token",
    });

    expect(result).toEqual(accepted);
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/customer/conversation/messages", {
      method: "POST",
      body: JSON.stringify(body),
      credentials: "include",
      headers: {
        "Content-Type": "application/json",
        "Idempotency-Key": "msg-request-1",
        "X-CSRF-Token": "csrf-test-token",
      },
    });
  });

  it("fails closed when idempotency or CSRF values are absent", async () => {
    const fetchMock = vi.fn<typeof fetch>();
    const client = new CustomerApiClient({ baseUrl: "", fetchImpl: fetchMock });

    await expect(client.submitMessage({ text: "hello" }, {
      idempotencyKey: "",
      csrfToken: "csrf",
    })).rejects.toMatchObject({ code: "IDEMPOTENCY_KEY_REQUIRED" });
    await expect(client.submitMessage({ text: "hello" }, {
      idempotencyKey: "key",
      csrfToken: "",
    })).rejects.toMatchObject({ code: "CSRF_TOKEN_REQUIRED" });
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("parses structured CustomerApiErrorEnvelope responses", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(
      jsonResponse({
        error: {
          code: "SESSION_EXPIRED",
          message: "This link has expired.",
          retryable: false,
          request_id: "req_err_1",
        },
      }, 410),
    );
    const client = new CustomerApiClient({ baseUrl: "", fetchImpl: fetchMock });

    await expect(client.exchangeSession({ token: "expired" })).rejects.toMatchObject({
      name: "CustomerApiError", code: "SESSION_EXPIRED", status: 410,
      retryable: false, requestId: "req_err_1",
    } satisfies Partial<CustomerApiError>);
  });

  it("falls back to an HTTP status error when the response body is not JSON", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(
      new Response("Service Unavailable", { status: 503 }),
    );
    const client = new CustomerApiClient({ baseUrl: "", fetchImpl: fetchMock });

    await expect(client.getConversation()).rejects.toMatchObject({
      name: "CustomerApiError", code: "HTTP_503", status: 503, retryable: true,
    } satisfies Partial<CustomerApiError>);
  });
});
