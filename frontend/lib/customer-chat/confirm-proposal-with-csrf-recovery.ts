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

function isInvalidCsrfFailure(error: unknown): error is CustomerApiError {
  return (
    error instanceof CustomerApiError &&
    error.status === 403 &&
    error.code === "CSRF_TOKEN_INVALID"
  );
}

function clearSessionForRejectedCredentials(
  session: CustomerSessionMemory,
  error: unknown,
): void {
  if (error instanceof CustomerApiError && error.status === 401) {
    session.clear();
    return;
  }
  if (isInvalidCsrfFailure(error)) session.clear();
}

/**
 * Retries one proposal confirmation at most once after a CSRF-only rejection.
 * The exact proposal ID and Idempotency-Key are retained across that retry.
 * A non-CSRF 403 preserves the valid in-memory session; ambiguous transport
 * failures are never retried automatically.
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
    if (!isInvalidCsrfFailure(error)) {
      clearSessionForRejectedCredentials(session, error);
      throw error;
    }

    // The submitted token is invalid; refresh it, but keep the coordinator's
    // pending idempotency key so the retry is the same logical confirmation.
    session.clear();
    await session.refresh(client);
    try {
      return await coordinator.confirm(proposalId, send);
    } catch (retryError) {
      clearSessionForRejectedCredentials(session, retryError);
      throw retryError;
    }
  }
}
