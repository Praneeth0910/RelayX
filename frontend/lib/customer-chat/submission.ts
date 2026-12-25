import type { SubmitCustomerMessageRequest } from "@/lib/customer-chat/contracts";

export interface PreparedCustomerMessageSubmission {
  readonly payload: Readonly<SubmitCustomerMessageRequest>;
  readonly idempotencyKey: string;
}

export type IdempotencyKeyFactory = () => string;

export interface PreparedCustomerRenderAcknowledgement {
  readonly messageId: string;
  readonly idempotencyKey: string;
}

function createSecureIdempotencyKey(): string {
  if (typeof crypto === "undefined" || typeof crypto.randomUUID !== "function") {
    throw new Error("A secure random UUID source is required for customer message submissions.");
  }
  return crypto.randomUUID();
}

/**
 * Creates one immutable logical submission. Keep this object until the server
 * outcome is known and reuse it for every transport retry. Never prepare a new
 * key merely because a request timed out or its response was lost.
 */
export function prepareCustomerMessageSubmission(
  payload: SubmitCustomerMessageRequest,
  keyFactory: IdempotencyKeyFactory = createSecureIdempotencyKey,
): PreparedCustomerMessageSubmission {
  const idempotencyKey = keyFactory();
  if (typeof idempotencyKey !== "string" || idempotencyKey.trim().length === 0) {
    throw new Error("The idempotency key factory returned an empty key.");
  }

  const immutablePayload = Object.freeze({ ...payload });
  return Object.freeze({
    payload: immutablePayload,
    idempotencyKey,
  });
}

/** A new key is required when the user changes the payload and starts a new logical submission. */
export function hasSameCustomerMessagePayload(
  prepared: PreparedCustomerMessageSubmission,
  payload: SubmitCustomerMessageRequest,
): boolean {
  return (
    prepared.payload.text === payload.text &&
    prepared.payload.language_hint === payload.language_hint
  );
}

/** Prepare once per outbound message; reuse this key for any ambiguous ACK retry. */
export function prepareCustomerRenderAcknowledgement(
  messageId: string,
  keyFactory: IdempotencyKeyFactory = createSecureIdempotencyKey,
): PreparedCustomerRenderAcknowledgement {
  if (messageId.trim().length === 0) {
    throw new Error("A message ID is required for render acknowledgement.");
  }
  const idempotencyKey = keyFactory();
  if (typeof idempotencyKey !== "string" || idempotencyKey.trim().length === 0) {
    throw new Error("The idempotency key factory returned an empty key.");
  }
  return Object.freeze({ messageId, idempotencyKey });
}
