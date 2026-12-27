import { describe, expect, it, vi } from "vitest";
import { CustomerApiClient } from "@/lib/customer-chat/api-client";
import type { AcknowledgeRenderedCustomerMessageResponse } from "@/lib/customer-chat/contracts";
import { CustomerSessionMemory } from "@/lib/customer-chat/session-memory";
import {
  acknowledgeCustomerMessageWithCsrfRecovery,
  createCustomerRenderAcknowledgementHandler,
} from "@/lib/customer-chat/render-ack-recovery";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const initialSession = {
  conversation_id: "conversation-render-ack",
  expires_at: "2026-12-25T16:00:00Z",
  idle_expires_at: "2026-12-25T09:30:00Z",
  absolute_expires_at: "2026-12-25T16:00:00Z",
  csrf_token: "csrf-before",
  csrf_expires_at: "2026-12-25T16:00:00Z",
  request_id: "session-before",
};

function displayed(messageId: string): AcknowledgeRenderedCustomerMessageResponse {
  return {
    message_id: messageId,
    status: "DISPLAYED",
    displayed_at: "2026-12-25T09:10:00Z",
    request_id: "request-displayed",
  };
}

describe("acknowledgeCustomerMessageWithCsrfRecovery", () => {
  it("refreshes one invalid CSRF token and reuses the exact message ID and ACK key", async () => {
    const fetchMock = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(jsonResponse({
        error: {
          code: "CSRF_TOKEN_INVALID",
          message: "The CSRF token is no longer current.",
          retryable: false,
          request_id: "request-csrf-rejected",
        },
      }, 403))
      .mockResolvedValueOnce(jsonResponse({
        ...initialSession,
        csrf_token: "csrf-refreshed",
        request_id: "session-refreshed",
      }))
      .mockResolvedValueOnce(jsonResponse(displayed("outbound-message-42")));
    const client = new CustomerApiClient({ baseUrl: "", fetchImpl: fetchMock });
    const session = new CustomerSessionMemory();
    session.setFromSessionResponse(initialSession);

    await expect(
      acknowledgeCustomerMessageWithCsrfRecovery({
        client,
        session,
        messageId: "outbound-message-42",
        idempotencyKey: "render-ack-logical-key",
      }),
    ).resolves.toEqual(displayed("outbound-message-42"));

    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
      "/api/v1/customer/conversation/messages/outbound-message-42/render-ack",
      "/api/v1/customer/session",
      "/api/v1/customer/conversation/messages/outbound-message-42/render-ack",
    ]);
    const first = fetchMock.mock.calls[0][1];
    const retry = fetchMock.mock.calls[2][1];
    expect(first?.body).toBe("{}");
    expect(retry?.body).toBe(first?.body);
    expect(first?.headers).toMatchObject({
      "Idempotency-Key": "render-ack-logical-key",
      "X-CSRF-Token": "csrf-before",
    });
    expect(retry?.headers).toMatchObject({
      "Idempotency-Key": "render-ack-logical-key",
      "X-CSRF-Token": "csrf-refreshed",
    });
    expect(session.requireCsrfToken()).toBe("csrf-refreshed");
  });

  it("does not retry a second CSRF rejection and clears the rejected token", async () => {
    const fetchMock = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(jsonResponse({
        error: { code: "CSRF_TOKEN_INVALID", message: "Stale token.", retryable: false },
      }, 403))
      .mockResolvedValueOnce(jsonResponse({
        ...initialSession,
        csrf_token: "csrf-refreshed",
      }))
      .mockResolvedValueOnce(jsonResponse({
        error: { code: "CSRF_TOKEN_INVALID", message: "Rejected again.", retryable: false },
      }, 403));
    const client = new CustomerApiClient({ baseUrl: "", fetchImpl: fetchMock });
    const session = new CustomerSessionMemory();
    session.setFromSessionResponse(initialSession);

    await expect(
      acknowledgeCustomerMessageWithCsrfRecovery({
        client,
        session,
        messageId: "outbound-message-43",
        idempotencyKey: "stable-render-ack-key",
      }),
    ).rejects.toMatchObject({ code: "CSRF_TOKEN_INVALID", status: 403 });

    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(fetchMock.mock.calls[0][1]?.headers).toMatchObject({
      "Idempotency-Key": "stable-render-ack-key",
    });
    expect(fetchMock.mock.calls[2][1]?.headers).toMatchObject({
      "Idempotency-Key": "stable-render-ack-key",
    });
    expect(session.getCsrfToken()).toBeNull();
  });

  it("does not retry permission errors or ambiguous network failures", async () => {
    const forbidden = vi.fn<typeof fetch>().mockResolvedValueOnce(jsonResponse({
      error: {
        code: "CUSTOMER_PERMISSION_DENIED",
        message: "The current session cannot acknowledge this message.",
        retryable: false,
      },
    }, 403));
    const forbiddenClient = new CustomerApiClient({ baseUrl: "", fetchImpl: forbidden });
    const forbiddenSession = new CustomerSessionMemory();
    forbiddenSession.setFromSessionResponse(initialSession);

    await expect(
      acknowledgeCustomerMessageWithCsrfRecovery({
        client: forbiddenClient,
        session: forbiddenSession,
        messageId: "outbound-message-forbidden",
        idempotencyKey: "forbidden-key",
      }),
    ).rejects.toMatchObject({ code: "CUSTOMER_PERMISSION_DENIED" });
    expect(forbidden).toHaveBeenCalledTimes(1);
    expect(forbiddenSession.getCsrfToken()).toBeNull();

    const network = vi.fn<typeof fetch>().mockRejectedValueOnce(new TypeError("ACK response lost"));
    const networkClient = new CustomerApiClient({ baseUrl: "", fetchImpl: network });
    const networkSession = new CustomerSessionMemory();
    networkSession.setFromSessionResponse(initialSession);

    await expect(
      acknowledgeCustomerMessageWithCsrfRecovery({
        client: networkClient,
        session: networkSession,
        messageId: "outbound-message-network",
        idempotencyKey: "network-ack-key",
      }),
    ).rejects.toMatchObject({
      code: "NETWORK_OUTCOME_UNKNOWN",
      status: 0,
      retryable: true,
    });
    expect(network).toHaveBeenCalledTimes(1);
    expect(networkSession.requireCsrfToken()).toBe("csrf-before");
  });

  it("does not retry when the session GET reports expiry", async () => {
    const fetchMock = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(jsonResponse({
        error: { code: "CSRF_TOKEN_INVALID", message: "Stale token.", retryable: false },
      }, 403))
      .mockResolvedValueOnce(jsonResponse({
        error: {
          code: "CUSTOMER_SESSION_EXPIRED",
          message: "The customer session has expired.",
          retryable: false,
        },
      }, 401));
    const client = new CustomerApiClient({ baseUrl: "", fetchImpl: fetchMock });
    const session = new CustomerSessionMemory();
    session.setFromSessionResponse(initialSession);

    await expect(
      acknowledgeCustomerMessageWithCsrfRecovery({
        client,
        session,
        messageId: "outbound-message-expired",
        idempotencyKey: "expired-session-ack-key",
      }),
    ).rejects.toMatchObject({ code: "CUSTOMER_SESSION_EXPIRED", status: 401 });

    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(session.getCsrfToken()).toBeNull();
  });
  it("binds the ACK handler to the conversation returned by the cookie-backed session", async () => {
    const fetchMock = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(jsonResponse(displayed("outbound-bound")));
    const client = new CustomerApiClient({ baseUrl: "", fetchImpl: fetchMock });
    const session = new CustomerSessionMemory();
    session.setFromSessionResponse(initialSession);
    expect(session.getConversationId()).toBe("conversation-render-ack");

    const acknowledge = createCustomerRenderAcknowledgementHandler(client, session);
    await expect(
      acknowledge("conversation-render-ack", "outbound-bound", "bound-ack-key"),
    ).resolves.toEqual(displayed("outbound-bound"));

    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock.mock.calls[0][0]).toBe(
      "/api/v1/customer/conversation/messages/outbound-bound/render-ack",
    );
  });

  it("rejects a stale or mismatched conversation before making a render ACK request", async () => {
    const fetchMock = vi.fn<typeof fetch>();
    const client = new CustomerApiClient({ baseUrl: "", fetchImpl: fetchMock });
    const session = new CustomerSessionMemory();
    session.setFromSessionResponse(initialSession);
    const acknowledge = createCustomerRenderAcknowledgementHandler(client, session);

    await expect(
      acknowledge("different-conversation", "outbound-stale", "stale-ack-key"),
    ).rejects.toThrow("CUSTOMER_CONVERSATION_MISMATCH");
    await expect(
      acknowledge("", "outbound-stale", "stale-ack-key"),
    ).rejects.toThrow("CUSTOMER_CONVERSATION_MISMATCH");
    expect(fetchMock).not.toHaveBeenCalled();
  });

});
