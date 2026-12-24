"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Activity, Boxes, ChevronRight, CircleHelp, LayoutDashboard, ListFilter, Settings2, ShieldAlert } from "lucide-react";
import type { ReactNode } from "react";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils/cn";

const navigation = [
  { label: "Overview", href: "/dashboard", icon: LayoutDashboard },
  { label: "NDR queue", href: "/queue", icon: ListFilter },
  { label: "Brand settings", href: "/settings/brands", icon: Settings2 },
];

function getCurrentTitle(pathname: string) {
  if (pathname.startsWith("/queue")) return "NDR queue";
  if (pathname.startsWith("/settings/brands")) return "Brand settings";
  if (pathname.startsWith("/conversations")) return "Conversation";
  return "Overview";
}

export function OperationsShell({ children }: Readonly<{ children: ReactNode }>) {
  const pathname = usePathname();
  const currentTitle = getCurrentTitle(pathname);

  return (
    <div className="ops-frame">
      <a className="skip-link" href="#main-content">Skip to main content</a>
      <aside className="ops-sidebar" aria-label="Operations sidebar">
        <Link className="brand-lockup" href="/dashboard" aria-label="RelayX operations overview">
          <span className="brand-mark" aria-hidden="true"><Activity size={17} strokeWidth={2.2} /></span>
          <span className="brand-wordmark"><strong>relay<span>x</span></strong><small>DELIVERY RECOVERY</small></span>
        </Link>
        <div className="sidebar-section">
          <span className="sidebar-label">WORKSPACE</span>
          <nav className="primary-nav" aria-label="Primary navigation">
            {navigation.map((item) => {
              const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
              const Icon = item.icon;
              return (
                <Link key={item.href} href={item.href} aria-current={active ? "page" : undefined} className={cn("nav-link", active && "nav-link--active")}>
                  <Icon size={17} strokeWidth={1.8} aria-hidden="true" />
                  <span>{item.label}</span>
                  {active ? <ChevronRight className="nav-link__chevron" size={14} /> : null}
                </Link>
              );
            })}
          </nav>
        </div>
        <div className="sidebar-spacer" />
        <div className="sidebar-support">
          <div className="sidebar-support__icon"><CircleHelp size={16} /></div>
          <div><strong>Need a hand?</strong><span>Help centre is not connected</span></div>
        </div>
        <div className="sidebar-environment">
          <span className="sidebar-environment__dot" />
          <div><strong>Preview workspace</strong><span>Platform session pending</span></div>
          <ShieldAlert size={15} aria-hidden="true" />
        </div>
        <div className="sidebar-version">RELAYX / FRONTEND FOUNDATION</div>
      </aside>

      <div className="ops-main">
        <header className="ops-topbar">
          <div className="ops-topbar__left">
            <span className="topbar-context">OPERATIONS</span><ChevronRight size={13} aria-hidden="true" /><span className="topbar-current">{currentTitle}</span>
          </div>
          <div className="ops-topbar__right">
            <Badge tone="warning" dot>Preview · Not connected</Badge>
            <span className="topbar-divider" aria-hidden="true" />
            <span className="session-indicator"><span className="session-indicator__avatar">—</span><span className="session-indicator__label">No active session</span></span>
          </div>
        </header>
        <div className="preview-ribbon" role="note">
          <ShieldAlert size={14} aria-hidden="true" />
          <span><strong>Preview only.</strong> No authenticated session, customer data or operational API is connected.</span>
        </div>
        <main className="ops-content" id="main-content" tabIndex={-1}>{children}</main>
        <footer className="ops-footer">
          <span>RelayX Operations</span><span>Built for clear, accountable recovery work.</span>
          <span className="ops-footer__right"><Boxes size={13} /> UI foundation</span>
        </footer>
      </div>
    </div>
  );
}
