import {
  CustomerApiError,
  type CustomerApiClient,
} from "@/lib/customer-chat/api-client";
import type { AcknowledgeRenderedCustomerMessageResponse } from "@/lib/customer-chat/contracts";
import { CustomerSessionMemory } from "@/lib/customer-chat/session-memory";

export interface AcknowledgeCustomerMessageWithRecoveryOptions {
  client: Pick<CustomerApiClient, "acknowledgeRenderedMessage" | "getSession">;
  session: CustomerSessionMemory;
  messageId: string;
  idempotencyKey: string;
}

/**
 * Acknowledge an already-rendered outbound bubble with one CSRF-only recovery.
 * The render-ack queue owns the logical idempotency key; this helper never
 * creates or replaces it. Ambiguous first responses are replayed with the same
 * message ID/key, so the server can return its original DISPLAYED receipt.
 */
export async function acknowledgeCustomerMessageWithCsrfRecovery({
  client,
  session,
  messageId,
  idempotencyKey,
}: AcknowledgeCustomerMessageWithRecoveryOptions): Promise<AcknowledgeRenderedCustomerMessageResponse> {
  const acknowledge = () =>
    client.acknowledgeRenderedMessage(messageId, {
      idempotencyKey,
      csrfToken: session.requireCsrfToken(),
    });

  try {
    return await acknowledge();
  } catch (error) {
    const isInvalidCsrf =
      error instanceof CustomerApiError &&
      error.status === 403 &&
      error.code === "CSRF_TOKEN_INVALID";

    session.clearForAuthorizationFailure(error);
    if (!isInvalidCsrf) {
      throw error;
    }

    await session.refresh(client);
    try {
      return await acknowledge();
    } catch (retryError) {
      // One recovery only. Clear rejected credentials, but never replace the
      // pending ACK key held by the render-ack queue.
      session.clearForAuthorizationFailure(retryError);
      throw retryError;
    }
  }
}
