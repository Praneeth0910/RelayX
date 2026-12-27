"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { AlertCircle, ArrowRight, ListFilter, MessageCircle, RefreshCw, Search, X } from "lucide-react";
import { useOperatorSession } from "@/components/ops/operator-session-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { PageHeading } from "@/components/ui/page-heading";
import { Panel } from "@/components/ui/panel";
import { getQueueFixtures, type ConversationStatus } from "@/lib/fixtures/operator-conversation";
import { OperatorApiError, type OperatorConversationListItem } from "@/lib/ops/api-client";

const STATUS_OPTIONS: Array<{ value: ConversationStatus | "ALL"; label: string }> = [
  { value: "ALL", label: "All statuses" },
  { value: "HUMAN_ACTIVE", label: "Human active" },
  { value: "HUMAN_QUEUE", label: "Human queue" },
  { value: "AWAITING_CONFIRMATION", label: "Awaiting confirmation" },
  { value: "OPTED_OUT", label: "Opted out" },
];
const LIVE_PAGE_LIMIT = 25;

interface LiveQueueState {
  requestKey: string;
  items: OperatorConversationListItem[];
  nextCursor: string | null;
  hasMore: boolean;
  error: string | null;
}

function statusLabel(status: string): string {
  return status.toLowerCase().split("_").map((part) => part ? part[0].toUpperCase() + part.slice(1) : "").join(" ");
}
function statusTone(status: string): "danger" | "info" | "warning" | "neutral" {
  if (status === "OPTED_OUT") return "danger";
  if (status === "HUMAN_ACTIVE") return "info";
  if (status === "HUMAN_QUEUE" || status === "AWAITING_CONFIRMATION") return "warning";
  return "neutral";
}
function formatTimestamp(value: string | null): string {
  if (!value) return "Unavailable";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleString();
}
function formatError(error: unknown, fallback: string): string {
  if (error instanceof OperatorApiError) return error.message;
  if (error instanceof Error && error.message.trim()) return error.message;
  return fallback;
}

