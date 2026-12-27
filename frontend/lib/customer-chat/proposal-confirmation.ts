import type { ConfirmCustomerProposalResponse } from "@/lib/customer-chat/contracts";
import { CustomerApiError } from "@/lib/customer-chat/api-client";

export type ConfirmProposalRequest = (
  proposalId: string,
  idempotencyKey: string,
) => Promise<ConfirmCustomerProposalResponse>;

/**
 * Keeps a separate operation key per proposal. Ambiguous failures leave the key
 * pending so a retry submits the exact same logical confirmation.
 */
export class CustomerProposalConfirmationCoordinator {
  private readonly pendingKeys = new Map<string, string>();
  private readonly completed = new Map<string, ConfirmCustomerProposalResponse>();

  constructor(private readonly createKey: () => string = createIdempotencyKey) {}

  async confirm(
    proposalId: string,
    send: ConfirmProposalRequest,
  ): Promise<ConfirmCustomerProposalResponse> {
    const id = proposalId.trim();
    if (!id) throw new Error("PROPOSAL_ID_REQUIRED");

    const done = this.completed.get(id);
    if (done) return done;

    let key = this.pendingKeys.get(id);
    if (!key) {
      key = this.createKey();
      if (!key.trim()) throw new Error("IDEMPOTENCY_KEY_GENERATION_FAILED");
      this.pendingKeys.set(id, key);
    }

    try {
      const result = await send(id, key);
      if (result.proposal_id !== id || result.status !== "CONFIRMED" || !result.confirmed_at) {
        throw new Error("PROPOSAL_CONFIRMATION_RESPONSE_INVALID");
      }

      this.pendingKeys.delete(id);
      this.completed.set(id, result);
      return result;
    } catch (cause) {
      // Keep the key for ambiguous transport/5xx outcomes; release it after a
      // definitive rejection so a refreshed proposal can start a new attempt.
      if (
        cause instanceof CustomerApiError &&
        !cause.retryable &&
        cause.code !== "CSRF_TOKEN_INVALID"
      ) {
        this.pendingKeys.delete(id);
      }
      throw cause;
    }
  }

  getPendingIdempotencyKey(proposalId: string): string | null {
    return this.pendingKeys.get(proposalId) ?? null;
  }
}

function createIdempotencyKey(): string {
  if (!globalThis.crypto?.randomUUID) {
    throw new Error("A secure random UUID generator is required for proposal confirmation.");
  }
  return globalThis.crypto.randomUUID();
}
