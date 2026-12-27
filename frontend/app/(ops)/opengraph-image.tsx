import { createRelayXPreview } from "@/lib/og-preview";

export const alt = "RelayX operations workspace preview";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

export default function OpenGraphImage() {
  return createRelayXPreview(
    "Operations, with context.",
    "Review delivery exceptions, customer conversations and evidence-backed outcomes in one workspace.",
  );
}
