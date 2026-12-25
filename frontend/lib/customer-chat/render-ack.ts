"use client";

import { useEffect } from "react";

export type AcknowledgeOutboundMessage = (messageId: string) => Promise<unknown>;

/**
 * Coalesces duplicate render acknowledgements in this browser runtime.
 *
 * The server remains the source of durable idempotency. If the response is
 * ambiguous, a later attempt may call this method again with the same message
 * ID; the server must treat that acknowledgement idempotently.
 */
export class CustomerRenderAcknowledgementScheduler {
  private readonly acknowledged = new Set<string>();
  private readonly inFlight = new Map<string, Promise<void>>();

  hasAcknowledged(messageId: string): boolean {
    return this.acknowledged.has(messageId);
  }

  acknowledge(
    messageId: string,
    acknowledgeOutbound: AcknowledgeOutboundMessage,
  ): Promise<void> {
    if (!messageId.trim()) {
      return Promise.reject(new Error("A message ID is required for render acknowledgement."));
    }

    if (this.acknowledged.has(messageId)) {
      return Promise.resolve();
    }

    const pending = this.inFlight.get(messageId);
    if (pending) {
      return pending;
    }

    const request = Promise.resolve()
      .then(() => acknowledgeOutbound(messageId))
      .then(() => {
        this.acknowledged.add(messageId);
      })
      .finally(() => {
        this.inFlight.delete(messageId);
      });

    this.inFlight.set(messageId, request);
    return request;
  }
}

const browserRenderAcknowledgements = new CustomerRenderAcknowledgementScheduler();

export interface UseCustomerRenderAcknowledgementOptions {
  messageId: string | null | undefined;
  /** Set true only in the message component whose DOM bubble has committed. */
  rendered: boolean;
  acknowledge?: AcknowledgeOutboundMessage;
  /** Increment to retry a failed acknowledgement for the same message ID. */
  retryToken?: number;
  onError?: (messageId: string, error: unknown) => void;
}

/**
 * Runs after React commits the bubble to the DOM. No endpoint is assumed:
 * the caller injects the authenticated API adapter once FORGE publishes it.
 */
export function useCustomerRenderAcknowledgement({
  messageId,
  rendered,
  acknowledge,
  retryToken = 0,
  onError,
}: UseCustomerRenderAcknowledgementOptions): void {
  useEffect(() => {
    if (!rendered || !messageId || !acknowledge) {
      return;
    }

    void browserRenderAcknowledgements
      .acknowledge(messageId, acknowledge)
      .catch((error: unknown) => {
        onError?.(messageId, error);
      });
  }, [acknowledge, messageId, onError, rendered, retryToken]);
}
