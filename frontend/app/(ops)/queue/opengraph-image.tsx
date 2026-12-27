import { createRelayXPreview } from "@/lib/og-preview";

export const alt = "RelayX client conversation directory preview";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

export default function OpenGraphImage() {
  return createRelayXPreview(
    "Client conversations.",
    "A focused view of delivery-support conversations and their next accountable step.",
  );
}
