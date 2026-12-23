# RelayX — Discovery Note
**Source:** Dellivery client brief and kickoff transcript, pilot pack v1.1  
**Status:** Pre-build baseline

## Users and stakeholders
- **Primary customer:** recipient of a COD/prepaid shipment with an NDR.
- **NDR desk agents:** currently call customers from a spreadsheet; need conversation visibility and takeover.
- **NDR desk lead (Fatima):** needs polite closure for abusive customers and a manageable no-reply queue.
- **Head of Last-Mile Operations (Ritu):** accountable for RTO reduction, reattempt success, time-to-resolution and cost.
- **TMS engineering (Karan):** owns the NDR feed, shipment state and write endpoints.
- **Brand teams:** require policy-compliant communication; no unauthorized discounts/refunds/free-delivery promises.
- **Legal/compliance:** prohibits customer phone numbers/addresses in third-party AI logs and requires STOP suppression.

## Current process and pain
The NDR desk has 40 people in Gurugram calling from a spreadsheet. It reaches about 35% of customers, often after the courier has already marked a shipment for return. First-attempt failure is about 18% for COD shipments. RTO costs brands INR 150–200 in two-way freight. The brief says pilot-brand RTO is 31%, with a four-week target below 24%.

## Desired pilot workflow
1. Receive NDR via webhook and reconcile via polling because webhooks may drop events.
2. Contact the customer within 30 minutes in an appropriate language.
3. Diagnose the failure using reason code, courier remark and customer response.
4. Collect an allowed structured outcome: reattempt slot, corrected address (house number/line, landmark, serviceable pincode), prepaid conversion, refusal/RTO, or opt-out.
5. Validate policy and TMS constraints before writing.
6. Write the confirmed action to TMS and verify the result.
7. Show the conversation and shipment timeline to operations; permit human takeover.
8. If there is no reply, send one reminder, then route to the desk.

## Success metrics
Client's four-week goals:
- Pilot-brand RTO rate: 31% to below 24%.
- Reattempt success: above 70%.
- Median time to resolve: under 2 hours.

Pilot operational targets:
- Reach every NDR customer within 30 minutes.
- One reminder maximum when no reply.
- Customer-facing language should match English, Hindi, Hinglish/Roman Hindi or Tamil where feasible.
- Ops can see every conversation and take over.
- Cost per rescued shipment should be measurable; Ritu wants a story if it exceeds INR 10.

## Scope
**In scope:** NDR ingestion; multilingual web chat; reason-specific dialogue; structured outcomes; date/slot policy; pincode validation; address correction; prepaid link handoff; RTO after explicit confirmation; STOP opt-out; one reminder; human takeover; TMS write-back; shipment and RelayX audit timeline; ops metrics; evaluation on 300 labelled conversations.

**Non-scope for five-day build:** real WhatsApp Business production onboarding unless credentials are supplied; real payment processing; refund/discount logic; autonomous RTO without explicit customer confirmation; route optimization; driver mobile app; predictive ML unless a reliable baseline and time remain; voice calls unless mandatory features are complete.

## Risks
- Flaky TMS and 30 requests/minute per key.
- Webhooks can drop events; polling is required.
- A lost response may follow a successful write; duplicate reattempts can penalize couriers.
- Missing preferred language (613/2,000 in pilot data).
- Pincode serviceability is not full address verification.
- Ambiguous "I never ordered this" claims; do not argue; if insistence continues, RTO.
- Abuse/off-topic messages; close politely or hand off according to policy.
- Sensitive PII must not enter third-party LLM logs.
- Reminder and STOP races; consent must be checked immediately before send.
- Payment link generation does not prove payment completion.

## Discovery questions to confirm with client
1. What is the exact NDR-to-shipment relationship and can multiple NDRs exist per AWB?
2. What counts as "contacted", "resolved", "rescued" and "reattempt success" in reporting?
3. What are approved contact windows and timezone rules for customer messaging?
4. Does a human takeover pause the bot and reminder scheduler?
5. Is address update allowed after a reattempt has already been scheduled?
6. How is prepaid payment completion verified? The supplied API docs show link creation/status `PREPAID_PENDING`, not a payment verification endpoint.
7. What exact reason codes/statuses are valid in all TMS responses?
8. Is opt-out shipment-scoped or customer/phone-scoped across all shipments and brands?
9. What are retention/deletion requirements for message content and audit data?
10. What is the allowed escalation SLA after no reply or low confidence?
