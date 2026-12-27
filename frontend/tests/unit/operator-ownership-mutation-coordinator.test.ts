import { describe, expect, it, vi } from "vitest";
import { OperatorApiError } from "@/lib/ops/api-client";
import {
  OperatorOwnershipMutationCoordinator,
  runReconciledOwnershipMutation,
} from "@/lib/ops/ownership-mutation-coordinator";
import type { OperatorConversationDetailResponse } from "@/lib/ops/api-client";

const detail = (
  status: "HUMAN_QUEUE" | "HUMAN_ACTIVE" | "ACTIVE",
  owner: { operator_ref: string } | null,
  intervention: "ACTIVE" | "RELEASED" | null,
): OperatorConversationDetailResponse => ({
  conversation: {
    id: "conversation-1",
    status,
    language: "en",
    script: "LATIN",
    started_at: "2026-12-25T08:00:00Z",
    last_message_at: null,
    closed_at: null,
    reminder_count: 0,
    updated_at: "2026-12-27T12:00:00Z",
    human_owner: owner,
    intervention_status: intervention,
  },
  shipment: {
    masked_awb: null,
    awb_display_state: "UNAVAILABLE",
    tms_status: null,
    tms_status_state: "UNAVAILABLE",
    tms_status_as_of: null,
    payment_mode: null,
  },
  ndr: {
    reason_code: "CUSTOMER_NOT_REACHABLE",
    attempt_no: null,
    attempted_at: null,
    occurred_at: "2026-12-25T07:55:00Z",
    courier_remark_redacted: null,
  },
  messages: { items: [], limit: 20, next_cursor: null, has_more: false },
  latest_outcome: null,
  actions: [],
  actions_truncated: false,
  request_id: "readback-request",
});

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
  it("reconciles an operation after reload before minting another key", async () => {
    const firstCoordinator = new OperatorOwnershipMutationCoordinator(() => "original-key");
    await expect(firstCoordinator.run({
      conversationId: "conversation-1",
      action: "TAKEOVER",
      reason: "COMPLEX_CASE",
      execute: async () => {
        throw new OperatorApiError({
          status: 0,
          code: "NETWORK_OUTCOME_UNKNOWN",
          message: "Unknown result.",
          retryable: true,
        });
      },
    })).rejects.toMatchObject({ code: "NETWORK_OUTCOME_UNKNOWN" });

    const makeNewKey = vi.fn(() => "must-not-be-created");
    const reloadedCoordinator = new OperatorOwnershipMutationCoordinator(makeNewKey);
    const readDetail = vi.fn().mockResolvedValue(
      detail("HUMAN_ACTIVE", { operator_ref: "operator-1" }, "ACTIVE"),
    );
    const execute = vi.fn();

    const result = await runReconciledOwnershipMutation({
      conversationId: "conversation-1",
      action: "TAKEOVER",
      reason: "COMPLEX_CASE",
      coordinator: reloadedCoordinator,
      readDetail,
      execute,
    });

    expect(result.outcome).toBe("ALREADY_APPLIED");
    expect(result.detail.conversation.human_owner?.operator_ref).toBe("operator-1");
    expect(readDetail).toHaveBeenCalledOnce();
    expect(makeNewKey).not.toHaveBeenCalled();
    expect(execute).not.toHaveBeenCalled();
  });

  it("requires authoritative GET readback after a new ownership POST before reporting confirmation", async () => {
    const coordinator = new OperatorOwnershipMutationCoordinator(() => "takeover-key");
    const readDetail = vi.fn()
      .mockResolvedValueOnce(detail("HUMAN_QUEUE", null, null))
      .mockResolvedValueOnce(detail("HUMAN_ACTIVE", { operator_ref: "operator-1" }, "ACTIVE"));
    const execute = vi.fn().mockResolvedValue({ request_id: "post-accepted" });

    const result = await runReconciledOwnershipMutation({
      conversationId: "conversation-1",
      action: "TAKEOVER",
      reason: "COMPLEX_CASE",
      coordinator,
      readDetail,
      execute,
    });

    expect(result.outcome).toBe("CONFIRMED");
    expect(readDetail).toHaveBeenCalledTimes(2);
    expect(execute).toHaveBeenCalledWith("takeover-key");
  });

  it("does not confirm a release while the authoritative owner remains assigned", async () => {
    const coordinator = new OperatorOwnershipMutationCoordinator(() => "release-key");
    const readDetail = vi.fn()
      .mockResolvedValueOnce(detail("HUMAN_ACTIVE", { operator_ref: "operator-1" }, "ACTIVE"))
      .mockResolvedValueOnce(detail("HUMAN_ACTIVE", { operator_ref: "operator-1" }, "ACTIVE"));

    const result = await runReconciledOwnershipMutation({
      conversationId: "conversation-1",
      action: "RELEASE",
      reason: "OPERATOR_RELEASED",
      coordinator,
      readDetail,
      execute: vi.fn().mockResolvedValue({ request_id: "post-accepted" }),
    });

    expect(result.outcome).toBe("NOT_CONFIRMED");
  });

});
