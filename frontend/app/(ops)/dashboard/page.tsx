import { Activity, BadgeCheck, CircleHelp, Coins, MessageCircle, PackageCheck, ShieldCheck } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { PageHeading } from "@/components/ui/page-heading";
import { Panel } from "@/components/ui/panel";
import { getQueueFixtures } from "@/lib/fixtures/operator-conversation";

const syntheticCaseCount = getQueueFixtures().length;

const metrics = [
  {
    label: "Synthetic cases in preview",
    value: String(syntheticCaseCount),
    detail: "Count of bundled synthetic case fixtures only. This is not a live queue total.",
    icon: Activity,
  },
  { label: "Contacted", value: "Not yet known", detail: "Requires a persisted authenticated DISPLAYED render acknowledgement for the exact outbound web-chat message.", icon: MessageCircle },
  { label: "Recovery secured", value: "Not yet known", detail: "Requires an authoritative TMS acceptance event linked to the intended Action.", icon: PackageCheck },
  { label: "Resolved", value: "Not yet known", detail: "Requires a persisted final outcome confirmation from the delivery system.", icon: BadgeCheck },
  { label: "Rescued", value: "Not yet known", detail: "Requires authoritative delivery confirmation; an accepted reattempt is not delivery.", icon: ShieldCheck },
  { label: "Cost per rescued shipment", value: "Not yet known", detail: "Requires verified rescued-shipment count and attributable cost for the same reporting cohort.", icon: Coins },
];

export default function DashboardPage() {
  return (
    <div className="page-stack">
      <PageHeading eyebrow="WORKSPACE / OVERVIEW" title="Operations, in context." description="A workbench for delivery recovery. This view keeps metrics unavailable until the required evidence and reporting definitions are connected." />
      <Panel className="workspace-intro">
        <div className="workspace-intro__copy">
          <span className="eyebrow">PREVIEW WORKSPACE</span>
          <h2>Recovery operations, without invented numbers.</h2>
          <p>The navigation, queue filters and case workspace use typed synthetic fixtures. No customer records, operational feed or live TMS endpoint is connected.</p>
          <div className="workspace-intro__foot"><Badge tone="warning">Synthetic preview</Badge><span className="muted-inline">Only the fixture count is derived. Operational KPIs remain Not yet known.</span></div>
        </div>
        <div className="workspace-intro__mark" aria-hidden="true">
          <div className="orbit orbit--outer" /><div className="orbit orbit--inner" />
          <div className="orbit__core"><Activity size={22} strokeWidth={1.8} /></div>
          <span className="orbit__point orbit__point--one" /><span className="orbit__point orbit__point--two" /><span className="orbit__point orbit__point--three" />
        </div>
      </Panel>
      <div className="section-heading"><div><span className="eyebrow">AUTHORITATIVE METRICS</span><h2>Recovery performance</h2></div><span className="section-heading__note">No live operational feed connected</span></div>
      <div className="metric-grid">
        {metrics.map((metric) => {
          const Icon = metric.icon;
          return (
            <Panel className="metric-card" key={metric.label} data-testid="metric-card">
              <div className="metric-card__top"><span className="foundation-card__icon"><Icon size={17} aria-hidden="true" /></span><Badge tone="warning">Synthetic preview</Badge></div>
              <span className="metric-card__label" data-testid="metric-card-label">{metric.label}</span>
              <strong>{metric.value}</strong>
              <p>{metric.detail}</p>
            </Panel>
          );
        })}
      </div>
      <Panel className="metric-integrity-note">
        <CircleHelp size={17} aria-hidden="true" />
        <div><strong>Why the metrics are unavailable</strong><p>Missing evidence is not treated as zero. No numerator, denominator, cohort window or cost attribution is inferred from local preview fixtures.</p></div>
      </Panel>
    </div>
  );
}
