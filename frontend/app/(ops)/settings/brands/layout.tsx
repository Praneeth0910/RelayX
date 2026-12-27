import type { Metadata } from "next";
import type { ReactNode } from "react";

const pageTitle = "Brand settings · RelayX";
const pageDescription = "Inspect supported tenant brand policy fields in the RelayX workspace.";

export const metadata: Metadata = {
  title: "Brand settings",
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
