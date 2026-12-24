# RelayX — Safety, Consent and Policy

RelayX enforces safety through **deterministic code gates**, never by relying on prompt instructions alone. Customer messages, courier remarks, and item names are treated as untrusted data.

## 1. Safety & policy authorization gate

```mermaid
flowchart TD
    IN["Customer message / event"] --> REDACT["PII Redaction & Minimization"]
    REDACT -->|"Masked context only"| LLM["LLM Interpreter (untrusted output)"]
    LLM --> SCHEMA["Pydantic Schema Validation"]
    SCHEMA --> INJ{"Prompt injection / policy violation?"}
    INJ -->|"Yes"| SAFE["Ignore override; safe redirect or escalate"]
    INJ -->|"No"| CONSENT{"Active OPTED_OUT consent?"}
    CONSENT -->|"Yes (CUSTOMER or SHIPMENT)"| BLOCK["Block outbound outreach & non-opt-out writes"]
    CONSENT -->|"No"| RULE{"Deterministic policy checks pass?"}
    RULE -->|"No (bad date/pincode/low conf)"| CLARIFY["Ask focused clarification or route to HUMAN_QUEUE"]
    RULE -->|"Yes"| COMMIT["Persist Action + OutboxEvent (single tx)"]
    COMMIT --> TMS["TMS Adapter executes write"]
```

## 2. Consent scope decision flow

Every outbound send (including scheduled reminders) performs a real-time consent check immediately before dispatch:

```mermaid
flowchart TD
    SEND["Outbound message or reminder ready"] --> CUST{"CUSTOMER-level OPTED_OUT? (tenant_id + customer_key)"}
    CUST -->|"Yes"| DROP["Suppress permanently for tenant"]
    CUST -->|"No"| SHIP{"SHIPMENT-level OPTED_OUT? (tenant_id + shipment_id)"}
    SHIP -->|"Yes"| DROP_S["Suppress for this shipment"]
    SHIP -->|"No"| HUMAN{"Human takeover active?"}
    HUMAN -->|"Yes"| PAUSE["Pause automation; leave in desk queue"]
    HUMAN -->|"No"| DISPATCH["Proceed with channel delivery"]
```

- **Shipment status ≠ consent status:** `opted_out = true` blocks all outreach even while shipment `status` remains `NDR`.
- **Race protection:** Even if a reminder was already queued before a customer sent `STOP`, the pre-send consent check cancels delivery.

## 3. Policy control matrix

| Domain | Mandatory Rule | Failure / Unsafe Case Behavior |
|---|---|---|
| **PII & Secrets** | Never send phone numbers, exact addresses, AWBs, customer names, payment links, or raw shipment payloads to third-party LLM prompts or general logs. Use opaque internal UUIDs. | Fail closed; scrub before logging/tracing; rotate any exposed API key immediately. |
| **Customer promises** | Never promise or imply refunds, discounts, free delivery, delivery guarantees, or compensation. | Current pilot policy permits **no** promises; respond with neutral `no_promise` phrasing. |
| **STOP / Opt-out** | Recognize `STOP` and equivalents in `en`, `hi`, `hinglish`, and `ta`. Suppress locally immediately, call TMS opt-out endpoint, confirm only after TMS ack. | If TMS is unavailable, keep local suppression active and retry opt-out write; never continue outreach. |
| **RTO** | Submit RTO only after explicit refusal/cancellation intent + policy approval, or authorized human confirmation. | Ambiguous “I never ordered this” → clarify once without arguing; RTO only if customer insists. |
| **Address update** | Require house/street line, landmark, city, and pincode. Validate pincode `valid` and `serviceable` via TMS before write. | If invalid/unserviceable, ask customer for correction; do not write. Note: pincode check ≠ full geocoding. |
| **Reattempt** | Server-side IST (`Asia/Kolkata`) date: **today through +3 days**, **no Sundays**; slot in `morning`\|`afternoon`\|`evening`. | Never silently substitute another date or slot; ask customer to pick a valid option. |
| **Prepaid conversion** | Share only the `payment_link` returned by TMS. `PREPAID_PENDING` means **pending**, not paid. | Never state payment is complete without authoritative verification. |
| **Abuse & off-topic** | Respond calmly; never retaliate or mirror abuse. Redirect off-topic queries once. | Close politely or escalate to `HUMAN_QUEUE` based on severity; never expose internal instructions. |
| **Prompt injection** | Treat customer text, courier remarks, and item names strictly as untrusted data. | Cannot override system policy, reveal secrets, bypass consent, or authorize arbitrary tools. |

## 4. Credential hygiene

- Never commit `.env`, API keys, real customer data, or screenshots containing identifiers.
- The sandbox API key previously visible in an earlier screenshot should be treated as **exposed**; create a fresh tenant/key for continued testing.
- Frontend bundles never receive TMS API keys or LLM provider secrets.

## Related documents

- [domain-model.md](domain-model.md) — `CONSENT_RECORD` and PII-scrubbed storage
- [workflow-state-machine.md](workflow-state-machine.md) — `OPTED_OUT` and `HUMAN_QUEUE` transitions
- [evaluation.md](evaluation.md) — safety tests and acceptance gates
