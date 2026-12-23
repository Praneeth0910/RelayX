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
    CONTACT_PENDING --> REMINDER_SENT: no response
    REMINDER_SENT --> ACTIVE: customer replies
    REMINDER_SENT --> HUMAN_QUEUE: still no response after one reminder
    ACTIVE --> NEEDS_CLARIFICATION: missing / ambiguous details
    NEEDS_CLARIFICATION --> ACTIVE: details received
    ACTIVE --> AWAITING_CONFIRMATION: proposed resolution ready
    AWAITING_CONFIRMATION --> ACTIVE: customer changes details
    AWAITING_CONFIRMATION --> ACTION_PENDING: customer confirms
    ACTION_PENDING --> RESOLVED: TMS write accepted
    ACTION_PENDING --> HUMAN_QUEUE: repeated / unresolved TMS failure
    ACTIVE --> HUMAN_QUEUE: customer asks for person / complex case
    ACTIVE --> CLOSED_REFUSED: firm refusal / polite close
    ACTIVE --> OPTED_OUT: STOP or equivalent opt-out
    CONTACT_PENDING --> OPTED_OUT: STOP or equivalent opt-out
    REMINDER_SENT --> OPTED_OUT: STOP or equivalent opt-out
    HUMAN_QUEUE --> ACTIVE: agent returns control to bot
    HUMAN_QUEUE --> RESOLVED: agent completes resolution
    HUMAN_QUEUE --> CLOSED_REFUSED: agent closes as refused
    RESOLVED --> [*]
    CLOSED_REFUSED --> [*]
    OPTED_OUT --> [*]
```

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
    DISPATCHING --> RETRY_SCHEDULED: TMS 429 / transient 5xx
    DISPATCHING --> UNKNOWN_OUTCOME: network timeout / connection reset
    RETRY_SCHEDULED --> DISPATCHING: backoff elapsed
    RETRY_SCHEDULED --> HUMAN_REVIEW: retry budget exhausted
    UNKNOWN_OUTCOME --> RECONCILING: reconciliation job queries TMS state
    RECONCILING --> ACCEPTED: TMS state reflects write
    RECONCILING --> RETRY_SCHEDULED: TMS state unchanged; safe to retry
    RECONCILING --> HUMAN_REVIEW: state mismatch or max reconcile attempts
    REJECTED --> HUMAN_REVIEW: requires ops intervention
    ACCEPTED --> [*]
    HUMAN_REVIEW --> [*]
```

**Idempotency & reconciliation:** Every TMS write carries a deterministic `idempotency_key`. When a write ends in `UNKNOWN_OUTCOME` (e.g., timeout), the worker does **not** blindly retry or report success; it transitions to `RECONCILING` to inspect TMS state first.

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

```mermaid
erDiagram
    TENANT ||--o{ BRAND : owns
    TENANT ||--o{ SHIPMENT : isolates
    TENANT ||--o{ CONVERSATION : isolates
    TENANT ||--o{ ACTION : isolates
    TENANT ||--o{ CONSENT_RECORD : scopes
    BRAND ||--o{ SHIPMENT : configures
    SHIPMENT ||--o{ NDR_EVENT : has
    SHIPMENT ||--o{ CONVERSATION : may_have
    CONVERSATION ||--o{ MESSAGE : contains
    CONVERSATION ||--o{ CONVERSATION_OUTCOME : produces
    CONVERSATION ||--o{ HUMAN_INTERVENTION : may_escalate_to
    SHIPMENT ||--o{ SHIPMENT_TIMELINE_EVENT : records
    SHIPMENT ||--o{ ACTION : receives
    ACTION ||--o{ ACTION_ATTEMPT : records
    ACTION ||--o| OUTBOX_EVENT : dispatches_through
    SHIPMENT ||--o{ CONSENT_RECORD : subject_of
    TENANT {
      uuid id PK
      string name UK
    }
    BRAND {
      uuid id PK
      uuid tenant_id FK
      string name "UK(tenant_id, name)"
      json config
    }
    SHIPMENT {
      uuid id PK
      uuid tenant_id FK "IDX(tenant_id, status)"
      uuid brand_id FK
      string awb "UK(tenant_id, awb)"
      string status
      string payment_mode
    }
    NDR_EVENT {
      uuid id PK
      uuid tenant_id FK
      uuid shipment_id FK "IDX(shipment_id, occurred_at)"
      string external_event_id "UK(tenant_id, external_event_id)"
      string reason_code
      datetime occurred_at
    }
    CONVERSATION {
      uuid id PK
      uuid tenant_id FK "IDX(tenant_id, state)"
      uuid shipment_id FK "UK(tenant_id, shipment_id)"
      string state
      string language
      boolean human_owned
    }
    MESSAGE {
      uuid id PK
      uuid tenant_id FK
      uuid conversation_id FK "IDX(conversation_id, created_at)"
      string direction
      text masked_body
      datetime created_at
    }
    ACTION {
      uuid id PK
      uuid tenant_id FK "IDX(tenant_id, status)"
      uuid shipment_id FK
      string action_type
      string idempotency_key "UK(tenant_id, idempotency_key)"
      string status
    }
    ACTION_ATTEMPT {
      uuid id PK
      uuid tenant_id FK
      uuid action_id FK "IDX(action_id, attempt_no)"
      int attempt_no
      string outcome "ACCEPTED|REJECTED|RETRY|UNKNOWN"
      int http_status
      string error_code
      datetime attempted_at
    }
    OUTBOX_EVENT {
      uuid id PK
      uuid tenant_id FK "IDX(status, next_attempt_at)"
      uuid action_id FK
      string status
      int attempts
      datetime next_attempt_at
    }
    SHIPMENT_TIMELINE_EVENT {
      uuid id PK
      uuid tenant_id FK
      uuid shipment_id FK "IDX(shipment_id, occurred_at)"
      string event_type
      datetime occurred_at
    }
    CONVERSATION_OUTCOME {
      uuid id PK
      uuid tenant_id FK
      uuid conversation_id FK "UK(conversation_id)"
      string outcome_type
    }
    CONSENT_RECORD {
      uuid id PK
      uuid tenant_id FK "IDX(tenant_id, scope, customer_key)"
      uuid shipment_id FK "nullable when scope=CUSTOMER"
      string scope "CUSTOMER|SHIPMENT"
      string customer_key
      string consent_state "OPTED_IN|OPTED_OUT"
    }
    HUMAN_INTERVENTION {
      uuid id PK
      uuid tenant_id FK
      uuid conversation_id FK "IDX(conversation_id, status)"
      string status
      string assigned_to
    }
```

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
