import { createRelayxOgImage, relayxOgSize } from "@/components/og/relayx-og-image";

export const alt = "RelayX customer delivery support preview image";
export const size = relayxOgSize;
export const contentType = "image/png";

export default function Image() {
  return createRelayxOgImage("Customer delivery support");
}
