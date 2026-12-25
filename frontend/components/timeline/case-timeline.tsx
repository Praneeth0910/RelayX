"use client";

import { useEffect, useState } from "react";
import { Activity, Clock3, Package, ShieldCheck } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ErrorState, LoadingState } from "@/components/ui/status-state";
import { Panel } from "@/components/ui/panel";
import type {
  OperatorConversationTimelineResponse,
  OperatorTimelineEvent,
  OperatorTimelineSource,
} from "@/lib/timeline/contracts";
import { getMockCaseTimeline } from "@/lib/timeline/mock-api";

const SOURCE_LABEL: Record<OperatorTimelineSource, string> = {
  TMS: "TMS",
  RELAYX: "RelayX",
  AUDIT: "Audit",
};
const SOURCE_TONE: Record<OperatorTimelineSource, "neutral" | "success" | "warning" | "danger" | "info"> = {
  TMS: "info",
  RELAYX: "success",
  AUDIT: "neutral",
};

type TimelineViewState = {
  conversationId: string;
  timeline: OperatorConversationTimelineResponse | null;
  loadingMore: boolean;
  error: string | null;
};

function SourceIcon({ source }: Readonly<{ source: OperatorTimelineSource }>) {
  if (source === "TMS") return <Package size={14} aria-hidden="true" />;
  if (source === "RELAYX") return <Activity size={14} aria-hidden="true" />;
  return <ShieldCheck size={14} aria-hidden="true" />;
}

function formatTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Time unavailable";
  return new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeStyle: "short" }).format(date);
}

function TimelineItem({ event }: Readonly<{ event: OperatorTimelineEvent }>) {
  const details = Object.entries(event.details);
  return (
    <li className="case-timeline__item" data-testid="timeline-event">
      <span className="case-timeline__marker"><SourceIcon source={event.source} /></span>
      <div className="case-timeline__content">
        <div className="case-timeline__meta">
          <Badge tone={SOURCE_TONE[event.source]}>{SOURCE_LABEL[event.source]}</Badge>
          <time dateTime={event.occurred_at}>{formatTime(event.occurred_at)}</time>
        </div>
        <h3>{event.title}</h3>
        <p className="case-timeline__event-code">{event.event_type}</p>
        {details.length > 0 ? (
          <dl className="case-timeline__details">
            {details.map(([key, value]) => (
              <div key={key}><dt>{key.replace(/_/g, " ")}</dt><dd>{String(value)}</dd></div>
            ))}
          </dl>
        ) : null}
        <p className="case-timeline__observed">Recorded {formatTime(event.observed_at)}</p>
      </div>
    </li>
  );
}

export function CaseTimeline({ conversationId }: Readonly<{ conversationId: string }>) {
  const [viewState, setViewState] = useState<TimelineViewState | null>(null);

  useEffect(() => {
    let active = true;

    // Key the result by conversationId. Until this request resolves, render a
    // loading state for the new key rather than briefly showing the old case.
    void getMockCaseTimeline(conversationId, false, null, 3)
      .then((result) => {
        if (active) {
          setViewState({
            conversationId,
            timeline: result,
            loadingMore: false,
            error: null,
          });
        }
      })
      .catch(() => {
        if (active) {
          setViewState({
            conversationId,
            timeline: null,
            loadingMore: false,
            error: "The local timeline fixture could not be loaded.",
          });
        }
      });

    return () => {
      active = false;
    };
  }, [conversationId]);

  const currentState =
    viewState?.conversationId === conversationId ? viewState : null;
  const timeline = currentState?.timeline ?? null;
  const loading = currentState === null;
  const loadingMore = currentState?.loadingMore ?? false;
  const error = currentState?.error ?? null;

  async function loadOlder() {
    if (!currentState?.timeline?.next_cursor || loadingMore) return;

    const requestedConversationId = conversationId;
    const cursor = currentState.timeline.next_cursor;
    setViewState({ ...currentState, loadingMore: true, error: null });

    try {
      const next = await getMockCaseTimeline(
        requestedConversationId,
        false,
        cursor,
        3,
      );
      setViewState((previous) => {
        if (
          previous?.conversationId !== requestedConversationId ||
          !previous.timeline
        ) {
          return previous;
        }
        return {
          ...previous,
          timeline: {
            ...next,
            items: [...previous.timeline.items, ...next.items],
          },
          loadingMore: false,
          error: null,
        };
      });
    } catch {
      setViewState((previous) =>
        previous?.conversationId === requestedConversationId
          ? {
              ...previous,
              loadingMore: false,
              error: "Older sample activity could not be loaded. Try again.",
            }
          : previous,
      );
    }
  }

  const progress = timeline?.progress_label ?? "Not yet known";
  const delivery =
    timeline?.progress_status === "RESCUED" ? "Rescued" : "Not yet known";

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
        An accepted Action is not proof of delivery or final resolution.
      </p>
      <div className="case-timeline__summary">
        <div data-testid="timeline-progress">
          <span>Recovery progress</span>
          <strong>{progress}</strong>
        </div>
        <div data-testid="timeline-delivery">
          <span>Delivery outcome</span>
          <strong>{delivery}</strong>
        </div>
      </div>
      <div className="case-timeline__disclosure" role="note">
        <ShieldCheck size={14} aria-hidden="true" />
        Local fixture only · no live TMS, message-delivery or audit query.
      </div>
      {loading ? (
        <LoadingState title="Loading sample timeline" description="Reading the local case fixture." />
      ) : error && !timeline ? (
        <ErrorState title="Timeline unavailable" description={error} />
      ) : !timeline || timeline.items.length === 0 ? (
        <p className="muted-note">No timeline events are present in this sample case.</p>
      ) : (
        <>
          <ol className="case-timeline__list" aria-label="Case timeline entries">
            {timeline.items.map((event) => <TimelineItem key={event.id} event={event} />)}
          </ol>
          {error ? <p className="case-timeline__inline-error" role="alert">{error}</p> : null}
          {timeline.has_more ? (
            <Button
              size="sm"
              variant="secondary"
              onClick={loadOlder}
              disabled={loadingMore}
              aria-label="Load older activity"
            >
              {loadingMore ? "Loading older activity…" : "Load older activity"}
            </Button>
          ) : null}
        </>
      )}
      <p className="case-timeline__audit-note">
        Audit-only entries are available only to audit-authorized operators. This preview hides them.
        The live API gates <code>AUDIT</code> rows on <code>audit:read</code>.
      </p>
    </Panel>
  );
}
