# RelayX — Operations Console

The Operations Console gives the Gurugram NDR desk and leadership live visibility into every conversation, clear escalation context, safe human takeover, and auditable shipment timelines.

## 1. Human takeover workflow

```mermaid
flowchart TD
    A["Conversation active"] --> B{"Escalation condition?"}
    B -->|"No"| C["Bot continues within approved playbook"]
    C --> A
    B -->|"Yes (no reply / low conf / TMS fail / abuse)"| D["Set HUMAN_QUEUE; pause bot & reminders"]
    D --> E["Show reason, transcript, masked customer details & timeline"]
    E --> F["Agent claims case (HUMAN_ACTIVE)"]
    F --> G{"Agent outcome"}
    G -->|"Resolve"| H["Validate & execute permitted TMS action (via policy + adapter)"]
    G -->|"Need customer detail"| I["Agent sends message"]
    G -->|"Firm refusal"| J["Close politely / RTO if explicitly confirmed"]
    I --> F
    H --> K["Record action, actor & timeline event"]
    K --> L{"Return to automation?"}
    L -->|"Yes"| M["Explicit release; resume eligible workflow"]
    L -->|"No"| N["Keep human ownership"]
```

### Takeover safety rules

- **Immediate pause:** Takeover immediately halts automated message generation and scheduled reminders.
- **No policy bypass:** Human-initiated TMS actions use the exact same policy engine, idempotency keys, and TMS adapter.
- **Full audit trail:** Record operator ID, timestamp, reason, action taken, and redacted resolution note in `HUMAN_INTERVENTION`.
- **Explicit release:** Automation resumes **only** via an explicit operator action.

## 2. Main console views

| View | Purpose & Key Elements |
|---|---|
| **Command center** | Total open NDRs, contacted, awaiting customer, resolved, rescued, escalated, RTO confirmed, opt-outs, median time-to-resolve, and estimated RTO cost avoided. |
| **NDR work queue** | Fast filters for status, brand, reason code, language, age, attempt number, confidence, opt-out flag, and human owner. |
| **Conversation workspace** | Chronological messages, detected language/script, extracted outcome, missing fields, policy decisions, TMS action status badges (`PENDING`/`UNKNOWN_OUTCOME`/`ACCEPTED`), and takeover/resume controls. |
| **Shipment timeline** | Dual-source timeline visually distinguishing authoritative **TMS events** from **RelayX audit events**. |
| **Human queue** | Prioritized exceptions: no reply after reminder, low confidence, repeated TMS failure, ambiguous refusal, unserviceable pincode, and customer complaints. |
| **Brand configuration** | Per-brand tone, supported languages, allowed actions, reminder policy, and escalation rules. |

## 3. Metric definitions

Exact formulas are displayed clearly in the UI so operations and leadership share a single source of truth:

| Metric | Definition |
|---|---|
| **Contacted** | First outbound message **accepted by the channel provider** (not merely queued). |
| **Resolved** | Conversation reached a terminal outcome and any required TMS write was confirmed. |
| **Rescued** | Shipment has a confirmed recovery action (reattempt, address correction, or prepaid conversion) under the agreed client definition. **Do not count a payment link as paid.** |
| **Rescue rate** | `rescued / eligible NDRs` (always display denominator and time window). |
| **Time to resolve** | Confirmed resolution timestamp minus NDR attempted/ingested timestamp. Report **median** and **p90**. |
| **Estimated RTO cost avoided** | `rescued shipments × configurable RTO cost` (₹150–₹200 from brief). Clearly label as **estimate**, not realized savings. |
| **Cost per rescued shipment** | `(model + messaging + infra cost) / rescued count`. |

## 4. UX & security requirements

- Responsive desktop-first layout tailored for high-volume NDR desk agents.
- Fast filters and searchable AWB with **masked display by default**.
- Clear visual badges for `PENDING`, `RETRY_SCHEDULED`, `UNKNOWN_OUTCOME`, and `HUMAN_REVIEW` actions.
- **Never** expose raw TMS API keys or LLM secrets in the browser.
- Audit exports must be **PII-redacted** and role-controlled.

## Related documents

- [workflow-state-machine.md](workflow-state-machine.md) — `HUMAN_QUEUE` transitions
- [domain-model.md](domain-model.md) — `HUMAN_INTERVENTION` and `SHIPMENT_TIMELINE_EVENT`
- [safety-and-policy.md](safety-and-policy.md) — PII masking and takeover invariants


### Canonical ownership states

The work queue corresponds to `HUMAN_QUEUE`. When an operator claims a case, its conversation status becomes `HUMAN_ACTIVE`; automated replies and reminders remain paused. An explicit release returns it to `ACTIVE` only when the operator has no unresolved in-flight action. The canonical vocabulary is specified in [ADR-004](execution/adr-004-canonical-conversation-states.md).
