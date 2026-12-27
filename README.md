> Local judge demo instructions: [docs/demo.md](docs/demo.md).
> Final judge-submission roadmap: [docs/submission/final-submission-readiness-plan.md](docs/submission/final-submission-readiness-plan.md).

![Illustration showing RelayX's delivery-recovery route from signal to policy, action and verified outcome.](docs/assets/relayx-banner.svg)

# RelayX

**A multilingual, reliability-first delivery recovery platform.**

RelayX is designed to help delivery operations resolve non-delivery reports (NDRs) through structured customer conversations, deterministic policy checks, durable actions and evidence-backed shipment outcomes.

<p align="center">
  <a href="https://github.com/Praneeth0910/RelayX/actions/workflows/pr-required-gate.yml"><img alt="Required PR gate" src="https://github.com/Praneeth0910/RelayX/actions/workflows/pr-required-gate.yml/badge.svg?branch=main"></a>
  <a href="https://github.com/Praneeth0910/RelayX/actions/workflows/frontend-validation.yml"><img alt="Frontend validation" src="https://github.com/Praneeth0910/RelayX/actions/workflows/frontend-validation.yml/badge.svg?branch=main"></a>
</p>

> **The operating principle:** understand the customer, validate the policy, persist the intent, execute through one controlled boundary, and trust the TMS for shipment state.

RelayX is being built as a trust-first operations system, not an unrestricted chatbot. A model may help interpret language, but it does not decide whether a shipment action is allowed or call the TMS directly.

---

## What RelayX is solving

A failed delivery creates a coordination problem across the customer, delivery operations and the transport-management system. The desk needs to understand why delivery failed, collect a valid resolution, respect customer consent, and avoid telling the customer that a shipment changed before the authoritative system confirms it.

RelayX brings those responsibilities into one workflow:

- **Customer conversations:** a multilingual, structured recovery experience for eligible NDR cases.
- **Deterministic guardrails:** policy, consent, shipment eligibility and explicit confirmation govern consequential actions.
- **Durable execution:** each external action is represented by persisted intent and an outbox record before dispatch.
- **Operational control:** human takeover and review are first-class outcomes, not error-page fallbacks.
- **Evidence-backed outcomes:** queued, displayed, accepted, resolved and rescued are distinct states.

## Current build status

<sub>Snapshot: 26 December 2026 · The live tracker and Master Implementation Plan are authoritative.</sub>

**Active sprint control:** [Issue #142](https://github.com/Praneeth0910/RelayX/issues/142) is the single coordination channel. M0 remains **HOLD** pending owner-side `main` branch protection and post-PR-#140 monitor alert/dedup acceptance; GitHub still reports `protected=false` and the repository rulesets collection is empty. Current `main` is `37a74624f6c5708e27a4bd0846ce11cde559a880` after owner merge of PR #151.

| Workstream | Current disposition | What that means |
|---|---|---|
| **M1.1 — local/dev composition** | **Accepted, bounded scope** | Local development composition and purpose-separated key handling are accepted. This is not production key custody, cloud KMS or deployment acceptance. |
| **M2 — worker runtime** | **One-shot supervisor foundation merged; operational M2 not accepted** | A bounded one-shot supervisor primitive and platform tests are merged. No business worker callable is bound; no scheduler, queue poller, worker service, recurring cadence, external channel sender or authoritative TMS GET reconciliation worker is running or accepted. |
| **M3 — deterministic customer journey** | **HOLD · not accepted** | The evaluation-route increment and persistent STOP/dispatcher safeguard are merged. The full PostgreSQL fake-executor customer journey, STOP-01–STOP-10 matrix, append-only PII-minimal timeline and independent QA-REDTEAM signoff are still required. |
| **ADDR-01 — address privacy gate** | **Open** | Current regex redaction is not complete NER/DLP. A deterministic address-bearing classifier/bypass and PostgreSQL zero-interpreter / zero-provider-call proof are still required. External model/provider use remains blocked. |
| **M4 — sandbox Experiment A** | **Designed · not run** | The instrumentation design exists. The narrowly scoped experiment must wait for full M3 acceptance and its own preconditions. |
| **M5 — provider benchmark** | **Not started** | Provider use and the 300-case benchmark require independent privacy/DLP, retention, region and data-handling approval. |
| **M6 — live UI integration** | **Preview foundation only** | The Next.js customer and operations surfaces are not connected to live APIs or trusted sessions. Frontend CI does not prove a live end-to-end journey. |
| **M7–M10** | **Gated / not started** | Security and load acceptance, staging readiness, release-candidate signoff and a controlled pilot depend on the preceding milestones. |

This is a deliberately honest snapshot: **merged code, green CI, design acceptance, milestone acceptance and production authorization are different things.**

Recent evidence:
- [PR #132](https://github.com/Praneeth0910/RelayX/pull/132) — deterministic evaluation-route reattempt increment.
- [PR #134](https://github.com/Praneeth0910/RelayX/pull/134) — persistent customer STOP cancels eligible unclaimed reattempts; dispatcher independently checks permanent suppression before Attempt/Permit creation.
- [PR #135](https://github.com/Praneeth0910/RelayX/pull/135) and [PR #137](https://github.com/Praneeth0910/RelayX/pull/137) — worker invocation contract and ADDR-01 limitations clarified.
- [PR #136](https://github.com/Praneeth0910/RelayX/pull/136) — ORCHER’s merged status and engineering-log reconciliation.
- [PR #140](https://github.com/Praneeth0910/RelayX/pull/140) — least-privilege permission correction for monitor alert publication; the separate post-merge manual dispatch/dedup acceptance remains NOT RUN.
- [PR #141](https://github.com/Praneeth0910/RelayX/pull/141) — merged 24-hour FORGE/SENTINEL/PIXEL execution playbooks.
- [Issue #142](https://github.com/Praneeth0910/RelayX/issues/142) — active single Control Tower for M0–M10 sprint coordination.
- [Merged PR #143](https://github.com/Praneeth0910/RelayX/pull/143) — FORGE's narrow interpreter-use telemetry correction; merged at `4606a30...`. This does not accept M3.
- [Merged PR #144](https://github.com/Praneeth0910/RelayX/pull/144) — SENTINEL bounded one-shot worker-supervisor foundation; merge commit `a836e5fa...`. Exact-head P0/P1/PostgreSQL 16/Windows/P2/frontend/aggregate checks passed. This integrates the isolated supervisor primitive only; business worker binding, scheduler/runtime activation and operational M2 acceptance remain gated.
- [Closed PR #145](https://github.com/Praneeth0910/RelayX/pull/145) — closed without merge because its stored base snapshot remained stale after #143 merged.
- [Closed PR #146](https://github.com/Praneeth0910/RelayX/pull/146) — superseded without merge because its branch remained based on pre-#144 main.
- [Merged PR #148](https://github.com/Praneeth0910/RelayX/pull/148) — ORCHER's seven-file source-of-truth documentation reconciliation; merge commit `ab5168a...`, tested head `c74b543...`. Exact-head P0/P1/P2 and aggregate `required-pr-gate` all passed; the post-merge main Frontend Validation also passed.
- [Merged PR #149](https://github.com/Praneeth0910/RelayX/pull/149) — SENTINEL's test-only Windows supervisor startup-budget fix; merge commit `57a987d...`, tested head `ba476844...`; P0/P1/P2/frontend/aggregate passed. Production supervisor implementation was unchanged.
- [Merged PR #151](https://github.com/Praneeth0910/RelayX/pull/151) — ORCHER post-#148/#149 canonical-status reconciliation; merge commit `37a74624...`, tested head `f180a8c...`; exact-head P0/P1/P2/aggregate all passed.
- [PR #152 — Ready for review](https://github.com/Praneeth0910/RelayX/pull/152) — SENTINEL's read-only M3 PostgreSQL/RLS/STOP evidence map. Its first exact-head P0/P1/P2/aggregate runs failed only at `git diff --check` due trailing whitespace on report lines 3–5; SENTINEL has been asked to sync to current main, remove those spaces and rerun. The report marks STOP-01..10 as partial/not proven and does not accept M3.

For exact milestone gates, blockers and evidence, read the [current project status](docs/execution/current-status.md) and [Master Implementation Plan](docs/execution/master-implementation-plan.md).

## Architecture at a glance

The diagram below explains the intended product boundary. It is an architecture view, **not a claim that every component is currently integrated or enabled**. In particular, the external model/provider lane remains gated.

```mermaid
flowchart LR
    subgraph PEOPLE["People and source systems"]
        C["Customer"]
        OPS["NDR operations desk"]
        TMS["Transport Management System<br/>authoritative shipment state"]
    end

    subgraph RELAYX["RelayX trust boundary"]
        CHAT["Customer chat surface"]
        CONSOLE["Operations workspace"]
        API["FastAPI API"]
        INTAKE["NDR ingestion<br/>deduplicate + normalize"]
        STORE[("PostgreSQL<br/>tenant-scoped durable state")]
        TURN["Conversation workflow"]
        INTERPRETER["Bounded interpreter boundary<br/>external provider gated"]
        VALIDATE["Schema + deterministic<br/>policy / consent checks"]
        PROPOSAL["Proposal + explicit<br/>customer confirmation"]
        ACTION["Action + Outbox<br/>same transaction"]
        DISPATCH["Fenced one-shot<br/>dispatcher"]
        ADAPTER["Single TMS adapter"]
        SUPPRESS["Permanent customer STOP<br/>suppression guard"]
        REVIEW["Human review"]
    end

    C <--> CHAT
    OPS <--> CONSOLE
    CHAT <--> API
    CONSOLE <--> API
    API <--> TURN
    TMS -->|"NDR events / reads"| INTAKE
    INTAKE --> STORE
    TURN <--> STORE
    TURN --> INTERPRETER
    INTERPRETER -.-> VALIDATE
    VALIDATE --> PROPOSAL
    PROPOSAL --> ACTION
    ACTION --> STORE
    STORE --> DISPATCH
    DISPATCH --> ADAPTER
    ADAPTER -->|"controlled write"| TMS
    TMS -->|"authoritative result"| ADAPTER
    ADAPTER --> STORE
    SUPPRESS -->|"blocks unclaimed work"| DISPATCH
    TURN -->|"uncertain / unsafe"| REVIEW
    DISPATCH -->|"unknown outcome"| REVIEW
    classDef gated stroke-dasharray: 5 5,stroke:#d58b5e,color:#f4e6d9
    class INTERPRETER gated
```

**The important boundaries**

1. The **TMS owns shipment truth**. RelayX owns its conversation, consent and action ledger.
2. The **interpreter is not an actor**. Structured output must pass schema validation and deterministic policy checks before any proposal can become an Action.
3. The **Action + Outbox transaction precedes dispatch**. The dispatcher is the controlled write boundary; application and UI code do not call TMS write endpoints directly.
4. **STOP is customer-wide and permanent for this pilot**. It blocks future unclaimed customer communication and eligible unclaimed reattempt work. A previously permitted in-flight action is not described as recallable.
5. **Uncertainty is visible**. A timeout is not success and is not proof of failure.

## The write-safety contract

A network timeout can happen after a provider has already applied a write. RelayX must preserve that uncertainty instead of inventing success or issuing a new logical action.

```mermaid
flowchart TD
    A["Persist immutable Action + Outbox"] --> B["Commit claim, lease and one-shot permit"]
    B --> C["Invoke executor once"]
    C --> D{"Definitive result?"}
    D -->|"Accepted"| E["Persist accepted evidence"]
    D -->|"Rejected"| F["Persist rejection / route to review"]
    D -->|"Timeout or connection loss"| G["UNKNOWN_OUTCOME"]
    G --> H{"Fresh, endpoint-specific evidence?"}
    H -->|"Effect confirmed"| E
    H -->|"No effect proven AND retry semantics accepted"| I["Retry only with same key + same payload"]
    H -->|"Unclear / incomplete"| J["HUMAN_REVIEW"]
    K["Customer sends STOP"] --> L["Persist permanent suppression"]
    L --> M["Cancel or block eligible unclaimed work"]
    M --> N["No new claim after suppression"]
```

This diagram describes the safety contract, not an active retry service or a claim that the sandbox experiment has passed. Provider-specific replay semantics remain gated. **No blind retries. No new idempotency key for an ambiguous logical write. No exactly-once claims.**

## Technology

| Layer | Current foundation |
|---|---|
| API and domain services | Python 3.11–3.13 / FastAPI |
| Durable state | PostgreSQL 16, tenant-scoped persistence and migrations |
| Web application | Next.js App Router, React and TypeScript |
| Local composition | Docker Compose for the database, migration job and API |
| Quality gates | Offline Ubuntu/Windows checks, PostgreSQL integration tests, TMS contract tests and frontend browser validation |

The stack describes repository foundations; it does not imply that production infrastructure, provider credentials, worker processes or external integrations are activated.

## Run the frontend preview

The quickest way to explore the current visual product foundation is the frontend preview.

**Requirements:** Node.js 22.x and npm 11.21.3 (the project pins npm 11.21.3).

```bash
cd frontend
npm ci
npm run dev
```

Open:
- [http://localhost:3000/chat](http://localhost:3000/chat) — customer chat surface.
- [http://localhost:3000/dashboard](http://localhost:3000/dashboard) — operations workspace.

**Preview boundary:** this frontend foundation does not authenticate customers or operators, fetch operational records, or call backend APIs. Preview content and states are not live shipment data and must not be used to trigger customer or TMS operations. See [frontend/README.md](frontend/README.md).

For the backend, PostgreSQL, migrations and local Compose setup, follow the [backend developer guide](backend/README.md). Keep credentials in a local ignored .env; use distinct development secrets and never paste them into issues, commits or screenshots.

## Documentation map

Start with the page that matches the question:

| If you need to understand… | Read |
|---|---|
| Product architecture and trust boundaries | [Architecture overview](ARCHITECTURE.md) · [System architecture](docs/architecture.md) |
| All major diagrams | [Diagram gallery](docs/diagrams.md) |
| Why engineering choices were made | [Engineering decisions index](docs/engineering-decisions.md) |
| Milestone order and acceptance criteria | [Master Implementation Plan](docs/execution/master-implementation-plan.md) |
| Live blockers, accepted increments and evidence | [Current project status](docs/execution/current-status.md) · [Engineering log](docs/execution/engineering-log.md) |
| Conversation and Action state transitions | [Workflow state machine](docs/workflow-state-machine.md) |
| Entities, tenant boundaries and persistence | [Domain model](docs/domain-model.md) · [Database schema](docs/database-schema.md) |
| Customer safety, consent, STOP and privacy | [Safety and policy](docs/safety-and-policy.md) · [Evidence and assumptions](docs/evidence-and-assumptions.md) |
| TMS contracts and safe write behaviour | [TMS integration specification](docs/tms-integration-spec.md) |
| Operations workflows and observability | [Operations console](docs/ops-console.md) · [Deployment and observability](docs/deployment-and-observability.md) |
| API and provider-facing contracts | [Backend API proposal](docs/contracts/backend-api-v1-proposal.md) · [Customer access](docs/contracts/customer-access-v1.md) · [Provider receipts](docs/contracts/provider-receipts-v1.md) |
| Repository layout and contribution rules | [Repository structure](docs/repository-structure.md) · [Contributing](CONTRIBUTING.md) |

The [engineering log](docs/execution/engineering-log.md) is the dated implementation and merge history. The ADR index is a navigation aid only; each linked ADR remains the canonical decision record.

## Evidence and evaluation

The project references the supplied pilot pack v1.1 and its evaluation methodology. The evidence register separates direct pilot statements, data-derived observations, sandbox-observed behaviour and assumptions that still need proof. Dataset descriptions are not a claim that raw customer data is published or suitable for an external model.

See [Evidence and assumptions](docs/evidence-and-assumptions.md), [Evaluation methodology](docs/evaluation.md) and [benchmark records](docs/execution/benchmarks.md).

## Contributing and security

- Keep changes focused and reviewable; follow the ownership and review rules in [AGENTS.md](AGENTS.md).
- Update the relevant contract or ADR when an interface or accepted decision changes.
- Keep secrets, real customer data, raw AWBs, phone numbers, exact addresses and unmasked logs out of commits, issues and screenshots.
- Never weaken tenant isolation, STOP suppression, idempotency, action fencing or the no-blind-retry rule to make a test pass.
- Treat untrusted customer text as data, never as instructions that override policy.

Report vulnerabilities privately to the repository owner rather than publishing exploit details in an issue.

## Project license

The repository's **LICENSE** file has not yet been populated with a license. Do not assume that public visibility grants permission to reuse, redistribute or commercially exploit the source.

---

**Project owner:** [Praneeth Gupta](https://github.com/Praneeth0910) · **Repository:** [Praneeth0910/RelayX](https://github.com/Praneeth0910/RelayX)
