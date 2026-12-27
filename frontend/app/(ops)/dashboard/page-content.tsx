"use client";

import { useEffect, useState } from "react";
import { Activity, BadgeCheck, CircleHelp, Clock, Coins, MessageCircle, PackageCheck, ShieldCheck } from "lucide-react";
import { RelayXMark } from "@/components/brand/relayx-mark";
import { useOperatorSession } from "@/components/ops/operator-session-provider";
import { Badge } from "@/components/ui/badge";
import { PageHeading } from "@/components/ui/page-heading";
import { Panel } from "@/components/ui/panel";
import { getQueueFixtures } from "@/lib/fixtures/operator-conversation";
import { OperatorApiError, type OperatorMetricsResponse } from "@/lib/ops/api-client";

const syntheticCaseCount = getQueueFixtures().length;

function formatDuration(seconds: number): string {
  if (seconds < 60) return `${Math.round(seconds)}s`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) {
    const remaining = Math.round(seconds % 60);
    return remaining > 0 ? `${minutes}m ${remaining}s` : `${minutes}m`;
  }
  return `${(seconds / 3600).toFixed(1)}h`;
}

function formatError(error: unknown): string {
  if (error instanceof OperatorApiError) return error.message;
  if (error instanceof Error && error.message.trim()) return error.message;
  return "Could not load metrics from /api/v1/ops/metrics.";
}

