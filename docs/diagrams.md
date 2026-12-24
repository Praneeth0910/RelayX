# RelayX — Workflow & Architecture Diagrams

This document collects the visual models for the pre-build design. The diagrams use Mermaid and render in GitHub, GitLab, and many Markdown viewers. They are design-level diagrams: implementation details may change during coding, but the responsibilities and safety boundaries should remain.

## 1. System context and end-to-end architecture

```mermaid
flowchart LR
    C[Customer] <-->|WhatsApp-style web chat| UI[Customer Chat UI]
    OPS[Human NDR Desk] <--> CON[Ops Console]
    UI <--> API[RelayX API / Orchestrator]
    CON <--> API
    TMS[Delhivery TMS API]
    TMS -->|Webhook events| WH[Webhook Receiver]
    POLL[Polling Worker] -->|Fallback fetch| TMS
    WH --> Q[Event Queue / Outbox]
    POLL --> Q
    Q --> ORCH[Conversation Orchestrator]
    API <--> ORCH
    ORCH <--> DB[(PostgreSQL)]
    ORCH <--> REDIS[(Redis: rate limits / short-lived state)]
    ORCH --> POLICY[Deterministic Policy & Validation]
    POLICY --> ADAPTER[TMS Adapter]
    ADAPTER -->|Idempotent writes| TMS
    ORCH <--> LLM[LLM: language understanding & response drafting]
    ORCH --> OBS[Logs, Metrics & Traces]
    API --> OBS
    CON -->|Takeover / release| ORCH
```

**Key boundary:** the LLM interprets customer language and drafts replies. It does not directly execute TMS actions. The policy layer validates the requested action, and the TMS adapter performs the write.

## 2. NDR ingestion and resilience workflow

```mermaid
flowchart TD
    A[TMS NDR event occurs] --> B{Webhook received?}
    B -->|Yes| C[Authenticate + validate webhook]
    B -->|No / dropped| D[Scheduled polling worker]
    D --> E[Fetch open NDR pages]
    C --> F[Normalize event]
    E --> F
    F --> G{Already processed?}
    G -->|Yes| H[Ignore duplicate; record metric]
    G -->|No| I[Persist event + outbox record]
    I --> J[Queue conversation job]
    J --> K[Load shipment + brand config]
    K --> L[Start or resume conversation]
    E --> M[Pagination + rate limiter]
    M --> N[Retry 429 using Retry-After; retry transient 5xx with backoff]
    N --> E
```

**Reliability rules:** webhook and polling events converge through the same deduplication path; event persistence precedes asynchronous processing; transient failures are retried with bounded exponential backoff and jitter; writes use idempotency keys; reconciliation checks RelayX state against TMS state.

## 3. Customer conversation to TMS write-back sequence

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

A customer-facing success message must be sent only after the corresponding TMS write is accepted and the result is recorded. Outbound customer messages and TMS writes are both persisted in the same database transaction as their outbox jobs before asynchronous dispatch. For prepaid conversion, `PREPAID_PENDING` and a payment link do **not** mean payment is complete.

## 4. Reason-based conversation routing

```mermaid
flowchart TD
    S[Open NDR received] --> R{Reason code}
    R -->|CUSTOMER_NOT_REACHABLE| NR[Ask preferred contact / delivery availability]
    R -->|FUTURE_DELIVERY_REQUESTED| FD[Offer valid reattempt date and slot]
    R -->|ADDRESS_ISSUE| AD[Collect house / street, landmark, city, pincode]
    R -->|COD_NOT_READY| COD[Offer prepaid option; no discount or pressure]
    R -->|CUSTOMER_REFUSED| RF[Clarify once; distinguish mistaken refusal from firm refusal]
    NR --> V[Validate response and constraints]
    FD --> V
    AD --> PC[Check pincode validity and serviceability]
    PC --> V
    COD --> PP[Customer chooses prepaid?]
    PP -->|Yes| V
    PP -->|No| V
    RF --> DEC{Customer insists on refusal?}
    DEC -->|Yes| RTO[Confirm RTO intent and submit RTO]
    DEC -->|No / unclear| V
    V --> CONF{Enough information and explicit confirmation?}
    CONF -->|No| ASK[Ask one focused follow-up]
    ASK --> V
    CONF -->|Yes| ACT[Policy-gated TMS action]
    ACT --> RESULT{TMS accepted?}
    RESULT -->|Yes| DONE[Confirm accepted outcome to customer]
    RESULT -->|No| HUMAN[Explain delay safely; retry / route to human]
    DONE --> CLOSE[Close or await final delivery result]
```

## 5. Conversation lifecycle and safety exits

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
    NDR_RECEIVED --> OPTED_OUT: STOP
    CONTACT_PENDING --> OPTED_OUT: STOP
    ACTIVE --> OPTED_OUT: STOP
    REMINDER_SENT --> OPTED_OUT: STOP
    NEEDS_CLARIFICATION --> OPTED_OUT: STOP
    AWAITING_CONFIRMATION --> OPTED_OUT: STOP
    ACTION_PENDING --> OPTED_OUT: STOP
    HUMAN_QUEUE --> OPTED_OUT: STOP
    HUMAN_ACTIVE --> OPTED_OUT: STOP
    RESOLVED --> [*]
    CLOSED_REFUSED --> [*]
    OPTED_OUT --> [*]
