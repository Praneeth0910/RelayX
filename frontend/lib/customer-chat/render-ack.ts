"use client";

import { useEffect, useRef } from "react";
import type { CustomerMessage } from "@/lib/customer-chat/contracts";

export type AcknowledgeRenderedMessage = (
  conversationId: string,
  messageId: string,
  idempotencyKey: string,
) => Promise<void>;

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
  private readonly acknowledged = new Set<string>();
  private readonly inFlight = new Map<string, Promise<void>>();
  private readonly idempotencyKeys = new Map<string, string>();

  constructor(private readonly createKey: () => string = createIdempotencyKey) {}

  acknowledgeRendered(
    messageId: string,
    acknowledge: (messageId: string, idempotencyKey: string) => Promise<void>,
  ): Promise<void> {
    const id = messageId.trim();
    if (!id) return Promise.reject(new Error("MESSAGE_ID_REQUIRED"));
    if (this.acknowledged.has(id)) return Promise.resolve();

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
      .then(() => {
        this.acknowledged.add(id);
        this.idempotencyKeys.delete(id);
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
}

/**
 * Invoke this hook in the customer conversation component after mapping the
 * message list. Its effect runs after React commits the message DOM. Only
 * OUTBOUND messages are eligible; QUEUED inbound requests are never receipts.
 *
 * FORGE's route is session-bound. The active conversation ID is used only as
 * a local stale-data guard; it is not sent as a tenant/conversation selector.
 */
export function useOutboundMessageRenderAcknowledgements(
  conversationId: string,
  messages: readonly CustomerMessage[],
  acknowledge: AcknowledgeRenderedMessage,
  onError?: (messageId: string, error: unknown) => void,
): void {
  const queue = useRef<CustomerMessageRenderAckQueue | null>(null);
  const activeConversation = useRef(conversationId);
  const acknowledgeRef = useRef(acknowledge);
  const onErrorRef = useRef(onError);

  if (queue.current === null) {
    queue.current = new CustomerMessageRenderAckQueue();
  }
  activeConversation.current = conversationId;
  acknowledgeRef.current = acknowledge;
  onErrorRef.current = onError;

  useEffect(() => {
    const currentQueue = queue.current;
    const renderedConversationId = conversationId;
    if (!currentQueue) return;

    for (const message of messages) {
      if (message.direction !== "OUTBOUND") continue;

      void currentQueue
        .acknowledgeRendered(message.id, (messageId, idempotencyKey) => {
          if (activeConversation.current !== renderedConversationId) {
            throw new StaleRenderAcknowledgementError();
          }
          return acknowledgeRef.current(
            renderedConversationId,
            messageId,
            idempotencyKey,
          );
        })
        .catch((error: unknown) => {
          if (error instanceof StaleRenderAcknowledgementError) return;
          onErrorRef.current?.(message.id, error);
        });
    }
  }, [conversationId, messages]);
}
