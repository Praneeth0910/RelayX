# RelayX — System Architecture

**Architecture style:** Modular monolith + independently scalable background workers  
**Status:** Proposed pre-build baseline; adapt only when sandbox evidence requires it.

For the consolidated diagram gallery, see [diagrams.md](diagrams.md).

## 1. Design principles

1. **TMS is authoritative for shipment state**; RelayX is authoritative for conversations, workflow state, consent intent, and the action ledger.
2. **LLM is an interpreter, not an unrestricted actor** — it extracts intent/entities and drafts replies, but cannot call the TMS directly.
3. **Every external side effect is durable** — represented by an `Action` with a stable `Idempotency-Key` and transactional `OutboxEvent`.
4. **Webhooks are hints, not the sole source of truth** — polling reconciles dropped events through the exact same deduplication path.
5. **Consent and shipment lifecycle are separate** — `opted_out` blocks outreach without closing or mutating the shipment's NDR status.
6. **Zero PII in third-party LLM prompts or logs** — opaque internal IDs and masked context only.
7. **Human takeover is a first-class state** — pauses automation and reminders immediately until explicitly released.

## 2. System context and end-to-end architecture

```mermaid
flowchart LR
    C["Customer"] <-->|"WhatsApp-style web chat"| UI["Customer Chat UI"]
    OPS["Human NDR Desk"] <--> CON["Ops Console"]
    UI <--> API["RelayX API"]
    CON <--> API
    CON -->|"Takeover / release"| ORCH["Conversation Orchestrator"]
    API <--> ORCH

    TMS["Delhivery TMS API"]
    TMS -->|"Webhook events"| WH["Webhook Receiver"]
    POLL["Polling Worker"] -->|"Fallback fetch"| TMS
    WH --> Q["Event Queue / Outbox"]
    POLL --> Q
    Q --> ORCH

    ORCH <--> DB[("PostgreSQL")]
    ORCH <--> REDIS[("Redis: rate limits / short-lived state")]
    ORCH <--> LLM["LLM: NLU & response drafting"]
    ORCH --> POLICY["Deterministic Policy & Validation"]
    POLICY --> ADAPTER["TMS Adapter"]
    ADAPTER -->|"Idempotent writes"| TMS

    ORCH --> OBS["Logs, Metrics & Traces"]
    API --> OBS
```

### Logical component responsibilities

| Component | Responsibility |
|---|---|
| **API / Web channel** | Customer chat endpoints, evaluation hooks (flag-gated), operator APIs, and SSE live updates. |
| **Webhook receiver** | Validates incoming event shape, persists/deduplicates, and acknowledges quickly. |
| **Polling worker** | Pages through open NDRs with checkpoint + overlap window; reconciles missed webhooks. |
| **Event normalizer** | Maps raw TMS payloads to the canonical internal `NdrEvent` model. |
| **Workflow orchestrator** | Creates/advances per-shipment conversations; schedules single reminder and escalations. |
| **Conversation intelligence** | Language detection (`en`/`hi`/`hinglish`/`ta`), intent/entity extraction, structured output, draft reply. |
| **Policy engine** | Deterministic gate for allowed actions, IST dates/slots, pincode serviceability, consent, confidence, and brand rules. |
| **TMS adapter** | Sole gateway to Delhivery TMS; owns auth, shared rate limiter, retries, pagination, and typed methods. |
| **Action / outbox worker** | Claims durable outbox jobs and executes customer message deliveries or TMS writes with idempotency keys. |
| **Reconciliation worker** | Verifies `UNKNOWN_OUTCOME` writes via `GET /v1/shipments/{awb}` and timeline inspection. |
| **PostgreSQL** | Durable domain state, messages, consent, actions, action attempts, audit timeline, and outbox. |
| **Redis** | Shared rate-limit coordination, short-lived locks/cache, and worker wake-up/transport. |
| **Ops console** | Live command center, filterable queue, conversation viewer, takeover controls, dual timeline, and metrics. |

## 3. Customer conversation to TMS write-back sequence

Both outbound customer messages and TMS writes follow the **transactional outbox pattern**: the domain record and outbox job are committed in the **same PostgreSQL transaction** before any asynchronous dispatch.

```mermaid
sequenceDiagram
    autonumber
    participant T as Delhivery TMS
    participant R as RelayX Ingestion
    participant O as Orchestrator
    participant L as Language Model
    participant P as Policy Engine
    participant D as Database (Tx + Outbox)
    participant W as Outbox Worker
    participant CH as Customer Channel (Web / WhatsApp-style)
    participant C as Customer

    T-->>R: NDR webhook or polling result
    R->>D: Deduplicate + persist NDR event (single tx)
    R->>O: Enqueue conversation job
    O->>D: Load shipment, brand and conversation state
    O->>L: Send masked context + allowed intent schema
    L-->>O: Intent + extracted fields + draft reply
    O->>P: Validate intent, fields, consent and business rules
    P-->>O: Approved action or clarification required
    O->>D: Persist outbound message + outbox job (single tx)
    W->>D: Claim outbox job
    W->>CH: Deliver clarification / confirmation prompt
    CH->>C: Render message to customer
    C-->>CH: Customer confirmation or correction
    CH-->>O: Forward inbound customer reply
    O->>P: Revalidate confirmed action
    P->>D: Persist action + idempotency key + outbox job (single tx)
    W->>D: Claim action outbox job
    W->>T: TMS write through adapter (with idempotency key)
    T-->>W: Write result (accepted / rejected / timeout)
    W->>D: Store attempt result + timeline event
    O->>D: Persist outcome message + outbox job (single tx)
    W->>CH: Deliver only the outcome TMS accepted
    CH->>C: Render confirmed outcome
    O->>D: Update conversation status and metrics
```

