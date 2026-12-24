# RelayX — Workflow and State Machine

RelayX coordinates three interconnected lifecycles: **reason-based dialogue routing**, **conversation lifecycle with safety exits**, and **durable action execution**.

For the consolidated diagram gallery, see [diagrams.md](diagrams.md).

## 1. Reason-based conversation routing

```mermaid
flowchart TD
    S["Open NDR received"] --> R{"Reason code"}
    R -->|"CUSTOMER_NOT_REACHABLE"| NR["Ask preferred contact / delivery availability"]
    R -->|"FUTURE_DELIVERY_REQUESTED"| FD["Offer valid IST reattempt date & slot"]
    R -->|"ADDRESS_ISSUE"| AD["Collect house/street, landmark, city, pincode"]
    R -->|"COD_NOT_READY"| COD["Offer prepaid option; no discount or pressure"]
    R -->|"CUSTOMER_REFUSED"| RF["Clarify once; mistaken vs. firm refusal"]

    NR --> V["Validate response and policy constraints"]
    FD --> V
    AD --> PC["Check pincode validity & serviceability"]
    PC --> V
    COD --> PP{"Customer chooses prepaid?"}
    PP -->|"Yes"| V
    PP -->|"No"| V
    RF --> DEC{"Customer insists on refusal?"}
    DEC -->|"Yes"| RTO["Confirm RTO intent & submit RTO"]
    DEC -->|"No / unclear"| V

    V --> CONF{"Enough info & explicit confirmation?"}
    CONF -->|"No"| ASK["Ask one focused follow-up"]
    ASK --> V
    CONF -->|"Yes"| ACT["Policy-gated TMS action (via outbox)"]
    ACT --> RESULT{"TMS accepted?"}
    RESULT -->|"Yes"| DONE["Confirm accepted outcome to customer"]
    RESULT -->|"No / unknown"| HUMAN["Explain delay safely; reconcile / route to human"]
    DONE --> CLOSE["Close or await final delivery result"]
```

## 2. Conversation lifecycle and safety exits

```mermaid
stateDiagram-v2
    [*] --> NDR_RECEIVED
    NDR_RECEIVED --> CONTACT_PENDING

    CONTACT_PENDING --> ACTIVE: first customer reply
    CONTACT_PENDING --> REMINDER_SENT: send the single reminder
    REMINDER_SENT --> ACTIVE: customer replies
    REMINDER_SENT --> HUMAN_QUEUE: no reply after reminder

    ACTIVE --> NEEDS_CLARIFICATION: missing / ambiguous details
    NEEDS_CLARIFICATION --> ACTIVE: details received
    ACTIVE --> AWAITING_CONFIRMATION: proposed resolution ready
    AWAITING_CONFIRMATION --> ACTIVE: customer changes details
    AWAITING_CONFIRMATION --> ACTION_PENDING: customer confirms

    ACTION_PENDING --> RESOLVED: required TMS action accepted and recorded
    ACTION_PENDING --> HUMAN_QUEUE: unresolved / ambiguous action needs operator

    ACTIVE --> HUMAN_QUEUE: human request / complex case
    ACTIVE --> CLOSED_REFUSED: firm refusal / polite close

    HUMAN_QUEUE --> HUMAN_ACTIVE: operator claims case
    HUMAN_ACTIVE --> ACTIVE: explicit operator release to automation
    HUMAN_ACTIVE --> RESOLVED: operator completes resolution
    HUMAN_ACTIVE --> CLOSED_REFUSED: operator closes as refused

    NDR_RECEIVED --> OPTED_OUT: STOP or equivalent opt-out
    CONTACT_PENDING --> OPTED_OUT: STOP or equivalent opt-out
    ACTIVE --> OPTED_OUT: STOP or equivalent opt-out
    REMINDER_SENT --> OPTED_OUT: STOP or equivalent opt-out
    NEEDS_CLARIFICATION --> OPTED_OUT: STOP or equivalent opt-out
    AWAITING_CONFIRMATION --> OPTED_OUT: STOP or equivalent opt-out
    ACTION_PENDING --> OPTED_OUT: STOP or equivalent opt-out
    HUMAN_QUEUE --> OPTED_OUT: STOP or equivalent opt-out
    HUMAN_ACTIVE --> OPTED_OUT: STOP or equivalent opt-out

    RESOLVED --> [*]
    CLOSED_REFUSED --> [*]
    OPTED_OUT --> [*]
```

### Consent scope clarification

The canonical conversation statuses are defined in [ADR-004](execution/adr-004-canonical-conversation-states.md). The nine non-terminal statuses are `NDR_RECEIVED`, `CONTACT_PENDING`, `ACTIVE`, `REMINDER_SENT`, `NEEDS_CLARIFICATION`, `AWAITING_CONFIRMATION`, `ACTION_PENDING`, `HUMAN_QUEUE`, and `HUMAN_ACTIVE`. The terminal statuses are `RESOLVED`, `CLOSED_REFUSED`, and `OPTED_OUT`. `UNKNOWN_OUTCOME` and `RECONCILING` belong to the separate Action lifecycle; while those occur, the conversation remains `ACTION_PENDING` until resolved or escalated to a human.

