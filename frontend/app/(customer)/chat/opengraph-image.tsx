import { createRelayXPreview } from "@/lib/og-preview";

export const alt = "RelayX delivery support chat page preview";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

export default function OpenGraphImage() {
  return createRelayXPreview(
    "Delivery support chat.",
    "Clear choices, readable messages and honest delivery-status updates.",
  );
}
