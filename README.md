# RelayX

**Multilingual, reliability-first NDR recovery and operations platform**

RelayX helps delivery operations recover eligible non-delivery reports (NDRs) through structured multilingual customer conversations, deterministic policy validation, reliable TMS write-back with idempotency and reconciliation, and a human-supervised operations console.

> **Core philosophy:** AI understands the customer. Deterministic policy decides what is allowed. Durable workflows execute actions. The TMS remains authoritative for shipment state.

## Current phase

**Phase 3B — durable action dispatcher is ACCEPTED / MERGED** through [PR #37](https://github.com/Praneeth0910/RelayX/pull/37), merge commit `e4af83d8b3343eac1023dfe004fdf24b9340a129`. The exact tested PR head passed all required workflows: Phase 0 Ubuntu/Windows [run 51631809020](https://github.com/Praneeth0910/RelayX/actions/runs/51631809020), Phase 1/PostgreSQL with **220 tests passed** [run 51631808916](https://github.com/Praneeth0910/RelayX/actions/runs/51631808916), and Phase 2/TMS with **182 tests passed** [run 51631809017](https://github.com/Praneeth0910/RelayX/actions/runs/51631809017). Runtime writes remain disabled by default and dry-run is enabled. No live TMS writes or customer messaging were performed.

**Current implementation work:** FORGE is authorized for Phase 4 conversation-engine and backend API contract work. PIXEL is building the disconnected M1 frontend foundation; its lockfile and exact-head frontend CI remain outstanding. SENTINEL is implementing the separately owner-authorized, provider-neutral operator OIDC/JWKS token verifier; it does not include login, IdP selection, browser sessions/BFF or customer grants. See [AGENTS.md](AGENTS.md) and [the coordination agreement](docs/execution/agent-coordination.md) for boundaries and status.

Phase 0 and Phase 1 are accepted and merged. Phase 1 established the FastAPI backend, PostgreSQL tenant isolation/RLS, durable action schema, migrations and health/readiness endpoints.

**Phase 2A — read-only TMS transport is accepted and merged** in [PR #6](https://github.com/Praneeth0910/RelayX/pull/6), merge commit `4910d726f3f2b7335f4f082a02c73d4001462c48`. Merge-triggered Phase 2, Phase 1 and Phase 0 workflows passed; the Phase 2 contract suite reports 59 passing tests, one non-blocking warning, and no failures in [run 51574000688](https://github.com/Praneeth0910/RelayX/actions/runs/51574000688).

**Phase 2B internal durable-ingestion core** is merged into `main` through PRs [#8](https://github.com/Praneeth0910/RelayX/pull/8), [#9](https://github.com/Praneeth0910/RelayX/pull/9), and [#10](https://github.com/Praneeth0910/RelayX/pull/10); PR #10's tested head passed 78 PostgreSQL/backend tests, 69 Phase 2 tests and Phase 0 Ubuntu/Windows CI. The next slice, NDR outbox leasing and recovery, merged in [PR #11](https://github.com/Praneeth0910/RelayX/pull/11) and formatter corrections merged in [PR #12](https://github.com/Praneeth0910/RelayX/pull/12), but their backend runs stopped at Ruff format before new tests ran. [PR #13](https://github.com/Praneeth0910/RelayX/pull/13) now passes exact-head CI on `89aacbaf7d5cd7b71219a1ff2c1d10a487091ff7`: 82 PostgreSQL/backend tests, 69 Phase 2 tests, and Phase 0 Ubuntu/Windows all passed. PR #13 and docs-only PR #14 are merged and CI-validated. The public Delhivery contract review is documented in [the provider-contract evidence report](docs/execution/phase-2b-provider-contract-evidence.md). Provider-facing webhook and polling adapters remain blocked until the account-specific webhook, event identity/replay, NDR read-feed and secret-resolution contracts are confirmed. No worker loop or external side effect is enabled.

- [Phase 1 backend foundation report](docs/execution/phase-1-report.md)
- [Phase 2A read-only TMS report](docs/execution/phase-2-report.md)
- [ADR-006 — read-only TMS boundary](docs/execution/adr-006-read-only-tms-client.md)
- [Phase 2B preflight report](docs/execution/phase-2b-preflight-report.md)
- [Phase 2B durable ingestion core report](docs/execution/phase-2b-core-report.md)
- [Phase 2B outbox lease lifecycle report](docs/execution/phase-2b-outbox-lease-report.md)
- [Phase 2B provider-contract evidence report](docs/execution/phase-2b-provider-contract-evidence.md)
- [ADR-007 — accepted core contract and gated provider adapters](docs/execution/adr-007-ndr-ingestion-contract.md)
- [Backend setup and security boundaries](backend/README.md)

Phase 1's restricted PostgreSQL runtime role and separate migration role remain the persistence boundary. TMS provider experiments A/B/C remain deferred and unverified under ADR-002. Phase 2B core implementation does not imply live TMS access, webhook registration, polling activation, customer messaging, or TMS writes.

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
