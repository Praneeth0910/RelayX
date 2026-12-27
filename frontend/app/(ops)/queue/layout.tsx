import type { ReactNode } from "react";

export const metadata = {
  title: "NDR case queue",
  description: "Browse supported delivery-exception queue states in the RelayX synthetic preview.",
};

export default function PageMetadataLayout({ children }: Readonly<{ children: ReactNode }>) {
  return children;
}
