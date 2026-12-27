import type { Metadata } from "next";
import type { ReactNode } from "react";

const pageTitle = "Customer delivery support · RelayX";
const pageDescription = "A synthetic customer support preview for delivery recovery conversations.";

export const metadata: Metadata = {
  title: "Customer delivery support",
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
