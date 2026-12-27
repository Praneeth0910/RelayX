import { createRelayXPreview } from "@/lib/og-preview";

export const alt = "RelayX customer delivery support preview";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

export default function OpenGraphImage() {
  return createRelayXPreview(
    "Delivery support, made clear.",
    "A readable customer conversation with explicit choices and clear delivery-status language.",
  );
}
