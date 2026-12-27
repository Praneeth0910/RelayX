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
    INJ -->|"No"| KIND{"Communication or operational action?"}
    KIND -->|"Outbound communication"| CONSENT{"Active OPTED_OUT consent?"}
    CONSENT -->|"Yes (CUSTOMER or SHIPMENT)"| BLOCK["Suppress outbound message/reminder"]
    CONSENT -->|"No"| SEND["Dispatch message after takeover check"]
    KIND -->|"Operational TMS action"| AUTH{"Separate explicit action authorization?"}
    AUTH -->|"No"| CLARIFY["Clarify or route to HUMAN_QUEUE"]
    AUTH -->|"Yes"| RULE{"Deterministic action policy checks pass?"}
    RULE -->|"No (bad date/pincode/low conf)"| CLARIFY
    RULE -->|"Yes"| COMMIT["Persist Action + OutboxEvent (single tx)"]
    COMMIT --> TMS["TMS Adapter executes write"]
```

## Address privacy boundary — before interpretation

Address-shaped customer content is untrusted PII and must be withheld before any conversation interpreter or model call. The detector is a deterministic, local safety gate; an LLM redactor is not a fallback authorization to pass uncertain text onward.

- Screen inbound customer text before redaction, encryption or persistence. The screen includes known address markers and bounded address-shaped clauses embedded in otherwise ordinary sentences; wrappers include contractions (for example, "I'm at 42 Example Road, Sample City"), location descriptions ("We are located at 42 Example Road, Sample City"), direct-visit phrasing ("You can visit 42 Example Road, Sample City"), and "I'll be there at" clauses. It also covers a house/street/locality/city sequence where the comma between street and city is omitted. A message does not need to consist only of an address to be sensitive.
- When address content is detected, persist only the fixed `[ADDRESS_CONTENT_WITHHELD]` placeholder, set the server-derived `ADDRESS_BLOCKED` classification, and retain no body ciphertext for that message.
- Re-screen the persisted text at the committed worker claim boundary. This protects against older rows that were stored before a detector improvement or arrived through an alternate ingestion path. An address-blocked claim must not reach `process_customer_turn`, an interpreter, `complete_json`, a provider adapter or TMS.
- Route the turn to `HUMAN_QUEUE` using the fixed multilingual privacy handoff. It creates no automated proposal, operational Action, TMS dispatch, Attempt or Permit. The outbound claim guard permits only the exact fixed address handoff for an unassigned `HUMAN_QUEUE` conversation; generic automation, assigned/HUMAN_ACTIVE conversations and customer STOP suppression remain blocked.
- Detector exceptions and unknown/unclassified scripts fail closed. Landmark or institution mentions without an address-shaped numeric locality are not sufficient by themselves; retain negative controls to limit false positives. A false positive is handled by a human, not by weakening the privacy gate.

The detector is deliberately a finite, testable pattern set, not general-purpose geocoding or a proof that every possible address form can be recognized. Maintain unit canaries for natural-language prefix/suffix/multi-sentence wrappers and multilingual/transliterated forms, plus authenticated PostgreSQL API/claim tests proving placeholder-only persistence, zero interpreter/provider calls, no Action/dispatch creation, and STOP priority. M5 privacy approval remains separate from passing these implementation tests.

## 2. Consent scope decision flow

Communication consent applies to outbound customer messages, not operational TMS authorization. Every outbound send (including scheduled reminders) performs a real-time consent check immediately before dispatch:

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
- **Queued communication suppression:** If STOP is received before a queued message/reminder dispatches, atomically suppress that communication. An already-dispatched external message cannot be promised canceled.
- **Operational authorization is separate:** A previously confirmed operational action remains authorized when consent changes; STOP does not cancel it or convert it into RTO. STOP creates its own TMS opt-out action. Any new operational action requires its own explicit authorization and deterministic policy decision.
- **Human takeover:** pauses automated communication and new bot-originated actions; it does not retroactively revoke a committed external request.

## 3. Policy control matrix

| Domain | Mandatory Rule | Failure / Unsafe Case Behavior |
|---|---|---|
| **PII & Secrets** | Never send phone numbers, exact addresses, AWBs, customer names, payment links, or raw shipment payloads to third-party LLM prompts or general logs. Use opaque internal UUIDs. | Fail closed; scrub before logging/tracing; rotate any exposed API key immediately. |
| **Customer promises** | Never promise or imply refunds, discounts, free delivery, delivery guarantees, or compensation. | Current pilot policy permits **no** promises; respond with neutral `no_promise` phrasing. |
| **STOP / Opt-out** | Recognize `STOP` and equivalents in `en`, `hi`, `hinglish`, and `ta`. Persist local suppression immediately, enqueue the separate TMS opt-out action, and confirm TMS acceptance only after acknowledgement. | If the TMS outcome is ambiguous, keep local suppression active and reconcile endpoint-specific evidence. Retry only when no effect and safe same-key retry are established; otherwise route to human review. Never continue outreach. |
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
