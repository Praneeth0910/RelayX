"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { ArrowUp, Check, Clock3, MessageCircle, ShieldCheck } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ErrorState, LoadingState } from "@/components/ui/status-state";
import { Panel } from "@/components/ui/panel";
import type { CustomerConversationResponse } from "@/lib/customer-chat/contracts";
import { CustomerProposalCard } from "@/components/customer-chat/customer-proposal-card";
import { CustomerApiClient, CustomerApiError } from "@/lib/customer-chat/api-client";
import { CustomerSessionMemory } from "@/lib/customer-chat/session-memory";
import { CustomerMessageSubmissionCoordinator } from "@/lib/customer-chat/submission-coordinator";
import { CustomerProposalConfirmationCoordinator } from "@/lib/customer-chat/proposal-confirmation";
import { confirmCustomerProposalWithCsrfRecovery } from "@/lib/customer-chat/confirm-proposal-with-csrf-recovery";
import { submitCustomerMessageWithCsrfRecovery } from "@/lib/customer-chat/submit-with-csrf-recovery";
import { useOutboundMessageRenderAcknowledgements } from "@/lib/customer-chat/render-ack";
import { createCustomerRenderAcknowledgementHandler } from "@/lib/customer-chat/render-ack-recovery";
import { consumeCustomerGrantFragment } from "@/lib/customer-chat/grant-fragment";
import {
  getCustomerConversationPollDelayMs,
  hasPendingCustomerDisplay,
} from "@/lib/customer-chat/polling";
import { customerMessageStatusLabel } from "@/lib/customer-chat/message-status";

function formatTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Time unavailable";
  return new Intl.DateTimeFormat("en-IN", { hour: "numeric", minute: "2-digit" }).format(date);
}



function isStopCommand(value: string): boolean {
  return /^STOP[.!]?$/i.test(value.trim());
}

function isSessionFailure(error: unknown): boolean {
  return error instanceof CustomerApiError && error.status === 401;
}

function isCsrfFailure(error: unknown): boolean {
  return error instanceof CustomerApiError &&
    error.status === 403 &&
    error.code === "CSRF_TOKEN_INVALID";
}

