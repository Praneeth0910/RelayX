import { describe, expect, it, vi } from "vitest";
import { CustomerApiClient, CustomerApiError } from "@/lib/customer-chat/api-client";
import type {
  PreparedCustomerMessageSubmission,
  PreparedCustomerRenderAcknowledgement,
} from "@/lib/customer-chat/submission";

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
  it("reuses the same prepared payload and idempotency key after an ambiguous transport failure", async () => {
    const accepted = { message_id: "msg_retry", status: "QUEUED" as const, request_id: "req_retry" };
    const fetchMock = vi.fn<typeof fetch>()
      .mockRejectedValueOnce(new TypeError("connection reset after request write"))
      .mockResolvedValueOnce(jsonResponse(accepted, 202));
    const keyFactory = vi.fn(() => "logical-submission-1");
    const client = new CustomerApiClient({
      baseUrl: "",
      fetchImpl: fetchMock,
      idempotencyKeyFactory: keyFactory,
    });
    const originalPayload = { text: "Please try tomorrow afternoon.", language_hint: "en" as const };
    const prepared: PreparedCustomerMessageSubmission = client.prepareMessage(originalPayload);

    expect(prepared.idempotencyKey).toBe("logical-submission-1");
    expect(Object.isFrozen(prepared)).toBe(true);
    expect(Object.isFrozen(prepared.payload)).toBe(true);

    originalPayload.text = "Changed after prepare";
    await expect(client.submitPreparedMessage(prepared, "csrf-token-1")).rejects.toThrow(
      "connection reset after request write",
    );

    const result = await client.submitPreparedMessage(prepared, "csrf-token-1");

    expect(result).toEqual(accepted);
    expect(keyFactory).toHaveBeenCalledTimes(1);
    const firstCall = fetchMock.mock.calls[0];
    const secondCall = fetchMock.mock.calls[1];
    expect(firstCall[0]).toBe("/api/v1/customer/conversation/messages");
    expect(secondCall[0]).toBe(firstCall[0]);
    expect(firstCall[1]?.body).toBe(secondCall[1]?.body);
    expect(firstCall[1]?.headers).toEqual(secondCall[1]?.headers);
    expect(firstCall[1]?.headers).toMatchObject({
      "Idempotency-Key": "logical-submission-1",
      "X-CSRF-Token": "csrf-token-1",
    });
  });

  it("surfaces a 409 idempotency payload conflict as a non-retryable API error", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(
      jsonResponse({
        error: {
          code: "IDEMPOTENCY_KEY_REUSED",
          message: "The key was already used with a different payload.",
          retryable: false,
          request_id: "req_conflict",
        },
      }, 409),
    );
    const client = new CustomerApiClient({ baseUrl: "", fetchImpl: fetchMock });

    await expect(
      client.submitMessage(
        { text: "A changed request" },
        { idempotencyKey: "already-used", csrfToken: "csrf-token" },
      ),
    ).rejects.toMatchObject({
      name: "CustomerApiError",
      code: "IDEMPOTENCY_KEY_REUSED",
      status: 409,
      retryable: false,
      requestId: "req_conflict",
    } satisfies Partial<CustomerApiError>);
  });

  it("creates a new key for a separately prepared logical submission", () => {
    const keys = ["logical-1", "logical-2"];
    const keyFactory = vi.fn(() => keys.shift() ?? "");
    const client = new CustomerApiClient({ fetchImpl: vi.fn(), idempotencyKeyFactory: keyFactory });

    const first = client.prepareMessage({ text: "First message" });
    const second = client.prepareMessage({ text: "Second message" });

    expect(first.idempotencyKey).toBe("logical-1");
    expect(second.idempotencyKey).toBe("logical-2");
    expect(first.idempotencyKey).not.toBe(second.idempotencyKey);
  });

  it("posts the exact authenticated render-ack contract and returns DISPLAYED evidence", async () => {
    const displayed = {
      message_id: "outbound-message-42",
      status: "DISPLAYED" as const,
      request_id: "req_displayed",
    };
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(jsonResponse(displayed, 200));
    const client = new CustomerApiClient({
      baseUrl: "https://api.relayx.test",
      fetchImpl: fetchMock,
      idempotencyKeyFactory: () => "render-ack-key-1",
    });
    const prepared: PreparedCustomerRenderAcknowledgement =
      client.prepareRenderAcknowledgement("outbound-message-42");

    const result = await client.acknowledgeRenderedMessage(prepared, "csrf-current");

    expect(result).toEqual(displayed);
    expect(fetchMock).toHaveBeenCalledWith(
      "https://api.relayx.test/api/v1/customer/conversation/messages/outbound-message-42/render-ack",
      {
        method: "POST",
        body: "{}",
        credentials: "include",
        headers: {
          "Content-Type": "application/json",
          "Idempotency-Key": "render-ack-key-1",
          "X-CSRF-Token": "csrf-current",
        },
      },
    );
  });

  it("reuses the same render-ack key after an ambiguous response", async () => {
    const displayed = {
      message_id: "outbound-message-ambiguous",
      status: "DISPLAYED" as const,
      request_id: "req_displayed_retry",
    };
    const fetchMock = vi.fn<typeof fetch>()
      .mockRejectedValueOnce(new TypeError("ack response lost"))
      .mockResolvedValueOnce(jsonResponse(displayed));
    const client = new CustomerApiClient({
      baseUrl: "",
      fetchImpl: fetchMock,
      idempotencyKeyFactory: () => "render-ack-stable-key",
    });
    const prepared = client.prepareRenderAcknowledgement("outbound-message-ambiguous");

    await expect(client.acknowledgeRenderedMessage(prepared, "csrf-current")).rejects.toThrow(
      "ack response lost",
    );
    await expect(
      client.acknowledgeRenderedMessage(prepared, "csrf-current"),
    ).resolves.toEqual(displayed);

    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(fetchMock.mock.calls[0][1]?.body).toBe("{}");
    expect(fetchMock.mock.calls[1][1]?.body).toBe("{}");
    expect(fetchMock.mock.calls[0][1]?.headers).toEqual(fetchMock.mock.calls[1][1]?.headers);
    expect(fetchMock.mock.calls[1][1]?.headers).toMatchObject({
      "Idempotency-Key": "render-ack-stable-key",
      "X-CSRF-Token": "csrf-current",
    });
  });

});
