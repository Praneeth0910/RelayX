import type { ReactNode } from "react";

export const metadata = {
  title: "Operations overview",
  description: "Evidence-aware overview of the RelayX delivery recovery workspace.",
};

export default function PageMetadataLayout({ children }: Readonly<{ children: ReactNode }>) {
  return children;
}
