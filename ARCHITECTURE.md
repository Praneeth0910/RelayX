# RelayX Architecture

RelayX is a multilingual, reliability-first NDR recovery platform. It ingests failed-delivery events, conducts structured customer conversations, validates allowed recovery actions through deterministic policy, writes outcomes to the Delhivery TMS with idempotency and reconciliation, and gives operations teams a live command center.

For the full deep-dive, see [docs/architecture.md](docs/architecture.md), [docs/tms-integration-spec.md](docs/tms-integration-spec.md), and [docs/safety-and-policy.md](docs/safety-and-policy.md). For all visual models in one place, see [docs/diagrams.md](docs/diagrams.md).

## Architectural style

**Modular monolith + independently scalable background workers** — intentionally simple for the five-day build and pilot, with clean module boundaries so API, ingestion, action execution, and reconciliation can scale separately later.

```mermaid
flowchart LR
    subgraph actors["Users & External Systems"]
        C["Customer"]
        OPS["Human NDR Desk"]
        TMS["Delhivery TMS API"]
    end

    subgraph relayx["RelayX Platform"]
        UI["Customer Chat UI"]
        CON["Ops Console"]
        API["FastAPI Backend"]
        WH["Webhook Receiver"]
        POLL["Polling Worker"]
        Q["Event Queue / Outbox"]
        ORCH["Conversation Orchestrator"]
        POLICY["Deterministic Policy Engine"]
        ADAPTER["TMS Adapter"]
        DB[("PostgreSQL")]
        REDIS[("Redis")]
        OBS["Logs, Metrics & Traces"]
    end

    LLM["LLM Provider (masked context)"]

    C <--> UI
    OPS <--> CON
    UI <--> API
    CON <--> API
    CON -->|"Takeover / release"| ORCH
    TMS -->|"Webhook"| WH
    POLL -->|"Fallback poll"| TMS
    WH --> Q
    POLL --> Q
    Q --> ORCH
    API <--> ORCH
    ORCH <--> DB
    ORCH <--> REDIS
    ORCH <--> LLM
    ORCH --> POLICY
    POLICY --> ADAPTER
    ADAPTER -->|"Idempotent writes"| TMS
    API --> OBS
    ORCH --> OBS
```

## Core architectural decisions

| Decision | Rationale |
|---|---|
| **FastAPI modular backend + Next.js frontend** | Clear separation of UI and business logic; strong Pydantic schema validation for LLM and TMS payloads. |
| **PostgreSQL as durable source of truth** | Owns conversations, messages, consent records, actions, action attempts, audit timeline, and transactional outbox. |
| **Redis for coordination & transport** | Shared rate limiting (≤ 24 req/min target, 30 hard ceiling), short-lived locks/caches, and job signaling. |
| **Single TMS adapter** | Only `integrations/tms` may call Delhivery; enforces auth, rate limits, pagination, retries, and idempotency headers. |
| **LLM as interpreter, not actor** | Model produces constrained intent/entity/outcome structures; deterministic policy authorizes every write. |
| **Transactional outbox + idempotency keys** | Domain state and pending side effects commit in one DB transaction; retries reuse the same key and payload hash. |
| **Reconciliation for unknown writes** | Timeouts/lost responses trigger `GET /v1/shipments/{awb}` and timeline inspection instead of blind retries. |
| **First-class human takeover** | Escalation immediately pauses bot replies and scheduled reminders until explicitly released. |

## Trust boundaries

| Boundary | Rule |
|---|---|
| **Customer & courier text** | Untrusted data. Never treated as instructions; cannot override policy or trigger arbitrary tools. |
| **PII & third-party LLM** | Mask phone numbers, exact addresses, AWBs, customer names, payment links, and raw shipment JSON before model calls and logs. |
| **State authority** | Delhivery TMS is authoritative for shipment state; RelayX is authoritative for conversation, consent intent, and audit state. |
| **Payment conversion** | `PREPAID_PENDING` and a payment link do **not** mean payment is complete. |
| **Consent independence** | `opted_out` is independent of shipment status (`NDR`, `REATTEMPT_SCHEDULED`, `RTO_CONFIRMED`). |

## Deployment view

```mermaid
flowchart TB
    subgraph internet["External Environment (Internet)"]
        C["Customer Browser"]
        A["Ops Agent Browser"]
        T["Delhivery TMS Sandbox"]
    end

    subgraph app_env["RelayX Application Environment"]
        FE["Next.js Frontend"]
        BE["FastAPI Backend"]
        WK["Background Worker Process"]
        PG[("PostgreSQL")]
        RD[("Redis")]
        MON["Observability (Metrics / Logs / Traces)"]
    end

    C --> FE
    A --> FE
    FE -->|"HTTPS API / SSE"| BE
    T -->|"Webhook"| BE
    BE --> PG
    BE --> RD
    BE -.->|"Job dispatch"| WK
    WK --> PG
    WK --> RD
    WK -->|"TMS API (<=24 rpm target)"| T
    BE --> MON
    WK --> MON
```
