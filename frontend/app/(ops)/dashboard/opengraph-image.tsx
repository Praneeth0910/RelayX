import { createRelayXPreview } from "@/lib/og-preview";

export const alt = "RelayX operations overview page preview";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

export default function OpenGraphImage() {
  return createRelayXPreview(
    "Operations overview.",
    "Clear operational context with evidence-aware recovery metrics.",
  );
}
