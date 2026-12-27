"use client";

import { useState } from "react";
import { LiveConversationWorkspace } from "@/components/ops/live-conversation-workspace";
import { useOperatorSession } from "@/components/ops/operator-session-provider";
import { CaseTimeline } from "@/components/timeline/case-timeline";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  ArrowLeft,
  CalendarClock,
  CheckCircle2,
  Clock3,
  FileText,
  MessageCircle,
  Package,
  ShieldAlert,
  Truck,
  UserRound,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { ErrorState, LoadingState } from "@/components/ui/status-state";
import { Panel } from "@/components/ui/panel";
import {
  getConversationFixture,
  getTranscriptPage,
  type ActionStatus,
  type ConversationStatus,
  type DemoAction,
  type DemoMessage,
} from "@/lib/fixtures/operator-conversation";

const DEMO_LABEL = "DEMO / SYNTHETIC DATA — NOT CONNECTED TO LIVE RELAYX";

function conversationStatusLabel(status: ConversationStatus): string {
  const labels: Record<ConversationStatus, string> = {
    NDR_RECEIVED: "NDR received",
    CONTACT_PENDING: "Contact pending",
    ACTIVE: "Active",
    REMINDER_SENT: "Reminder sent",
    NEEDS_CLARIFICATION: "Needs clarification",
    AWAITING_CONFIRMATION: "Awaiting confirmation",
    ACTION_PENDING: "Action pending",
    HUMAN_QUEUE: "Human queue",
    HUMAN_ACTIVE: "Human active",
    RESOLVED: "Resolved",
    CLOSED_REFUSED: "Closed · refused",
    OPTED_OUT: "Opted out",
  };
  return labels[status];
}

function actionStatusLabel(status: ActionStatus): string {
  const labels: Record<ActionStatus, string> = {
    PENDING: "Pending",
    DISPATCHING: "Dispatching",
    RETRY_SCHEDULED: "Retry scheduled",
    UNKNOWN_OUTCOME: "Unknown outcome",
    RECONCILING: "Reconciling",
    ACCEPTED: "Accepted by TMS",
    REJECTED: "Rejected",
    HUMAN_REVIEW: "Human review",
    CANCELLED: "Cancelled",
  };
  return labels[status];
}

function actionStatusTone(status: ActionStatus): "neutral" | "success" | "warning" | "danger" | "info" {
  if (status === "ACCEPTED") return "success";
  if (status === "REJECTED" || status === "UNKNOWN_OUTCOME") return "danger";
  if (status === "DISPATCHING" || status === "RECONCILING") return "info";
  if (status === "PENDING" || status === "RETRY_SCHEDULED" || status === "HUMAN_REVIEW") return "warning";
  return "neutral";
}

function actionTypeLabel(action: DemoAction): string {
  if (action.type === "REATTEMPT") return "Delivery reattempt";
  if (action.type === "ADDRESS_CORRECTION") return "Address correction";
  return "Prepaid conversion";
}

function MessageItem({ message }: Readonly<{ message: DemoMessage }>) {
  const directionLabel =
    message.direction === "INBOUND"
      ? "Inbound message"
      : message.direction === "OUTBOUND"
        ? "Outbound message"
        : "System event";
  const directionClass =
    message.direction === "OUTBOUND"
      ? "transcript-message transcript-message--outbound"
      : message.direction === "SYSTEM"
        ? "transcript-message transcript-message--system"
        : "transcript-message";

  return (
    <li className={directionClass} data-testid="transcript-message">
      <div className="transcript-message__meta">
        <span>{message.senderLabel}</span>
        <span>{message.sentAt}</span>
      </div>
      <article className="transcript-bubble" aria-label={directionLabel}>
        <p>{message.text}</p>
        <span className="transcript-bubble__channel">
          {message.channel === "SYSTEM" ? "System event" : message.channel}
        </span>
      </article>
    </li>
  );
}

