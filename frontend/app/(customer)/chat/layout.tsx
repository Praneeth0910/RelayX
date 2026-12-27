import type { ReactNode } from "react";

export const metadata = {
  title: "Customer delivery support",
  description: "A synthetic customer support preview for delivery recovery conversations.",
};

export default function PageMetadataLayout({ children }: Readonly<{ children: ReactNode }>) {
  return children;
}
