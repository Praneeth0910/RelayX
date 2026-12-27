import type { ReactNode } from "react";

export const metadata = {
  title: "Conversation workspace",
  description: "Review a delivery recovery conversation and its evidence-aware timeline.",
};

export default function PageMetadataLayout({ children }: Readonly<{ children: ReactNode }>) {
  return children;
}
