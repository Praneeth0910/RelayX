import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "RelayX — Delivery recovery", template: "%s · RelayX" },
  description: "A clear workspace for delivery recovery operations.",
  applicationName: "RelayX",
  robots: { index: false, follow: false },
  openGraph: {
    type: "website",
    siteName: "RelayX",
    title: "RelayX — Delivery recovery",
    description: "A clear workspace for delivery recovery operations.",
  },
  twitter: {
    card: "summary_large_image",
    title: "RelayX — Delivery recovery",
    description: "A clear workspace for delivery recovery operations.",
  },
};

export const viewport: Viewport = {
  themeColor: "#f3f5f1",
  colorScheme: "light",
  width: "device-width",
  initialScale: 1,
};

export default function RootLayout({ children }: Readonly<{ children: ReactNode }>) {
  return <html lang="en"><body>{children}</body></html>;
}
