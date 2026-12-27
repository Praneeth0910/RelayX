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
        idle_expires_at: "2026-12-25T09:00:00Z",
        absolute_expires_at: "2026-12-26T00:00:00Z",
        request_id: "req_1",
      }),
    );
    const client = new CustomerApiClient({ baseUrl: "https://api.relayx.test/", fetchImpl: fetchMock });
    const token = "g".repeat(32);
    const result = await client.exchangeSession({ token });

    expect(result.conversation_id).toBe("conv_123");
    expect(fetchMock).toHaveBeenCalledWith(
      "https://api.relayx.test/api/v1/customer/session/exchange",
      {
        method: "POST",
        body: JSON.stringify({ token }),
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
        idle_expires_at: "2026-12-25T09:00:00Z",
        absolute_expires_at: "2026-12-26T00:00:00Z",
        csrf_token: "csrf-in-memory",
        csrf_expires_at: "2026-12-26T00:00:00Z",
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

  it("confirms a proposal with a separate operation idempotency key", async () => {
    const confirmed = {
      proposal_id: "proposal-1",
      status: "CONFIRMED" as const,
      confirmed_at: "2026-12-25T08:25:00Z",
      replayed: false,
      request_id: "req_confirm_1",
    };
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(jsonResponse(confirmed));
    const client = new CustomerApiClient({ baseUrl: "", fetchImpl: fetchMock });
    await expect(client.confirmProposal("proposal/1", {
      idempotencyKey: "proposal-confirm-key-1",
      csrfToken: "csrf-confirm-1",
    })).resolves.toEqual(confirmed);
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/customer/conversation/proposals/proposal%2F1/confirm",
      {
        method: "POST",
        body: JSON.stringify({}),
        credentials: "include",
        headers: {
          "Content-Type": "application/json",
          "Idempotency-Key": "proposal-confirm-key-1",
          "X-CSRF-Token": "csrf-confirm-1",
        },
      },
    );
  });

  it("rejects an empty proposal ID without making a request", async () => {
    const fetchMock = vi.fn<typeof fetch>();
    const client = new CustomerApiClient({ baseUrl: "", fetchImpl: fetchMock });
    await expect(client.confirmProposal(" ", {
      idempotencyKey: "proposal-key",
      csrfToken: "csrf",
    })).rejects.toMatchObject({ code: "PROPOSAL_ID_REQUIRED", status: 400 });
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("posts an authenticated render acknowledgement and returns DISPLAYED, not DELIVERED", async () => {
    const displayed = {
      message_id: "outbound-message-1",
      status: "DISPLAYED" as const,
      displayed_at: "2026-12-25T08:20:00Z",
      request_id: "req_render_1",
    };
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(jsonResponse(displayed, 200));
    const client = new CustomerApiClient({ baseUrl: "", fetchImpl: fetchMock });

    const result = await client.acknowledgeRenderedMessage("outbound/message-1", {
      idempotencyKey: "render-ack-key-1",
      csrfToken: "csrf-render-1",
    });

    expect(result).toEqual(displayed);
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/customer/conversation/messages/outbound%2Fmessage-1/render-ack",
      {
        method: "POST",
        body: JSON.stringify({}),
        credentials: "include",
        headers: {
          "Content-Type": "application/json",
          "Idempotency-Key": "render-ack-key-1",
          "X-CSRF-Token": "csrf-render-1",
        },
      },
    );
  });

  it("parses IDEMPOTENCY_KEY_REUSED as a definitive 409 conflict", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(
      jsonResponse({
        error: {
          code: "IDEMPOTENCY_KEY_REUSED",
          message: "The key was already used with different content.",
          retryable: false,
          request_id: "req_conflict",
        },
      }, 409),
    );
    const client = new CustomerApiClient({ baseUrl: "", fetchImpl: fetchMock });

    await expect(
      client.submitMessage({ text: "changed text" }, {
        idempotencyKey: "reused-key",
        csrfToken: "csrf",
      }),
    ).rejects.toMatchObject({
      name: "CustomerApiError",
      code: "IDEMPOTENCY_KEY_REUSED",
      status: 409,
      retryable: false,
      requestId: "req_conflict",
    } satisfies Partial<CustomerApiError>);
  });

  it("fails closed when idempotency or CSRF values are absent", async () => {
    const fetchMock = vi.fn<typeof fetch>();
    const client = new CustomerApiClient({ baseUrl: "", fetchImpl: fetchMock });

    await expect(client.submitMessage({ text: "hello" }, {
      idempotencyKey: "",
      csrfToken: "csrf",
    })).rejects.toMatchObject({ code: "IDEMPOTENCY_KEY_REQUIRED", status: 400 });
    await expect(client.submitMessage({ text: "hello" }, {
      idempotencyKey: "key",
      csrfToken: "",
    })).rejects.toMatchObject({ code: "CSRF_TOKEN_REQUIRED", status: 403 });
    await expect(client.acknowledgeRenderedMessage("", {
      idempotencyKey: "key",
      csrfToken: "csrf",
    })).rejects.toMatchObject({ code: "MESSAGE_ID_REQUIRED", status: 400 });
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("parses structured CustomerApiErrorEnvelope responses", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(
      jsonResponse({
        error: {
          code: "CUSTOMER_SESSION_EXPIRED",
          message: "This link has expired.",
          retryable: false,
          request_id: "req_err_1",
        },
      }, 401),
    );
    const client = new CustomerApiClient({ baseUrl: "", fetchImpl: fetchMock });

    await expect(client.exchangeSession({ token: "expired" })).rejects.toMatchObject({
      name: "CustomerApiError", code: "CUSTOMER_SESSION_EXPIRED", status: 401,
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

  it("rotates CSRF only through the explicit session rotation endpoint", async () => {
    const rotated = {
      conversation_id: "conv_123",
      expires_at: "2026-12-26T00:00:00Z",
      idle_expires_at: "2026-12-25T09:30:00Z",
      absolute_expires_at: "2026-12-26T00:00:00Z",
      csrf_token: "csrf-after-rotate",
      csrf_expires_at: "2026-12-26T00:00:00Z",
      request_id: "req_rotate",
    };
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(jsonResponse(rotated));
    const client = new CustomerApiClient({ baseUrl: "", fetchImpl: fetchMock });

    await expect(client.rotateCsrfToken("csrf-current")).resolves.toEqual(rotated);
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/customer/session/csrf/rotate", {
      method: "POST",
      body: JSON.stringify({}),
      credentials: "include",
      headers: {
        "Content-Type": "application/json",
        "X-CSRF-Token": "csrf-current",
      },
    });
  });

  it("surfaces CSRF 403 and validation 422 responses without treating them as success", async () => {
    const forbidden = jsonResponse({
      error: { code: "CSRF_TOKEN_INVALID", message: "Refresh the security token.", retryable: false, request_id: "req_403" },
    }, 403);
    const unprocessable = jsonResponse({
      error: { code: "MESSAGE_INVALID", message: "Message text is invalid.", retryable: false, request_id: "req_422" },
    }, 422);
    const fetchMock = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(forbidden)
      .mockResolvedValueOnce(unprocessable);
    const client = new CustomerApiClient({ baseUrl: "", fetchImpl: fetchMock });

    await expect(client.submitMessage({ text: "hello" }, {
      idempotencyKey: "csrf-key",
      csrfToken: "stale-csrf",
    })).rejects.toMatchObject({ code: "CSRF_TOKEN_INVALID", status: 403, retryable: false, requestId: "req_403" });
    await expect(client.submitMessage({ text: "hello" }, {
      idempotencyKey: "validation-key",
      csrfToken: "valid-csrf",
    })).rejects.toMatchObject({ code: "MESSAGE_INVALID", status: 422, retryable: false, requestId: "req_422" });
  });

  it("marks a lost message POST response as an unknown outcome for same-key retry", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockRejectedValueOnce(new TypeError("socket closed"));
    const client = new CustomerApiClient({ baseUrl: "", fetchImpl: fetchMock });

    await expect(client.submitMessage({ text: "Please retry" }, {
      idempotencyKey: "retry-same-key",
      csrfToken: "csrf",
    })).rejects.toMatchObject({
      code: "NETWORK_OUTCOME_UNKNOWN",
      status: 0,
      retryable: true,
    });
  });

  it("rejects a malformed successful response instead of rendering fabricated acceptance", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(
      jsonResponse({ message_id: "message-1", status: "ACCEPTED", request_id: "req_bad" }, 202),
    );
    const client = new CustomerApiClient({ baseUrl: "", fetchImpl: fetchMock });

    await expect(client.submitMessage({ text: "Please retry" }, {
      idempotencyKey: "malformed-key",
      csrfToken: "csrf",
    })).rejects.toMatchObject({
      code: "INVALID_API_RESPONSE",
      status: 0,
      retryable: true,
    });
  });

});
