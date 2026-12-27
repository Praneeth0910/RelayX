import { createRelayxOgImage, relayxOgSize } from "@/components/og/relayx-og-image";

export const alt = "RelayX delivery recovery workspace preview image";
export const size = relayxOgSize;
export const contentType = "image/png";

export default function Image() {
  return createRelayxOgImage("Delivery recovery workspace");
}
