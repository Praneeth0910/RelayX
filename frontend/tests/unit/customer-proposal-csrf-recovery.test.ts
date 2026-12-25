import { describe, expect, it, vi } from "vitest";
import { CustomerApiError, type CustomerApiClient, type CustomerSessionResponse } from "@/lib/customer-chat/api-client";
import { confirmCustomerProposalWithCsrfRecovery } from "@/lib/customer-chat/confirm-proposal-with-csrf-recovery";
import { CustomerProposalConfirmationCoordinator } from "@/lib/customer-chat/proposal-confirmation";
import { CustomerSessionMemory } from "@/lib/customer-chat/session-memory";

const sessionResponse = (csrf: string): CustomerSessionResponse => ({
  conversation_id: "conversation-1",
  expires_at: "2026-12-25T09:00:00Z",
  idle_expires_at: "2026-12-25T09:00:00Z",
  absolute_expires_at: "2026-12-25T16:00:00Z",
  csrf_token: csrf,
  csrf_expires_at: "2026-12-25T16:00:00Z",
  request_id: "session-request",
});

const confirmed = {
  proposal_id: "proposal-1",
  status: "CONFIRMED" as const,
  confirmed_at: "2026-12-25T08:00:00Z",
  replayed: false,
  request_id: "confirm-request",
};

describe("proposal confirmation CSRF recovery", () => {
  it("refreshes CSRF once and retains the same idempotency key", async () => {
    const client = {
      confirmProposal: vi.fn()
        .mockRejectedValueOnce(new CustomerApiError({
          code: "CSRF_TOKEN_INVALID",
          message: "refresh",
          status: 403,
          retryable: false,
        }))
        .mockResolvedValueOnce(confirmed),
      getSession: vi.fn().mockResolvedValue(sessionResponse("csrf-new")),
    } as unknown as CustomerApiClient;
    const session = new CustomerSessionMemory();
    session.setFromSessionResponse(sessionResponse("csrf-old"));
    const coordinator = new CustomerProposalConfirmationCoordinator(() => "proposal-key-stable");

    await expect(confirmCustomerProposalWithCsrfRecovery({
      client,
      session,
      coordinator,
      proposalId: "proposal-1",
    })).resolves.toEqual(confirmed);

    expect(client.confirmProposal).toHaveBeenNthCalledWith(1, "proposal-1", {
      idempotencyKey: "proposal-key-stable",
      csrfToken: "csrf-old",
    });
    expect(client.confirmProposal).toHaveBeenNthCalledWith(2, "proposal-1", {
      idempotencyKey: "proposal-key-stable",
      csrfToken: "csrf-new",
    });
    expect(client.getSession).toHaveBeenCalledOnce();
  });

  it("does not retry ambiguous transport failures", async () => {
    const client = {
      confirmProposal: vi.fn().mockRejectedValue(new TypeError("response lost")),
      getSession: vi.fn().mockResolvedValue(sessionResponse("csrf-new")),
    } as unknown as CustomerApiClient;
    const session = new CustomerSessionMemory();
    session.setFromSessionResponse(sessionResponse("csrf-old"));
    const coordinator = new CustomerProposalConfirmationCoordinator(() => "proposal-key-stable");

    await expect(confirmCustomerProposalWithCsrfRecovery({
      client,
      session,
      coordinator,
      proposalId: "proposal-1",
    })).rejects.toThrow("response lost");
    expect(client.confirmProposal).toHaveBeenCalledOnce();
    expect(client.getSession).not.toHaveBeenCalled();
    expect(coordinator.getPendingIdempotencyKey("proposal-1")).toBe("proposal-key-stable");
  });
});
