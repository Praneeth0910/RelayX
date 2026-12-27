"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Boxes, ChevronRight, CircleHelp, KeyRound, LayoutDashboard, ListFilter, Settings2, ShieldAlert, X } from "lucide-react";
import { useState, type FormEvent, type ReactNode } from "react";
import { RelayXMark } from "@/components/brand/relayx-mark";
import { useOperatorSession, type OperatorSessionVerificationStatus } from "@/components/ops/operator-session-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils/cn";

const navigation = [
  { label: "Overview", href: "/dashboard", icon: LayoutDashboard },
  { label: "Clients", href: "/queue", icon: ListFilter },
  { label: "Brand settings", href: "/settings/brands", icon: Settings2 },
];

function getCurrentTitle(pathname: string) {
  if (pathname.startsWith("/queue")) return "Clients";
  if (pathname.startsWith("/settings/brands")) return "Brand settings";
  if (pathname.startsWith("/conversations")) return "Conversation";
  return "Overview";
}

function accessPresentation(status: OperatorSessionVerificationStatus) {
  switch (status) {
    case "VERIFIED":
      return { label: "Backend access verified", detail: "A validated protected API response succeeded. Permissions remain endpoint-specific.", tone: "success" as const };
    case "REJECTED":
      return { label: "Credential rejected", detail: "The API returned 401. The credential was removed from memory; live mode remains active to prevent fixture fallback.", tone: "danger" as const };
    case "PERMISSION_DENIED":
      return { label: "Permission denied", detail: "The API returned 403 for this resource. This is distinct from an invalid or expired credential.", tone: "warning" as const };
    case "UNAVAILABLE":
      return { label: "Verification unavailable", detail: "The API could not be reached or returned a server error. No preview fixtures were substituted.", tone: "warning" as const };
    case "PENDING":
      return { label: "Credential supplied · unverified", detail: "Waiting for a successful protected API response. Pasting a token does not authenticate the operator.", tone: "warning" as const };
    default:
      return { label: "Preview · Not connected", detail: "Synthetic preview only. No operator credential is supplied.", tone: "warning" as const };
  }
}

export function OperationsShell({ children }: Readonly<{ children: ReactNode }>) {
  const pathname = usePathname();
  const currentTitle = getCurrentTitle(pathname);
  const { isLiveMode, verificationStatus, setAccessToken, clearSession } = useOperatorSession();
  const access = accessPresentation(verificationStatus);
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
          <span className="brand-mark"><RelayXMark size={23} /></span>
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
            <strong>{isLiveMode ? access.label : "Preview workspace"}</strong>
            <span>{isLiveMode ? access.detail : "Synthetic preview · no credential supplied"}</span>
          </div>
          <ShieldAlert size={15} aria-hidden="true" />
        </div>
        <div className="sidebar-version">RELAYX / DELIVERY RECOVERY</div>
      </aside>

      <div className="ops-main">
        <header className="ops-topbar">
          <div className="ops-topbar__left">
            <span className="topbar-context">OPERATIONS</span>
            <ChevronRight size={13} aria-hidden="true" />
            <span className="topbar-current">{currentTitle}</span>
          </div>
          <div className="ops-topbar__right">
            <span data-testid="operator-access-status">
              {isLiveMode ? (
                <Badge tone={access.tone} dot>{access.label}</Badge>
              ) : (
                <Badge tone="warning" dot>Preview · Not connected</Badge>
              )}
            </span>
            <span className="topbar-divider" />
            {isLiveMode ? (
              <Button size="sm" variant="secondary" onClick={handleDisconnect}>Return to preview</Button>
            ) : (
              <Button size="sm" variant="secondary" onClick={() => setTokenDialogOpen((open) => !open)}>
                <KeyRound size={14} aria-hidden="true" /> Connect session
              </Button>
            )}
          </div>
        </header>
        {tokenDialogOpen && !isLiveMode ? (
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
        {!isLiveMode ? (
          <div className="preview-ribbon" role="note">
            <ShieldAlert size={14} aria-hidden="true" />
            <span><strong>Preview only.</strong> No operator credential is supplied. This workspace uses clearly labelled synthetic fixtures.</span>
          </div>
        ) : verificationStatus !== "VERIFIED" ? (
          <div className="preview-ribbon" role="status">
            <ShieldAlert size={14} aria-hidden="true" />
            <span><strong>{access.label}.</strong> {access.detail} Use “Return to preview” only when you explicitly want to leave live mode.</span>
          </div>
        ) : null}
        <main className="ops-content" id="main-content" tabIndex={-1}>{children}</main>
        <footer className="ops-footer">
          <span>RelayX Operations</span>
          <span>Built for clear, accountable recovery work.</span>
          <span className="ops-footer__right"><Boxes size={13} /> {isLiveMode ? (verificationStatus === "VERIFIED" ? "Protected API verified" : "Protected API not verified") : "Synthetic preview"}</span>
        </footer>
      </div>
    </div>
  );
}
