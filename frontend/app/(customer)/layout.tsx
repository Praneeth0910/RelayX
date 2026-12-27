import type { Metadata } from "next";
import type { ReactNode } from "react";
import { CustomerShell } from "@/components/navigation/customer-shell";

export const metadata: Metadata = {
  title: { default: "Delivery support chat", template: "%s · RelayX" },
  description: "A clear customer conversation for delivery recovery preferences and updates.",
  openGraph: {
    title: "RelayX — Customer delivery support",
    description: "A readable customer conversation with explicit delivery choices.",
  },
  twitter: {
    title: "RelayX — Customer delivery support",
    description: "A readable customer conversation with explicit delivery choices.",
  },
};

export default function CustomerLayout({ children }: Readonly<{ children: ReactNode }>) {
  return <CustomerShell>{children}</CustomerShell>;
}
