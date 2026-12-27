import { createRelayXPreview } from "@/lib/og-preview";

export const alt = "RelayX conversation workspace page preview";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

export default function OpenGraphImage() {
  return createRelayXPreview(
    "Conversation workspace.",
    "Customer context, ownership and an evidence-backed timeline.",
  );
}
