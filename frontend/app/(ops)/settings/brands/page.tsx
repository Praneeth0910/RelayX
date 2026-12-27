import type { Metadata } from "next";
import PageContent from "./page-content";

export const metadata: Metadata = {
  title: "Brand settings",
  description: "Review tenant-scoped brand voice, language and action policies in RelayX.",
  openGraph: {
    title: "RelayX — Brand settings",
    description: "Review tenant-scoped brand voice, language and action policies in RelayX.",
  },
  twitter: {
    title: "RelayX — Brand settings",
    description: "Review tenant-scoped brand voice, language and action policies in RelayX.",
  },
};

export default function BrandSettingsPage() {
  return <PageContent />;
}
