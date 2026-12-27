import type { Metadata } from "next";
import PageContent from "./page-content";

export const metadata: Metadata = {
  title: "Operations overview",
  description: "A clear view of delivery recovery metrics, current operational context and evidence-backed outcomes.",
  openGraph: {
    title: "RelayX — Operations overview",
    description: "A clear view of delivery recovery metrics, current operational context and evidence-backed outcomes.",
  },
  twitter: {
    title: "RelayX — Operations overview",
    description: "A clear view of delivery recovery metrics, current operational context and evidence-backed outcomes.",
  },
};

export default function OperationsOverviewPage() {
  return <PageContent />;
}
