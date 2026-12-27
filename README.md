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

<sub>Snapshot: 27 December 2026 · Verified against current main at `7f17e58d2a0c84cfff80a989e880317315e1c467`.</sub>

**Submission posture:** technical prototype / synthetic evaluation demonstration only. The [technical submission packet](docs/submission/README.md) contains the reviewer walkthrough, exact-SHA CI evidence, claim boundaries and open gates.

**Active coordination:** [Issue #142](https://github.com/Praneeth0910/RelayX/issues/142) remains the single Control Tower. **M0 is HOLD**: OD-17 monitor acceptance was recorded PASS, while OD-12 branch governance was last recorded blocked pending current owner-side branch-protection evidence. The current `main` head is `7f17e58d2a0c84cfff80a989e880317315e1c467`.

| Workstream | Current disposition | What that means |
|---|---|---|
| **M1.1 — local/dev composition** | **Accepted, bounded scope** | Local development composition is accepted; this is not production key custody, cloud KMS or deployment acceptance. |
| **M2 — worker runtime** | **Partial** | The one-shot supervisor foundation exists; a complete business-worker topology, recurring scheduler, external sender and authoritative TMS GET reconciliation worker are not accepted or activated. |
| **M3 — deterministic customer journey** | **HOLD · not accepted** | The persistent customer-chat E2E exists; PR #176 added a separate PostgreSQL evaluation HTTP-to-dispatch test, and PR #177 added a read-only REATTEMPT simulation. Canonical STOP-01…STOP-10 acceptance, independent REDTEAM signoff and authoritative post-ACK shipment readback remain open. |
| **ADDR-01 / M5 — privacy and benchmark** | **HOLD / not run** | Upstream DLP/privacy approval and the 300-case provider benchmark remain outstanding. The evaluation simulation is REATTEMPT-only; address correction remains blocked. |
| **M4 — sandbox Experiment A** | **Designed · not run** | The single bounded lost-response experiment remains gated on M3 and separate owner-approved sandbox preconditions. |
| **M6 — live UI integration** | **Preview foundation only** | The default customer/operations experience is synthetic preview; conditional API paths do not amount to accepted live browser integration. |
| **M7–M10** | **Gated / not started** | Hardening, staging, benchmark-ready release signoff and controlled pilot require the preceding gates and separate owner decisions. |

**Recent verified increments**
- [PR #174](https://github.com/Praneeth0910/RelayX/pull/174) — durable address-correction proposal capture; subsequent privacy review keeps address correction blocked pending controls.
- [PR #176](https://github.com/Praneeth0910/RelayX/pull/176) — merged PostgreSQL evaluation HTTP-to-dispatch test using only a test fake executor.
- [PR #177](https://github.com/Praneeth0910/RelayX/pull/177) — merged read-only, REATTEMPT-only evaluation simulation returning `SIMULATED_ONLY`.
- [PR #175](https://github.com/Praneeth0910/RelayX/pull/175) — merged PIXEL documentation clarifying that address correction is blocked and UI simulation cannot be shown as carrier acceptance.
- [Issue #142](https://github.com/Praneeth0910/RelayX/issues/142) — canonical milestone gates and owner decisions.

The exact PR-head validation and remaining restrictions are recorded in the [submission packet](docs/submission/README.md) and [current project status](docs/execution/current-status.md). **Merged code, green PR CI, milestone acceptance, benchmark readiness and production authorization are different things.**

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
