import { createRelayXPreview } from "@/lib/og-preview";

export const alt = "RelayX delivery recovery workspace preview";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

export default function OpenGraphImage() {
  return createRelayXPreview(
    "Delivery recovery, with clarity.",
    "A focused workspace for customer conversations and accountable recovery operations.",
  );
}
