import {
  CustomerApiError,
  type CustomerApiClient,
} from "@/lib/customer-chat/api-client";
import { CustomerProposalConfirmationCoordinator } from "@/lib/customer-chat/proposal-confirmation";
import { CustomerSessionMemory } from "@/lib/customer-chat/session-memory";

export interface ConfirmCustomerProposalWithRecoveryOptions {
  client: Pick<CustomerApiClient, "confirmProposal" | "getSession">;
  session: CustomerSessionMemory;
  coordinator: CustomerProposalConfirmationCoordinator;
  proposalId: string;
}

/**
 * Retries one proposal confirmation at most once after a CSRF-only rejection.
 * The exact proposal ID and Idempotency-Key are retained across that retry.
 * Ambiguous transport failures are never retried automatically.
 */
export async function confirmCustomerProposalWithCsrfRecovery({
  client,
  session,
  coordinator,
  proposalId,
}: ConfirmCustomerProposalWithRecoveryOptions) {
  const send = (id: string, idempotencyKey: string) =>
    client.confirmProposal(id, {
      idempotencyKey,
      csrfToken: session.requireCsrfToken(),
    });

  try {
    return await coordinator.confirm(proposalId, send);
  } catch (error) {
    const invalidCsrf =
      error instanceof CustomerApiError &&
      error.status === 403 &&
      error.code === "CSRF_TOKEN_INVALID";

    session.clearForAuthorizationFailure(error);
    if (!invalidCsrf) throw error;

    await session.refresh(client);
    try {
      return await coordinator.confirm(proposalId, send);
    } catch (retryError) {
      session.clearForAuthorizationFailure(retryError);
      throw retryError;
    }
  }
}
