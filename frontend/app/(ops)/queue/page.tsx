import type { Metadata } from "next";
import PageContent from "./page-content";

export const metadata: Metadata = {
  title: "Client conversations",
  description: "Review delivery exceptions and their current recovery status in the RelayX operations workspace.",
  openGraph: {
    title: "RelayX — Client conversations",
    description: "Review delivery exceptions and their current recovery status in the RelayX operations workspace.",
  },
  twitter: {
    title: "RelayX — Client conversations",
    description: "Review delivery exceptions and their current recovery status in the RelayX operations workspace.",
  },
};

export default function NdrQueuePage() {
  return <PageContent />;
}
