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

<sub>Reviewed main snapshot: 27 December 2026 · `ae5c7b83934c45cf146a0e569c913b423abfabd2` (PR #214 merge). This section is reconciled against repository and exact-head CI evidence, not an assertion of production deployment readiness.</sub>

| Workstream | Current disposition | What judges should understand |
|---|---|---|
| **Repository** | **Public** | [Praneeth0910/RelayX](https://github.com/Praneeth0910/RelayX) is public. GitHub reports creation on 23 December 2026 at 18:15:24 UTC (23:45:24 IST). The original brief-unlock timestamp has not been independently located, so “created after unlock” is not yet certified. |
| **M0 / repository governance** | **HOLD** | OD-12 remains blocked: GitHub currently reports `main.protected=false` and no repository rulesets. |
| **M1.1 local/dev composition** | **Accepted, bounded scope** | Purpose-separated local keys and the local Compose foundation are present. This is not production secret custody, KMS, cloud workload identity or key-rotation acceptance. |
| **M2 worker runtime** | **Supervisor foundation only** | A bounded one-shot supervisor primitive is merged. The judge demo uses a manually invoked finite CLI; no recurring worker/scheduler or business worker service is running. |
| **M3 customer journey** | **HOLD / not accepted** | The local judge demo proves a synthetic PostgreSQL-backed customer/Ops journey. Full STOP-01–STOP-10, authoritative readback/reconciliation and independent QA-REDTEAM acceptance remain incomplete. |
| **M4 TMS fault experiments** | **Not accepted as run** | Experiment designs exist; do not claim sandbox results or write reliability acceptance without their own executed evidence. |
| **M5 privacy / external LLM** | **HOLD** | ADDR-01 and independent provider data-handling/privacy approval remain open. The judge demo has no external LLM, messaging or voice provider call. |
| **M6 live UI integration** | **Preview foundation only** | The refreshed dashboard, Clients directory, customer chat and operator transcript are on main. A design merge does not prove production authentication, live API journeys or a public deployment. |
| **M7–M10** | **Gated / not accepted** | Security/load, staging, release-candidate and pilot approvals depend on preceding milestone evidence. |

### Latest product and review increments

- [PR #208](https://github.com/Praneeth0910/RelayX/pull/208) — merged dashboard, Clients directory, customer/operator chat styling, RelayX mark and clearer operator access-verification states.
- [PR #211](https://github.com/Praneeth0910/RelayX/pull/211) — merged seven-check remediation: current Clients/search selectors, protected operator API browser journeys, 320px chat overflow fix, README and architecture reconciliation, endpoint/tool-name crosswalk and AI-use disclosure. Exact-head Frontend Validation, Phase 0 and `RelayX / required-pr-gate` all passed on `423e62dc69b036ddb79963b8b9d8d022904770e6` (runs 52154049107, 52154049151 and 52154049182).
- [PR #213](https://github.com/Praneeth0910/RelayX/pull/213) — merged PostgreSQL migration function-grant authority correction.
- [PR #214](https://github.com/Praneeth0910/RelayX/pull/214) — merged evidence refresh with the current seven-check tally and credential-alert notes; a whitespace-only follow-up is tracked separately.
- [PR #209](https://github.com/Praneeth0910/RelayX/pull/209) — **open Draft, not part of main**. It repairs Gemini/Groq adapter code and adds a guarded provider composition/health-check seam. External LLM remains disabled; no real provider connectivity has been established, and ADDR-01 / privacy approval are prerequisites.
- [PR #197](https://github.com/Praneeth0910/RelayX/pull/197), [#200](https://github.com/Praneeth0910/RelayX/pull/200), and [#193](https://github.com/Praneeth0910/RelayX/pull/193) remain open workstreams; their existence is not acceptance evidence.
- [Issue #142](https://github.com/Praneeth0910/RelayX/issues/142) is the active Control Tower for exact-head evidence, decisions and release holds.

### Deployment and secret posture

There is **no verified public judge-preview URL** and no Cloudflare Workers/Containers deployment manifest on this main snapshot. The agreed target is Next.js 16 through Cloudflare Workers/OpenNext, FastAPI through a Worker/Container/Durable Object boundary, and managed PostgreSQL 16 with migrations as a one-shot release step. This topology remains a plan, not a deployed system.

A historical repository commit exposed Neon database connection credentials and a tenant JWT signing fallback. Neon sent credential-exposure alerts on 26 December 2026 for earlier `docker-compose.neon.yml` commits; GitGuardian sent a PostgreSQL-URI alert on 27 December 2026 at 09:43 UTC, pointing to commit `25bf8d455af20a2ee50d65188344dd58766071e9`. The current default-branch file uses environment-variable placeholders, and the current code index no longer finds the known `npg_` prefix or raw `postgresql://` pattern. These are current-tree cleanup checks only: the old credential material remains in Git history, and no issuer-side Neon password rotation/revocation or old-value rejection proof has been supplied. The tenant JWT signing fallback also needs issuer-side rotation and old-token rejection evidence. Never use historic values or commit populated `.env` files. See [Current project status](docs/execution/current-status.md) and the [seven-check submission register](docs/submission/seven-checks.md).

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

## Reproduce the local judge demo

The reproducible evaluation target currently available in main is a **local synthetic-data demo**, not a public production service.

1. Review [`.env.example`](.env.example), then follow [the backend setup guide](backend/README.md). Generate fresh local values; do not reuse or recover any historical repository credential.
2. For the isolated demo profile, run `python scripts/prepare_demo_env.py`.
3. Start the API and PostgreSQL profile with `docker compose --env-file .env.demo up --build -d api`.
4. Seed a synthetic customer case with `docker compose --env-file .env.demo exec api python -m app.cli.seed_demo_data`.
5. Publish the next bounded customer-chat batch explicitly with `docker compose --env-file .env.demo exec api python -m app.cli.run_demo_once`.
6. Issue a short-lived local operator test token with `docker compose --env-file .env.demo exec api python -m app.cli.issue_demo_operator_token`; paste it into **Operations → Connect session**. There are no shared or permanent judge credentials in the repository.
7. Start the web UI with `cd frontend && npm ci && npm run dev`.

The exact supported walkthrough, language examples, STOP scenario and reset steps are in [`docs/demo.md`](docs/demo.md). The customer URL is a one-time synthetic grant printed by the seed command; the operator token is short-lived. Keep both private. The demo intentionally performs **no** external LLM, channel-provider or TMS request/write and starts no recurring worker or scheduler.

### AI / LLM disclosure

AI-assisted development and the product's runtime model are different things. The engineering workflow used OpenAI ChatGPT assistance for planning, code drafting/review, test debugging and documentation; the project owner remains responsible for understanding and verifying the submission. The local judge demo does not invoke an external LLM. Gemini/Groq provider adapter work is in unmerged Draft PR #209 and remains feature-disabled pending privacy gates. See [the AI usage log](docs/AI-usage-log.md).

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
| Live blockers, accepted increments and evidence | [Current project status](docs/execution/current-status.md) · [Engineering log](docs/execution/engineering-log.md) · [Seven-check submission register](docs/submission/seven-checks.md) · [AI usage log](docs/AI-usage-log.md) |
| Conversation and Action state transitions | [Workflow state machine](docs/workflow-state-machine.md) |
| Entities, tenant boundaries and persistence | [Domain model](docs/domain-model.md) · [Database schema](docs/database-schema.md) |
| Customer safety, consent, STOP and privacy | [Safety and policy](docs/safety-and-policy.md) · [Evidence and assumptions](docs/evidence-and-assumptions.md) |
| TMS contracts and safe write behaviour | [TMS integration specification](docs/tms-integration-spec.md) |
| Operations workflows and observability | [Operations console](docs/ops-console.md) · [Deployment and observability](docs/deployment-and-observability.md) |
| API and provider-facing contracts | [Backend API proposal](docs/contracts/backend-api-v1-proposal.md) · [Endpoint/tool-name crosswalk](docs/submission/endpoint-tool-name-crosswalk.md) · [Customer access](docs/contracts/customer-access-v1.md) · [Provider receipts](docs/contracts/provider-receipts-v1.md) |
| Submission packet | [Seven-check register](docs/submission/seven-checks.md) · [Submission index](docs/submission/README.md) · [AI usage log](docs/AI-usage-log.md) |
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