`OPTED_OUT` is a consent state that blocks all further outbound messages. It is **not** the same as `RTO_CONFIRMED` and does **not** automatically close the shipment's NDR lifecycle. STOP can move any non-terminal conversation to `OPTED_OUT`; it does not cancel a separately authorized operational action.

- **Customer-level opt-out** (`scope = CUSTOMER`, keyed by `tenant_id` + `customer_key`): blocks outbound automation across all current and future shipments for that customer within the tenant.
- **Shipment-level opt-out** (`scope = SHIPMENT`, keyed by `tenant_id` + `shipment_id`): blocks outbound automation only for that specific shipment's NDR conversation.

## 3. Action execution lifecycle

```mermaid
stateDiagram-v2
    [*] --> PENDING: action + outbox persisted
    PENDING --> DISPATCHING: worker claims outbox job
    DISPATCHING --> ACCEPTED: TMS 2xx accepted
    DISPATCHING --> REJECTED: TMS 4xx validation / business error
    DISPATCHING --> RETRY_SCHEDULED: endpoint proves request was not applied
    DISPATCHING --> UNKNOWN_OUTCOME: timeout / reset / ambiguous 429 or 5xx
    RETRY_SCHEDULED --> DISPATCHING: backoff elapsed
    RETRY_SCHEDULED --> HUMAN_REVIEW: retry budget exhausted
    UNKNOWN_OUTCOME --> RECONCILING: reconciliation job queries TMS state
    RECONCILING --> ACCEPTED: endpoint-specific positive evidence
    RECONCILING --> RETRY_SCHEDULED: proven no effect + contractually safe retry
    RECONCILING --> HUMAN_REVIEW: incomplete, stale, or uncorrelated evidence
    REJECTED --> HUMAN_REVIEW: requires ops intervention
    ACCEPTED --> [*]
    HUMAN_REVIEW --> [*]
```

## 4. Shipment state projection

Shipment status is read from Delhivery TMS and stored as a synchronized projection. **Never invent TMS statuses.**
- Observed statuses: `NDR`, `REATTEMPT_SCHEDULED`, `RTO_CONFIRMED`.
- Observed payment modes: `COD`, `PREPAID_PENDING`.
- Consent flag is separate: `opted_out`.

## 5. Reason-specific playbooks

| Reason Code | Dialogue Strategy | Validation & Exit |
|---|---|---|
| `CUSTOMER_NOT_REACHABLE` | Briefly explain failed delivery attempt; ask for a suitable contact/delivery time. | Capture date + slot; if no reply → 1 reminder → `HUMAN_QUEUE`. |
| `ADDRESS_ISSUE` | Collect house/flat number & street line, landmark, city, and pincode. | Validate pincode via TMS (`valid` & `serviceable`). If invalid, ask to correct; do not write. Note: pincode serviceability ≠ full address accuracy. |
| `FUTURE_DELIVERY_REQUESTED` | Offer/collect preferred date and slot. | Enforce IST range **today through +3 days**, **no Sundays**, slot in `morning`/`afternoon`/`evening`. Confirm exact slot before write. |
| `CUSTOMER_REFUSED` / “I never ordered this” | Do not argue. Clarify once to distinguish mistaken vs. firm refusal. | Never infer RTO from a single ambiguous statement. If customer insists on refusal → confirm RTO intent → submit RTO. |
| `COD_NOT_READY` | Offer prepaid conversion neutrally (no discounts, pressure, or refund promises). | On agreement, call payment-mode endpoint and share returned link. Explicitly state payment is **pending** until verified. |

## 6. Cross-cutting conversation rules

- **Language policy:** Support English (`en`), Hindi (`hi`), Hinglish/Roman Hindi (`hinglish`), and Tamil (`ta`). Preserve script where practical. If preference is missing (30.65% of pilot NDRs), detect from first customer reply; if uncertain, ask preference. Never treat language detection as consent.
- **Reminder policy:** At most **one reminder**. Immediately before sending, re-check opt-out, conversation state, human takeover, and shipment state. Still no reply → `HUMAN_QUEUE`.
- **Abuse & off-topic:** Do not mirror abuse. Set a calm boundary and close politely or route to human depending on severity. Redirect off-topic messages once; never hallucinate policy.
- **STOP / opt-out:** Recognize `STOP` and clear equivalents in supported languages/scripts. Immediately persist local communication suppression and suppress queued messages/reminders; independently enqueue the TMS opt-out action. Confirm TMS opt-out only after acknowledgement. If TMS is unavailable, keep local suppression active and reconcile the opt-out write. STOP does not cancel a separately confirmed, persisted operational TMS action or revoke an action already dispatched. An action not already authorized still needs its own explicit authorization and policy checks.
- **Human takeover:** Immediately pauses automated replies and reminders. Only an explicit operator release resumes automation. Every intervention is audited.
- **Action pipeline:** Structured LLM extraction → Pydantic schema validation → deterministic policy → durable `Action` + `OutboxEvent` → TMS adapter → reconciliation (if unknown) → customer confirmation. Low confidence or missing fields produce **clarification**, never a write.

## Related documents

- [domain-model.md](domain-model.md) — persisted tables and invariants
- [safety-and-policy.md](safety-and-policy.md) — PII, consent, and prompt-injection rules
- [ops-console.md](ops-console.md) — human takeover workflow in the UI
