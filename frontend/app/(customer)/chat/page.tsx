"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { ArrowUp, Check, Clock3, MessageCircle, ShieldCheck, Sparkles } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ErrorState, LoadingState } from "@/components/ui/status-state";
import { Panel } from "@/components/ui/panel";
import type { CustomerMessage } from "@/lib/customer-chat/contracts";
import { CustomerProposalCard } from "@/components/customer-chat/customer-proposal-card";
import { LiveCustomerChatPage } from "@/components/customer-chat/live-customer-chat";
import { customerMessageDisplayStateLabel } from "@/lib/customer-chat/display-state-label";
import { isCustomerChatLiveMode } from "@/lib/customer-chat/live-mode";
import {
  CustomerChatMockError,
  getMockCustomerConversation,
  postMockCustomerMessage,
  confirmMockCustomerProposal,
} from "@/lib/customer-chat/mock-api";
import { CustomerProposalConfirmationCoordinator } from "@/lib/customer-chat/proposal-confirmation";
import {
  hasSameCustomerMessagePayload,
  prepareCustomerMessageSubmission,
  type PreparedCustomerMessageSubmission,
} from "@/lib/customer-chat/submission";

const SLOTS = ["morning", "afternoon", "evening"] as const;
type ReattemptSlot = (typeof SLOTS)[number];

function formatTime(value:string):string {
  const date=new Date(value);
  if(Number.isNaN(date.getTime())) return "Time unavailable";
  return new Intl.DateTimeFormat("en-IN",{hour:"numeric",minute:"2-digit"}).format(date);
}
function stateLabel(message: CustomerMessage, queuedMessageId: string | null): string {
  if (message.id === queuedMessageId) return "Sent · local preview";
  return message.display_state
    ? customerMessageDisplayStateLabel(message.display_state)
    : message.direction === "OUTBOUND"
      ? "Preview"
      : "Status not yet known";
}

