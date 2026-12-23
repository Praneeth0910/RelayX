# RelayX — Operations Console

## Main views
1. **Command center:** total open NDRs, contacted, awaiting customer, resolved, rescued, escalated, RTO confirmed, opt-outs, median time-to-resolve and estimated RTO cost avoided.
2. **NDR work queue:** filters for status, brand, reason, language, age, attempt number, confidence, opt-out and human owner.
3. **Conversation workspace:** chronological messages, detected language/script, extracted outcome, missing fields, policy decisions, TMS action status and takeover/resume controls.
4. **Shipment timeline:** separate TMS events and RelayX audit events, visually distinguished.
5. **Human queue:** no reply after reminder, low confidence, repeated TMS failure, ambiguous refusal, unserviceable pincode and customer complaint.
6. **Brand configuration:** tone, languages, allowed actions, reminder policy and escalation rules.

## Human takeover
- Takeover immediately pauses automated message generation and reminders.
- Show why the case was escalated and what fields remain missing.
- Human actions use the same policy and TMS adapter; no bypass of idempotency.
- Record owner, timestamp, action and resolution note.
- Resume automation only with explicit operator action.

## Metric definitions
- Contacted: first outbound message accepted by channel provider (not merely queued).
- Resolved: conversation reached a terminal outcome and any required TMS write was confirmed.
- Rescued: shipment has a confirmed recovery action (reattempt/address correction/prepaid conversion) under agreed client definition; do not count a payment link as paid.
- Rescue rate: rescued / eligible NDRs (show denominator and time window).
- Time to resolve: confirmed resolution timestamp minus NDR attempted/ingested timestamp; report median and p90.
- Estimated RTO cost avoided: rescued shipments × configurable expected RTO cost (₹150–₹200 from brief); label as estimate, not realized savings.
- Cost per rescued shipment: attributable model + messaging + infra cost / rescued count.

## UX requirements
- Responsive desktop-first interface.
- Fast filters and searchable AWB with masked display by default.
- Clear pending/unknown action badges.
- Never show raw API keys.
- Audit export must be redacted and role-controlled.
