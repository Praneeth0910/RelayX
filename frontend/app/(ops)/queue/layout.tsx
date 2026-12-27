import type { Metadata } from "next";
import type { ReactNode } from "react";

const pageTitle = "NDR case queue · RelayX";
const pageDescription = "Browse supported delivery-exception queue states in the RelayX synthetic preview.";

export const metadata: Metadata = {
  title: "NDR case queue",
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
