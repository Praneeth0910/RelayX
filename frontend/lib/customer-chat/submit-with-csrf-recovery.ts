import {
  CustomerApiError,
  type CustomerApiClient,
} from "@/lib/customer-chat/api-client";
import type {
  SubmitCustomerMessageRequest,
  SubmitCustomerMessageResponse,
} from "@/lib/customer-chat/contracts";
import { CustomerSessionMemory } from "@/lib/customer-chat/session-memory";
import { CustomerMessageSubmissionCoordinator } from "@/lib/customer-chat/submission-coordinator";

export interface SubmitCustomerMessageWithRecoveryOptions {
  client: Pick<CustomerApiClient, "submitMessage" | "getSession">;
  session: CustomerSessionMemory;
  coordinator: CustomerMessageSubmissionCoordinator;
  payload: SubmitCustomerMessageRequest;
}

/**
 * Submits one logical message and performs at most one CSRF recovery.
 *
 * A 403 CSRF_TOKEN_INVALID invalidates only the attempt's CSRF context:
 * fetch the current stable session token, then retry the exact same payload
 * with the coordinator's unchanged Idempotency-Key. A session 401, permission
 * 403, or a second CSRF failure is surfaced to the caller. Ambiguous transport
 * errors never trigger an automatic retry here.
 */
export async function submitCustomerMessageWithCsrfRecovery({
  client,
  session,
  coordinator,
  payload,
}: SubmitCustomerMessageWithRecoveryOptions): Promise<SubmitCustomerMessageResponse> {
  const send = (
    request: SubmitCustomerMessageRequest,
    options: { idempotencyKey: string; csrfToken: string },
  ) => client.submitMessage(request, options);

  try {
    return await coordinator.submit(payload, session.requireCsrfToken(), send);
  } catch (error) {
    const isInvalidCsrf =
      error instanceof CustomerApiError &&
      error.status === 403 &&
      error.code === "CSRF_TOKEN_INVALID";

    session.clearForAuthorizationFailure(error);
    if (!isInvalidCsrf) {
      throw error;
    }

    // GET /session is stable/read-only. It supplies the current token without
    // rotating it. If the session itself has expired, refresh throws and the
    // coordinator keeps the pending key for a later explicit re-exchange.
    await session.refresh(client);
    try {
      return await coordinator.submit(payload, session.requireCsrfToken(), send);
    } catch (retryError) {
      // The recovery is deliberately one-shot. Clear rejected credentials,
      // preserve the pending logical-message key, and let the caller decide
      // whether/how to recover the customer session again.
      session.clearForAuthorizationFailure(retryError);
      throw retryError;
    }
  }
}
