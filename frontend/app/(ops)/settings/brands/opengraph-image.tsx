import { createRelayXPreview } from "@/lib/og-preview";

export const alt = "RelayX brand settings page preview";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

export default function OpenGraphImage() {
  return createRelayXPreview(
    "Brand settings.",
    "Brand voice, supported languages and controlled recovery policies.",
  );
}
