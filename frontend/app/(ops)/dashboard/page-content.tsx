"use client";

import { useEffect, useState } from "react";
import {
  Activity,
  BadgeCheck,
  CircleHelp,
  Clock,
  Coins,
  MessageCircle,
  PackageCheck,
  ShieldCheck,
} from "lucide-react";
import { useOperatorSession } from "@/components/ops/operator-session-provider";
import { Badge } from "@/components/ui/badge";
import { PageHeading } from "@/components/ui/page-heading";
import { Panel } from "@/components/ui/panel";
import { getQueueFixtures } from "@/lib/fixtures/operator-conversation";
import {
  OperatorApiError,
  type OperatorMetricsResponse,
} from "@/lib/ops/api-client";

const syntheticCaseCount = getQueueFixtures().length;

function formatDuration(seconds: number): string {
  if (seconds < 60) return `${Math.round(seconds)}s`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) {
    const rem = Math.round(seconds % 60);
    return rem > 0 ? `${minutes}m ${rem}s` : `${minutes}m`;
  }
  const hours = seconds / 3600;
  return `${hours.toFixed(1)}h`;
}

function formatError(error: unknown, fallback: string): string {
  if (error instanceof OperatorApiError) return error.message;
  if (error instanceof Error && error.message.trim()) return error.message;
  return fallback;
}

