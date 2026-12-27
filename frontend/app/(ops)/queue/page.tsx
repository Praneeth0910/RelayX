"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AlertCircle, ArrowRight, ListFilter, RefreshCw, Search, X } from "lucide-react";
import { useOperatorSession } from "@/components/ops/operator-session-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { PageHeading } from "@/components/ui/page-heading";
import { Panel } from "@/components/ui/panel";
import { getQueueFixtures, type ConversationStatus } from "@/lib/fixtures/operator-conversation";
import {
  OperatorApiError,
  type OperatorConversationListItem,
} from "@/lib/ops/api-client";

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
  return status
    .toLowerCase()
    .split("_")
    .map((part) => (part ? part[0].toUpperCase() + part.slice(1) : ""))
    .join(" ");
}

function formatTimestamp(value: string | null): string {
  if (!value) return "Unavailable";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleString();
}

function formatError(error: unknown, fallback: string): string {
  if (error instanceof OperatorApiError) return error.message;
  if (error instanceof Error && error.message.trim()) return error.message;
  return fallback;
}

export default function QueuePage() {
  const router = useRouter();
  const { isConnected, client } = useOperatorSession();
  const [liveConversationId, setLiveConversationId] = useState("");
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState<ConversationStatus | "ALL">("ALL");
  const [owner, setOwner] = useState<"ALL" | "ASSIGNED" | "UNASSIGNED">("ALL");
  const [cursor, setCursor] = useState<string | null>(null);
  const [reloadNonce, setReloadNonce] = useState(0);
  const [liveState, setLiveState] = useState<LiveQueueState>({
    requestKey: "",
    items: [],
    nextCursor: null,
    hasMore: false,
    error: null,
  });

  const fixtureCases = useMemo(
    () => (isConnected ? [] : getQueueFixtures({ query, status, owner })),
    [isConnected, query, status, owner],
  );

  const trimmedQuery = query.trim();
  const requestKey = `${status}|${owner}|${trimmedQuery}|${cursor ?? ""}|${reloadNonce}`;

  useEffect(() => {
    if (!isConnected) return;
    let active = true;
    void client
      .listConversations({
        status: status === "ALL" ? undefined : status,
        owner,
        query: trimmedQuery || undefined,
        limit: LIVE_PAGE_LIMIT,
        cursor,
      })
      .then((res) => {
        if (!active) return;
        setLiveState((prev) => {
          const isPagination =
            cursor !== null && prev.requestKey.startsWith(`${status}|${owner}|${trimmedQuery}|`);
          return {
            requestKey,
            items: isPagination
              ? [
                  ...prev.items,
                  ...res.items.filter((row) => !prev.items.some((existing) => existing.id === row.id)),
                ]
              : res.items,
            nextCursor: res.next_cursor,
            hasMore: res.has_more,
            error: null,
          };
        });
      })
      .catch((error: unknown) => {
        if (!active) return;
        setLiveState({
          requestKey,
          items: [],
          nextCursor: null,
          hasMore: false,
          error: formatError(error, "Could not load conversations from /api/v1/ops/conversations."),
        });
      });
    return () => {
      active = false;
    };
  }, [isConnected, client, status, owner, trimmedQuery, cursor, reloadNonce, requestKey]);

  const liveLoading = isConnected && liveState.requestKey !== requestKey;
  const liveError = isConnected && liveState.requestKey === requestKey ? liveState.error : null;
  const liveItems =
    isConnected && !liveError && liveState.requestKey === requestKey ? liveState.items : [];
  const liveHasMore = isConnected && liveState.requestKey === requestKey && liveState.hasMore;
  const liveNextCursor = isConnected && liveState.requestKey === requestKey ? liveState.nextCursor : null;

  function resetFilters() {
    setQuery("");
    setStatus("ALL");
    setOwner("ALL");
    setCursor(null);
  }

  function handleStatusChange(next: ConversationStatus | "ALL") {
    setStatus(next);
    setCursor(null);
  }

  function handleOwnerChange(next: "ALL" | "ASSIGNED" | "UNASSIGNED") {
    setOwner(next);
    setCursor(null);
  }

  function handleQueryChange(next: string) {
    setQuery(next);
    setCursor(null);
  }

  return (
    <div className="page-stack">
      <PageHeading
        eyebrow="WORKSPACE / NDR QUEUE"
        title="The queue."
        description={
          isConnected
            ? "Live-mode requests use the tenant-scoped GET /api/v1/ops/conversations endpoint after the backend verifies the supplied bearer credential. API failures never fall back to preview fixtures."
            : "A scan-first workspace for synthetic delivery-exception cases. Filters and ownership controls are local preview interactions only."
        }
      />
      {isConnected ? (
        <Panel className="queue-filters">
          <div className="queue-filters__heading">
            <div><span className="eyebrow">LIVE CONVERSATION LOOKUP</span><h2>Open conversation by ID</h2></div>
            <Badge tone="success">Credential supplied</Badge>
          </div>
          <form
            className="queue-filter-grid"
            onSubmit={(event) => {
              event.preventDefault();
              const id = liveConversationId.trim();
              if (id) router.push(`/conversations/${encodeURIComponent(id)}`);
            }}
          >
            <label className="queue-search">
              <span>Conversation UUID</span>
              <span className="queue-search__control">
                <Search size={15} aria-hidden="true" />
                <input
                  value={liveConversationId}
                  onChange={(event) => setLiveConversationId(event.target.value)}
                  placeholder="Enter live conversation UUID"
                  aria-label="Live conversation UUID"
                />
              </span>
            </label>
            <div style={{ display: "flex", alignItems: "flex-end" }}>
              <Button type="submit" size="sm" disabled={!liveConversationId.trim()}>
                Open live case <ArrowRight size={14} aria-hidden="true" />
              </Button>
            </div>
          </form>
        </Panel>
      ) : (
        <div className="demo-disclosure" role="note">
          <ListFilter size={16} aria-hidden="true" />
          <span>DEMO / SYNTHETIC DATA — this queue is a typed local fixture, not a live operational feed.</span>
        </div>
      )}

      <Panel className="queue-filters">
        <div className="queue-filters__heading">
          <div><span className="eyebrow">FIND A CASE</span><h2>Filter queue</h2></div>
          <Button size="sm" variant="secondary" onClick={resetFilters}><X size={14} aria-hidden="true" /> Clear filters</Button>
        </div>
        <div className="queue-filter-grid">
          <label className="queue-search">
            <span>Search cases</span>
            <span className="queue-search__control">
              <Search size={15} aria-hidden="true" />
              <input value={query} onChange={(event) => handleQueryChange(event.target.value)} placeholder="Conversation ID, NDR reason, TMS status or payment mode" aria-label="Search cases" />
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

      {isConnected ? (
        <>
          <div className="queue-results-heading">
            <div><span className="eyebrow">LIVE TENANT CASES</span><h2>Cases matching filters</h2></div>
            <span role="status">
              {liveLoading
                ? "Loading live queue…"
                : liveError
                  ? "API error"
                  : `${liveItems.length} live case${liveItems.length === 1 ? "" : "s"}`}
            </span>
          </div>

          {liveError ? (
            <Panel className="queue-empty" role="alert" data-testid="queue-error">
              <div className="queue-empty__icon"><AlertCircle size={18} aria-hidden="true" /></div>
              <h2>Could not load the live queue.</h2>
              <p>{liveError} No synthetic fixtures were substituted.</p>
              <Button size="sm" variant="secondary" onClick={() => setReloadNonce((n) => n + 1)}>
                <RefreshCw size={14} aria-hidden="true" /> Retry
              </Button>
            </Panel>
          ) : liveLoading && liveItems.length === 0 ? (
            <Panel className="queue-empty" data-testid="queue-loading">
              <h2>Loading live conversations…</h2>
              <p>Querying GET /api/v1/ops/conversations for the active operator session.</p>
            </Panel>
          ) : liveItems.length === 0 ? (
            <Panel className="queue-empty" id="queue-empty" data-testid="queue-empty">
              <div className="queue-empty__icon"><ListFilter size={18} aria-hidden="true" /></div>
              <h2>No live conversations match these filters.</h2>
              <p>Clear one or more filters or retry to check for new tenant cases.</p>
              <Button size="sm" variant="secondary" onClick={resetFilters}>Clear filters</Button>
            </Panel>
          ) : (
            <div className="queue-case-list">
              {liveItems.map((item) => (
                <Panel className="queue-case" key={item.id}>
                  <div className="queue-case__main">
                    <div className="queue-case__identity">
                      <div><span className="eyebrow">LIVE CASE</span><h3>{item.id}</h3></div>
                      <Badge tone="success">Live</Badge>
                    </div>
                    <div className="queue-case__facts">
                      <div><span>TMS status</span><strong>{item.tms_status ?? "Unavailable"}</strong></div>
                      <div><span>NDR reason</span><strong>{statusLabel(item.ndr_reason_code)}</strong></div>
                      <div><span>Payment</span><strong>{item.payment_mode ?? "Unavailable"}</strong></div>
                      <div><span>Owner</span><strong>{item.human_owner ? statusLabel(item.human_owner.operator_ref) : "Unassigned"}</strong></div>
                    </div>
                  </div>
                  <div className="queue-case__side">
                    <Badge tone={item.status === "OPTED_OUT" ? "danger" : item.status === "HUMAN_ACTIVE" ? "info" : "neutral"}>{statusLabel(item.status)}</Badge>
                    <span className="queue-case__updated">Last activity · {formatTimestamp(item.last_message_at ?? item.started_at)}</span>
                    <Link className="queue-case__open" href={"/conversations/" + encodeURIComponent(item.id)} aria-label={"Open case " + item.id}>Open case <ArrowRight size={14} aria-hidden="true" /></Link>
                  </div>
                </Panel>
              ))}
              {liveHasMore && liveNextCursor ? (
                <div style={{ display: "flex", justifyContent: "center" }}>
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={liveLoading}
                    onClick={() => setCursor(liveNextCursor)}
                  >
                    {liveLoading ? "Loading more…" : "Load more cases"}
                  </Button>
                </div>
              ) : null}
            </div>
          )}
          <p className="muted-note">Queue data is loaded live from the tenant-scoped operator API. Errors never fall back to synthetic fixtures.</p>
        </>
      ) : (
        <>
          <div className="queue-results-heading">
            <div><span className="eyebrow">SYNTHETIC CASES</span><h2>Cases matching filters</h2></div>
            <span role="status">{fixtureCases.length} local fixture{fixtureCases.length === 1 ? "" : "s"}</span>
          </div>

          {fixtureCases.length === 0 ? (
            <Panel className="queue-empty" id="queue-empty" data-testid="queue-empty">
              <div className="queue-empty__icon"><ListFilter size={18} aria-hidden="true" /></div>
              <h2>No synthetic cases match these filters.</h2>
              <p>Clear one or more filters to see the available local fixture cases. No live queue was queried.</p>
              <Button size="sm" variant="secondary" onClick={resetFilters}>Clear filters</Button>
            </Panel>
          ) : (
            <div className="queue-case-list">
              {fixtureCases.map((item) => (
                <Panel className="queue-case" key={item.id}>
                  <div className="queue-case__main">
                    <div className="queue-case__identity">
                      <div><span className="eyebrow">SYNTHETIC CASE</span><h3>{item.displayId}</h3></div>
                      <Badge tone="warning">Preview</Badge>
                    </div>
                    <div className="queue-case__facts">
                      <div><span>Masked AWB</span><strong>{item.shipment.maskedAwb}</strong></div>
                      <div><span>NDR reason</span><strong>{item.ndr.reasonLabel}</strong></div>
                      <div><span>Payment</span><strong>{item.shipment.paymentMode}</strong></div>
                      <div><span>Owner</span><strong>{item.owner.state === "ACTIVE" ? item.owner.reference : statusLabel(item.owner.state)}</strong></div>
                    </div>
                  </div>
                  <div className="queue-case__side">
                    <Badge tone={item.status === "OPTED_OUT" ? "danger" : item.status === "HUMAN_ACTIVE" ? "info" : "neutral"}>{statusLabel(item.status)}</Badge>
                    <span className="queue-case__updated">Last activity · {item.lastActivityAt}</span>
                    <Link className="queue-case__open" href={"/conversations/" + item.id} aria-label={"Open case " + item.displayId}>Open case <ArrowRight size={14} aria-hidden="true" /></Link>
                  </div>
                </Panel>
              ))}
            </div>
          )}
          <p className="muted-note">Queue sorting and filters operate only on bundled synthetic fixtures. No customer, shipment or live operator data is accessed.</p>
        </>
      )}
    </div>
  );
}
