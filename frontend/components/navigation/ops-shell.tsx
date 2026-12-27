"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Activity, Boxes, ChevronRight, CircleHelp, KeyRound, LayoutDashboard, ListFilter, Settings2, ShieldAlert, X } from "lucide-react";
import { useState, type FormEvent, type ReactNode } from "react";
import { useOperatorSession } from "@/components/ops/operator-session-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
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
  const { isConnected, setAccessToken, clearSession } = useOperatorSession();

  const [tokenDialogOpen, setTokenDialogOpen] = useState(false);
  const [tokenDraft, setTokenDraft] = useState("");

  function handleConnect(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = tokenDraft.trim();
    if (!trimmed) return;
    setAccessToken(trimmed);
    setTokenDraft("");
    setTokenDialogOpen(false);
  }

  function handleDisconnect() {
    clearSession();
    setTokenDraft("");
    setTokenDialogOpen(false);
  }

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
          <div>
            <strong>{isConnected ? "Operator session" : "Preview workspace"}</strong>
            <span>{isConnected ? "Token in memory only" : "Platform session pending"}</span>
          </div>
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
            {isConnected ? (
              <Badge tone="success" dot>Session in memory</Badge>
            ) : (
              <Badge tone="warning" dot>Preview · Not connected</Badge>
            )}
            <span className="topbar-divider" aria-hidden="true" />
            {isConnected ? (
              <Button size="sm" variant="secondary" onClick={handleDisconnect}>
                Clear session
              </Button>
            ) : (
              <Button size="sm" variant="secondary" onClick={() => setTokenDialogOpen((open) => !open)}>
                <KeyRound size={14} aria-hidden="true" /> Connect session
              </Button>
            )}
          </div>
        </header>
        {tokenDialogOpen && !isConnected ? (
          <form className="preview-ribbon" onSubmit={handleConnect} aria-label="Operator token handoff">
            <KeyRound size={14} aria-hidden="true" />
            <label htmlFor="operator-token-input" className="sr-only">Externally issued operator Bearer token</label>
            <input
              id="operator-token-input"
              type="password"
              autoComplete="off"
              spellCheck={false}
              value={tokenDraft}
              onChange={(event) => setTokenDraft(event.target.value)}
              placeholder="Paste short-lived operator Bearer token (held in memory only)"
              style={{ flex: 1, minWidth: 220, padding: "4px 8px", borderRadius: 6, border: "1px solid currentColor", background: "transparent" }}
            />
            <Button type="submit" size="sm" disabled={!tokenDraft.trim()}>Apply</Button>
            <Button type="button" size="sm" variant="secondary" onClick={() => setTokenDialogOpen(false)} aria-label="Cancel token handoff">
              <X size={14} aria-hidden="true" />
            </Button>
          </form>
        ) : null}
        {process.env.NEXT_PUBLIC_RELAYX_DEMO_MODE === "true" ? (
          <div className="preview-ribbon" role="note">
            <ShieldAlert size={14} aria-hidden="true" />
            <span><strong>Local judge demo.</strong> Cases are synthetic and persisted in local PostgreSQL. Customer web chat is local only; TMS writes and external AI/provider calls are disabled.</span>
          </div>
        ) : null}
        {!isConnected ? (
          <div className="preview-ribbon" role="note">
            <ShieldAlert size={14} aria-hidden="true" />
            <span><strong>Preview only.</strong> No authenticated session is loaded. Connect a short-lived operator token to query live conversation, timeline, and brand APIs.</span>
          </div>
        ) : null}
        <main className="ops-content" id="main-content" tabIndex={-1}>{children}</main>
        <footer className="ops-footer">
          <span>RelayX Operations</span><span>Built for clear, accountable recovery work.</span>
          <span className="ops-footer__right"><Boxes size={13} /> {isConnected ? "Live session active" : "UI foundation"}</span>
        </footer>
      </div>
    </div>
  );
}
