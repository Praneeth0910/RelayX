import { describe, expect, it, vi } from "vitest";
import { CustomerApiError } from "@/lib/customer-chat/api-client";
import { CustomerMessageSubmissionCoordinator } from "@/lib/customer-chat/submission-coordinator";

describe("CustomerMessageSubmissionCoordinator", () => {
  it("retains the same key across an unknown outcome and resolves after accepted replay", async () => {
    const coordinator = new CustomerMessageSubmissionCoordinator(() => "message-key");
    const send = vi.fn()
      .mockRejectedValueOnce(new CustomerApiError({
        status: 0,
        code: "NETWORK_OUTCOME_UNKNOWN",
        message: "unknown",
        retryable: true,
      }))
      .mockResolvedValueOnce({ message_id: "message-1", status: "QUEUED", request_id: "request-1" });

    const payload = { text: "Please retry tomorrow" };
    await expect(coordinator.submit(payload, "csrf", send)).rejects.toMatchObject({ code: "NETWORK_OUTCOME_UNKNOWN" });
    expect(coordinator.pendingIdempotencyKey).toBe("message-key");

    await expect(coordinator.submit(payload, "csrf", send)).resolves.toMatchObject({ status: "QUEUED" });
    expect(send).toHaveBeenNthCalledWith(1, payload, { idempotencyKey: "message-key", csrfToken: "csrf" });
    expect(send).toHaveBeenNthCalledWith(2, payload, { idempotencyKey: "message-key", csrfToken: "csrf" });
    expect(coordinator.pendingIdempotencyKey).toBeNull();
  });

  it("releases the pending key after a definitive 422 rejection so a corrected payload can proceed", async () => {
    const coordinator = new CustomerMessageSubmissionCoordinator(() => "message-key");
    await expect(coordinator.submit({ text: "invalid" }, "csrf", async () => {
      throw new CustomerApiError({
        status: 422,
        code: "MESSAGE_INVALID",
        message: "Message rejected.",
        retryable: false,
      });
    })).rejects.toMatchObject({ status: 422 });

    expect(coordinator.pendingIdempotencyKey).toBeNull();
    await expect(coordinator.submit({ text: "corrected" }, "csrf", async () => ({
      message_id: "message-2", status: "QUEUED", request_id: "request-2",
    }))).resolves.toMatchObject({ message_id: "message-2" });
  });
  it("retains the original key for the one recoverable CSRF rejection", async () => {
    const coordinator = new CustomerMessageSubmissionCoordinator(() => "csrf-replay-key");
    const payload = { text: "same logical request" };
    await expect(coordinator.submit(payload, "stale-csrf", async () => {
      throw new CustomerApiError({
        status: 403,
        code: "CSRF_TOKEN_INVALID",
        message: "Refresh the CSRF token.",
        retryable: false,
      });
    })).rejects.toMatchObject({ code: "CSRF_TOKEN_INVALID" });

    expect(coordinator.pendingIdempotencyKey).toBe("csrf-replay-key");
    await expect(coordinator.submit(payload, "fresh-csrf", async (_body, options) => {
      expect(options).toEqual({ idempotencyKey: "csrf-replay-key", csrfToken: "fresh-csrf" });
      return { message_id: "message-3", status: "QUEUED", request_id: "request-3" };
    })).resolves.toMatchObject({ message_id: "message-3" });
    expect(coordinator.pendingIdempotencyKey).toBeNull();
  });

  it("retains IDEMPOTENCY_KEY_REUSED until the caller explicitly abandons that key", async () => {
    let generated = 0;
    const createKey = vi.fn(() => "message-key-" + ++generated);
    const coordinator = new CustomerMessageSubmissionCoordinator(createKey);
    const rejected = vi.fn(async () => {
      throw new CustomerApiError({
        status: 409,
        code: "IDEMPOTENCY_KEY_REUSED",
        message: "The idempotency key was already used with a different payload.",
        retryable: false,
      });
    });

    await expect(coordinator.submit({ text: "original payload" }, "csrf", rejected))
      .rejects.toMatchObject({ status: 409, code: "IDEMPOTENCY_KEY_REUSED" });
    expect(coordinator.pendingIdempotencyKey).toBe("message-key-1");
    expect(createKey).toHaveBeenCalledOnce();

    await expect(coordinator.submit({ text: "changed payload" }, "csrf", vi.fn()))
      .rejects.toMatchObject({ code: "PENDING_SUBMISSION_OUTCOME_UNKNOWN" });

    coordinator.abandon("message-key-1");
    expect(coordinator.pendingIdempotencyKey).toBeNull();

    await expect(coordinator.submit({ text: "corrected logical request" }, "csrf", async (_body, options) => {
      expect(options.idempotencyKey).toBe("message-key-2");
      return { message_id: "message-after-abandon", status: "QUEUED", request_id: "request-after-abandon" };
    })).resolves.toMatchObject({ message_id: "message-after-abandon", status: "QUEUED" });

    expect(createKey).toHaveBeenCalledTimes(2);
  });

});
