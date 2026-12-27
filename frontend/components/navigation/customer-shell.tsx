"use client";

import { MessageCircle } from "lucide-react";
import { useEffect, type ReactNode } from "react";

export function CustomerShell({ children }: Readonly<{ children: ReactNode }>) {
  useEffect(() => {
    document.title = "Delivery support chat · RelayX";
  }, []);

  return (
    <div className="customer-frame">
      <a className="skip-link" href="#customer-main">Skip to main content</a>
      <header className="customer-topbar">
        <div className="customer-brand">
          <span className="customer-brand__mark"><MessageCircle size={16} strokeWidth={2} /></span>
          <strong>relay<span>x</span></strong>
        </div>
        <span className="customer-topbar__label">DELIVERY SUPPORT</span>
        <span className="customer-topbar__preview">PREVIEW</span>
      </header>
      <div className="customer-preview-note" role="note">Preview interface · No customer conversation or shipment data is connected</div>
      {children}
    </div>
  );
}
