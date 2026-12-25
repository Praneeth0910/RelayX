"use client";

import { useEffect, useMemo, useRef } from "react";
import type {
  AcknowledgeRenderedCustomerMessageResponse,
  CustomerMessage,
} from "@/lib/customer-chat/contracts";

export type AcknowledgeRenderedMessage = (
  conversationId: string,
  messageId: string,
  idempotencyKey: string,
) => Promise<AcknowledgeRenderedCustomerMessageResponse>;

export type CustomerRenderAcknowledged = (
  messageId: string,
  response: AcknowledgeRenderedCustomerMessageResponse,
) => void;

export class StaleRenderAcknowledgementError extends Error {
  constructor() {
    super("The message no longer belongs to the active conversation.");
    this.name = "StaleRenderAcknowledgementError";
  }
}

function createIdempotencyKey(): string {
  if (!globalThis.crypto?.randomUUID) {
    throw new Error("A secure random UUID generator is required for render acknowledgement.");
  }
  return globalThis.crypto.randomUUID();
}

/**
 * Deduplicates a render acknowledgement across Strict Mode effects, rerenders
 * and overlapping message-list updates. Each message retains its own stable
 * Idempotency-Key if the transport outcome is ambiguous.
 */
export class CustomerMessageRenderAckQueue {
  private readonly acknowledged = new Map<string, AcknowledgeRenderedCustomerMessageResponse>();
  private readonly inFlight = new Map<string, Promise<AcknowledgeRenderedCustomerMessageResponse>>();
  private readonly idempotencyKeys = new Map<string, string>();

  constructor(private readonly createKey: () => string = createIdempotencyKey) {}

  acknowledgeRendered(
    messageId: string,
    acknowledge: (
      messageId: string,
      idempotencyKey: string,
    ) => Promise<AcknowledgeRenderedCustomerMessageResponse>,
  ): Promise<AcknowledgeRenderedCustomerMessageResponse> {
    const id = messageId.trim();
    if (!id) return Promise.reject(new Error("MESSAGE_ID_REQUIRED"));
    const previous = this.acknowledged.get(id);
    if (previous) return Promise.resolve(previous);

    const existing = this.inFlight.get(id);
    if (existing) return existing;

    let idempotencyKey = this.idempotencyKeys.get(id);
    if (!idempotencyKey) {
      idempotencyKey = this.createKey();
      if (!idempotencyKey.trim()) {
        return Promise.reject(new Error("The idempotency key generator returned an empty value."));
      }
      this.idempotencyKeys.set(id, idempotencyKey);
    }

    const pending = Promise.resolve()
      .then(() => acknowledge(id, idempotencyKey))
      .then((response) => {
        if (response.message_id !== id || response.status !== "DISPLAYED" || !response.displayed_at) {
          throw new Error("RENDER_ACK_RESPONSE_INVALID");
        }
        this.acknowledged.set(id, response);
        this.idempotencyKeys.delete(id);
        return response;
      })
      .finally(() => {
        this.inFlight.delete(id);
      });

    this.inFlight.set(id, pending);
    return pending;
  }

  hasAcknowledged(messageId: string): boolean {
    return this.acknowledged.has(messageId);
  }

  getAcknowledgement(messageId: string): AcknowledgeRenderedCustomerMessageResponse | null {
    return this.acknowledged.get(messageId) ?? null;
  }
}

/**
 * Invoke this hook in the customer conversation component after mapping the
 * message list. Its effect runs after React commits the message DOM. Only
 * OUTBOUND messages are eligible; QUEUED inbound requests are never receipts.
 *
 * Both IDs are required so stale messages from a previous conversation cannot
 * trigger an acknowledgement after the active session/conversation changes.
 * The actual HTTP request is injected; this hook does not invent a route.
 */
export function useOutboundMessageRenderAcknowledgements(
  activeConversationId: string | null,
  messagesConversationId: string | null,
  messages: readonly CustomerMessage[],
  acknowledge: AcknowledgeRenderedMessage,
  onError?: (messageId: string, error: unknown) => void,
  onAcknowledged?: CustomerRenderAcknowledged,
): void {
  const queue = useMemo(
    () => new CustomerMessageRenderAckQueue(),
    [activeConversationId],
  );
  const activeConversationRef = useRef(activeConversationId);
  const acknowledgeRef = useRef(acknowledge);
  const onErrorRef = useRef(onError);
  const onAcknowledgedRef = useRef(onAcknowledged);

  useEffect(() => {
    activeConversationRef.current = activeConversationId;
    acknowledgeRef.current = acknowledge;
    onErrorRef.current = onError;
    onAcknowledgedRef.current = onAcknowledged;
  }, [activeConversationId, acknowledge, onError, onAcknowledged]);

  useEffect(() => {
    if (
      !activeConversationId ||
      messagesConversationId !== activeConversationId
    ) {
      return;
    }

    let effectIsActive = true;
    const renderedConversationId = activeConversationId;
    for (const message of messages) {
      if (message.direction !== "OUTBOUND") continue;

      void queue
        .acknowledgeRendered(message.id, (messageId, idempotencyKey) => {
          if (activeConversationRef.current !== renderedConversationId) {
            throw new StaleRenderAcknowledgementError();
          }
          return acknowledgeRef.current(
            renderedConversationId,
            messageId,
            idempotencyKey,
          );
        })
        .then((response) => {
          if (
            effectIsActive &&
            activeConversationRef.current === renderedConversationId
          ) {
            onAcknowledgedRef.current?.(message.id, response);
          }
        })
        .catch((error: unknown) => {
          if (!effectIsActive || error instanceof StaleRenderAcknowledgementError) return;
          onErrorRef.current?.(message.id, error);
        });
    }

    return () => {
      effectIsActive = false;
    };
  }, [activeConversationId, messagesConversationId, messages, queue]);
}