export default function QueuePage() {
  const { isLiveMode, verificationStatus, client } = useOperatorSession();
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState<ConversationStatus | "ALL">("ALL");
  const [owner, setOwner] = useState<"ALL" | "ASSIGNED" | "UNASSIGNED">("ALL");
  const [cursor, setCursor] = useState<string | null>(null);
  const [reloadNonce, setReloadNonce] = useState(0);
  const [liveState, setLiveState] = useState<LiveQueueState>({
    requestKey: "", items: [], nextCursor: null, hasMore: false, error: null,
  });
  const fixtureCases = useMemo(
    () => isLiveMode ? [] : getQueueFixtures({ query, status, owner }),
    [isLiveMode, query, status, owner],
  );
  const trimmedQuery = query.trim();
  const requestKey = `${status}|${owner}|${trimmedQuery}|${cursor ?? ""}|${reloadNonce}`;

  useEffect(() => {
    if (!isLiveMode) return;
    let active = true;
    void client.listConversations({
      status: status === "ALL" ? undefined : status,
      owner,
      query: trimmedQuery || undefined,
      limit: LIVE_PAGE_LIMIT,
      cursor,
    }).then((res) => {
      if (!active) return;
      setLiveState((prev) => {
        const isPagination = cursor !== null && prev.requestKey.startsWith(`${status}|${owner}|${trimmedQuery}|`);
        return {
          requestKey,
          items: isPagination ? [
            ...prev.items,
            ...res.items.filter((row) => !prev.items.some((existing) => existing.id === row.id)),
          ] : res.items,
          nextCursor: res.next_cursor,
          hasMore: res.has_more,
          error: null,
        };
      });
    }).catch((error: unknown) => {
      if (!active) return;
      setLiveState({
        requestKey, items: [], nextCursor: null, hasMore: false,
        error: formatError(error, "Could not load conversations from /api/v1/ops/conversations."),
      });
    });
    return () => { active = false; };
  }, [isLiveMode, client, status, owner, trimmedQuery, cursor, reloadNonce, requestKey]);

  const liveLoading = isLiveMode && liveState.requestKey !== requestKey;
  const liveError = isLiveMode && liveState.requestKey === requestKey ? liveState.error : null;
  const liveItems = isLiveMode && !liveError && liveState.requestKey === requestKey ? liveState.items : [];
  const liveHasMore = isLiveMode && liveState.requestKey === requestKey && liveState.hasMore;
  const liveNextCursor = isLiveMode && liveState.requestKey === requestKey ? liveState.nextCursor : null;

  function resetFilters() { setQuery(""); setStatus("ALL"); setOwner("ALL"); setCursor(null); }
  function handleStatusChange(next: ConversationStatus | "ALL") { setStatus(next); setCursor(null); }
  function handleOwnerChange(next: "ALL" | "ASSIGNED" | "UNASSIGNED") { setOwner(next); setCursor(null); }
  function handleQueryChange(next: string) { setQuery(next); setCursor(null); }

  return (
    <div className="page-stack client-directory-page">
      <PageHeading
        eyebrow="WORKSPACE / CLIENTS"
        title="Clients & conversations"
        description="A conversation-first client directory. Search and review the delivery conversations that need a clear next step."
      />

      {isLiveMode ? (
        <Panel className="queue-filters client-directory-toolbar">
          <div className="queue-filters__heading">
            <div><span className="eyebrow">TENANT-SCOPED DIRECTORY</span><h2>Find a conversation</h2></div>
            <Badge tone={verificationStatus === "VERIFIED" ? "success" : verificationStatus === "REJECTED" ? "danger" : "warning"}>
              {verificationStatus === "VERIFIED" ? "Backend verified" :
                verificationStatus === "REJECTED" ? "Credential rejected" :
                  verificationStatus === "PERMISSION_DENIED" ? "Permission denied" :
                    verificationStatus === "UNAVAILABLE" ? "API unavailable" : "Credential unverified"}
            </Badge>
          </div>
          <div className="queue-filter-grid">
            <label className="queue-search">
              <span>Search conversations</span>
              <span className="queue-search__control">
                <Search size={16} aria-hidden="true" />
                <input value={query} onChange={(event) => handleQueryChange(event.target.value)} placeholder="Conversation ID, NDR reason, TMS status or payment mode" aria-label="Search conversations" />
              </span>
            </label>
            <label>
              <span className="queue-filter-label">Conversation status</span>
              <select aria-label="Conversation status filter" value={status} onChange={(event) => handleStatusChange(event.target.value as ConversationStatus | "ALL")}>
                {STATUS_OPTIONS.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
              </select>
            </label>
            <label>
              <span className="queue-filter-label">Ownership</span>
              <select aria-label="Ownership filter" value={owner} onChange={(event) => handleOwnerChange(event.target.value as "ALL" | "ASSIGNED" | "UNASSIGNED")}>
                <option value="ALL">All ownership</option>
                <option value="ASSIGNED">Actively assigned</option>
                <option value="UNASSIGNED">Unassigned or released</option>
              </select>
            </label>
          </div>
          <p className="client-directory-hint">Search is limited to conversation ID, NDR reason, last-synced TMS status and payment mode. Customer names, phone numbers and AWB search are not exposed by this API.</p>
        </Panel>
      ) : (
        <>
          <div className="demo-disclosure" role="note">
            <ListFilter size={16} aria-hidden="true" />
            <span>DEMO / SYNTHETIC DATA — these are local fixtures, not real clients, conversations, shipments or a live operational feed.</span>
          </div>
          <Panel className="queue-filters client-directory-toolbar">
            <div className="queue-filters__heading">
              <div><span className="eyebrow">LOCAL PREVIEW</span><h2>Filter example conversations</h2></div>
              <Button size="sm" variant="secondary" onClick={resetFilters}><X size={14} aria-hidden="true" /> Clear filters</Button>
            </div>
            <div className="queue-filter-grid">
              <label className="queue-search">
                <span>Search examples</span>
                <span className="queue-search__control">
                  <Search size={16} aria-hidden="true" />
                  <input value={query} onChange={(event) => handleQueryChange(event.target.value)} placeholder="Conversation ID, NDR reason or payment mode" aria-label="Search examples" />
                </span>
              </label>
              <label>
                <span className="queue-filter-label">Conversation status</span>
                <select aria-label="Conversation status filter" value={status} onChange={(event) => handleStatusChange(event.target.value as ConversationStatus | "ALL")}>
                  {STATUS_OPTIONS.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
                </select>
              </label>
              <label>
                <span className="queue-filter-label">Ownership</span>
                <select aria-label="Ownership filter" value={owner} onChange={(event) => handleOwnerChange(event.target.value as "ALL" | "ASSIGNED" | "UNASSIGNED")}>
                  <option value="ALL">All ownership</option>
                  <option value="ASSIGNED">Actively assigned</option>
                  <option value="UNASSIGNED">Unassigned or released</option>
                </select>
              </label>
            </div>
          </Panel>
        </>
      )}

      <div className="client-list-heading">
        <div><span className="eyebrow">{isLiveMode ? "LIVE CLIENT CONVERSATIONS" : "SAMPLE CLIENT CONVERSATIONS"}</span><h2>Conversation directory</h2></div>
        <span role="status" className="client-list-count">
          {isLiveMode ? liveLoading ? "Loading…" : liveError ? "Unavailable" : `${liveItems.length} conversation${liveItems.length === 1 ? "" : "s"}` : `${fixtureCases.length} local examples`}
        </span>
      </div>

      {isLiveMode ? (
        liveError ? (
          <Panel className="queue-empty" role="alert" data-testid="queue-error">
            <div className="queue-empty__icon"><AlertCircle size={18} aria-hidden="true" /></div>
            <h2>Could not load client conversations.</h2>
            <p>{liveError} No synthetic fixtures were substituted.</p>
            <Button size="sm" variant="secondary" onClick={() => setReloadNonce((n) => n + 1)}>
              <RefreshCw size={14} aria-hidden="true" /> Retry
            </Button>
          </Panel>
        ) : liveLoading && liveItems.length === 0 ? (
          <Panel className="queue-empty" data-testid="queue-loading">
            <h2>Loading conversations…</h2>
            <p>Querying the tenant-scoped operator API. No preview data is being substituted.</p>
          </Panel>
        ) : liveItems.length === 0 ? (
          <Panel className="queue-empty" id="queue-empty" data-testid="queue-empty">
            <div className="queue-empty__icon"><ListFilter size={18} aria-hidden="true" /></div>
            <h2>No conversations match these filters.</h2>
            <p>Clear one or more filters or retry to check for new tenant-scoped conversations.</p>
            <Button size="sm" variant="secondary" onClick={resetFilters}>Clear filters</Button>
          </Panel>
        ) : (
          <div className="client-list" data-testid="client-list">
            {liveItems.map((item) => (
              <Link className="client-row" key={item.id} href={"/conversations/" + encodeURIComponent(item.id)}>
                <span className="client-row__avatar"><MessageCircle size={19} aria-hidden="true" /></span>
                <span className="client-row__identity">
                  <span className="client-row__eyebrow">CLIENT CONVERSATION</span>
                  <strong>{item.id}</strong>
                  <span className="client-row__sub">Last activity · {formatTimestamp(item.last_message_at ?? item.started_at)}</span>
                </span>
                <span className="client-row__facts">
                  <span><small>Delivery exception</small><strong>{statusLabel(item.ndr_reason_code)}</strong></span>
                  <span><small>Shipment status</small><strong>{item.tms_status ?? "Not yet known"}</strong></span>
                  <span><small>Payment</small><strong>{item.payment_mode ?? "Not yet known"}</strong></span>
                  <span><small>Assigned to</small><strong>{item.human_owner ? statusLabel(item.human_owner.operator_ref) : "Unassigned"}</strong></span>
                </span>
                <span className="client-row__action">
                  <Badge tone={statusTone(item.status)}>{statusLabel(item.status)}</Badge>
                  <span>Open conversation <ArrowRight size={14} aria-hidden="true" /></span>
                </span>
              </Link>
            ))}
            {liveHasMore && liveNextCursor ? (
              <div className="client-list__more">
                <Button size="sm" variant="secondary" disabled={liveLoading} onClick={() => setCursor(liveNextCursor)}>
                  {liveLoading ? "Loading more…" : "Load more conversations"}
                </Button>
              </div>
            ) : null}
          </div>
        )
      ) : fixtureCases.length === 0 ? (
        <Panel className="queue-empty" id="queue-empty" data-testid="queue-empty">
          <div className="queue-empty__icon"><ListFilter size={18} aria-hidden="true" /></div>
          <h2>No example conversations match these filters.</h2>
          <p>Clear one or more filters to see the available local examples. No live client directory was queried.</p>
          <Button size="sm" variant="secondary" onClick={resetFilters}>Clear filters</Button>
        </Panel>
      ) : (
        <div className="client-list" data-testid="client-list">
          {fixtureCases.map((item) => (
            <Link className="client-row" key={item.id} href={"/conversations/" + item.id}>
              <span className="client-row__avatar"><MessageCircle size={19} aria-hidden="true" /></span>
              <span className="client-row__identity">
                <span className="client-row__eyebrow">SAMPLE CLIENT CONVERSATION</span>
                <strong>{item.displayId}</strong>
                <span className="client-row__sub">Last activity · {item.lastActivityAt}</span>
              </span>
              <span className="client-row__facts">
                <span><small>Shipment reference</small><strong>{item.shipment.maskedAwb}</strong></span>
                <span><small>Delivery exception</small><strong>{item.ndr.reasonLabel}</strong></span>
                <span><small>Payment</small><strong>{item.shipment.paymentMode}</strong></span>
                <span><small>Assigned to</small><strong>{item.owner.state === "ACTIVE" ? item.owner.reference : statusLabel(item.owner.state)}</strong></span>
              </span>
              <span className="client-row__action">
                <Badge tone={statusTone(item.status)}>{statusLabel(item.status)}</Badge>
                <span>Open example <ArrowRight size={14} aria-hidden="true" /></span>
              </span>
            </Link>
          ))}
        </div>
      )}

      {isLiveMode
        ? <p className="muted-note">Live data is loaded from the tenant-scoped operator API. Queue errors never fall back to synthetic fixtures.</p>
        : <p className="muted-note">This list contains only bundled synthetic fixtures. It is not a live client or shipment feed.</p>}
    </div>
  );
}
