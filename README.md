# RelayX

**Multilingual, reliability-first NDR recovery and operations platform**

RelayX helps delivery operations recover eligible non-delivery reports (NDRs) through structured multilingual customer conversations, deterministic policy validation, reliable TMS write-back with idempotency and reconciliation, and a human-supervised operations console.

> **Core philosophy:** AI understands the customer. Deterministic policy decides what is allowed. Durable workflows execute actions. The TMS remains authoritative for shipment state.

## Current phase

Phase 0 and Phase 1 are merged to main. Phase 1 established the FastAPI backend, PostgreSQL tenant isolation/RLS, durable action schema, migrations, health/readiness endpoints and its 36-test CI baseline.

**Phase 2A — read-only TMS client** is merged through [PR #6](https://github.com/Praneeth0910/RelayX/pull/6). The current increment is Phase 2B contract and schema design on `phase/2b-ingestion-contract-gate`; no NDR poller or webhook receiver is enabled. The first increment is a read-only TMS client and offline contract suite; it does not make live TMS calls or writes. The current contract suite has 59 passing tests, with compile, Ruff and patch checks green in [CI run 51571877302](https://github.com/Praneeth0910/RelayX/actions/runs/51571877302). The synchronized Phase 2 head is CI-verified: [59 tests passed](https://github.com/Praneeth0910/RelayX/actions/runs/51573522410), with compile, Ruff, and patch checks green.

- [Phase 1 backend foundation report](docs/execution/phase-1-report.md)
- [Phase 2A / Phase 2 report](docs/execution/phase-2-report.md)
- [ADR-006 — read-only TMS boundary](docs/execution/adr-006-read-only-tms-client.md)
- [ADR-007 — NDR polling and Scan Push boundaries](docs/execution/adr-007-ndr-and-scanpush-ingestion-boundary.md)
- [Backend setup and security boundaries](backend/README.md)

Phase 1's restricted PostgreSQL runtime role and separate migration role remain the persistence boundary. TMS provider experiments A/B/C remain deferred and unverified under ADR-002. Webhook ingestion and persistent polling are not enabled until webhook trust, stable event identity, secret resolution and PII-safe normalization are designed and tested.

## Evidence baseline

- **Pilot pack v1.1**: client brief, kickoff transcript, 2,000 NDR events (5 reason codes, 10 brands), and 300 labelled conversations (`en`, `hinglish`, `hi`, `ta`).
- **TMS sandbox**: verified interactively for tenant creation, paginated NDR reads, shipment retrieval, pincode lookup, and all 5 write endpoints.
- See [docs/evidence-and-assumptions.md](docs/evidence-and-assumptions.md) for what is verified, observed, or still unproven.

## System at a glance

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
    ORCH <--> REDIS[("Redis")]
    ORCH <--> LLM["LLM (masked context only)"]
    ORCH --> POLICY["Deterministic Policy Engine"]
    POLICY --> ADAPTER["TMS Adapter"]
    ADAPTER -->|"Idempotent writes"| TMS

    ORCH --> OBS["Logs, Metrics & Traces"]
    API --> OBS
```

**Trust boundary:** The LLM interprets customer language and drafts replies, but never calls the TMS directly. Every external write passes through the deterministic policy engine, is persisted in PostgreSQL with an idempotency key and outbox job, and is executed solely by the TMS adapter.

## Documentation map

Every document below includes the relevant Mermaid diagrams and full design details. For a single consolidated gallery of all diagrams, see [docs/diagrams.md](docs/diagrams.md).

| Document | Focus | Included Diagrams |
|---|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | Executive architecture summary & trust boundaries | System context, Deployment view |
| [docs/discovery.md](docs/discovery.md) | Users, pain points, goals, scope, risks & open questions | Current vs. target flow, NDR & language breakdown |
| [docs/architecture.md](docs/architecture.md) | Modular monolith design, boundaries, reliability & scaling | System context, Write-back sequence, AI boundary |
| [docs/tms-integration-spec.md](docs/tms-integration-spec.md) | Delhivery TMS contracts, pagination, retries & idempotency | Ingestion & resilience, Action lifecycle |
| [docs/domain-model.md](docs/domain-model.md) | Entities, keys, indexes, tenant isolation & invariants | Conceptual ER diagram |
| [docs/workflow-state-machine.md](docs/workflow-state-machine.md) | Conversation states, reason playbooks & action execution | Reason routing, Conversation state machine, Action lifecycle |
| [docs/safety-and-policy.md](docs/safety-and-policy.md) | PII redaction, consent scopes, STOP & prompt-injection defense | Policy gate, Consent scope decision flow |
| [docs/evaluation.md](docs/evaluation.md) | Pilot dataset, metrics, test pyramid & acceptance gates | Evaluation pipeline, Gold outcome distribution |
| [docs/ops-console.md](docs/ops-console.md) | Command center, queues, metric formulas & takeover | Human takeover workflow |
| [docs/deployment-and-observability.md](docs/deployment-and-observability.md) | Environments, config, telemetry, alerts & runbooks | Deployment view, Incident response flow |
| [docs/evidence-and-assumptions.md](docs/evidence-and-assumptions.md) | Verified facts vs. assumptions vs. unproven items | Evidence confidence tiers |
| [docs/repository-structure.md](docs/repository-structure.md) | Repo layout, module ownership & hygiene | Module dependency boundaries |
| [docs/diagrams.md](docs/diagrams.md) | Master visual gallery of all architecture & workflow diagrams | All 9 core diagrams |
| [docs/execution/current-status.md](docs/execution/current-status.md) | Current phase, branches, blockers & acceptance gates | Status snapshot |
| [docs/execution/phase-2-report.md](docs/execution/phase-2-report.md) | Phase 2A delivered scope, tests and Phase 2B gates | TMS read-only foundation report |
| [docs/execution/adr-006-read-only-tms-client.md](docs/execution/adr-006-read-only-tms-client.md) | Read-only TMS HTTP boundary | HTTPS, retries, pagination, privacy |
| [docs/execution/adr-007-ndr-and-scanpush-ingestion-boundary.md](docs/execution/adr-007-ndr-and-scanpush-ingestion-boundary.md) | NDR identity, polling, Scan Push and ingestion schema gates | Phase 2B prerequisites |
| [docs/execution/adr-004-canonical-conversation-states.md](docs/execution/adr-004-canonical-conversation-states.md) | Canonical conversation lifecycle states and active-index invariant | State vocabulary & transitions |

## Security notice

Never commit `.env`, API keys, real customer data, raw screenshots containing identifiers, or unmasked logs. Any sandbox API key shown in an earlier screenshot should be considered exposed; use a fresh tenant/key for future testing.
