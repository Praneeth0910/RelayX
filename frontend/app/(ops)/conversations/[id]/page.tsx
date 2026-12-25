import { Badge } from "@/components/ui/badge";
import { PageHeading } from "@/components/ui/page-heading";
import { Panel } from "@/components/ui/panel";

interface SyntheticMessage {
  id: string;
  direction: "INBOUND" | "OUTBOUND";
  timestamp: string;
  body: string;
  language: string;
}

interface SyntheticTimelineItem {
  id: string;
  source: "TMS" | "RELAYX_AUDIT";
  occurredAt: string;
  event: string;
  detail: string;
}

const SYNTHETIC_MESSAGES: SyntheticMessage[] = [
  {
    id: "msg-01",
    direction: "OUTBOUND",
    timestamp: "2026-12-25 04:45 UTC",
    language: "en",
    body: "Hello, your shipment AWB-****-9042 could not be delivered (Future Delivery Requested). Please share a preferred date (today to +3 days, excluding Sunday) and slot (morning, afternoon, or evening).",
  },
  {
    id: "msg-02",
    direction: "INBOUND",
    timestamp: "2026-12-25 04:52 UTC",
    language: "en",
    body: "Please deliver tomorrow morning.",
  },
];

const SYNTHETIC_TIMELINE: SyntheticTimelineItem[] = [
  {
    id: "tl-01",
    source: "TMS",
    occurredAt: "2026-12-25 04:30 UTC",
    event: "NDR_ATTEMPT_FAILED",
    detail: "Reason: FUTURE_DELIVERY_REQUESTED (Attempt 1)",
  },
  {
    id: "tl-02",
    source: "RELAYX_AUDIT",
    occurredAt: "2026-12-25 04:45 UTC",
    event: "CONVERSATION_OPENED",
    detail: "Automated outreach queued (language: en, reminder: 0/1)",
  },
  {
    id: "tl-03",
    source: "RELAYX_AUDIT",
    occurredAt: "2026-12-25 04:53 UTC",
    event: "ESCALATED_HUMAN_QUEUE",
    detail: "Awaiting operator review before TMS reattempt dispatch",
  },
];

export default async function ConversationPage({
  params,
}: Readonly<{ params: Promise<{ id: string }> }>) {
  const { id } = await params;

  return (
    <div className="page-stack">
      <div
        role="status"
        aria-live="polite"
        style={{
          padding: "0.75rem 1rem",
          borderRadius: "0.5rem",
          border: "1px solid var(--border-strong, #cbd5e1)",
          background: "var(--surface-muted, #f8fafc)",
          fontWeight: 600,
        }}
      >
        DEMO / SYNTHETIC DATA — NOT CONNECTED TO LIVE RELAYX
      </div>

      <PageHeading
        eyebrow={`WORKSPACE / CASE DETAIL (M2 PREVIEW — ${id})`}
        title="Conversation workspace"
        description="Synthetic read-only preview aligned with API v1 §5.3. No live APIs, authentication, or operational controls are active."
      />

      <div style={{ display: "grid", gap: "1rem", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))" }}>
        <Panel>
          <h2 style={{ fontSize: "1rem", fontWeight: 600, marginBottom: "0.5rem" }}>
            Shipment &amp; NDR Context
          </h2>
          <dl style={{ display: "grid", gap: "0.35rem", fontSize: "0.875rem" }}>
            <div><dt style={{ display: "inline", fontWeight: 600 }}>Masked AWB: </dt><dd style={{ display: "inline" }}>AWB-****-9042</dd></div>
            <div><dt style={{ display: "inline", fontWeight: 600 }}>TMS Status: </dt><dd style={{ display: "inline" }}><Badge>NDR</Badge></dd></div>
            <div><dt style={{ display: "inline", fontWeight: 600 }}>Payment Mode: </dt><dd style={{ display: "inline" }}>COD</dd></div>
            <div><dt style={{ display: "inline", fontWeight: 600 }}>Reason Code: </dt><dd style={{ display: "inline" }}>FUTURE_DELIVERY_REQUESTED</dd></div>
          </dl>
        </Panel>

        <Panel>
          <h2 style={{ fontSize: "1rem", fontWeight: 600, marginBottom: "0.5rem" }}>
            Conversation &amp; Policy State
          </h2>
          <dl style={{ display: "grid", gap: "0.35rem", fontSize: "0.875rem" }}>
            <div><dt style={{ display: "inline", fontWeight: 600 }}>Status: </dt><dd style={{ display: "inline" }}><Badge>HUMAN_QUEUE</Badge></dd></div>
            <div><dt style={{ display: "inline", fontWeight: 600 }}>Language: </dt><dd style={{ display: "inline" }}>en</dd></div>
            <div><dt style={{ display: "inline", fontWeight: 600 }}>Human Owned: </dt><dd style={{ display: "inline" }}>false</dd></div>
            <div><dt style={{ display: "inline", fontWeight: 600 }}>Extracted Outcome: </dt><dd style={{ display: "inline" }}>reattempt (2026-12-26, morning IST)</dd></div>
          </dl>
        </Panel>
      </div>

      <Panel>
        <h2 style={{ fontSize: "1rem", fontWeight: 600, marginBottom: "0.75rem" }}>
          Synthetic Message Transcript
        </h2>
        <ul style={{ display: "grid", gap: "0.75rem", listStyle: "none", padding: 0, margin: 0 }}>
          {SYNTHETIC_MESSAGES.map((msg) => (
            <li
              key={msg.id}
              style={{
                padding: "0.75rem",
                borderRadius: "0.5rem",
                border: "1px solid var(--border-subtle, #e2e8f0)",
              }}
            >
              <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.75rem", marginBottom: "0.25rem" }}>
                <strong>{msg.direction} ({msg.language})</strong>
                <span>{msg.timestamp}</span>
              </div>
              <p style={{ margin: 0, fontSize: "0.875rem" }}>{msg.body}</p>
            </li>
          ))}
        </ul>
      </Panel>

      <Panel>
        <h2 style={{ fontSize: "1rem", fontWeight: 600, marginBottom: "0.75rem" }}>
          Dual-Source Timeline (TMS vs. RelayX Audit)
        </h2>
        <ul style={{ display: "grid", gap: "0.5rem", listStyle: "none", padding: 0, margin: 0 }}>
          {SYNTHETIC_TIMELINE.map((item) => (
            <li
              key={item.id}
              style={{
                padding: "0.625rem 0.75rem",
                borderRadius: "0.5rem",
                border: "1px solid var(--border-subtle, #e2e8f0)",
                fontSize: "0.875rem",
              }}
            >
              <div style={{ display: "flex", gap: "0.5rem", alignItems: "center", marginBottom: "0.2rem" }}>
                <Badge>{item.source}</Badge>
                <strong>{item.event}</strong>
                <span style={{ marginLeft: "auto", fontSize: "0.75rem" }}>{item.occurredAt}</span>
              </div>
              <div>{item.detail}</div>
            </li>
          ))}
        </ul>
      </Panel>
    </div>
  );
}