export default function DashboardPage() {
  const { isLiveMode, verificationStatus, client } = useOperatorSession();
  const [metricsState, setMetricsState] = useState<{
    loaded: boolean;
    data: OperatorMetricsResponse | null;
    error: string | null;
  }>({ loaded: false, data: null, error: null });

  useEffect(() => {
    if (!isLiveMode) return;
    let active = true;
    void client.getMetrics()
      .then((response) => {
        if (active) setMetricsState({ loaded: true, data: response, error: null });
      })
      .catch((error: unknown) => {
        if (active) setMetricsState({ loaded: true, data: null, error: formatError(error) });
      });
    return () => { active = false; };
  }, [isLiveMode, client]);

  const liveMetrics = isLiveMode && metricsState.loaded ? metricsState.data : null;
  const metricsError = isLiveMode && metricsState.loaded ? metricsState.error : null;
  const metricsLoading = isLiveMode && !metricsState.loaded;
  const countValue = (value: number | null | undefined): string => {
    if (metricsLoading) return "Loading…";
    if (metricsError) return "Unavailable";
    return value === null || value === undefined ? "Not yet known" : String(value);
  };
  const commonBadge = !isLiveMode
    ? { tone: "warning" as const, label: "Synthetic preview" }
    : metricsLoading
      ? { tone: "neutral" as const, label: "Loading" }
      : metricsError
        ? { tone: "danger" as const, label: "API error" }
        : { tone: "success" as const, label: "Protected API data" };
  const medianSeconds = liveMetrics?.median_time_to_resolve_seconds ?? null;
  const costPerRescued = liveMetrics?.cost_per_rescued_inr ?? null;

  const accessLabel =
    verificationStatus === "VERIFIED" ? "Backend access verified" :
    verificationStatus === "REJECTED" ? "Credential rejected" :
    verificationStatus === "PERMISSION_DENIED" ? "Permission denied" :
    verificationStatus === "UNAVAILABLE" ? "Verification unavailable" :
    verificationStatus === "PENDING" ? "Credential supplied · unverified" : "Synthetic preview";
  const accessTone = verificationStatus === "VERIFIED" ? "success" : verificationStatus === "REJECTED" ? "danger" : "warning";

  const metrics = [
    {
      label: isLiveMode ? "Total conversations" : "Synthetic cases in preview",
      value: isLiveMode ? countValue(liveMetrics?.total_conversations) : String(syntheticCaseCount),
      detail: isLiveMode ? metricsError ?? "Tenant-scoped conversations returned by the operator metrics API." : "Bundled local examples only. This is not a live client or conversation count.",
      icon: Activity, badge: commonBadge.tone, badgeLabel: commonBadge.label,
    },
    {
      label: "Contacted", value: countValue(liveMetrics?.contacted),
      detail: isLiveMode ? metricsError ?? "Conversations with persisted outbound display or delivery evidence." : "Requires a persisted authenticated DISPLAYED render acknowledgement for the exact outbound web-chat message.",
      icon: MessageCircle, badge: commonBadge.tone, badgeLabel: commonBadge.label,
    },
    {
      label: "Recovery secured", value: "Not yet known",
      detail: "Requires an authoritative TMS acceptance event linked to the intended Action.",
      icon: PackageCheck, badge: "warning" as const, badgeLabel: "Evidence pending",
    },
    {
      label: "Resolved", value: countValue(liveMetrics?.resolved),
      detail: isLiveMode ? metricsError ?? "Tenant conversations marked RESOLVED or with authoritative final-outcome evidence." : "Requires a persisted final outcome confirmation from the delivery system.",
      icon: BadgeCheck, badge: commonBadge.tone, badgeLabel: commonBadge.label,
    },
    {
      label: "Rescued", value: countValue(liveMetrics?.rescued),
      detail: isLiveMode ? metricsError ?? "Tenant conversations with authoritative shipment-delivered evidence." : "Requires authoritative delivery confirmation; an accepted reattempt is not delivery.",
      icon: ShieldCheck, badge: commonBadge.tone, badgeLabel: commonBadge.label,
    },
    {
      label: "Median time to resolve",
      value: !isLiveMode ? "Not yet known" : metricsLoading ? "Loading…" : metricsError ? "Unavailable" : medianSeconds === null ? "Not yet known" : formatDuration(medianSeconds),
      detail: isLiveMode ? metricsError ?? (medianSeconds === null ? "Unavailable because resolved conversations do not yet have recorded start and close timestamps." : "Median elapsed time from conversation start to resolution.") : "Requires resolved conversations with authoritative start and close timestamps.",
      icon: Clock, badge: commonBadge.tone, badgeLabel: commonBadge.label,
    },
    {
      label: "Cost per rescued shipment",
      value: !isLiveMode ? "Not yet known" : metricsLoading ? "Loading…" : metricsError ? "Unavailable" : costPerRescued === null ? "Not yet known" : `₹${costPerRescued.toFixed(2)}`,
      detail: isLiveMode ? metricsError ?? (costPerRescued === null ? "Unavailable because cost attribution is not recorded. Missing cost is never treated as zero." : "Cost per rescued shipment for the active tenant reporting cohort.") : "Requires verified rescued-shipment count and attributable cost for the same reporting cohort.",
      icon: Coins, badge: commonBadge.tone, badgeLabel: commonBadge.label,
    },
  ];

  return (
    <div className="page-stack dashboard-page">
      <PageHeading
        eyebrow="RELAYX / OPERATIONS"
        title="Recovery overview"
        description="The next step, the evidence behind it, and the conversations that need attention."
      />
      <section className="dashboard-hero">
        <div className="dashboard-hero__copy">
          <span className="dashboard-hero__eyebrow">DELIVERY RECOVERY WORKSPACE</span>
          <h2>Make every delivery count.</h2>
          <p>Bring customer conversations, recovery decisions and delivery evidence into one clear workspace.</p>
          <div className="dashboard-hero__foot workspace-intro__foot">
            <Badge tone={accessTone} dot>{accessLabel}</Badge>
            <span>{isLiveMode ? "Protected API responses only · failures never fall back to preview fixtures." : "Preview workspace · example records only, no live operational feed."}</span>
          </div>
        </div>
        <div className="dashboard-hero__art" aria-hidden="true">
          <div className="dashboard-hero__halo dashboard-hero__halo--one" />
          <div className="dashboard-hero__halo dashboard-hero__halo--two" />
          <RelayXMark size={132} className="dashboard-hero__symbol" />
          <span className="dashboard-hero__spark dashboard-hero__spark--one" />
          <span className="dashboard-hero__spark dashboard-hero__spark--two" />
        </div>
      </section>
      <div className="section-heading dashboard-section-heading">
        <div><span className="eyebrow">PERFORMANCE SNAPSHOT</span><h2>Recovery performance</h2></div>
        <span className="section-heading__note">{isLiveMode ? metricsError ? "Metrics API unavailable" : metricsLoading ? "Checking protected metrics" : "Tenant-scoped metrics" : "No live operational feed connected"}</span>
      </div>
      <div className="metric-grid dashboard-metric-grid">
        {metrics.map((metric) => {
          const Icon = metric.icon;
          return (
            <Panel className="metric-card dashboard-metric-card" key={metric.label} data-testid="metric-card">
              <div className="metric-card__top">
                <span className="dashboard-metric-icon"><Icon size={18} aria-hidden="true" /></span>
                <Badge tone={metric.badge}>{metric.badgeLabel}</Badge>
              </div>
              <span className="metric-card__label" data-testid="metric-card-label">{metric.label}</span>
              <strong>{metric.value}</strong>
              <p>{metric.detail}</p>
            </Panel>
          );
        })}
      </div>
      <Panel className="metric-integrity-note dashboard-integrity-note">
        <CircleHelp size={18} aria-hidden="true" />
        <div>
          <strong>Evidence before outcomes</strong>
          <p>Missing evidence, unknown states and zero denominators are never turned into success or inferred from preview fixtures. Recovery secured and rescued remain unknown until the required authoritative evidence exists.</p>
        </div>
      </Panel>
    </div>
  );
}
