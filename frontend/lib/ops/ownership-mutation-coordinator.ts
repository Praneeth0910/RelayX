import { OperatorApiError, type OperatorConversationDetailResponse } from "@/lib/ops/api-client";

export type OperatorOwnershipAction = "TAKEOVER" | "RELEASE";

interface PendingOwnershipMutation {
  readonly fingerprint: string;
  readonly idempotencyKey: string;
}

interface OperatorOwnershipMutationRequest<T> {
  conversationId: string;
  action: OperatorOwnershipAction;
  reason: string;
  execute: (idempotencyKey: string) => Promise<T>;
}

function createIdempotencyKey(): string {
  if (!globalThis.crypto?.getRandomValues) {
    throw new Error("A cryptographically secure idempotency-key generator is required.");
  }
  const bytes = new Uint8Array(32);
  globalThis.crypto.getRandomValues(bytes);
  let binary = "";
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/g, "");
}

/**
 * Retains the same ownership-operation key after ambiguous transport/5xx
 * outcomes. A retry must repeat the same conversation, action and reason.
 * Definitive 4xx responses and authoritative success resolve the pending key.
 */
export class OperatorOwnershipMutationCoordinator {
  private readonly pending = new Map<string, PendingOwnershipMutation>();

  constructor(private readonly makeKey: () => string = createIdempotencyKey) {}

  async run<T>(request: OperatorOwnershipMutationRequest<T>): Promise<T> {
    const conversationId = request.conversationId.trim();
    const reason = request.reason.trim();
    if (!conversationId || !reason) {
      throw new Error("OWNERSHIP_MUTATION_INPUT_REQUIRED");
    }

    const operationId = conversationId + ":" + request.action;
    const fingerprint = JSON.stringify({ conversationId, action: request.action, reason });
    let pending = this.pending.get(operationId);

    if (pending && pending.fingerprint !== fingerprint) {
      throw new Error("PENDING_OWNERSHIP_OUTCOME_MUST_BE_RESOLVED_FIRST");
    }

    if (!pending) {
      const idempotencyKey = this.makeKey();
      if (!idempotencyKey.trim()) throw new Error("IDEMPOTENCY_KEY_GENERATION_FAILED");
      pending = { fingerprint, idempotencyKey };
      this.pending.set(operationId, pending);
    }

    try {
      const result = await request.execute(pending.idempotencyKey);
      this.pending.delete(operationId);
      return result;
    } catch (cause) {
      // Network failures and retryable server responses can happen after commit.
      // Keep the key so the next click replays the identical logical operation.
      if (cause instanceof OperatorApiError && !cause.retryable) {
        this.pending.delete(operationId);
      }
      throw cause;
    }
  }

  getPendingIdempotencyKey(conversationId: string, action: OperatorOwnershipAction): string | null {
    return this.pending.get(conversationId.trim() + ":" + action)?.idempotencyKey ?? null;
  }
}

export type ReconciledOwnershipOutcome = "ALREADY_APPLIED" | "CONFIRMED" | "NOT_CONFIRMED";

export function isOwnershipStateSatisfied(
  detail: OperatorConversationDetailResponse,
  action: OperatorOwnershipAction,
): boolean {
  if (action === "TAKEOVER") {
    return (
      detail.conversation.status === "HUMAN_ACTIVE" &&
      detail.conversation.human_owner !== null &&
      detail.conversation.intervention_status === "ACTIVE"
    );
  }

  return (
    detail.conversation.status === "ACTIVE" &&
    detail.conversation.human_owner === null &&
    detail.conversation.intervention_status !== "ACTIVE"
  );
}

/**
 * Always performs an authenticated read before it can mint a new key. This
 * reconciles a previous unknown operation after reload/reopen: if the desired
 * owner state is already authoritative, it skips the POST. After a new POST it
 * reads again and reports confirmation only when the backend state agrees.
 */
export async function runReconciledOwnershipMutation(options: {
  conversationId: string;
  action: OperatorOwnershipAction;
  reason: string;
  coordinator: OperatorOwnershipMutationCoordinator;
  readDetail: () => Promise<OperatorConversationDetailResponse>;
  execute: (idempotencyKey: string) => Promise<unknown>;
}): Promise<{
  outcome: ReconciledOwnershipOutcome;
  detail: OperatorConversationDetailResponse;
}> {
  const before = await options.readDetail();
  if (isOwnershipStateSatisfied(before, options.action)) {
    return { outcome: "ALREADY_APPLIED", detail: before };
  }

  await options.coordinator.run({
    conversationId: options.conversationId,
    action: options.action,
    reason: options.reason,
    execute: options.execute,
  });

  const after = await options.readDetail();
  return {
    outcome: isOwnershipStateSatisfied(after, options.action) ? "CONFIRMED" : "NOT_CONFIRMED",
    detail: after,
  };
}
