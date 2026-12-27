import type { Metadata } from "next";
import PageContent from "./page-content";

export const metadata: Metadata = {
  title: "Conversation workspace",
  description: "Review the conversation, delivery context, ownership and timeline for a delivery exception.",
  openGraph: {
    title: "RelayX — Conversation workspace",
    description: "Review the conversation, delivery context, ownership and timeline for a delivery exception.",
  },
  twitter: {
    title: "RelayX — Conversation workspace",
    description: "Review the conversation, delivery context, ownership and timeline for a delivery exception.",
  },
};

export default function ConversationWorkspacePage() {
  return <PageContent />;
}
