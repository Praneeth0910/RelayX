import type { Metadata } from "next";
import Link from "next/link";
import {
  Activity,
  ArrowRight,
  ClipboardList,
  MessageCircle,
  PackageCheck,
  ShieldCheck,
} from "lucide-react";
import styles from "./page.module.css";

export const metadata: Metadata = {
  title: { absolute: "Delivery recovery overview · RelayX" },
  description: "Explore the RelayX delivery recovery workspace and its synthetic operations and customer previews.",
  openGraph: {
    title: "RelayX — Delivery recovery overview",
    description: "Explore the RelayX delivery recovery workspace.",
  },
  twitter: {
    title: "RelayX — Delivery recovery overview",
    description: "Explore the RelayX delivery recovery workspace.",
  },
};

export default function HomePage() {
  const localJudgeDemo = process.env.NEXT_PUBLIC_RELAYX_DEMO_MODE === "true";
  return (
    <main className={styles.page} id="main-content">
      <a className={styles.skipLink} href="#explore">Skip to preview destinations</a>

      <header className={styles.header}>
        <div className={styles.container}>
          <Link className={styles.brand} href="/" aria-label="RelayX home">
            <span className={styles.brandMark}><Activity size={17} aria-hidden="true" /></span>
            <span className={styles.brandName}>relay<span>x</span></span>
          </Link>
          <nav className={styles.headerNav} aria-label="Preview navigation">
            <Link href="/dashboard">Operations</Link>
            <Link href="/chat">Customer chat</Link>
            <span className={styles.previewBadge}><span aria-hidden="true" /> {localJudgeDemo ? "Local judge demo" : "Synthetic preview"}</span>
          </nav>
        </div>
      </header>

      <div className={styles.container}>
        <section className={styles.hero} aria-labelledby="hero-title">
          <div className={styles.heroCopy}>
            <p className={styles.eyebrow}>DELIVERY RECOVERY WORKSPACE</p>
            <h1 id="hero-title">A clearer path through delivery exceptions.</h1>
            <p className={styles.heroLead}>
              RelayX brings the customer conversation and the operator’s recovery work
              into one focused experience, with clear boundaries around what is known
              and what still needs confirmation.
            </p>
            <div className={styles.heroActions}>
              <Link className={styles.primaryAction} href="/dashboard">
                Open operations overview <ArrowRight size={16} aria-hidden="true" />
              </Link>
              <Link className={styles.secondaryAction} href="/chat">
                Try customer chat
              </Link>
            </div>
            <p className={styles.heroFootnote}>
              {localJudgeDemo
                ? "This local demo uses synthetic PostgreSQL records and authenticated APIs. TMS writes and external AI calls are disabled."
                : "You are exploring a local preview. The screens below use synthetic examples."}
            </p>
          </div>

          <aside className={styles.workflowCard} aria-label="Conceptual delivery recovery workflow">
            <div className={styles.workflowHeader}>
              <div>
                <p className={styles.eyebrow}>THE RECOVERY WORKFLOW</p>
                <h2>One accountable journey</h2>
              </div>
              <span className={styles.workflowIcon}><PackageCheck size={19} aria-hidden="true" /></span>
            </div>
            <ol className={styles.workflowList}>
              <li>
                <span className={styles.stepNumber}>01</span>
                <span className={styles.stepCopy}><strong>Understand the exception</strong><small>Start with the delivery context.</small></span>
              </li>
              <li>
                <span className={styles.stepNumber}>02</span>
                <span className={styles.stepCopy}><strong>Hear the customer</strong><small>Capture a clear delivery preference.</small></span>
              </li>
              <li>
                <span className={styles.stepNumber}>03</span>
                <span className={styles.stepCopy}><strong>Review the next action</strong><small>Keep consequential decisions explicit.</small></span>
              </li>
              <li>
                <span className={styles.stepNumber}>04</span>
                <span className={styles.stepCopy}><strong>Verify the outcome</strong><small>Do not call recovery until evidence confirms it.</small></span>
              </li>
            </ol>
            <div className={styles.workflowFooter}>
              <ShieldCheck size={15} aria-hidden="true" />
              Outcomes stay unknown until supported by authoritative evidence.
            </div>
          </aside>
        </section>

        <section className={styles.previewNotice} aria-label="Preview limitations">
          <span className={styles.noticeIcon}><ShieldCheck size={18} aria-hidden="true" /></span>
          <div>
            <strong>{localJudgeDemo ? "Local demo · synthetic PostgreSQL records" : "Synthetic preview · no live operations"}</strong>
            <p>
              {localJudgeDemo
                ? "Customer chat, proposals and the operations workspace use persisted synthetic records. No real customers, shipment identifiers, external AI provider or TMS writes are used. A customer confirmation is not a TMS acceptance."
                : "This environment does not contact customers, access real shipment records, change a delivery, call the TMS, or invoke an external AI provider. Operational outcomes that need backend evidence remain “Not yet known”."}
            </p>
          </div>
        </section>

        <section className={styles.explore} id="explore" tabIndex={-1} aria-labelledby="explore-title">
          <div className={styles.sectionHeading}>
            <div>
              <p className={styles.eyebrow}>EXPLORE RELAYX</p>
              <h2 id="explore-title">Choose a workspace</h2>
            </div>
            <span className={styles.sectionHint}>{localJudgeDemo ? "Persisted local demo destinations" : "Three preview destinations"}</span>
          </div>

          <div className={styles.destinationGrid}>
            <Link className={styles.destinationCard} href="/dashboard">
              <span className={styles.destinationIcon}><Activity size={19} aria-hidden="true" /></span>
              <span className={styles.cardTag}>OPERATIONS</span>
              <strong>Operations overview</strong>
              <p>{localJudgeDemo ? "Review the authenticated tenant-scoped queue, metrics and persisted demo cases." : "Review the dashboard layout, sample case count and evidence-aware metric states."}</p>
              <span className={styles.cardAction}>Open overview <ArrowRight size={15} aria-hidden="true" /></span>
            </Link>

            <Link className={styles.destinationCard} href="/queue">
              <span className={styles.destinationIcon}><ClipboardList size={19} aria-hidden="true" /></span>
              <span className={styles.cardTag}>CASE MANAGEMENT</span>
              <strong>NDR queue</strong>
              <p>{localJudgeDemo ? "Browse synthetic NDR records stored in the local PostgreSQL database." : "Explore the bundled synthetic cases and the filters supported by this preview."}</p>
              <span className={styles.cardAction}>Browse the queue <ArrowRight size={15} aria-hidden="true" /></span>
            </Link>

            <Link className={styles.destinationCard} href="/chat">
              <span className={styles.destinationIcon}><MessageCircle size={19} aria-hidden="true" /></span>
              <span className={styles.cardTag}>CUSTOMER EXPERIENCE</span>
              <strong>Customer chat</strong>
              <p>{localJudgeDemo ? "Open a one-time link and exercise the persisted customer web-chat flow." : "Try the local conversation flow and see how preferences are presented."}</p>
              <span className={styles.cardAction}>Try the chat <ArrowRight size={15} aria-hidden="true" /></span>
            </Link>
          </div>
        </section>

        <section className={styles.scopeSection} aria-labelledby="scope-title">
          <div>
            <p className={styles.eyebrow}>CURRENT ENVIRONMENT</p>
            <h2 id="scope-title">Know what is connected.</h2>
            <p className={styles.scopeIntro}>
              {localJudgeDemo
                ? "The demo is useful for reviewing the persisted customer and operator workflow. It is not a staging environment or proof of a real TMS write."
                : "The preview is useful for exploring the interface. It is not a staging environment or proof of an operational integration."}
            </p>
          </div>
          <dl className={styles.scopeGrid}>
            <div><dt>Data</dt><dd><span /> {localJudgeDemo ? "Synthetic PostgreSQL records" : "Synthetic fixtures"}</dd></div>
            <div><dt>Customer contact</dt><dd><span /> {localJudgeDemo ? "Local web chat only" : "Disabled"}</dd></div>
            <div><dt>Transport Management System</dt><dd><span /> {localJudgeDemo ? "Writes disabled" : "Not connected"}</dd></div>
            <div><dt>Production traffic</dt><dd><span /> Not enabled</dd></div>
          </dl>
        </section>
      </div>

      <footer className={styles.footer}>
        <div className={styles.container}>
          <span className={styles.footerBrand}>relay<span>x</span></span>
          <span>Delivery recovery, with clear evidence and accountable decisions.</span>
          <span className={styles.footerState}>{localJudgeDemo ? "LOCAL JUDGE DEMO" : "LOCAL PREVIEW"}</span>
        </div>
      </footer>
    </main>
  );
}
