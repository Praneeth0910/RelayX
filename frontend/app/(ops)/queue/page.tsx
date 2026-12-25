"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { ArrowRight, ListFilter, Search, X } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { PageHeading } from "@/components/ui/page-heading";
import { Panel } from "@/components/ui/panel";
import { getQueueFixtures, type ConversationStatus } from "@/lib/fixtures/operator-conversation";

const STATUS_OPTIONS: Array<{ value: ConversationStatus | "ALL"; label: string }> = [
  { value: "ALL", label: "All statuses" },
  { value: "HUMAN_ACTIVE", label: "Human active" },
  { value: "HUMAN_QUEUE", label: "Human queue" },
  { value: "AWAITING_CONFIRMATION", label: "Awaiting confirmation" },
  { value: "OPTED_OUT", label: "Opted out" },
];

function statusLabel(status: string): string {
  return status.toLowerCase().split("_").map((part) => part[0].toUpperCase() + part.slice(1)).join(" ");
}

export default function QueuePage() {
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState<ConversationStatus | "ALL">("ALL");
  const [owner, setOwner] = useState<"ALL" | "ASSIGNED" | "UNASSIGNED">("ALL");
  const cases = useMemo(() => getQueueFixtures({ query, status, owner }), [query, status, owner]);

  function resetFilters() {
    setQuery("");
    setStatus("ALL");
    setOwner("ALL");
  }

  return (
    <div className="page-stack">
      <PageHeading
        eyebrow="WORKSPACE / NDR QUEUE"
        title="The queue."
        description="A scan-first workspace for synthetic delivery-exception cases. Filters and ownership controls are local preview interactions only."
      />
      <div className="demo-disclosure" role="note">
        <ListFilter size={16} aria-hidden="true" />
        <span>DEMO / SYNTHETIC DATA — this queue is a typed local fixture, not a live operational feed.</span>
      </div>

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
              <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Case ID, masked AWB or NDR reason" aria-label="Search cases" />
            </span>
          </label>
          <label>
            <span className="queue-filter-label">Conversation status</span>
            <select aria-label="Conversation status filter" value={status} onChange={(event) => setStatus(event.target.value as ConversationStatus | "ALL")}>
              {STATUS_OPTIONS.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
            </select>
          </label>
          <label>
            <span className="queue-filter-label">Ownership</span>
            <select aria-label="Ownership filter" value={owner} onChange={(event) => setOwner(event.target.value as "ALL" | "ASSIGNED" | "UNASSIGNED")}>
              <option value="ALL">All ownership</option>
              <option value="ASSIGNED">Actively assigned</option>
              <option value="UNASSIGNED">Unassigned or released</option>
            </select>
          </label>
        </div>
      </Panel>

      <div className="queue-results-heading">
        <div><span className="eyebrow">SYNTHETIC CASES</span><h2>Cases matching filters</h2></div>
        <span role="status">{cases.length} local fixture{cases.length === 1 ? "" : "s"}</span>
      </div>

      {cases.length === 0 ? (
        <Panel className="queue-empty" id="queue-empty" data-testid="queue-empty">
          <div className="queue-empty__icon"><ListFilter size={18} aria-hidden="true" /></div>
          <h2>No synthetic cases match these filters.</h2>
          <p>Clear one or more filters to see the available local fixture cases. No live queue was queried.</p>
          <Button size="sm" variant="secondary" onClick={resetFilters}>Clear filters</Button>
        </Panel>
      ) : (
        <div className="queue-case-list">
          {cases.map((item) => (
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
    </div>
  );
}
