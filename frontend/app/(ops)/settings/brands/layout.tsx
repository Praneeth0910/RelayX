import type { ReactNode } from "react";

export const metadata = {
  title: "Brand settings",
  description: "Inspect supported tenant brand policy fields in the RelayX workspace.",
};

export default function PageMetadataLayout({ children }: Readonly<{ children: ReactNode }>) {
  return children;
}
