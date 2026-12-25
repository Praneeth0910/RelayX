import type { CustomerMessageDisplayState } from "@/lib/customer-chat/contracts";

const CUSTOMER_MESSAGE_DISPLAY_LABELS: Record<CustomerMessageDisplayState, string> = {
  NOT_APPLICABLE: "Not applicable",
  QUEUED: "Queued",
  AVAILABLE: "Available in chat · pending render",
  DISPLAYED: "Displayed in chat",
  SUPPRESSED: "Suppressed",
  UNKNOWN_OUTCOME: "Status not yet known",
  FAILED: "Not sent",
};

export function customerMessageDisplayStateLabel(
  state: CustomerMessageDisplayState,
): string {
  return CUSTOMER_MESSAGE_DISPLAY_LABELS[state];
}
