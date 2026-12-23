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
    participant D as Database / Outbox
    participant C as Customer
    T-->>R: NDR webhook or polling result
    R->>D: Deduplicate + persist NDR event
    R->>O: Enqueue conversation job
    O->>D: Load shipment, brand and conversation state
    O->>L: Send masked context + allowed intent schema
    L-->>O: Intent + extracted fields + draft reply
    O->>P: Validate intent, fields, consent and business rules
    P-->>O: Approved action or clarification required
    O->>C: Ask clarification / confirm proposed resolution
    C-->>O: Customer confirmation or correction
    O->>P: Revalidate confirmed action
    P->>D: Persist action + idempotency key in outbox
    P->>T: TMS write through adapter
    T-->>P: Write result
    P->>D: Store result + timeline event
    O->>C: Confirm only the outcome TMS accepted
    O->>D: Update conversation status and metrics
```

A customer-facing success message must be sent only after the corresponding TMS write is accepted and the result is recorded. For prepaid conversion, `PREPAID_PENDING` and a payment link do **not** mean payment is complete.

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

`OPTED_OUT` is a consent state that blocks all further outbound messages. It is not the same as `RTO_CONFIRMED` and does not automatically close the shipment's NDR lifecycle. Human takeover pauses automated customer messaging until control is explicitly returned.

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
    BRAND ||--o{ SHIPMENT : configures
    SHIPMENT ||--o{ NDR_EVENT : has
    SHIPMENT ||--o{ CONVERSATION : may_have
    CONVERSATION ||--o{ MESSAGE : contains
    CONVERSATION ||--o{ CONVERSATION_OUTCOME : produces
    CONVERSATION ||--o{ HUMAN_INTERVENTION : may_escalate_to
    SHIPMENT ||--o{ SHIPMENT_TIMELINE_EVENT : records
    SHIPMENT ||--o{ ACTION : receives
    ACTION ||--o| OUTBOX_EVENT : dispatches_through
    TENANT ||--o{ CONSENT_RECORD : scopes
    SHIPMENT ||--o{ CONSENT_RECORD : subject_of
    TENANT {
      uuid id PK
      string name
    }
    BRAND {
      uuid id PK
      uuid tenant_id FK
      string name
      json config
    }
    SHIPMENT {
      uuid id PK
      uuid brand_id FK
      string awb
      string status
      string payment_mode
    }
    NDR_EVENT {
      uuid id PK
      uuid shipment_id FK
      string reason_code
      datetime occurred_at
    }
    CONVERSATION {
      uuid id PK
      uuid shipment_id FK
      string state
      string language
      boolean human_owned
    }
    MESSAGE {
      uuid id PK
      uuid conversation_id FK
      string direction
      text masked_body
    }
    ACTION {
      uuid id PK
      uuid shipment_id FK
      string action_type
      string idempotency_key
      string status
    }
    OUTBOX_EVENT {
      uuid id PK
      uuid action_id FK
      string status
      int attempts
    }
    SHIPMENT_TIMELINE_EVENT {
      uuid id PK
      uuid shipment_id FK
      string event_type
      datetime occurred_at
    }
    CONVERSATION_OUTCOME {
      uuid id PK
      uuid conversation_id FK
      string outcome_type
    }
    CONSENT_RECORD {
      uuid id PK
      uuid tenant_id FK
      uuid shipment_id FK
      string consent_state
    }
    HUMAN_INTERVENTION {
      uuid id PK
      uuid conversation_id FK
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
