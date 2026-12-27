"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { ArrowLeft, Clock3, MessageCircle, Package, UserRound } from "lucide-react";
import { useOperatorSession } from "@/components/ops/operator-session-provider";
import { CaseTimeline } from "@/components/timeline/case-timeline";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Panel } from "@/components/ui/panel";
import { ErrorState, LoadingState } from "@/components/ui/status-state";
import {
  OperatorApiError,
  type OperatorConversationDetailResponse,
} from "@/lib/ops/api-client";
import {
  OperatorOwnershipMutationCoordinator,
  runReconciledOwnershipMutation,
} from "@/lib/ops/ownership-mutation-coordinator";

function formatLabel(value: string): string {
  return value.toLowerCase().split("_").map((part) => part[0]?.toUpperCase() + part.slice(1)).join(" ");
}

export function LiveConversationWorkspace({ conversationId }: Readonly<{ conversationId: string }>) {
  const { client, hasCredential, verificationStatus } = useOperatorSession();
  const ownershipMutations = useMemo(() => new OperatorOwnershipMutationCoordinator(), []);
  const [viewState, setViewState] = useState<{
    key: string;
    detail: OperatorConversationDetailResponse | null;
    loading: boolean;
    error: string | null;
  }>({ key: "", detail: null, loading: true, error: null });
  const [mutating, setMutating] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const requestKey = `${conversationId}`;

  const loadDetail = useCallback(async () => {
    setViewState({ key: requestKey, detail: null, loading: true, error: null });
    try {
      const response = await client.getConversationDetail(conversationId);
      setViewState({ key: requestKey, detail: response, loading: false, error: null });
    } catch (cause) {
      setViewState({
        key: requestKey,
        detail: null,
        loading: false,
        error:
          cause instanceof OperatorApiError
            ? `${cause.message} (${cause.code})`
            : "Could not load conversation detail from the API.",
      });
    }
  }, [client, conversationId, requestKey]);

  useEffect(() => {
    let active = true;
    void client
      .getConversationDetail(conversationId)
      .then((response) => {
        if (active) {
          setViewState({ key: requestKey, detail: response, loading: false, error: null });
        }
      })
      .catch((cause: unknown) => {
        if (active) {
          setViewState({
            key: requestKey,
            detail: null,
            loading: false,
            error:
              cause instanceof OperatorApiError
                ? `${cause.message} (${cause.code})`
                : "Could not load conversation detail from the API.",
          });
        }
      });
    return () => {
      active = false;
    };
  }, [client, conversationId, requestKey]);

  const currentView = viewState.key === requestKey ? viewState : null;
  const detail = currentView?.detail ?? null;
  const loading = currentView?.loading ?? true;
  const error = currentView?.error ?? null;

  const loadTimeline = useCallback(
    async (id: string, cursor: string | null, limit: number) => {
      return client.getTimeline(id, { limit, cursor });
    },
    [client],
  );

  async function runOwnership(action: "TAKEOVER" | "RELEASE") {
    if (!detail || mutating) return;
    setMutating(true);
    setNotice(null);
    const reason = action === "TAKEOVER" ? "COMPLEX_CASE" : "OPERATOR_RELEASED";
    try {
      const result = await runReconciledOwnershipMutation({
        conversationId: detail.conversation.id,
        action,
        reason,
        coordinator: ownershipMutations,
        readDetail: () => client.getConversationDetail(detail.conversation.id),
        execute: (idempotencyKey) =>
          action === "TAKEOVER"
            ? client.takeover(detail.conversation.id, "COMPLEX_CASE", idempotencyKey)
            : client.release(detail.conversation.id, "OPERATOR_RELEASED", idempotencyKey),
      });
      setViewState({
        key: requestKey,
        detail: result.detail,
        loading: false,
        error: null,
      });
      if (result.outcome === "CONFIRMED" || result.outcome === "ALREADY_APPLIED") {
        setNotice(action === "TAKEOVER"
          ? "Takeover confirmed by the latest operator API readback."
          : "Release confirmed by the latest operator API readback.");
      } else {
        setNotice("The ownership request returned, but the latest API readback does not yet confirm the requested state. Refresh and review before retrying.");
      }
    } catch (cause) {
      setViewState((prev) => ({
        ...prev,
        key: requestKey,
        error: cause instanceof OperatorApiError ? `${cause.message} (${cause.code})` : "Ownership update failed.",
      }));
    } finally {
      setMutating(false);
    }
  }

  return (
    <div className="page-stack">
      <div className="case-back-row">
        <Link className="case-back-link" href="/queue">
          <ArrowLeft size={15} aria-hidden="true" /> Back to queue
        </Link>
        <Badge tone={detail && !error ? "success" : "neutral"} dot>
          {verificationStatus === "REJECTED" ? "Credential rejected" : verificationStatus === "PERMISSION_DENIED" ? "Permission denied" : verificationStatus === "UNAVAILABLE" ? "Verification unavailable" : error ? "API access not verified" : detail ? "Backend access verified" : "Checking API access"}
        </Badge>
      </div>

      {loading ? (
        <Panel><LoadingState title="Loading conversation" description="Querying /api/v1/ops/conversations/…" /></Panel>
      ) : error && !detail ? (
        <Panel>
          <ErrorState title="Live conversation unavailable" description={error} />
          <div style={{ marginTop: 12 }}>
            <Button size="sm" variant="secondary" onClick={() => void loadDetail()}>Retry</Button>
          </div>
        </Panel>
      ) : detail ? (
        <>
          {error ? <div className="demo-disclosure" role="alert"><span>{error}</span></div> : null}
          {notice ? <div className="demo-disclosure" role="status"><span>{notice}</span></div> : null}
          <div className="case-layout">
            <Panel className="case-panel">
              <div className="case-panel__heading">
                <div className="case-panel__title">
                  <span className="case-panel__icon"><MessageCircle size={17} aria-hidden="true" /></span>
                  <div>
                    <span className="eyebrow">CONVERSATION</span>
                    <h2>{detail.conversation.id}</h2>
                  </div>
                </div>
                <Badge tone="info">{formatLabel(detail.conversation.status)}</Badge>
              </div>
              {detail.messages.items.length === 0 ? (
                <EmptyState
                  icon={<MessageCircle size={18} aria-hidden="true" />}
                  eyebrow="NO MESSAGES"
                  title="No messages recorded"
                  description="No inbound or outbound messages were returned for this conversation."
                />
              ) : (
                <ol className="transcript-list">
                  {detail.messages.items.map((message) => (
                    <li
                      key={message.id}
                      className={
                        message.direction === "OUTBOUND"
                          ? "transcript-message transcript-message--outbound"
                          : message.direction === "SYSTEM"
                            ? "transcript-message transcript-message--system"
                            : "transcript-message"
                      }
                    >
                      <div className="transcript-message__meta">
                        <span>{formatLabel(message.direction)}</span>
                        <span>{message.created_at}</span>
                      </div>
                      <article className="transcript-bubble">
                        <p>{message.text ?? "Message content unavailable."}</p>
                        <span className="transcript-bubble__channel">{message.channel}</span>
                      </article>
                    </li>
                  ))}
                </ol>
              )}
            </Panel>

            <aside className="case-sidebar">
              <Panel className="case-panel">
                <div className="case-panel__heading">
                  <div className="case-panel__title">
                    <span className="case-panel__icon"><Package size={17} aria-hidden="true" /></span>
                    <div><span className="eyebrow">SHIPMENT</span><h2>Context</h2></div>
                  </div>
                </div>
                <dl className="context-list">
                  <div><dt>Masked AWB</dt><dd>{detail.shipment.masked_awb ?? "Unavailable"}</dd></div>
                  <div><dt>NDR reason</dt><dd>{detail.ndr.reason_code}</dd></div>
                  <div><dt>Payment</dt><dd>{detail.shipment.payment_mode ?? "Unavailable"}</dd></div>
                  <div><dt>TMS snapshot</dt><dd>{detail.shipment.tms_status ?? "Unavailable"}</dd></div>
                </dl>
              </Panel>

              <Panel className="case-panel action-panel">
                <div className="case-panel__heading">
                  <div className="case-panel__title">
                    <span className="case-panel__icon"><Clock3 size={17} aria-hidden="true" /></span>
                    <div><span className="eyebrow">ACTIONS</span><h2>Lifecycle</h2></div>
                  </div>
                </div>
                {detail.actions.length === 0 ? (
                  <p className="panel-description">No actions recorded.</p>
                ) : (
                  <div className="action-list">
                    {detail.actions.map((action) => (
                      <article className="action-item" key={action.id}>
                        <strong>{formatLabel(action.type)}</strong>{" "}
                        <Badge tone="neutral">{formatLabel(action.status)}</Badge>
                      </article>
                    ))}
                  </div>
                )}
              </Panel>

              <Panel className="case-panel owner-panel">
                <div className="case-panel__heading">
                  <div className="case-panel__title">
                    <span className="case-panel__icon"><UserRound size={17} aria-hidden="true" /></span>
                    <div><span className="eyebrow">OWNERSHIP</span><h2>Human desk</h2></div>
                  </div>
                </div>
                <p className="panel-description">
                  {detail.conversation.human_owner
                    ? `Assigned to ${detail.conversation.human_owner.operator_ref}`
                    : "Unassigned"}
                </p>
                <div className="ownership-preview-buttons">
                  {detail.conversation.human_owner ? (
                    <Button size="sm" variant="secondary" disabled={mutating || !hasCredential} onClick={() => void runOwnership("RELEASE")}>
                      {mutating ? "Updating…" : "Release"}
                    </Button>
                  ) : (
                    <Button size="sm" disabled={mutating || !hasCredential} onClick={() => void runOwnership("TAKEOVER")}>
                      {mutating ? "Updating…" : "Take over"}
                    </Button>
                  )}
                </div>
              </Panel>
            </aside>
          </div>
          <CaseTimeline conversationId={conversationId} preview={false} loadTimeline={loadTimeline} />
        </>
      ) : null}
    </div>
  );
}
