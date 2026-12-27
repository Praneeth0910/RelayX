import type { Metadata } from "next";
import PageContent from "./page-content";

export const metadata: Metadata = {
  title: "Delivery support chat",
  description: "A clear customer conversation for delivery recovery preferences and updates.",
  openGraph: {
    title: "RelayX — Delivery support chat",
    description: "A clear customer conversation for delivery recovery preferences and updates.",
  },
  twitter: {
    title: "RelayX — Delivery support chat",
    description: "A clear customer conversation for delivery recovery preferences and updates.",
  },
};

export default function DeliverySupportChatPage() {
  return <PageContent />;
}
