# RelayX

**Multilingual, reliability-first NDR recovery and operations platform**

RelayX helps delivery operations recover eligible non-delivery reports (NDRs) through structured multilingual customer conversations, deterministic policy validation, reliable TMS write-back with idempotency and reconciliation, and a human-supervised operations console.

> **Core philosophy:** AI understands the customer. Deterministic policy decides what is allowed. Durable workflows execute actions. The TMS remains authoritative for shipment state.

## Current implementation phase

**Phase 5 final acceptance is merged into main.** PR #106 merged on 2026-12-25 at commit 2404a060e3dce25479074a6879e5f8a9983d0c3c. Its exact tested head passed PostgreSQL/backend, TMS/unit/contract, offline Ubuntu/Windows, frontend/browser and aggregate required-gate validation.

**Next execution:** reconcile governance and runtime decisions, then complete the bounded customer-chat → explicit confirmation → durable Action/Outbox → TMS-confirmed reattempt path, privacy-approved model benchmarking, real frontend integration, deployed workers, security/load testing and staging operations.

**Planning authority:** [Master Implementation Plan](docs/execution/master-implementation-plan.md). The merged code and CI success do not imply production readiness. Customer activation, external LLM use, ambiguous TMS replay and production writes remain separately gated by owner approval.

See [Current Status](docs/execution/current-status.md), [Agent Coordination](docs/execution/agent-coordination.md) and the accepted ADRs for verified implementation details.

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
