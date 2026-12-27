import type { Metadata } from "next";
import type { ReactNode } from "react";

const pageTitle = "Operations overview · RelayX";
const pageDescription = "Evidence-aware overview of the RelayX delivery recovery workspace.";

export const metadata: Metadata = {
  title: "Operations overview",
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
