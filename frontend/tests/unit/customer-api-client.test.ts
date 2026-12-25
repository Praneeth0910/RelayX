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

  it("fetches a conversation with encoded id and credentials: include", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(
      jsonResponse({
        conversation: {
          id: "conv/1",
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
    const result = await client.getConversation("conv/1");

    expect(result.conversation.id).toBe("conv/1");
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/customer/conversations/conv%2F1", {
      method: "GET",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
    });
  });

  it("submits a customer message with client_message_id", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(
      jsonResponse({
        message: {
          id: "msg_1",
          direction: "INBOUND",
          processing_state: "ACCEPTED_FOR_PROCESSING",
          created_at: "2026-12-25T00:01:00Z",
        },
        conversation: { id: "conv_1", status: "ACTION_PENDING" },
        request_id: "req_3",
      }),
    );

    const client = new CustomerApiClient({ baseUrl: "", fetchImpl: fetchMock });
    const result = await client.submitMessage("conv_1", {
      text: "afternoon",
      client_message_id: "cm_1",
    });

    expect(result.message.processing_state).toBe("ACCEPTED_FOR_PROCESSING");
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/customer/conversations/conv_1/messages", {
      method: "POST",
      body: JSON.stringify({ text: "afternoon", client_message_id: "cm_1" }),
      credentials: "include",
      headers: { "Content-Type": "application/json" },
    });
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
    await expect(client.getConversation("conv_1")).rejects.toMatchObject({
      name: "CustomerApiError",
      code: "HTTP_503",
      status: 503,
      retryable: true,
    } satisfies Partial<CustomerApiError>);
  });
});