**Critical invariant:** A customer-facing success message is sent **only after** the TMS write is accepted and recorded. For prepaid conversion, `PREPAID_PENDING` and a payment link do **not** confirm payment.

## 4. AI and trust boundary

```mermaid
flowchart LR
    RAW["Raw Message / Courier Remark / Shipment"] --> SCRUB["PII Redaction & Minimization"]
    SCRUB -->|"Masked context + opaque IDs"| LLM["LLM Interpreter"]
    LLM -->|"Constrained JSON"| SCHEMA["Pydantic Schema Check"]
    SCHEMA --> POLICY["Deterministic Policy Engine"]
    POLICY -->|"Rejected / Low confidence"| CLARIFY["Ask Clarification or Escalate"]
    POLICY -->|"Approved"| OUTBOX["PostgreSQL Action + Outbox"]
    OUTBOX --> TMS["TMS Adapter"]
```

- **Allowed in LLM context:** `reason_code`, scrubbed `courier_remark`, brand policy rules, language hint, and redacted conversation turns.
- **Forbidden in LLM context:** phone number, AWB, exact address, customer name, payment link, API keys, or raw shipment JSON.
- **LLM output contract:** constrained JSON with `intent`, `entities`, `language`/`script`, `confidence`, `missing_fields`, `proposed_action`, and `customer_safe_reply`.

## 5. Reliability guarantees

| Concern | Design Mechanism |
|---|---|
| **Rate limiting** | Global per-API-key token bucket / sliding window in Redis. Safe target **24 req/min**, hard ceiling **30 req/min**. |
| **HTTP 429** | Honor `Retry-After` header globally across API and workers. |
| **Transient 5xx / network errors** | Reads may use bounded exponential backoff with full jitter. Ambiguous writes enter `UNKNOWN_OUTCOME`; retry only when endpoint-specific evidence proves no effect and provider retry semantics are established. |
| **Validation 4xx** | Never retry automatically (except 429); surface actionable error or escalate to ops. |
| **Pagination durability** | Persist `page`/`next_page` checkpoint; resume safely and deduplicate overlapping records. |
| **Write atomicity** | Commit `Action` + `OutboxEvent` in a single PostgreSQL transaction. |
| **Idempotency** | Same logical action always reuses the same `Idempotency-Key` and immutable `payload_hash`. |
| **Lost response / timeout** | Transition to `UNKNOWN_OUTCOME` → `RECONCILING` using fresh, correlated, endpoint-specific evidence before deciding to escalate. An unchanged/stale projection does not prove no effect. Never invent success or mint a new key. |
| **Circuit breaking** | Slow polling and pause non-critical writes during sustained TMS outages; keep consent suppression active. |

## 6. Evaluation endpoints

Keep these exact competition contracts, gated behind `ENABLE_EVAL_ENDPOINTS=true`:

| Method | Path | Request Body | Response Body |
|---|---|---|---|
| `POST` | `/api/eval/conversations` | `{"awb", "tms_api_key"}` | `{"conversation_id", "messages": [{"text"}]}` |
| `POST` | `/api/eval/conversations/{id}/messages` | `{"text"}` | `{"messages": [{"text"}]}` |

The `tms_api_key` supplied to evaluation routes is used server-side only and must **never** be logged, persisted in plaintext, or returned.

## 7. Deployment shape & scaling path

For the initial build and pilot: one **FastAPI** backend image (serving API and running one or more worker processes), one **Next.js** frontend, **PostgreSQL**, and **Redis**.

If measured load requires scaling beyond the pilot:
1. Replace Redis job signaling with a durable broker (e.g., SQS / RabbitMQ / Kafka).
2. Split workers by workload (webhook ingestion, polling, conversation agent, action execution, reconciliation).
3. Add PostgreSQL read replicas and partition high-volume `message`, `shipment_timeline_event`, and `action_attempt` tables.

## Related documents

- [tms-integration-spec.md](tms-integration-spec.md) — exact endpoint contracts and resilience
- [domain-model.md](domain-model.md) — database entities, constraints, and invariants
- [safety-and-policy.md](safety-and-policy.md) — PII, consent, and prompt-injection rules
- [deployment-and-observability.md](deployment-and-observability.md) — deployment diagram, alerts, and runbooks
