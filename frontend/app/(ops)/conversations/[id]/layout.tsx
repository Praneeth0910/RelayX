import type { Metadata } from "next";
import type { ReactNode } from "react";

const pageTitle = "Conversation workspace · RelayX";
const pageDescription = "Review a delivery recovery conversation and its evidence-aware timeline.";

export const metadata: Metadata = {
  title: "Conversation workspace",
  description: pageDescription,
  openGraph: {
    title: pageTitle,
    description: pageDescription,
  },
  twitter: {
    card: "summary_large_image",
    title: pageTitle,
    description: pageDescription,
  },
};

export default function PageMetadataLayout({ children }: Readonly<{ children: ReactNode }>) {
  return children;
}
