import type { CustomerMessage } from "@/lib/customer-chat/contracts";
import { customerMessageDisplayStateLabel } from "@/lib/customer-chat/display-state-label";

/** Sent requires a 202 acceptance for this exact message ID. */
export function customerMessageStatusLabel(
  message: CustomerMessage,
  acceptedMessageIds: ReadonlySet<string>,
): string {
  if (message.display_state === "DISPLAYED") return "Delivered to chat";
  if (message.direction === "INBOUND" && acceptedMessageIds.has(message.id)) return "Sent";
  if (message.display_state) return customerMessageDisplayStateLabel(message.display_state);
  if (message.direction === "OUTBOUND") return "Display status not yet known";
  return message.direction === "SYSTEM" ? "System event" : "Received";
}
