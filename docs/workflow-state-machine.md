# Visual workflow diagrams

See [diagrams.md](diagrams.md) for reason-based conversation routing, the conversation lifecycle state machine, and human takeover flow.

# RelayX — Workflow and State Machine

## Conversation states
`NEW` → `CONTACT_PENDING` → `ACTIVE` → `OUTCOME_CAPTURED` → `POLICY_VALIDATING` → `ACTION_PENDING` → `ACTION_CONFIRMED` → `CLOSED`

Alternative states:
- `WAITING_FOR_CUSTOMER`
- `REMINDER_SCHEDULED`
- `HUMAN_REVIEW`
- `HUMAN_ACTIVE`
- `CUSTOMER_REFUSED`
- `OPTED_OUT`
- `ABUSIVE_CLOSED`
- `NO_REPLY_ESCALATED`
- `ACTION_UNKNOWN`

## Shipment state
Shipment status is read from TMS and stored as a synchronized projection. Do not invent TMS statuses. Observed examples include `NDR`, `REATTEMPT_SCHEDULED`, `RTO_CONFIRMED`. Payment mode includes `COD`, `PREPAID_PENDING`. Consent is separate (`opted_out`).

## Reason-specific playbooks
### CUSTOMER_NOT_REACHABLE
Open with a brief explanation of failed attempt; ask whether a suitable delivery time is available. Capture date and slot. If no reply, one reminder, then desk queue.

### ADDRESS_ISSUE
Ask for complete house/flat number and street/address line, landmark, city and pincode. Validate pincode via TMS. If invalid/unserviceable, ask for correction; do not write. Pincode serviceability does not prove address accuracy.

### FUTURE_DELIVERY_REQUESTED
Collect preferred date and slot; validate IST range today through +3 days and exclude Sunday. Confirm exact requested slot before write.

### CUSTOMER_REFUSED / “I never ordered this”
Do not argue. Clarify once if appropriate. If customer insists they did not order/refuses, politely close and request RTO according to explicit customer intent and policy. Never infer cancellation from a single ambiguous statement.

### COD_NOT_READY
Offer prepaid conversion neutrally as an option. If customer agrees, call payment-mode endpoint and share returned payment link. Say payment is pending until authoritative confirmation; no discounts or refund promises.

## Language policy
Supported input: English, Hindi, Hinglish/Roman Hindi and Tamil. Preserve script where practical. If preference is missing, detect from first message; if uncertain, ask preference. Do not treat language detection as customer consent.

## Reminder
At most one reminder. Before sending, re-check opt-out, conversation state, human takeover and shipment state. No reply after reminder → `NO_REPLY_ESCALATED`.

## Abuse/off-topic
Do not mirror abuse. Briefly set a boundary and close politely or route to human according to severity. Off-topic requests should be redirected once; do not hallucinate policy.

## STOP
Recognize STOP and clear equivalents in supported languages/scripts. Immediately persist opt-out intent, call TMS opt-out endpoint, suppress queued messages/reminders and confirm only after TMS acknowledgement. If TMS unavailable, suppress locally immediately and retry the opt-out write; never continue outreach while pending.

## Human takeover
Human takeover pauses automated replies and reminders. Agent can resume or close. Every intervention is recorded.

## Action execution
Structured LLM extraction → schema validation → deterministic policy → durable action/outbox → TMS adapter → reconciliation → customer confirmation. Low confidence or incomplete fields produce clarification, not a write.