export default function DashboardPage() {
  const { isConnected, client } = useOperatorSession();
  const [brandState, setBrandState] = useState<{
    loaded: boolean;
    count: number | null;
    error: string | null;
  }>({ loaded: false, count: null, error: null });
  const [metricsState, setMetricsState] = useState<{
    loaded: boolean;
    data: OperatorMetricsResponse | null;
    error: string | null;
  }>({ loaded: false, data: null, error: null });

  useEffect(() => {
    if (!isConnected) return;
    let active = true;
    void client
      .listBrands()
      .then((res) => {
        if (active) {
          setBrandState({ loaded: true, count: res.brands.length, error: null });
        }
      })
      .catch((error: unknown) => {
        if (active) {
          setBrandState({
            loaded: true,
            count: null,
            error: formatError(error, "Could not load brands from /api/v1/ops/brands."),
          });
        }
      });
    void client
      .getMetrics()
      .then((res) => {
        if (active) {
          setMetricsState({ loaded: true, data: res, error: null });
        }
      })
      .catch((error: unknown) => {
        if (active) {
          setMetricsState({
            loaded: true,
            data: null,
            error: formatError(error, "Could not load metrics from /api/v1/ops/metrics."),
          });
        }
      });
    return () => {
      active = false;
    };
  }, [isConnected, client]);

  const liveBrandCount = isConnected && brandState.loaded ? brandState.count : null;
  const brandError = isConnected && brandState.loaded ? brandState.error : null;
  const liveMetrics = isConnected && metricsState.loaded ? metricsState.data : null;
  const metricsError = isConnected && metricsState.loaded ? metricsState.error : null;
  const metricsLoading = isConnected && !metricsState.loaded;

  function liveCountMetricValue(value: number | null | undefined): string {
    if (!isConnected) return "Not yet known";
    if (metricsLoading) return "Loading…";
    if (metricsError) return "Error";
    if (value === null || value === undefined) return "Not yet known";
    return String(value);
  }

  function liveCountBadge(): { tone: "success" | "danger" | "warning" | "neutral"; label: string } {
    if (!isConnected) return { tone: "warning", label: "Pending feed" };
    if (metricsLoading) return { tone: "neutral", label: "Loading" };
    if (metricsError) return { tone: "danger", label: "API error" };
    return { tone: "success", label: "Live API" };
  }

  const countBadge = liveCountBadge();
  const medianSeconds = liveMetrics?.median_time_to_resolve_seconds ?? null;
  const costPerRescued = liveMetrics?.cost_per_rescued_inr ?? null;

  const metrics = [
    {
      label: isConnected ? "Brands in tenant (live)" : "Synthetic cases in preview",
      value: isConnected
        ? brandError
          ? "Error"
          : liveBrandCount === null
            ? "Loading…"
            : String(liveBrandCount)
        : String(syntheticCaseCount),
      detail: isConnected
        ? brandError ?? "Count returned by GET /api/v1/ops/brands for the active operator session."
        : "Count of bundled synthetic case fixtures only. This is not a live queue total.",
      icon: Activity,
      badge: isConnected ? (brandError ? ("danger" as const) : ("success" as const)) : ("warning" as const),
      badgeLabel: isConnected ? (brandError ? "API error" : "Live API") : "Synthetic preview",
    },
    {
      label: "Contacted",
      value: liveCountMetricValue(liveMetrics?.contacted),
      detail: isConnected
        ? metricsError ?? "Tenant conversations with persisted outbound DISPLAYED or delivered message evidence."
        : "Requires a persisted authenticated DISPLAYED render acknowledgement for the exact outbound web-chat message.",
      icon: MessageCircle,
      badge: countBadge.tone,
      badgeLabel: countBadge.label,
    },
    {
      label: "Recovery secured",
      value: "Not yet known",
      detail: "Requires an authoritative TMS acceptance event linked to the intended Action.",
      icon: PackageCheck,
      badge: "warning" as const,
      badgeLabel: "Pending feed",
    },
    {
      label: "Resolved",
      value: liveCountMetricValue(liveMetrics?.resolved),
      detail: isConnected
        ? metricsError ?? "Tenant conversations marked RESOLVED or with authoritative TMS FINAL_OUTCOME_CONFIRMED evidence."
        : "Requires a persisted final outcome confirmation from the delivery system.",
      icon: BadgeCheck,
      badge: countBadge.tone,
      badgeLabel: countBadge.label,
    },
    {
      label: "Rescued",
      value: liveCountMetricValue(liveMetrics?.rescued),
      detail: isConnected
        ? metricsError ?? "Tenant conversations with authoritative TMS SHIPMENT_DELIVERED or DELIVERY_CONFIRMED events."
        : "Requires authoritative delivery confirmation; an accepted reattempt is not delivery.",
      icon: ShieldCheck,
      badge: countBadge.tone,
      badgeLabel: countBadge.label,
    },
    {
      label: "Median time to resolve",
      value: !isConnected
        ? "Not yet known"
        : metricsLoading
          ? "Loading…"
          : metricsError
            ? "Error"
            : medianSeconds === null
              ? "Not yet known"
              : formatDuration(medianSeconds),
      detail: isConnected
        ? metricsError ??
          (medianSeconds === null
            ? "Unavailable because no resolved tenant conversations have recorded start and close timestamps yet."
            : "Median elapsed time from conversation start to resolution across resolved tenant conversations.")
        : "Requires resolved conversations with authoritative start and close timestamps.",
      icon: Clock,
      badge: !isConnected
        ? ("warning" as const)
        : metricsLoading
          ? ("neutral" as const)
          : metricsError
            ? ("danger" as const)
            : medianSeconds === null
              ? ("warning" as const)
              : ("success" as const),
      badgeLabel: !isConnected
        ? "Pending feed"
        : metricsLoading
          ? "Loading"
          : metricsError
            ? "API error"
            : medianSeconds === null
              ? "Unavailable"
              : "Live API",
    },
    {
      label: "Cost per rescued shipment",
      value: !isConnected
        ? "Not yet known"
        : metricsLoading
          ? "Loading…"
          : metricsError
            ? "Error"
            : costPerRescued === null
              ? "Not yet known"
              : `₹${costPerRescued.toFixed(2)}`,
      detail: isConnected
        ? metricsError ??
          (costPerRescued === null
            ? "Unavailable because cost attribution is not yet recorded by the backend. Missing cost is never treated as zero."
            : "Cost per rescued shipment for the active tenant reporting cohort.")
        : "Requires verified rescued-shipment count and attributable cost for the same reporting cohort.",
      icon: Coins,
      badge: !isConnected
        ? ("warning" as const)
        : metricsLoading
          ? ("neutral" as const)
          : metricsError
            ? ("danger" as const)
            : costPerRescued === null
              ? ("warning" as const)
              : ("success" as const),
      badgeLabel: !isConnected
        ? "Pending feed"
        : metricsLoading
          ? "Loading"
          : metricsError
            ? "API error"
            : costPerRescued === null
              ? "Unavailable"
              : "Live API",
    },
  ];

  return (
    <div className="page-stack">
      <PageHeading eyebrow="WORKSPACE / OVERVIEW" title="Operations, in context." description="A workbench for delivery recovery. This view keeps metrics unavailable until the required evidence and reporting definitions are connected." />
      <Panel className="workspace-intro">
        <div className="workspace-intro__copy">
          <span className="eyebrow">{isConnected ? "OPERATOR CREDENTIAL SUPPLIED" : "PREVIEW WORKSPACE"}</span>
          <h2>Recovery operations, without invented numbers.</h2>
          <p>{isConnected ? "Operator token is held in memory. Brand count and recovery counts are queried live from /api/v1/ops/brands and /api/v1/ops/metrics." : "The navigation, queue filters and case workspace use typed synthetic fixtures. Connect an operator session to query live APIs."}</p>
          <div className="workspace-intro__foot"><Badge tone={isConnected ? "success" : "warning"}>{isConnected ? "Live session" : "Synthetic preview"}</Badge><span className="muted-inline">{isConnected ? "Unavailable metrics return null and are never estimated." : "Operational KPIs remain Not yet known until summary endpoints exist."}</span></div>
        </div>
        <div className="workspace-intro__mark" aria-hidden="true">
          <div className="orbit orbit--outer" /><div className="orbit orbit--inner" />
          <div className="orbit__core"><Activity size={22} strokeWidth={1.8} /></div>
          <span className="orbit__point orbit__point--one" /><span className="orbit__point orbit__point--two" /><span className="orbit__point orbit__point--three" />
        </div>
      </Panel>
      <div className="section-heading"><div><span className="eyebrow">AUTHORITATIVE METRICS</span><h2>Recovery performance</h2></div><span className="section-heading__note">{isConnected ? (metricsError ? "Metrics API error" : "Live tenant metrics") : "No live operational feed connected"}</span></div>
      <div className="metric-grid">
        {metrics.map((metric) => {
          const Icon = metric.icon;
          return (
            <Panel className="metric-card" key={metric.label} data-testid="metric-card">
              <div className="metric-card__top"><span className="foundation-card__icon"><Icon size={17} aria-hidden="true" /></span><Badge tone={metric.badge}>{metric.badgeLabel}</Badge></div>
              <span className="metric-card__label" data-testid="metric-card-label">{metric.label}</span>
              <strong>{metric.value}</strong>
              <p>{metric.detail}</p>
            </Panel>
          );
        })}
      </div>
      <Panel className="metric-integrity-note">
        <CircleHelp size={17} aria-hidden="true" />
        <div><strong>Why some metrics are unavailable</strong><p>Missing evidence or a zero denominator is not treated as zero. No numerator, denominator, cohort window or cost attribution is inferred from local preview fixtures.</p></div>
      </Panel>
    </div>
  );
}
