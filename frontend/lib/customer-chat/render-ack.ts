"use client";

import { useEffect } from "react";

import type { CustomerMessageRenderAcknowledgementResponse } from "@/lib/customer-chat/contracts";

export type AcknowledgeOutboundMessage = (
  messageId: string,
) => Promise<CustomerMessageRenderAcknowledgementResponse>;

/**
 * Coalesces duplicate render acknowledgements in this browser runtime.
 *
 * The server remains the source of durable idempotency. If the response is
 * ambiguous, a later attempt may call this method again with the same message
 * ID; the server must treat that acknowledgement idempotently.
 */
export class CustomerRenderAcknowledgementScheduler {
  private readonly acknowledged = new Set<string>();
  private readonly inFlight = new Map<
    string,
    Promise<CustomerMessageRenderAcknowledgementResponse>
  >();

  hasAcknowledged(messageId: string): boolean {
    return this.acknowledged.has(messageId);
  }

  acknowledge(
    messageId: string,
    acknowledgeOutbound: AcknowledgeOutboundMessage,
  ): Promise<CustomerMessageRenderAcknowledgementResponse> {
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
      .then((response) => {
        this.acknowledged.add(messageId);
        return response;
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
  conversationId: string;
  activeConversationId: string | null;
  /** Set true only in the message component whose DOM bubble has committed. */
  rendered: boolean;
  acknowledge?: AcknowledgeOutboundMessage;
  /** Increment to retry a failed acknowledgement for the same message ID. */
  retryToken?: number;
  onAcknowledged?: (
    messageId: string,
    response: CustomerMessageRenderAcknowledgementResponse,
  ) => void;
  onError?: (messageId: string, error: unknown) => void;
}

/**
 * Runs after React commits the bubble to the DOM. No endpoint is assumed:
 * the caller injects the authenticated API adapter once FORGE publishes it.
 */
export function useCustomerRenderAcknowledgement({
  messageId,
  conversationId,
  activeConversationId,
  rendered,
  acknowledge,
  retryToken = 0,
  onAcknowledged,
  onError,
}: UseCustomerRenderAcknowledgementOptions): void {
  useEffect(() => {
    if (
      !rendered ||
      !messageId ||
      !acknowledge ||
      activeConversationId !== conversationId
    ) {
      return;
    }

    let active = true;
    void browserRenderAcknowledgements
      .acknowledge(messageId, acknowledge)
      .then((response) => {
        if (active) {
          onAcknowledged?.(messageId, response);
        }
      })
      .catch((error: unknown) => {
        if (active) {
          onError?.(messageId, error);
        }
      });

    return () => {
      active = false;
    };
  }, [
    acknowledge,
    activeConversationId,
    conversationId,
    messageId,
    onAcknowledged,
    onError,
    rendered,
    retryToken,
  ]);
}
