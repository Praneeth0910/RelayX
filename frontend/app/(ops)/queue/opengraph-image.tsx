import { createRelayXPreview } from "@/lib/og-preview";

export const alt = "RelayX NDR queue page preview";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

export default function OpenGraphImage() {
  return createRelayXPreview(
    "NDR queue.",
    "A focused view of delivery exceptions and their next accountable step.",
  );
}
