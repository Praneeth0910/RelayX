"use client";

import { useEffect, useState } from "react";
import { Activity, Clock3, MessageCircle, Package, ShieldCheck, UserRound } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { ErrorState, LoadingState } from "@/components/ui/status-state";
import { Panel } from "@/components/ui/panel";
import type { CaseMilestone, CaseTimelineEvent, TimelineSource } from "@/lib/timeline/contracts";
import { getMockCaseMilestones, getMockCaseTimeline } from "@/lib/timeline/mock-api";

const SOURCE_LABEL: Record<TimelineSource, string> = {
  TMS: "TMS",
  CUSTOMER_COMMUNICATION: "Customer communication",
  ACTION: "Action",
  HUMAN_INTERVENTION: "Human intervention",
  RELAYX_AUDIT: "RelayX audit",
};
const SOURCE_TONE: Record<TimelineSource, "neutral" | "success" | "warning" | "danger" | "info"> = {
  TMS: "info",
  CUSTOMER_COMMUNICATION: "neutral",
  ACTION: "warning",
  HUMAN_INTERVENTION: "success",
  RELAYX_AUDIT: "neutral",
};

function SourceIcon({ source }: Readonly<{ source: TimelineSource }>) {
  if (source === "TMS") return <Package size={14} aria-hidden="true" />;
  if (source === "CUSTOMER_COMMUNICATION") return <MessageCircle size={14} aria-hidden="true" />;
  if (source === "ACTION") return <Activity size={14} aria-hidden="true" />;
  if (source === "HUMAN_INTERVENTION") return <UserRound size={14} aria-hidden="true" />;
  return <ShieldCheck size={14} aria-hidden="true" />;
}

function formatTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Time unavailable";
  return new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeStyle: "short" }).format(date);
}

function TimelineItem({ event }: Readonly<{ event: CaseTimelineEvent }>) {
  return (
    <li className="case-timeline__item" data-testid="timeline-event">
      <span className="case-timeline__marker"><SourceIcon source={event.source} /></span>
      <div className="case-timeline__content">
        <div className="case-timeline__meta">
          <Badge tone={SOURCE_TONE[event.source]}>{SOURCE_LABEL[event.source]}</Badge>
          <time dateTime={event.occurred_at}>{formatTime(event.occurred_at)}</time>
        </div>
        <h3>{event.event_type.toLowerCase().replace(/_/g, " ")}</h3>
        <p>{event.summary}</p>
      </div>
    </li>
  );
}

function Milestone({ item }: Readonly<{ item: CaseMilestone }>) {
  const known = item.state === "CONFIRMED_IN_FIXTURE";
  const testId = "milestone-" + item.label.toLowerCase().replace(/ /g, "-");
  return (
    <div className="case-milestone" data-testid={testId}>
      <span>{item.label}</span>
      <strong>{known ? "Accepted · demo fixture" : "Not yet known"}</strong>
      <small>{item.detail}</small>
    </div>
  );
}

export function CaseTimeline({ conversationId }: Readonly<{ conversationId: string }>) {
  const [events, setEvents] = useState<CaseTimelineEvent[]>([]);
  const [milestones, setMilestones] = useState<CaseMilestone[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    void Promise.all([
      getMockCaseTimeline(conversationId, false),
      getMockCaseMilestones(conversationId),
    ])
      .then(([timeline, summary]) => {
        if (active) {
          setEvents(timeline.items);
          setMilestones(summary);
        }
      })
      .catch(() => {
        if (active) setError("The local timeline fixture could not be loaded.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => { active = false; };
  }, [conversationId]);

  return (
    <Panel className="case-panel case-timeline">
      <div className="case-panel__heading">
        <div className="case-panel__title">
          <span className="case-panel__icon"><Clock3 size={17} aria-hidden="true" /></span>
          <div><span className="eyebrow">OPERATIONAL HISTORY</span><h2>Case timeline</h2></div>
        </div>
        <Badge tone="neutral">Synthetic preview</Badge>
      </div>
      <p className="panel-description">
        Events are grouped by source. An accepted Action is not proof of delivery or final resolution.
      </p>
      <div className="case-milestones" aria-label="Recovery progress">
        {milestones.map((item) => <Milestone key={item.label} item={item} />)}
      </div>
      <div className="case-timeline__disclosure" role="note">
        <ShieldCheck size={14} aria-hidden="true" />
        Local sample events only · no live TMS, message-delivery or audit query.
      </div>
      {loading ? (
        <LoadingState title="Loading sample timeline" description="Reading the local case fixture." />
      ) : error ? (
        <ErrorState title="Timeline unavailable" description={error} />
      ) : events.length === 0 ? (
        <p className="muted-note">No timeline events are present in this sample case.</p>
      ) : (
        <ol className="case-timeline__list" aria-label="Case timeline entries">
          {events.map((event) => <TimelineItem key={event.id} event={event} />)}
        </ol>
      )}
      <p className="case-timeline__audit-note">
        Audit-only events are omitted by this preview. Operational events remain visible; the live API gates only RelayX audit entries on <code>audit:read</code>.
      </p>
    </Panel>
  );
}