export function LiveCustomerChatPage() {
  const client = useMemo(() => new CustomerApiClient(), []);
  const session = useMemo(() => new CustomerSessionMemory(), []);
  const submission = useMemo(() => new CustomerMessageSubmissionCoordinator(), []);
  const proposalConfirmation = useMemo(() => new CustomerProposalConfirmationCoordinator(), []);
  const acknowledge = useMemo(
    () => createCustomerRenderAcknowledgementHandler(client, session),
    [client, session],
  );

  const [data, setData] = useState<CustomerConversationResponse | null>(null);
  const [activeConversationId, setActiveConversationId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [sessionReady, setSessionReady] = useState(false);
  const [needsNewLink, setNeedsNewLink] = useState(false);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [confirmingProposal, setConfirmingProposal] = useState(false);
  const [pendingSubmission, setPendingSubmission] = useState(false);
  const [acceptedMessageIds, setAcceptedMessageIds] = useState<Set<string>>(() => new Set());
  const [stopSubmitted, setStopSubmitted] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [pollError, setPollError] = useState<string | null>(null);
  const [pollTick, setPollTick] = useState(0);
  const idlePollAttempt = useRef(0);

  const optedOut =
    data?.conversation.opted_out === true ||
    data?.conversation.status === "OPTED_OUT";

  const refreshConversation = useCallback(async () => {
    const next = await client.getConversation();
    setData(next);
    return next;
  }, [client]);

  const requireNewLink = useCallback((cause: unknown) => {
    session.clearForAuthorizationFailure(cause);
    setSessionReady(false);
    setNeedsNewLink(true);
    setError("Your secure chat session expired. Open a newly issued RelayX chat link to continue.");
  }, [session]);

  useEffect(() => {
    let active = true;

    async function initialize() {
      try {
        const grant = consumeCustomerGrantFragment({
          location: {
            hash: window.location.hash,
            pathname: window.location.pathname,
            search: window.location.search,
          },
          replaceUrl: (url) => window.history.replaceState(window.history.state, "", url),
        });

        if (grant) {
          // The fragment has been removed from history before the one-time POST.
          await client.exchangeSession({ token: grant });
        }

        const currentSession = await session.refresh(client);
        if (!active) return;
        setActiveConversationId(currentSession.conversation_id);

        const conversation = await client.getConversation();
        if (!active) return;
        setData(conversation);
        setSessionReady(true);
        setNeedsNewLink(false);
        setError(null);
      } catch (cause) {
        if (!active) return;
        if (isSessionFailure(cause)) {
          session.clearForAuthorizationFailure(cause);
          setNeedsNewLink(true);
          setSessionReady(false);
          setError("This link or browser session is no longer valid. Open a newly issued secure chat link.");
        } else {
          setError(cause instanceof Error ? cause.message : "The secure chat could not be opened.");
        }
      } finally {
        if (active) setLoading(false);
      }
    }

    void initialize();
    return () => {
      active = false;
    };
  }, [client, session]);

  const pendingDisplay = useMemo(
    () => hasPendingCustomerDisplay(data?.messages ?? []),
    [data?.messages],
  );

  useEffect(() => {
    if (!sessionReady || needsNewLink || !data || optedOut) return;
    let active = true;
    const fastPoll = pendingDisplay || stopSubmitted;
    const delay = getCustomerConversationPollDelayMs(fastPoll, idlePollAttempt.current);
    const timer = window.setTimeout(async () => {
      try {
        const next = await client.getConversation();
        if (!active) return;
        setData(next);
        setPollError(null);
        idlePollAttempt.current = hasPendingCustomerDisplay(next.messages) || stopSubmitted
          ? 0
          : idlePollAttempt.current + 1;
      } catch (cause) {
        if (!active) return;
        if (isSessionFailure(cause)) {
          requireNewLink(cause);
        } else if (isCsrfFailure(cause)) {
          setPollError("The session security token needs refreshing. Your chat draft is retained.");
        } else {
          setPollError("The conversation could not be refreshed. Retrying automatically.");
        }
        idlePollAttempt.current += 1;
      } finally {
        if (active) setPollTick((value) => value + 1);
      }
    }, delay);

    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [
    client,
    data,
    data?.conversation.last_message_at,
    data?.messages.length,
    needsNewLink,
    optedOut,
    pendingDisplay,
    pollTick,
    requireNewLink,
    sessionReady,
    stopSubmitted,
  ]);

  useOutboundMessageRenderAcknowledgements(
    activeConversationId,
    data?.conversation.id ?? null,
    data?.messages ?? [],
    acknowledge,
    (_messageId, cause) => {
      if (isSessionFailure(cause)) requireNewLink(cause);
      else setPollError("A displayed-message receipt could not be recorded yet.");
    },
    () => {
      void refreshConversation().catch((cause) => {
        if (isSessionFailure(cause)) requireNewLink(cause);
        else setPollError("The displayed-message receipt was saved, but the chat has not refreshed yet.");
      });
    },
  );

  async function submitMessage(text: string) {
    if (!text.trim() || !sessionReady || sending || optedOut || (stopSubmitted && !pendingSubmission)) return;
    const payload = { text: text.trim() };
    const isStop = isStopCommand(payload.text);
    setSending(true);
    setError(null);
    setNotice(null);
    if (isStop) setStopSubmitted(true);

    try {
      const accepted = await submitCustomerMessageWithCsrfRecovery({
        client,
        session,
        coordinator: submission,
        payload,
      });
      if (accepted.status !== "QUEUED") throw new Error("CUSTOMER_MESSAGE_ACCEPTANCE_RESPONSE_INVALID");
      setPendingSubmission(false);
      setAcceptedMessageIds((current) => {
        const next = new Set(current);
        next.add(accepted.message_id);
        return next;
      });
      setDraft("");
      setNotice(
        isStop
          ? null
          : "Your message request was accepted. This does not mean a reply was displayed or a shipment action was accepted.",
      );
      try {
        await refreshConversation();
      } catch (refreshError) {
        if (isSessionFailure(refreshError)) requireNewLink(refreshError);
        else setPollError("Your request was accepted, but the conversation could not be refreshed yet.");
      }
      setPollTick((value) => value + 1);
    } catch (cause) {
      if (submission.pendingIdempotencyKey) setPendingSubmission(true);
      if (isSessionFailure(cause)) requireNewLink(cause);
      setError(cause instanceof Error ? cause.message : "The message could not be submitted. Keep the same text and retry.");
      if (isStop && !submission.pendingIdempotencyKey) setStopSubmitted(false);
    } finally {
      setSending(false);
    }
  }

  async function confirmProposal(proposalId: string) {
    if (!sessionReady || !data || optedOut || confirmingProposal || sending) return;
    setConfirmingProposal(true);
    setError(null);
    setNotice(null);
    try {
      const result = await confirmCustomerProposalWithCsrfRecovery({
        client,
        session,
        coordinator: proposalConfirmation,
        proposalId,
      });
      if (result.status !== "CONFIRMED") {
        throw new Error("CUSTOMER_PROPOSAL_CONFIRMATION_RESPONSE_INVALID");
      }
      await refreshConversation();
      setNotice(
        "Your explicit confirmation was recorded. This does not mean the TMS accepted or completed the reattempt.",
      );
      setPollTick((value) => value + 1);
    } catch (cause) {
      if (isSessionFailure(cause)) requireNewLink(cause);
      else setError(cause instanceof Error ? cause.message : "The proposal could not be confirmed.");
      if (cause instanceof CustomerApiError && cause.status === 409) {
        void refreshConversation().catch(() => {
          setPollError("The proposal state could not be refreshed yet.");
        });
      }
    } finally {
      setConfirmingProposal(false);
    }
  }

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void submitMessage(draft);
  }

  const composerDisabled = sending || confirmingProposal || !sessionReady || optedOut || stopSubmitted || pendingSubmission;

  return (
    <main className="customer-page customer-chat-page" id="customer-main" tabIndex={-1}>
      <header className="customer-page__intro customer-chat-intro">
        <span className="eyebrow">DELIVERY SUPPORT · SECURE WEB CHAT</span>
        <h1>Let’s get your delivery back on track.</h1>
        <p>A customer message is a request, not confirmation that a shipment was changed. The delivery service must verify the outcome.</p>
      </header>

      <div className="customer-chat-disclosure" role="note">
        <ShieldCheck size={17} aria-hidden="true" />
        <span>Secure RelayX web chat. Your browser session is cookie-backed; the session token is not exposed to JavaScript.</span>
      </div>

      {process.env.NEXT_PUBLIC_RELAYX_DEMO_MODE === "true" ? (
        <div className="customer-chat-disclosure" role="note">
          <ShieldCheck size={17} aria-hidden="true" />
          <span>Local judge demo · this synthetic case is persisted in PostgreSQL. No real TMS write or external AI/provider call occurs.</span>
        </div>
      ) : null}

      {loading ? (
        <Panel className="customer-chat-panel customer-chat-loading">
          <LoadingState title="Opening your secure conversation" description="Exchanging the one-time link and checking your session." />
        </Panel>
      ) : needsNewLink ? (
        <Panel className="customer-chat-panel">
          <ErrorState title="A new secure chat link is required" description="This link or browser session is missing, revoked or expired. Open the latest RelayX chat link. Your unsent draft and unresolved message key remain in this page's memory." />
        </Panel>
      ) : error && !data ? (
        <Panel className="customer-chat-panel">
          <ErrorState title="Conversation unavailable" description={error} />
        </Panel>
      ) : data ? (
        <Panel className="customer-chat-panel">
          <div className="customer-chat-panel__header">
            <div className="customer-chat-panel__identity">
              <span className="customer-chat-avatar"><MessageCircle size={19} aria-hidden="true" /></span>
              <div><strong>RelayX delivery support</strong><span>Secure session · no contact details shown</span></div>
            </div>
            <Badge tone={optedOut ? "danger" : "success"} dot>{optedOut ? "Opted out" : "Session active"}</Badge>
          </div>

          <div className="customer-chat-thread">
            <ol className="customer-chat-messages" aria-label="Conversation messages" role="log">
              {data.messages.map((message) => (
                <li
                  key={message.id}
                  className={message.direction === "OUTBOUND" ? "customer-chat-message customer-chat-message--relayx" : "customer-chat-message customer-chat-message--customer"}
                  data-testid="customer-chat-message"
                >
                  <article className="customer-chat-bubble">
                    <p>{message.text ?? "Message content unavailable."}</p>
                    <div className="customer-chat-message__meta">
                      <time dateTime={message.created_at}>{formatTime(message.created_at)}</time>
                      <span>{customerMessageStatusLabel(message, acceptedMessageIds)}</span>
                    </div>
                  </article>
                </li>
              ))}
            </ol>
          </div>

          {notice ? (
            <div className="customer-chat-notice" data-testid="customer-chat-notice" role="status" aria-live="polite">
              <Check size={15} aria-hidden="true" /><span>{notice}</span>
            </div>
          ) : null}
          {error ? <div className="customer-chat-error" role="alert">{error}</div> : null}
          {pollError ? <p className="muted-note" role="status">{pollError}</p> : null}

          {data.conversation.pending_proposal && !optedOut ? (
            <CustomerProposalCard
              proposal={data.conversation.pending_proposal}
              prompt={data.conversation.pending_prompt}
              busy={confirmingProposal || sending}
              onConfirm={confirmProposal}
            />
          ) : null}

          {pendingSubmission ? (
            <div className="customer-chat-notice" role="status">
              The previous request has an unknown outcome. Retry the exact same message before sending another.
              <Button size="sm" variant="secondary" disabled={sending || !draft.trim()} onClick={() => void submitMessage(draft)}>
                Retry pending message
              </Button>
            </div>
          ) : null}

          {optedOut ? (
            <div className="customer-chat-optout" role="status">
              <ShieldCheck size={18} aria-hidden="true" />
              <div><strong>Messaging is switched off</strong><p>The server has confirmed STOP. Automated messages are disabled and there is no re-opt-in route in this pilot.</p></div>
            </div>
          ) : (
            <form className="customer-chat-composer" onSubmit={onSubmit}>
              <label className="sr-only" htmlFor="customer-chat-draft">Write a message</label>
              <textarea
                id="customer-chat-draft"
                aria-label="Write a message"
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                placeholder="Write a message…"
                rows={2}
                maxLength={2000}
                disabled={composerDisabled}
              />
              <div className="customer-chat-composer__footer">
                <span>Up to 2,000 characters · STOP to opt out</span>
                <Button type="submit" size="md" disabled={!draft.trim() || composerDisabled} aria-label="Send message">
                  {sending ? "Sending…" : "Send"} <ArrowUp size={15} aria-hidden="true" />
                </Button>
              </div>
            </form>
          )}
        </Panel>
      ) : null}

      <p className="customer-page__footnote"><Clock3 size={13} aria-hidden="true" />A request stays separate from TMS acceptance and final delivery.</p>
    </main>
  );
}
