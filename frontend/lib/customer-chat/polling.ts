import type { CustomerMessage } from "@/lib/customer-chat/contracts";

const PENDING_DISPLAY_STATES = new Set(["QUEUED", "AVAILABLE", "UNKNOWN_OUTCOME"]);

/** Only outbound web-chat messages keep the fast polling interval active. */
export function hasPendingCustomerDisplay(messages: readonly CustomerMessage[]): boolean {
  return messages.some(
    (message) =>
      message.direction === "OUTBOUND" &&
      message.display_state !== null &&
      message.display_state !== undefined &&
      PENDING_DISPLAY_STATES.has(message.display_state),
  );
}

export function getCustomerConversationPollDelayMs(
  hasPendingDisplay: boolean,
  idleAttempt: number,
): number {
  if (hasPendingDisplay) return 2_000;
  const attempt = Math.max(0, Math.min(3, Math.floor(idleAttempt)));
  return Math.min(30_000, 5_000 * 2 ** attempt);
}
