import type {
  OperatorConversationTimelineResponse,
  OperatorTimelineEvent,
  OperatorTimelineProgressStatus,
} from "./contracts";

const SOURCE_RANK: Record<OperatorTimelineEvent["source"], number> = {
  TMS: 0,
  RELAYX: 1,
  AUDIT: 2,
};

const FIXTURE: OperatorTimelineEvent[] = [
  {
    id: "demo-timeline-01",
    source: "TMS",
    source_entity_id: "shipment-demo-1042",
    event_type: "NDR_RECEIVED",
    title: "Delivery exception recorded",
    action_id: null,
    occurred_at: "2026-12-24T09:08:00+05:30",
    observed_at: "2026-12-24T09:08:02+05:30",
    details: { reason_code: "CUSTOMER_NOT_REACHABLE" },
  },
  {
    id: "demo-timeline-02",
    source: "RELAYX",
    source_entity_id: "action-demo-01",
    event_type: "ACTION_ENQUEUED",
    title: "Reattempt action requested",
    action_id: "demo-action-01",
    occurred_at: "2026-12-24T10:32:00+05:30",
    observed_at: "2026-12-24T10:32:01+05:30",
    details: { action_type: "REATTEMPT" },
  },
  {
    id: "demo-timeline-03",
    source: "RELAYX",
    source_entity_id: "message-demo-03",
    event_type: "CUSTOMER_MESSAGE_DISPLAYED",
    title: "Delivered to chat",
    action_id: null,
    occurred_at: "2026-12-24T10:34:00+05:30",
    observed_at: "2026-12-24T10:34:03+05:30",
    details: {
      display_state: "DISPLAYED",
      evidence: "AUTHENTICATED_RENDER_ACK",
      channel: "RELAYX_WEB_CHAT",
    },
  },
  {
    id: "demo-timeline-04",
    source: "RELAYX",
    source_entity_id: "intervention-demo-01",
    event_type: "HUMAN_INTERVENTION_CREATED",
    title: "Operator intervention assigned",
    action_id: null,
    occurred_at: "2026-12-24T10:44:00+05:30",
    observed_at: "2026-12-24T10:44:00+05:30",
    details: { state: "ACTIVE" },
  },
  {
    id: "demo-timeline-05",
    source: "TMS",
    source_entity_id: "shipment-demo-1042",
    event_type: "REATTEMPT_ACCEPTED",
    title: "Recovery secured",
    action_id: "demo-action-01",
    occurred_at: "2026-12-24T10:45:00+05:30",
    observed_at: "2026-12-24T10:45:04+05:30",
    details: { action_type: "REATTEMPT" },
  },
  {
    id: "demo-timeline-06",
    source: "AUDIT",
    source_entity_id: "audit-demo-01",
    event_type: "CONVERSATION_TAKEOVER",
    title: "Operator action recorded",
    action_id: null,
    occurred_at: "2026-12-24T10:44:00+05:30",
    observed_at: "2026-12-24T10:44:00+05:30",
    details: { before_status: "HUMAN_QUEUE", after_status: "HUMAN_ACTIVE" },
  },
];

const clone = <T,>(value: T): T => structuredClone(value);
const delay = () => new Promise<void>((resolve) => setTimeout(resolve, 60));

function sortTimeline(events: OperatorTimelineEvent[]): OperatorTimelineEvent[] {
  return [...events].sort((a, b) =>
    a.occurred_at.localeCompare(b.occurred_at) ||
    SOURCE_RANK[a.source] - SOURCE_RANK[b.source] ||
    (a.source_entity_id ?? a.id).localeCompare(b.source_entity_id ?? b.id) ||
    a.id.localeCompare(b.id),
  );
}

/** Derive progress only for synthetic preview events. Live views use server progress verbatim. */
export function derivePreviewTimelineProgress(
  events: readonly OperatorTimelineEvent[],
): {
  status: OperatorTimelineProgressStatus;
  label: OperatorConversationTimelineResponse["progress_label"];
} {
  if (events.some((event) =>
    event.source === "TMS" &&
    ["SHIPMENT_DELIVERED", "DELIVERY_CONFIRMED"].includes(event.event_type)
  )) return { status: "RESCUED", label: "Rescued" };

  if (events.some((event) =>
    event.source === "TMS" && event.event_type === "FINAL_OUTCOME_CONFIRMED"
  )) return { status: "RESOLVED", label: "Resolved" };

  if (events.some((event) =>
    event.source === "TMS" && event.event_type === "REATTEMPT_ACCEPTED"
  )) return { status: "RECOVERY_SECURED", label: "Recovery secured" };

  const hasAuthenticatedDisplayAck = events.some((event) =>
    event.source === "RELAYX" &&
    event.event_type === "CUSTOMER_MESSAGE_DISPLAYED" &&
    event.details.display_state === "DISPLAYED" &&
    event.details.evidence === "AUTHENTICATED_RENDER_ACK"
  );
  if (hasAuthenticatedDisplayAck) return { status: "CONTACTED", label: "Contacted" };

  return { status: "NOT_YET_KNOWN", label: "Not yet known" };
}

/**
 * Fixture-only timeline. Cursor values are local preview offsets, not the
 * production v2 opaque tuple cursor. No network request or audit authorization
 * is performed here; the flag only controls which synthetic audit rows render.
 */
export async function getMockCaseTimeline(
  conversationId: string,
  canReadAudit = false,
  cursor: string | null = null,
  limit = 50,
): Promise<OperatorConversationTimelineResponse> {
  await delay();
  if (!Number.isInteger(limit) || limit < 1 || limit > 100) {
    throw new Error("Invalid timeline page size.");
  }

  let offset = 0;
  if (cursor !== null) {
    const match = /^mock-cursor:(0|[1-9][0-9]*)$/.exec(cursor);
    if (!match) throw new Error("Invalid mock timeline cursor.");
    offset = Number(match[1]);
  }

  const all = sortTimeline(
    (conversationId === "demo-conversation-1042" ? FIXTURE : [])
      .filter((event) => canReadAudit || event.source !== "AUDIT"),
  );
  const items = all.slice(offset, offset + limit);
  const nextOffset = offset + items.length;
  const nextCursor = nextOffset < all.length ? "mock-cursor:" + nextOffset : null;
  const current = derivePreviewTimelineProgress(all);

  return {
    conversation_id: conversationId,
    progress_status: current.status,
    progress_label: current.label,
    items: clone(items),
    limit,
    next_cursor: nextCursor,
    has_more: nextCursor !== null,
    request_id: "mock-timeline-002",
  };
}
