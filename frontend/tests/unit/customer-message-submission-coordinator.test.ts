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
});
