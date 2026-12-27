import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";
import "./globals.css";

const siteDescription =
  "A focused delivery recovery workspace with clear evidence and accountable decisions.";

export const metadata: Metadata = {
  title: { default: "Delivery recovery workspace", template: "%s · RelayX" },
  description: siteDescription,
  applicationName: "RelayX",
  openGraph: {
    type: "website",
    siteName: "RelayX",
    title: "Delivery recovery workspace",
    description: siteDescription,
  },
  twitter: {
    card: "summary_large_image",
    title: "Delivery recovery workspace",
    description: siteDescription,
  },
  robots: { index: false, follow: false },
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