```

The canonical conversation status vocabulary and terminal/active distinction are defined in [ADR-004](execution/adr-004-canonical-conversation-states.md). Action uncertainty (`UNKNOWN_OUTCOME`, `RECONCILING`) is modeled separately from conversation status.

`OPTED_OUT` is a consent state that blocks all further outbound messages. Consent scope is explicit:
- **Customer-level opt-out** (`scope = CUSTOMER`, keyed by `tenant_id` + customer phone/contact): blocks outbound automation across all current and future shipments for that customer within the tenant.
- **Shipment-level opt-out** (`scope = SHIPMENT`, keyed by `tenant_id` + `shipment_id`): blocks outbound automation only for that specific shipment's NDR conversation.

`OPTED_OUT` is not the same as `RTO_CONFIRMED` and does not automatically close the shipment's NDR lifecycle. Human takeover pauses automated customer messaging until control is explicitly returned.

## 5b. Action lifecycle (unknown outcomes, retries & reconciliation)

```mermaid
stateDiagram-v2
    [*] --> PENDING: action + outbox persisted
    PENDING --> DISPATCHING: worker claims outbox job
    DISPATCHING --> ACCEPTED: TMS 2xx accepted
    DISPATCHING --> REJECTED: TMS 4xx validation / business error
    DISPATCHING --> RETRY_SCHEDULED: endpoint contract proves request was not applied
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

**Idempotency & reconciliation:** Every TMS write carries a deterministic `idempotency_key`. When a write ends in `UNKNOWN_OUTCOME` (e.g., timeout or ambiguous `5xx`), the worker does **not** blindly retry or report success; it transitions to `RECONCILING` and requires endpoint-specific positive evidence or proven no-effect evidence plus safe provider retry semantics. An unchanged state is not proof of failure. See [ADR-002](execution/adr-002-durable-action-execution.md) for action-specific evidence and worker fencing.

## 6. Human takeover in the operations console

```mermaid
flowchart TD
    A[Conversation active] --> B{Escalation condition?}
    B -->|No| C[Bot continues within approved playbook]
    B -->|Yes| D[Set HUMAN_QUEUE; pause bot messages]
    D --> E[Show reason, transcript, masked customer details, shipment timeline]
    E --> F[Agent reviews and takes ownership]
    F --> G{Agent outcome}
    G -->|Resolve| H[Validate and execute permitted TMS action]
    G -->|Need customer detail| I[Agent sends message]
    G -->|Firm refusal| J[Close politely / RTO if explicitly confirmed]
    I --> F
    H --> K[Record action, actor and timeline]
    K --> L{Return to automation?}
    L -->|Yes| M[Release takeover; resume eligible workflow]
    L -->|No| N[Keep human ownership]
    C --> A
```

## 7. Core data relationships (conceptual ER diagram)

**ADR-001:** A shipment may have many NDR events. Each NDR event may have multiple historical conversations, but only one active conversation at a time.

```mermaid
erDiagram
    TENANT ||--o{ BRAND : owns
    TENANT ||--o{ CUSTOMER_REFERENCE : identifies
    TENANT ||--o{ SHIPMENT : manages
    BRAND ||--o{ SHIPMENT : configures
    CUSTOMER_REFERENCE ||--o{ SHIPMENT : associated_with
    SHIPMENT ||--o{ NDR_EVENT : experiences
    NDR_EVENT ||--o{ CONVERSATION : initiates
    CONVERSATION ||--o{ MESSAGE : contains
    CONVERSATION ||--o{ CONVERSATION_OUTCOME : produces
    CONVERSATION ||--o{ HUMAN_INTERVENTION : escalates_to
    CONVERSATION ||--o{ ACTION : proposes
    SHIPMENT ||--o{ ACTION : receives
    ACTION ||--o{ ACTION_ATTEMPT : records
    ACTION ||--o{ OUTBOX_EVENT : dispatches
    SHIPMENT ||--o{ SHIPMENT_TIMELINE_EVENT : records
    CUSTOMER_REFERENCE ||--o{ CONSENT_RECORD : has
    TENANT ||--o{ AUDIT_EVENT : records
```

The physical PostgreSQL schema, including tenant-safe composite foreign keys, partial unique indexes and transaction boundaries, is specified in [database-schema.md](database-schema.md).

## 8. Deployment view (initial competition setup)

```mermaid
flowchart TB
    subgraph internet["Internet"]
      C[Customer Browser]
      A[Ops Agent Browser]
      T[Delhivery TMS Sandbox]
    end
    subgraph app_env["App Environment"]
      FE[Next.js Frontend]
      BE[FastAPI Backend]
      WK[Worker Process]
      PG[(PostgreSQL)]
      RD[(Redis)]
      MON[Metrics / Logs / Traces]
    end
    C --> FE
    A --> FE
    FE -->|HTTPS API| BE
    T -->|Webhook| BE
    BE --> PG
    BE --> RD
    BE --> WK
    WK --> PG
    WK --> RD
    WK -->|TMS API| T
    BE --> MON
    WK --> MON
```

For the first implementation, the worker may run as a separate process in the same deployment environment. Keep the interface separable so it can move to a managed queue/worker service later.

## Diagram maintenance

- Update these diagrams whenever API contracts, state transitions, or service boundaries change.
- Keep the workflow state machine in sync with `workflow-state-machine.md`.
- Keep the ER diagram in sync with the actual database migrations once implementation begins.
- Treat all diagrams as design artifacts, not proof that a feature has already been implemented.
