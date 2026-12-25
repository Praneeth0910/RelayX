"use client";

import { useEffect, useState } from "react";
import { CalendarClock, Clock3, ShieldCheck } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type {
  CustomerPendingProposal,
  CustomerPendingPrompt,
} from "@/lib/customer-chat/contracts";

interface CustomerProposalCardProps {
  proposal: CustomerPendingProposal;
  prompt?: CustomerPendingPrompt | null;
  busy?: boolean;
  previewOnly?: boolean;
  onConfirm: (proposalId: string) => void | Promise<void>;
}

function formatExpiry(value: string): string {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return "Expiry unavailable";
  return new Intl.DateTimeFormat("en-IN", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(parsed);
}

export function CustomerProposalCard({
  proposal,
  prompt,
  busy = false,
  previewOnly = false,
  onConfirm,
}: CustomerProposalCardProps) {
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    const expiry = Date.parse(proposal.expires_at);
    if (!Number.isFinite(expiry)) return;
    const timeout = window.setTimeout(
      () => setNow(Date.now()),
      Math.max(0, expiry - Date.now()),
    );
    return () => window.clearTimeout(timeout);
  }, [proposal.proposal_id, proposal.expires_at]);

  const expiry = Date.parse(proposal.expires_at);
  const expired = !Number.isFinite(expiry) || expiry <= now;

  return (
    <section
      className="customer-chat-confirmation"
      aria-labelledby="customer-proposal-title"
      data-testid="customer-proposal-card"
    >
      <div className="customer-chat-confirmation__heading">
        <span className="customer-chat-confirmation__icon">
          <CalendarClock size={16} aria-hidden="true" />
        </span>
        <div>
          <span className="eyebrow">DELIVERY OPTION</span>
          <h2 id="customer-proposal-title">Confirm delivery reattempt</h2>
        </div>
        <Badge tone={expired ? "danger" : "success"} dot>
          {expired ? "Expired" : "Pending"}
        </Badge>
      </div>

      <p>
        {prompt?.text ??
          "A delivery reattempt is proposed. Review the conversation details before confirming."}
      </p>

      <p className="customer-chat-confirmation__hint">
        <Clock3 size={13} aria-hidden="true" /> Expires {formatExpiry(proposal.expires_at)}.
      </p>

      {previewOnly ? (
        <p className="customer-chat-confirmation__hint" role="note">
          <ShieldCheck size={13} aria-hidden="true" /> Local preview only. No durable Action,
          Outbox event or TMS request will be created.
        </p>
      ) : null}

      {expired ? (
        <p className="customer-chat-confirmation__hint" role="status">
          This proposal has expired. Request an updated option before confirming.
        </p>
      ) : (
        <Button
          size="lg"
          className="customer-chat-confirm-button"
          disabled={busy || proposal.status !== "PENDING"}
          onClick={() => void onConfirm(proposal.proposal_id)}
        >
          {busy ? "Confirming…" : previewOnly ? "Confirm reattempt · preview" : "Confirm reattempt"}
        </Button>
      )}
    </section>
  );
}
