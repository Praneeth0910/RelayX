import Link from "next/link";
import { ArrowLeft, MessageCircle } from "lucide-react";
import type { ReactNode } from "react";

export function CustomerShell({ children }: Readonly<{ children: ReactNode }>) {
  return (
    <div className="customer-frame">
      <header className="customer-topbar">
        <Link className="customer-brand" href="/chat">
          <span className="customer-brand__mark"><MessageCircle size={16} strokeWidth={2} /></span><strong>relay<span>x</span></strong>
        </Link>
        <span className="customer-topbar__label">DELIVERY SUPPORT</span>
        <Link className="customer-topbar__back" href="/dashboard"><ArrowLeft size={14} /> Operations preview</Link>
      </header>
      <div className="customer-preview-note" role="note">Preview interface · No customer conversation or shipment data is connected</div>
      {children}
    </div>
  );
}