function MockCustomerChatPage(){
  const [data,setData]=useState<Awaited<ReturnType<typeof getMockCustomerConversation>>|null>(null);
  const [loading,setLoading]=useState(true);
  const [loadError,setLoadError]=useState<string|null>(null);
  const [draft,setDraft]=useState("");
  const [slot,setSlot]=useState<ReattemptSlot>("afternoon");
  const [sending,setSending]=useState(false);
  const [error,setError]=useState<string|null>(null);
  const [notice,setNotice]=useState<string|null>(null);
  const [queuedMessageId,setQueuedMessageId]=useState<string|null>(null);
  const preparedSubmissionRef = useRef<PreparedCustomerMessageSubmission | null>(null);
  const proposalConfirmationRef = useRef(new CustomerProposalConfirmationCoordinator());
  const [proposalSubmitting, setProposalSubmitting] = useState(false);

  useEffect(()=>{
    let mounted=true;
    void getMockCustomerConversation()
      .then((result)=>{if(mounted)setData(result);})
      .catch(()=>{if(mounted)setLoadError("The local conversation fixture could not be loaded.");})
      .finally(()=>{if(mounted)setLoading(false);});
    return ()=>{mounted=false;};
  },[]);

  const optedOut=data?.conversation.status==="OPTED_OUT" || data?.conversation.opted_out===true;
  const pendingPrompt=data?.conversation.pending_prompt;
  const pendingProposal=data?.conversation.pending_proposal;

  async function submit(text:string,clearDraft:boolean){
    if(!data || !text.trim() || sending || optedOut)return;
    setSending(true);setError(null);setNotice(null);
    try{
      const payload = { text: text.trim() };
      const currentPrepared = preparedSubmissionRef.current;
      const prepared =
        currentPrepared && hasSameCustomerMessagePayload(currentPrepared, payload)
          ? currentPrepared
          : prepareCustomerMessageSubmission(payload);
      preparedSubmissionRef.current = prepared;

      // The same prepared payload/key is retained when a request fails ambiguously.
      const result=await postMockCustomerMessage(prepared.payload,prepared.idempotencyKey);
      const refreshed=await getMockCustomerConversation();
      setData(refreshed);
      preparedSubmissionRef.current = null;
      if(clearDraft)setDraft("");
      if(refreshed.conversation.status==="OPTED_OUT"){
        // STOP must not produce a customer-facing acknowledgement or queued-success marker.
        setQueuedMessageId(null);
        setNotice(null);
      }else{
        setQueuedMessageId(result.message_id);
        setNotice("Accepted for processing by the local mock only. This does not mean a reply was delivered or a shipment was changed.");
      }
    }catch(cause){
      setError(cause instanceof CustomerChatMockError?cause.message:"The local mock could not accept this message. Your text is still here so you can try again.");
    }finally{setSending(false);}
  }
  async function confirmPreviewProposal(proposalId:string){
    if(!data || optedOut || proposalSubmitting)return;
    setProposalSubmitting(true);setError(null);setNotice(null);
    try{
      await proposalConfirmationRef.current.confirm(
        proposalId,
        (id,key)=>confirmMockCustomerProposal(id,key),
      );
      const refreshed=await getMockCustomerConversation();
      setData(refreshed);
      setNotice("Your confirmation was recorded in the local preview only. No durable Action or Outbox event was created and no TMS request was sent.");
    }catch(cause){
      setError(cause instanceof CustomerChatMockError?cause.message:"The local preview could not confirm this proposal.");
    }finally{setProposalSubmitting(false);}
  }

  function onSubmit(event:FormEvent<HTMLFormElement>){event.preventDefault();void submit(draft,true);}

  return <main className="customer-page customer-chat-page" id="customer-main" tabIndex={-1}>
    <header className="customer-page__intro customer-chat-intro">
      <span className="eyebrow">DELIVERY SUPPORT · LOCAL MOCK</span>
      <h1>Let’s get your delivery back on track.</h1>
      <p>Talk with RelayX about the next delivery step. A request is not a confirmed shipment change; the delivery service must verify the outcome.</p>
    </header>
    <div className="customer-chat-disclosure" role="note">
      <ShieldCheck size={17} aria-hidden="true"/>
      <span>Synthetic customer and message fixture. This page uses an in-memory mock API; it does not send a real message, access a shipment, or call the TMS.</span>
    </div>
    {loading?<Panel className="customer-chat-panel customer-chat-loading"><LoadingState title="Opening your conversation" description="Loading the local demo fixture."/></Panel>
    :loadError?<Panel className="customer-chat-panel"><ErrorState title="Conversation unavailable" description={loadError}/></Panel>
    :data?<Panel className="customer-chat-panel">
      <div className="customer-chat-panel__header">
        <div className="customer-chat-panel__identity">
          <span className="customer-chat-avatar"><MessageCircle size={19} aria-hidden="true"/></span>
          <div><strong>RelayX delivery support</strong><span>Conversation preview · no contact details shown</span></div>
        </div>
        <Badge tone={optedOut?"danger":"success"} dot>{optedOut?"Opted out":"Active"}</Badge>
      </div>
      <div className="customer-chat-thread">
        <div className="customer-chat-date-divider"><span>Today · sample conversation</span></div>
        <ol className="customer-chat-messages" aria-label="Conversation messages" role="log">
          {data.messages.map(message=><li key={message.id} className={message.direction==="OUTBOUND"?"customer-chat-message customer-chat-message--relayx":"customer-chat-message customer-chat-message--customer"} data-testid="customer-chat-message">
            <article className="customer-chat-bubble">
              <p>{message.text ?? "Message content unavailable."}</p>
              <div className="customer-chat-message__meta">
                <time dateTime={message.created_at}>{formatTime(message.created_at)}</time>
                <span>{stateLabel(message, queuedMessageId)}</span>
              </div>
            </article>
          </li>)}
        </ol>
      </div>
      {notice?<div className="customer-chat-notice" data-testid="customer-chat-notice" role="status" aria-live="polite"><Check size={15} aria-hidden="true"/><span>{notice}</span></div>:null}
      {error?<div className="customer-chat-error" role="alert">{error}</div>:null}
      {pendingProposal && !optedOut?<CustomerProposalCard proposal={pendingProposal} prompt={pendingPrompt} busy={sending||proposalSubmitting} previewOnly onConfirm={confirmPreviewProposal}/>:null}
      {!pendingProposal && pendingPrompt && !optedOut?<section className="customer-chat-confirmation" aria-labelledby="customer-confirmation-title">
        <div className="customer-chat-confirmation__heading">
          <span className="customer-chat-confirmation__icon"><Sparkles size={16} aria-hidden="true"/></span>
          <div><span className="eyebrow">YOUR CHOICE</span><h2 id="customer-confirmation-title">Share a preferred delivery window</h2></div>
        </div>
        <p>{pendingPrompt.text}</p>
        <div className="customer-chat-slots" role="group" aria-label="Preferred delivery time">
          {SLOTS.filter(value=>pendingPrompt.allowed_values.includes(value)).map(value=><Button key={value} size="sm" variant={slot===value?"primary":"secondary"} aria-pressed={slot===value} onClick={()=>setSlot(value)}>{value[0].toUpperCase()+value.slice(1)}</Button>)}
        </div>
        <span className="customer-chat-confirmation__hint">Your preference is not a confirmation that a reattempt has been scheduled.</span>
        <Button size="lg" className="customer-chat-confirm-button" disabled={sending||proposalSubmitting} onClick={()=>void submit(`I can be available in the ${slot} slot.`,false)}>
          {sending?"Sending preference…":`Send preference · ${slot}`}
        </Button>
      </section>:null}
      {optedOut?<div className="customer-chat-optout" role="status">
        <ShieldCheck size={18} aria-hidden="true"/><div><strong>Messaging is switched off</strong><p>This preview has recorded STOP. The production service must suppress queued and future messages across the customer’s shipments; this UI offers no re-opt-in.</p></div>
      </div>:<form className="customer-chat-composer" onSubmit={onSubmit}>
        <label className="sr-only" htmlFor="customer-chat-draft">Write a message</label>
        <textarea id="customer-chat-draft" aria-label="Write a message" value={draft} onChange={event=>setDraft(event.target.value)} placeholder="Write a message…" rows={2} maxLength={2000} disabled={sending}/>
        <div className="customer-chat-composer__footer">
          <span>Up to 2,000 characters · STOP to opt out</span>
          <Button type="submit" size="md" disabled={!draft.trim()||sending} aria-label="Send message">{sending?"Sending…":"Send"}<ArrowUp size={15} aria-hidden="true"/></Button>
        </div>
      </form>}
    </Panel>:null}
    <p className="customer-page__footnote"><Clock3 size={13} aria-hidden="true"/>A requested reattempt stays pending until the delivery service verifies the outcome.</p>
  </main>;
}


/**
 * The synthetic preview remains the default. Live mode is opt-in and never
 * falls back to a mock when the connected service returns an error.
 */
export default function CustomerChatPage() {
  return isCustomerChatLiveMode() ? <LiveCustomerChatPage /> : <MockCustomerChatPage />;
}
