import type { ReactNode } from "react";
import { RelayXMark } from "@/components/brand/relayx-mark";
import { isCustomerChatLiveMode } from "@/lib/customer-chat/live-mode";

export function CustomerShell({ children }: Readonly<{ children: ReactNode }>) {
  const live = isCustomerChatLiveMode();

  return (
    <div className="customer-frame">
      <a className="skip-link" href="#customer-main">Skip to main content</a>
      <header className="customer-topbar">
        <div className="customer-brand">
          <span className="customer-brand__mark"><RelayXMark size={23} /></span>
          <strong>relay<span>x</span></strong>
        </div>
        <span className="customer-topbar__label">DELIVERY SUPPORT</span>
        <span className="customer-topbar__preview">{live ? "LIVE MODE" : "PREVIEW"}</span>
      </header>
      <div className="customer-preview-note" role="note">
        {live
          ? "Live chat mode selected · a customer session must be verified before messages are accepted"
          : "Preview interface · No customer conversation or shipment data is connected"}
      </div>
      {children}
    </div>
  );
}
