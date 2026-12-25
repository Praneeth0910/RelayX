import {
  CustomerApiError,
  type CustomerApiClient,
} from "@/lib/customer-chat/api-client";
import type { AcknowledgeRenderedCustomerMessageResponse } from "@/lib/customer-chat/contracts";
import type { AcknowledgeRenderedMessage } from "@/lib/customer-chat/render-ack";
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

/**
 * Adapter for the post-commit render hook. It compares the hook's conversation
 * with the cookie-backed session projection; the ID is never sent as an API
 * selector because the server binds the operation from the HttpOnly cookie.
 */
export function createCustomerRenderAcknowledgementHandler(
  client: Pick<CustomerApiClient, "acknowledgeRenderedMessage" | "getSession">,
  session: CustomerSessionMemory,
): AcknowledgeRenderedMessage {
  return (conversationId, messageId, idempotencyKey) => {
    if (!conversationId || session.getConversationId() !== conversationId) {
      return Promise.reject(new Error("CUSTOMER_CONVERSATION_MISMATCH"));
    }
    return acknowledgeCustomerMessageWithCsrfRecovery({
      client,
      session,
      messageId,
      idempotencyKey,
    });
  };
}
