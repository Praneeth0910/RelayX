import { describe, expect, it, vi } from "vitest";
import { OperatorApiError } from "@/lib/ops/api-client";
import { OperatorOwnershipMutationCoordinator } from "@/lib/ops/ownership-mutation-coordinator";

describe("OperatorOwnershipMutationCoordinator", () => {
  it("reuses the exact key after an ambiguous network outcome", async () => {
    const coordinator = new OperatorOwnershipMutationCoordinator(() => "stable-owner-key");
    const execute = vi.fn()
      .mockRejectedValueOnce(new OperatorApiError({
        status: 0,
        code: "NETWORK_OUTCOME_UNKNOWN",
        message: "The ownership request outcome is unknown.",
        retryable: true,
      }))
      .mockResolvedValueOnce({ replayed: true });

    await expect(coordinator.run({
      conversationId: "conversation-1",
      action: "TAKEOVER",
      reason: "COMPLEX_CASE",
      execute,
    })).rejects.toMatchObject({ code: "NETWORK_OUTCOME_UNKNOWN" });

    expect(coordinator.getPendingIdempotencyKey("conversation-1", "TAKEOVER")).toBe("stable-owner-key");
    await expect(coordinator.run({
      conversationId: "conversation-1",
      action: "TAKEOVER",
      reason: "COMPLEX_CASE",
      execute,
    })).resolves.toEqual({ replayed: true });

    expect(execute).toHaveBeenNthCalledWith(1, "stable-owner-key");
    expect(execute).toHaveBeenNthCalledWith(2, "stable-owner-key");
    expect(coordinator.getPendingIdempotencyKey("conversation-1", "TAKEOVER")).toBeNull();
  });

  it("releases the pending key after a definitive conflict", async () => {
    const coordinator = new OperatorOwnershipMutationCoordinator(() => "conflict-key");
    await expect(coordinator.run({
      conversationId: "conversation-2",
      action: "RELEASE",
      reason: "OPERATOR_RELEASED",
      execute: async () => {
        throw new OperatorApiError({
          status: 409,
          code: "OWNERSHIP_CONFLICT",
          message: "The conversation cannot be released.",
          retryable: false,
        });
      },
    })).rejects.toMatchObject({ status: 409 });

    expect(coordinator.getPendingIdempotencyKey("conversation-2", "RELEASE")).toBeNull();
  });

  it("blocks a changed request while the original outcome is unresolved", async () => {
    const coordinator = new OperatorOwnershipMutationCoordinator(() => "pending-key");
    await expect(coordinator.run({
      conversationId: "conversation-3",
      action: "TAKEOVER",
      reason: "COMPLEX_CASE",
      execute: async () => {
        throw new OperatorApiError({
          status: 503,
          code: "HTTP_503",
          message: "Unavailable",
          retryable: true,
        });
      },
    })).rejects.toMatchObject({ status: 503 });

    await expect(coordinator.run({
      conversationId: "conversation-3",
      action: "TAKEOVER",
      reason: "OTHER",
      execute: vi.fn(),
    })).rejects.toThrow("PENDING_OWNERSHIP_OUTCOME_MUST_BE_RESOLVED_FIRST");
  });
});