function ActionItem({ action }: Readonly<{ action: DemoAction }>) {
  return (
    <article className="action-item" data-testid="action-item">
      <div className="action-item__header">
        <div>
          <span className="eyebrow">ACTION LIFECYCLE</span>
          <h3>{actionTypeLabel(action)}</h3>
        </div>
        <Badge tone={actionStatusTone(action.status)}>{actionStatusLabel(action.status)}</Badge>
      </div>
      <p>{action.description}</p>
      <span className="action-item__time">
        <Clock3 size={13} aria-hidden="true" />
        Requested {action.requestedAt}
      </span>
    </article>
  );
}

function DemoDisclosure() {
  return (
    <div className="demo-disclosure" role="note" aria-label="Synthetic demo disclosure">
      <ShieldAlert size={16} aria-hidden="true" />
      <span>{DEMO_LABEL}</span>
    </div>
  );
}

function ConversationWorkspace({ conversationId }: Readonly<{ conversationId: string }>) {
  const conversation = getConversationFixture(conversationId);
  const firstPage = getTranscriptPage(conversationId, null, 3);
  const [messages, setMessages] = useState<DemoMessage[]>(
    firstPage.kind === "page" ? firstPage.items : [],
  );
  const [nextCursor, setNextCursor] = useState<string | null>(
    firstPage.kind === "page" ? firstPage.nextCursor : null,
  );
  const [isLoadingMore, setIsLoadingMore] = useState(false);
  const [transcriptError, setTranscriptError] = useState<string | null>(
    firstPage.kind === "error" ? firstPage.message : null,
  );
  const [ownerState, setOwnerState] = useState<"ACTIVE" | "UNASSIGNED" | "RELEASED">(
    conversation?.owner.state ?? "UNASSIGNED",
  );
  const [ownerReference, setOwnerReference] = useState(conversation?.owner.reference ?? "UNASSIGNED");
  const [ownershipAction, setOwnershipAction] = useState<"TAKEOVER" | "RELEASE" | null>(null);
  const [ownershipNotice, setOwnershipNotice] = useState<string | null>(null);
  const [proposalState, setProposalState] = useState(conversation?.proposal?.state ?? null);
  const [proposalNotice, setProposalNotice] = useState<string | null>(null);

  async function loadMoreMessages() {
    if (!nextCursor || isLoadingMore) return;

    setIsLoadingMore(true);
    setTranscriptError(null);

    // This delay is local UI simulation only; no network request is made.
    await new Promise<void>((resolve) => window.setTimeout(resolve, 160));
    const result = getTranscriptPage(conversationId, nextCursor, 3);

    if (result.kind === "page") {
      setMessages((current) => [...current, ...result.items]);
      setNextCursor(result.nextCursor);
    } else if (result.kind === "error") {
      setTranscriptError(result.message);
    }

    setIsLoadingMore(false);
  }

  function confirmProposalPreview() {
    if (!conversation?.proposal || proposalState !== "PENDING_CONFIRMATION") return;
    setProposalState("CONFIRMED_PREVIEW");
    setProposalNotice("Preview only: the synthetic proposal was confirmed in this browser. No Action was created or dispatched and no TMS request was sent.");
  }

  function confirmOwnershipPreview() {
    if (ownershipAction === "TAKEOVER") {
      setOwnerState("ACTIVE");
      setOwnerReference("OPS-••99");
      setOwnershipNotice("Preview only: this case is now shown as assigned to a synthetic operator. No server ownership change occurred.");
    } else if (ownershipAction === "RELEASE") {
      setOwnerState("RELEASED");
      setOwnerReference("UNASSIGNED");
      setOwnershipNotice("Preview only: this case is now shown as released. No server ownership change occurred.");
    }
    setOwnershipAction(null);
  }

  if (!conversation) {
    return (
      <div className="conversation-workspace">
        <DemoDisclosure />
        <div className="case-heading">
          <div>
            <Link className="case-back-link" href="/queue">
              <ArrowLeft size={15} aria-hidden="true" />
              Back to NDR queue
            </Link>
            <span className="eyebrow">OPERATIONS / CASE DETAIL</span>
            <h1>Conversation workspace</h1>
          </div>
        </div>
        <Panel className="case-state-panel">
          <ErrorState
            title="Demo case not found"
            description="This route does not match a local synthetic fixture. No customer, shipment or live RelayX record was looked up."
          />
        </Panel>
      </div>
    );
  }

  const transcriptIsEmpty = firstPage.kind === "empty";

  return (
    <div className="conversation-workspace">
      <DemoDisclosure />

      <header className="case-heading">
        <div className="case-heading__copy">
          <Link className="case-back-link" href="/queue">
            <ArrowLeft size={15} aria-hidden="true" />
            Back to NDR queue
          </Link>
          <span className="eyebrow">OPERATIONS / CASE DETAIL</span>
          <h1>Conversation workspace</h1>
          <p>One synthetic case, with conversation state and action lifecycle shown separately.</p>
        </div>
        <div className="case-heading__meta">
          <Badge tone="info" dot>Preview workspace</Badge>
          <span className="case-updated">Sample activity · {conversation.lastActivityAt}</span>
        </div>
      </header>

      <Panel className="case-overview">
        <div className="case-overview__top">
          <div>
            <span className="eyebrow">SYNTHETIC RECOVERY CASE</span>
            <h2>{conversation.displayId}</h2>
            <p>Created {conversation.startedAt}</p>
          </div>
          <div className="case-facts">
            <div className="case-fact">
              <span><Package size={14} aria-hidden="true" /> Shipment</span>
              <strong>{conversation.shipment.maskedAwb}</strong>
            </div>
            <div className="case-fact">
              <span><Truck size={14} aria-hidden="true" /> Payment</span>
              <strong>{conversation.shipment.paymentMode}</strong>
            </div>
            <div className="case-fact">
              <span><CalendarClock size={14} aria-hidden="true" /> Last activity</span>
              <strong>{conversation.lastActivityAt}</strong>
            </div>
          </div>
        </div>

        <div className="case-status-grid">
          <div className="case-status-card" data-testid="conversation-status">
            <span>Conversation status</span>
            <Badge tone="info" dot>{conversationStatusLabel(conversation.status)}</Badge>
            <small>Case workflow state</small>
          </div>
          <div className="case-status-card">
            <span>Shipment snapshot</span>
            <strong>{conversation.shipment.tmsSnapshot}</strong>
            <small>Last recorded sample · {conversation.shipment.tmsSnapshotAt}</small>
          </div>
          <div className="case-status-card">
            <span>NDR reason</span>
            <strong>{conversation.ndr.reasonLabel}</strong>
            <small>{conversation.ndr.reasonCode}</small>
          </div>
        </div>
      </Panel>

      <div className="conversation-layout">
        <div className="conversation-main-column">
          <Panel className="case-panel transcript-panel">
            <div className="case-panel__heading">
              <div className="case-panel__title">
                <span className="case-panel__icon"><MessageCircle size={17} aria-hidden="true" /></span>
                <div>
                  <span className="eyebrow">CUSTOMER COMMUNICATION</span>
                  <h2>Message transcript</h2>
                </div>
              </div>
              <Badge tone="neutral">Synthetic fixture</Badge>
            </div>
            <p className="panel-description">
              Redacted sample messages only. No provider delivery or read receipt is implied.
            </p>

            {transcriptIsEmpty ? (
              <EmptyState
                icon={<MessageCircle size={19} aria-hidden="true" />}
                eyebrow="NO SAMPLE MESSAGES"
                title="This demo transcript is empty."
                description="The fixture contains no messages. No live conversation was queried."
              />
            ) : (
              <>
                <ol className="transcript-list" aria-label="Synthetic conversation transcript">
                  {messages.map((message) => (
                    <MessageItem key={message.id} message={message} />
                  ))}
                </ol>
                <div className="transcript-pagination">
                  <p role="status" aria-live="polite">
                    Showing {messages.length} of {firstPage.kind === "page" ? firstPage.total : 0} synthetic messages
                  </p>
                  {transcriptError ? (
                    <div className="transcript-pagination__error">
                      <ErrorState title="Could not load the next sample page" description={transcriptError} />
                      {nextCursor ? (
                        <Button size="sm" variant="secondary" onClick={loadMoreMessages} disabled={isLoadingMore}>
                          Try again
                        </Button>
                      ) : null}
                    </div>
                  ) : nextCursor ? (
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={loadMoreMessages}
                      disabled={isLoadingMore}
                      aria-label="Load more transcript messages"
                    >
                      {isLoadingMore ? "Loading sample messages…" : "Load more messages"}
                    </Button>
                  ) : (
                    <span className="transcript-pagination__complete">
                      <CheckCircle2 size={14} aria-hidden="true" />
                      End of sample transcript
                    </span>
                  )}
                  {isLoadingMore ? (
                    <LoadingState title="Loading next sample page" description="Reading from the local fixture only." />
                  ) : null}
                </div>
              </>
            )}
          </Panel>

          <Panel className="case-panel outcome-panel">
            <div className="case-panel__heading">
              <div className="case-panel__title">
                <span className="case-panel__icon"><FileText size={17} aria-hidden="true" /></span>
                <div>
                  <span className="eyebrow">STRUCTURED RESULT</span>
                  <h2>Latest conversation outcome</h2>
                </div>
              </div>
              <Badge tone="neutral">Demo only</Badge>
            </div>
            <h3 className="outcome-title">{conversation.latestOutcome.title}</h3>
            <p className="panel-description">{conversation.latestOutcome.summary}</p>
            {conversation.latestOutcome.fields.length > 0 ? (
              <dl className="outcome-fields">
                {conversation.latestOutcome.fields.map((field) => (
                  <div key={field.label}>
                    <dt>{field.label}</dt>
                    <dd>{field.value}</dd>
                  </div>
                ))}
              </dl>
            ) : (
              <p className="muted-note">No structured outcome is present in this fixture.</p>
            )}
          </Panel>

          {conversation.proposal ? (
            <Panel className="case-panel proposal-panel" data-testid="proposal-preview">
              <div className="case-panel__heading">
                <div className="case-panel__title">
                  <span className="case-panel__icon"><CalendarClock size={17} aria-hidden="true" /></span>
                  <div><span className="eyebrow">CUSTOMER PROPOSAL</span><h2>Confirm delivery option</h2></div>
                </div>
                <Badge tone={proposalState === "CONFIRMED_PREVIEW" ? "success" : "warning"}>
                  {proposalState === "CONFIRMED_PREVIEW" ? "Confirmed · preview" : "Awaiting confirmation"}
                </Badge>
              </div>
              <p className="panel-description">{conversation.proposal.summary}</p>
              <dl className="proposal-fields">
                <div><dt>Proposal reference</dt><dd>{conversation.proposal.id}</dd></div>
                <div><dt>Action</dt><dd>{actionTypeLabel({ id: conversation.proposal.id, type: conversation.proposal.actionType, status: "PENDING", requestedAt: conversation.startedAt, description: "" })}</dd></div>
                <div><dt>Proposed date</dt><dd>{conversation.proposal.proposedDate}</dd></div>
                <div><dt>Preferred slot</dt><dd>{conversation.proposal.proposedSlot}</dd></div>
              </dl>
              {proposalNotice ? <p className="proposal-preview-notice" role="status">{proposalNotice}</p> : null}
              {proposalState === "PENDING_CONFIRMATION" ? (
                <Button size="sm" onClick={confirmProposalPreview}>Confirm reattempt in preview</Button>
              ) : (
                <p className="muted-note">This synthetic proposal is already confirmed in the local preview. No shipment action was scheduled.</p>
              )}
              <p className="muted-note">A proposal confirmation is not TMS acceptance. “Scheduled” is not shown without authoritative TMS evidence.</p>
            </Panel>
          ) : null}
        </div>

        <aside className="conversation-side-column" aria-label="Case context and action lifecycle">
          <Panel className="case-panel context-panel">
            <div className="case-panel__heading">
              <div className="case-panel__title">
                <span className="case-panel__icon"><Truck size={17} aria-hidden="true" /></span>
                <div>
                  <span className="eyebrow">DELIVERY EXCEPTION</span>
                  <h2>Shipment context</h2>
                </div>
              </div>
            </div>
            <dl className="context-list">
              <div><dt>Masked AWB</dt><dd>{conversation.shipment.maskedAwb}</dd></div>
              <div><dt>NDR reason</dt><dd>{conversation.ndr.reasonLabel}</dd></div>
              <div><dt>Attempted</dt><dd>{conversation.ndr.attemptedAt}</dd></div>
              <div><dt>Courier remark</dt><dd>{conversation.ndr.courierRemark}</dd></div>
              <div><dt>TMS snapshot</dt><dd>{conversation.shipment.tmsSnapshot}</dd></div>
            </dl>
          </Panel>

          <Panel className="case-panel action-panel">
            <div className="case-panel__heading">
              <div className="case-panel__title">
                <span className="case-panel__icon"><Clock3 size={17} aria-hidden="true" /></span>
                <div>
                  <span className="eyebrow">SEPARATE LIFECYCLE</span>
                  <h2>Actions</h2>
                </div>
              </div>
            </div>
            <p className="panel-description">
              Action status is distinct from Conversation status. Accepted requests do not mean the shipment was delivered.
            </p>
            {conversation.actions.length > 0 ? (
              <div className="action-list" aria-label="Action status list">
                {conversation.actions.map((action) => (
                  <ActionItem key={action.id} action={action} />
                ))}
              </div>
            ) : (
              <EmptyState
                icon={<Clock3 size={18} aria-hidden="true" />}
                eyebrow="NO SAMPLE ACTIONS"
                title="No action fixtures"
                description="No action has been created or submitted from this view."
              />
            )}
          </Panel>

          <Panel className="case-panel owner-panel">
            <div className="case-panel__heading">
              <div className="case-panel__title">
                <span className="case-panel__icon"><UserRound size={17} aria-hidden="true" /></span>
                <div>
                  <span className="eyebrow">HUMAN INTERVENTION</span>
                  <h2>Ownership</h2>
                </div>
              </div>
              <Badge tone={ownerState === "ACTIVE" ? "info" : "neutral"}>
                {ownerState === "ACTIVE" ? "Active" : ownerState === "RELEASED" ? "Released" : "Unassigned"}
              </Badge>
            </div>
            <div className="owner-reference">
              <span className="owner-reference__avatar" aria-hidden="true"><UserRound size={17} /></span>
              <div><strong>{ownerReference}</strong><span>Opaque synthetic operator reference</span></div>
            </div>
            <p className="panel-description">{conversation.owner.reason}</p>
            <span className="action-item__time">
              <Clock3 size={13} aria-hidden="true" />
              {ownerState === "ACTIVE" ? "Assigned " : ownerState === "RELEASED" ? "Released in fixture · " : "No active assignment · "}
              {conversation.owner.assignedAt}
            </span>
            <div className="ownership-preview-controls" data-testid="ownership-preview-controls">
              {ownershipNotice ? <p className="ownership-preview-notice" role="status">{ownershipNotice}</p> : null}
              {ownershipAction ? (
                <div className="ownership-preview-confirm" role="group" aria-label="Confirm preview ownership action">
                  <p>{ownershipAction === "TAKEOVER" ? "Preview this case as assigned to a synthetic operator?" : "Preview this case as released from operator ownership?"}</p>
                  <div>
                    <Button size="sm" onClick={confirmOwnershipPreview}>Confirm preview</Button>
                    <Button size="sm" variant="secondary" onClick={() => setOwnershipAction(null)}>Cancel</Button>
                  </div>
                </div>
              ) : (
                <div className="ownership-preview-buttons">
                  {ownerState === "ACTIVE" ? (
                    <Button size="sm" variant="secondary" onClick={() => { setOwnershipNotice(null); setOwnershipAction("RELEASE"); }}>
                      Release in preview
                    </Button>
                  ) : (
                    <Button size="sm" onClick={() => { setOwnershipNotice(null); setOwnershipAction("TAKEOVER"); }}>
                      Take over in preview
                    </Button>
                  )}
                </div>
              )}
              <p className="muted-note">Local preview controls only. They do not call the API or change server-side ownership.</p>
            </div>
          </Panel>
        </aside>
      </div>
      <CaseTimeline conversationId={conversationId} />
    </div>
  );
}

export default function ConversationPage() {
  const params = useParams<{ id: string }>();
  const { isConnected } = useOperatorSession();
  const conversationId = typeof params.id === "string" ? params.id : "";
  return isConnected ? (
    <LiveConversationWorkspace key={`live-${conversationId}`} conversationId={conversationId} />
  ) : (
    <ConversationWorkspace key={conversationId} conversationId={conversationId} />
  );
}
