# RelayX

**Multilingual, reliability-first NDR recovery and operations platform**

RelayX helps delivery operations recover eligible non-delivery reports (NDRs) through structured multilingual customer conversations, deterministic policy validation, reliable TMS write-back with idempotency and reconciliation, and a human-supervised operations console.

> **Core philosophy:** AI understands the customer. Deterministic policy decides what is allowed. Durable workflows execute actions. The TMS remains authoritative for shipment state.

## Current phase

The Phase 0 baseline and offline proxy/security hardening are merged. ADR-002 and ADR-004 are owner-approved. The Phase 1 backend foundation is implemented and PostgreSQL CI-verified on the separate phase/1-backend-foundation branch; it is awaiting review and is not merged to main.

## Phase 1 backend foundation

Phase 0's offline-only exit is accepted. ADR-002 and ADR-004 are owner-approved; TMS provider experiments A/B/C remain deferred and unverified. Phase 1 backend foundation is CI-verified on phase/1-backend-foundation and is open as [draft PR #5](https://github.com/Praneeth0910/RelayX/pull/5) for owner review.

- [Phase 1 implementation report](docs/execution/phase-1-report.md)
- [Backend setup and security boundaries](backend/README.md)
- [Accepted backend technology decision](docs/execution/adr-005-backend-foundation-technology.md)

The API uses a restricted PostgreSQL role with RLS; migrations run through a separate privileged role. The latest tested head passed 36 backend/PostgreSQL tests, a fresh migration, repeated migration idempotence and Alembic-head verification. Phase 1 does not make live TMS calls or dispatch actions.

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
| [docs/execution/adr-004-canonical-conversation-states.md](docs/execution/adr-004-canonical-conversation-states.md) | Canonical conversation lifecycle states and active-index invariant | State vocabulary & transitions |

## Security notice

Never commit `.env`, API keys, real customer data, raw screenshots containing identifiers, or unmasked logs. Any sandbox API key shown in an earlier screenshot should be considered exposed; use a fresh tenant/key for future testing.
