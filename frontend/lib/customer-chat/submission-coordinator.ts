import type {
  SubmitCustomerMessageRequest,
  SubmitCustomerMessageResponse,
} from "@/lib/customer-chat/contracts";
import { CustomerApiError, type SubmitCustomerMessageOptions } from "@/lib/customer-chat/api-client";

export type CustomerMessageSender = (
  payload: SubmitCustomerMessageRequest,
  options: SubmitCustomerMessageOptions,
) => Promise<SubmitCustomerMessageResponse>;

export class PendingCustomerSubmissionError extends Error {
  readonly code = "PENDING_SUBMISSION_OUTCOME_UNKNOWN";

  constructor() {
    super(
      "A previous message submission still has an unknown outcome. Retry that exact message before starting another one.",
    );
    this.name = "PendingCustomerSubmissionError";
  }
}

interface PendingSubmission {
  readonly idempotencyKey: string;
  readonly payloadFingerprint: string;
}

function fingerprintPayload(payload: SubmitCustomerMessageRequest): string {
  // Keep this deterministic and local. Never log or persist message text here.
  return JSON.stringify({
    text: payload.text,
    language_hint: payload.language_hint ?? null,
  });
}

function createIdempotencyKey(): string {
  if (!globalThis.crypto?.randomUUID) {
    throw new Error("A secure random UUID generator is required for message submission.");
  }
  return globalThis.crypto.randomUUID();
}

/**
 * Holds one logical submission key in memory until the outcome is known.
 *
 * Transport failures, timeouts and retryable server errors leave the pending
 * key intact. Calling submit again with the same payload therefore reuses the
 * same key. A different payload is blocked until the caller explicitly
 * abandons the pending request after a definitive server outcome.
 */
export class CustomerMessageSubmissionCoordinator {
  private pending: PendingSubmission | null = null;

  constructor(private readonly createKey: () => string = createIdempotencyKey) {}

  get pendingIdempotencyKey(): string | null {
    return this.pending?.idempotencyKey ?? null;
  }

  async submit(
    payload: SubmitCustomerMessageRequest,
    csrfToken: string,
    send: CustomerMessageSender,
  ): Promise<SubmitCustomerMessageResponse> {
    if (!csrfToken.trim()) {
      throw new Error("CSRF_TOKEN_REQUIRED");
    }

    const idempotencyKey = this.getOrCreateKey(payload);
    try {
      const result = await send(payload, { idempotencyKey, csrfToken });
      this.resolve(idempotencyKey);
      return result;
    } catch (cause) {
      // Definitive rejections release the key, except CSRF_TOKEN_INVALID (the
      // single same-key refresh path) and IDEMPOTENCY_KEY_REUSED (which must
      // remain blocked until the caller explicitly abandons the logical request).
      // Network, 429 and 5xx outcomes also retain the key for safe replay.
      if (
        cause instanceof CustomerApiError &&
        !cause.retryable &&
        cause.code !== "CSRF_TOKEN_INVALID" &&
        cause.code !== "IDEMPOTENCY_KEY_REUSED"
      ) {
        this.resolve(idempotencyKey);
      }
      throw cause;
    }
  }

  /**
   * Release a pending key only after a definitive response proves that the
   * submission was not accepted, or after the user explicitly cancels it.
   * Never call this for an ambiguous network/timeout/5xx outcome.
   */
  abandon(idempotencyKey: string): void {
    if (this.pending?.idempotencyKey !== idempotencyKey) return;
    this.pending = null;
  }

  private resolve(idempotencyKey: string): void {
    if (this.pending?.idempotencyKey === idempotencyKey) {
      this.pending = null;
    }
  }

  private getOrCreateKey(payload: SubmitCustomerMessageRequest): string {
    const payloadFingerprint = fingerprintPayload(payload);

    if (this.pending) {
      if (this.pending.payloadFingerprint !== payloadFingerprint) {
        throw new PendingCustomerSubmissionError();
      }
      return this.pending.idempotencyKey;
    }

    const idempotencyKey = this.createKey();
    if (!idempotencyKey.trim()) {
      throw new Error("The idempotency key generator returned an empty value.");
    }

    this.pending = { idempotencyKey, payloadFingerprint };
    return idempotencyKey;
  }
}
