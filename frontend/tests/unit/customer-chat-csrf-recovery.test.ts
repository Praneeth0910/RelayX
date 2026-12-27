import { describe, expect, it, vi } from "vitest";
import { CustomerApiClient } from "@/lib/customer-chat/api-client";
import { CustomerSessionMemory } from "@/lib/customer-chat/session-memory";
import { CustomerMessageSubmissionCoordinator } from "@/lib/customer-chat/submission-coordinator";
import { submitCustomerMessageWithCsrfRecovery } from "@/lib/customer-chat/submit-with-csrf-recovery";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const initialSession = {
  conversation_id: "conversation-csrf-recovery",
  expires_at: "2026-12-25T16:00:00Z",
  idle_expires_at: "2026-12-25T09:30:00Z",
  absolute_expires_at: "2026-12-25T16:00:00Z",
  csrf_token: "csrf-before",
  csrf_expires_at: "2026-12-25T16:00:00Z",
  request_id: "session-before",
};

describe("submitCustomerMessageWithCsrfRecovery", () => {
  it("refreshes CSRF once and retries the same body/key with the refreshed token", async () => {
    const accepted = {
      message_id: "message-after-csrf-refresh",
      status: "QUEUED" as const,
      request_id: "request-after-refresh",
    };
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
      .mockResolvedValueOnce(jsonResponse(accepted, 202));
    const client = new CustomerApiClient({ baseUrl: "", fetchImpl: fetchMock });
    const session = new CustomerSessionMemory();
    session.setFromSessionResponse(initialSession);
    let generatedKeys = 0;
    const createKey = vi.fn(() => "message-key-" + ++generatedKeys);
    const coordinator = new CustomerMessageSubmissionCoordinator(createKey);
    const payload = { text: "Please try tomorrow afternoon.", language_hint: "en" as const };

    await expect(
      submitCustomerMessageWithCsrfRecovery({ client, session, coordinator, payload }),
    ).resolves.toEqual(accepted);

    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
      "/api/v1/customer/conversation/messages",
      "/api/v1/customer/session",
      "/api/v1/customer/conversation/messages",
    ]);
    const firstAttempt = fetchMock.mock.calls[0][1];
    const secondAttempt = fetchMock.mock.calls[2][1];
    expect(firstAttempt?.body).toBe(JSON.stringify(payload));
    expect(secondAttempt?.body).toBe(firstAttempt?.body);
    expect(firstAttempt?.headers).toMatchObject({
      "Idempotency-Key": "message-key-1",
      "X-CSRF-Token": "csrf-before",
    });
    expect(secondAttempt?.headers).toMatchObject({
      "Idempotency-Key": "message-key-1",
      "X-CSRF-Token": "csrf-refreshed",
    });
    expect(session.requireCsrfToken()).toBe("csrf-refreshed");
    expect(coordinator.pendingIdempotencyKey).toBeNull();
    expect(createKey).toHaveBeenCalledOnce();
  });

  it("does not retry a second CSRF rejection and keeps the unresolved key", async () => {
    const fetchMock = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(jsonResponse({
        error: {
          code: "CSRF_TOKEN_INVALID",
          message: "Token invalid.",
          retryable: false,
        },
      }, 403))
      .mockResolvedValueOnce(jsonResponse({
        ...initialSession,
        csrf_token: "csrf-refreshed",
      }))
      .mockResolvedValueOnce(jsonResponse({
        error: {
          code: "CSRF_TOKEN_INVALID",
          message: "Token rejected again.",
          retryable: false,
        },
      }, 403));
    const client = new CustomerApiClient({ baseUrl: "", fetchImpl: fetchMock });
    const session = new CustomerSessionMemory();
    session.setFromSessionResponse(initialSession);
    const coordinator = new CustomerMessageSubmissionCoordinator(() => "pending-csrf-key");

    await expect(
      submitCustomerMessageWithCsrfRecovery({
        client,
        session,
        coordinator,
        payload: { text: "same text" },
      }),
    ).rejects.toMatchObject({ code: "CSRF_TOKEN_INVALID", status: 403 });

    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(coordinator.pendingIdempotencyKey).toBe("pending-csrf-key");
    expect(session.getCsrfToken()).toBeNull();
  });

  it("does not turn a permission 403 or an ambiguous transport failure into an automatic retry", async () => {
    const permissionFetch = vi.fn<typeof fetch>().mockResolvedValueOnce(
      jsonResponse({
        error: {
          code: "CUSTOMER_PERMISSION_DENIED",
          message: "The session is not allowed to perform this operation.",
          retryable: false,
        },
      }, 403),
    );
    const permissionClient = new CustomerApiClient({ baseUrl: "", fetchImpl: permissionFetch });
    const permissionSession = new CustomerSessionMemory();
    permissionSession.setFromSessionResponse(initialSession);
    const permissionCoordinator = new CustomerMessageSubmissionCoordinator(() => "permission-key");

    await expect(
      submitCustomerMessageWithCsrfRecovery({
        client: permissionClient,
        session: permissionSession,
        coordinator: permissionCoordinator,
        payload: { text: "hello" },
      }),
    ).rejects.toMatchObject({ code: "CUSTOMER_PERMISSION_DENIED" });
    expect(permissionFetch).toHaveBeenCalledTimes(1);
    expect(permissionCoordinator.pendingIdempotencyKey).toBeNull();
    expect(permissionSession.getCsrfToken()).toBeNull();

    const networkFetch = vi.fn<typeof fetch>().mockRejectedValueOnce(
      new TypeError("connection lost"),
    );
    const networkClient = new CustomerApiClient({ baseUrl: "", fetchImpl: networkFetch });
    const networkSession = new CustomerSessionMemory();
    networkSession.setFromSessionResponse(initialSession);
    const networkCoordinator = new CustomerMessageSubmissionCoordinator(() => "network-key");

    await expect(
      submitCustomerMessageWithCsrfRecovery({
        client: networkClient,
        session: networkSession,
        coordinator: networkCoordinator,
        payload: { text: "hello" },
      }),
    ).rejects.toMatchObject({
      code: "NETWORK_OUTCOME_UNKNOWN",
      status: 0,
      retryable: true,
    });
    expect(networkFetch).toHaveBeenCalledTimes(1);
    expect(networkCoordinator.pendingIdempotencyKey).toBe("network-key");
    expect(networkSession.requireCsrfToken()).toBe("csrf-before");
  });

  it("does not discard the pending key if the session refresh after 403 reports an expired session", async () => {
    const fetchMock = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(jsonResponse({
        error: {
          code: "CSRF_TOKEN_INVALID",
          message: "Token invalid.",
          retryable: false,
        },
      }, 403))
      .mockResolvedValueOnce(jsonResponse({
        error: {
          code: "CUSTOMER_SESSION_EXPIRED",
          message: "Session expired.",
          retryable: false,
        },
      }, 401));
    const client = new CustomerApiClient({ baseUrl: "", fetchImpl: fetchMock });
    const session = new CustomerSessionMemory();
    session.setFromSessionResponse(initialSession);
    const coordinator = new CustomerMessageSubmissionCoordinator(() => "pending-reexchange-key");

    await expect(
      submitCustomerMessageWithCsrfRecovery({
        client,
        session,
        coordinator,
        payload: { text: "same logical message" },
      }),
    ).rejects.toMatchObject({ code: "CUSTOMER_SESSION_EXPIRED", status: 401 });
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(session.getCsrfToken()).toBeNull();
    expect(coordinator.pendingIdempotencyKey).toBe("pending-reexchange-key");
  });
});
