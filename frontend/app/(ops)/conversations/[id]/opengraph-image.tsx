import { createRelayxOgImage, relayxOgSize } from "@/components/og/relayx-og-image";

export const alt = "RelayX conversation workspace preview image";
export const size = relayxOgSize;
export const contentType = "image/png";

export default function Image() {
  return createRelayxOgImage("Conversation workspace");
}
