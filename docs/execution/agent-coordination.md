# RelayX Multi-Agent Coordination Agreement


## PHASE 5 OVERRIDE — owner-authorized shared integration branch (2026-12-25)

This addendum supersedes generic branch/PR guidance above only for the authorized Phase 5 vertical slice. The project owner has explicitly authorized parallel Phase 5 implementation on one shared branch:

- Shared branch: phase/5-e2e-vertical-slice. Do not create agent-specific implementation branches or agent PRs for Phase 5.
- FORGE owns backend APIs, services, conversation/turn orchestration, workers, evaluation safety, Action/Outbox integration, and backend unit/contract/safety tests.
- SENTINEL owns database models/migrations, PostgreSQL providers/persistence, RLS/grants, transaction boundaries, lock ordering, concurrency and PostgreSQL integration tests.
- PIXEL owns frontend/** and keeps customer chat LOCAL MOCK/synthetic until backend runtime/API and DB gates are accepted.
- Cross-owner edits require an explicit interface handoff in #27/#30/#28 before either side changes the shared boundary. Do not make convenience edits in another workstream's paths.
- No agent PRs, self-merges, direct main pushes or production activation. One consolidated PR only after every required exact-head gate passes; project owner alone approves and merges.
- Every implementation report must give start/result SHAs, changed paths and symbols, real test commands/counts, exact Actions URLs, transaction/locking guarantees and blockers.
- Acceptance is evidence-based and fail-closed: P1 must run on PostgreSQL 16 with zero DB skips; P0, P1, P2, frontend and aggregate required gate must all be green on one exact PR head. The aggregate gate runs on PR-to-main; it does not run merely because a workflow file exists.
- Phase 5 safety gates remain Experiment A owner acceptance, 300-conversation evaluation, PII/address-redaction assessment, production secret-manager/KMS/workload identity, and owner-configured main branch protection.

### Current accepted checkpoint for this addendum

Phase 5 SHA 61376658edfde6f97b59ea29163921c6964b8f07; main 8ab74649b34c27448a071781882f9f34257149c3; 232 ahead / 4 behind; merge base 053504d590b8c13a1ae88c7d87a166ba0bd345e2. P1 run 51770259292: 526 passed, zero skips; P2 51770259244: 401 passed, 10 PostgreSQL-only skips in its non-DB lane. This validates the core customer-chat persistence/security layer, not the complete vertical slice. Durable turn claim/complete/proposal/confirmation persistence and worker are still outstanding; customer router stays unmounted; P0/frontend/aggregate exact-head evidence is pending.


- **Status:** Active engineering operating agreement
- **Created:** 2026-12-24
- **Repository:** [Praneeth0910/RelayX](https://github.com/Praneeth0910/RelayX)
- **Coordination hub:** [Issue #32](https://github.com/Praneeth0910/RelayX/issues/32)
- **Authority:** Project owner retains final product, architecture acceptance and merge authority.

This document is the shared operating contract for FORGE, PIXEL, SENTINEL, the Phase 4 contract specialists and the technical orchestrator. It is intentionally repository-visible so agents can independently inspect the same boundaries, decisions and evidence.

## 1. Operating model

All agents work in one repository and communicate only through GitHub. The repository is the shared source of truth; no agent should rely on private chat, hidden context or assumptions about another agent's work.

The team is:

| Identity | Role | Primary responsibility |
|---|---|---|
| FORGE | Backend & AI Engineering | Backend APIs, domain/application logic, conversation intelligence, integrations and workflow workers |
| PIXEL | Frontend & Product Experience | Customer chat, operations console, design system, client-side API integration and frontend QA |
| SENTINEL | Database & Platform Engineering | PostgreSQL, RLS, migrations, backend platform primitives, infrastructure, CI/CD, evaluation infrastructure and observability |
| IDENTITY | Customer Access & Session Architect | Contract/threat-model design for customer grants and operator browser sessions; no implementation until owner acceptance |
| MESSAGING | Message Idempotency & Consent Engineer | Contract design for message idempotency, Message+Outbox atomicity, consent/suppression and delivery lifecycle |
| RECEIPTS | Provider Receipt & Delivery-State Engineer | Provider receipt contract, callback threat model and synthetic offline fixtures; no live provider calls |
| INSIGHTS | Timeline & Operations Metrics Analyst | Read-only timeline source, metric cohort and denominator definitions |
| PHASE4-COORD | Phase 4 Contract Orchestrator | Coordinate specialist dependencies/reviews, decision register and canonical docs; no production code or merge authority |
| Technical orchestrator | Architecture, integration and review | Maintain the roadmap, coordinate contracts, inspect diffs/CI, resolve cross-agent ambiguity, maintain canonical project records |
| Project owner | Product and final technical authority | Authorize scope, accept ADRs and PRs, approve risky changes and merge |

The orchestrator communicates with agents through GitHub issues, PRs, commits and review comments only. Agents must do the same.

## 2. Workstream issue index

Each agent has exactly one primary workstream issue. Substantial cross-agent requests use linked dependency issues or comments.

- [FORGE — Backend & AI Engineering (#27)](https://github.com/Praneeth0910/RelayX/issues/27)
- [PIXEL — Frontend & Product Experience (#28)](https://github.com/Praneeth0910/RelayX/issues/28)
- [PIXEL → SENTINEL — Authentication, session & runtime contract (#29)](https://github.com/Praneeth0910/RelayX/issues/29)
- [SENTINEL — Database & Platform Engineering (#30)](https://github.com/Praneeth0910/RelayX/issues/30)
- [Project control tower and decision index (#32)](https://github.com/Praneeth0910/RelayX/issues/32)
- [IDENTITY — merged contract and follow-up review (PR #72)](https://github.com/Praneeth0910/RelayX/pull/72)
- [MESSAGING — merged contract and follow-up review (PR #73)](https://github.com/Praneeth0910/RelayX/pull/73)
- [RECEIPTS — merged contract and follow-up review (PR #74)](https://github.com/Praneeth0910/RelayX/pull/74)
- [INSIGHTS — merged contract and follow-up review (PR #75)](https://github.com/Praneeth0910/RelayX/pull/75)
- [PHASE4-COORD — cross-contract integration review (#80)](https://github.com/Praneeth0910/RelayX/issues/80)

Do not create duplicate primary workstream issues. Link requests to the relevant issue and update it with decisions and evidence.

## 3. Exclusive path ownership

Ownership is exclusive. If a required change falls outside your assigned paths, request the owner agent to make it through GitHub. Do not directly edit its files as a convenience.

### FORGE owns
- `backend/app/api/**`
- `backend/app/domain/**`
- `backend/app/services/**`
- `backend/app/workers/**`
- `backend/app/integrations/**`
- `backend/app/main.py`
- `backend/app/schemas.py`
- `backend/tests/unit/**`
- `backend/tests/contract/**`
- `backend/tests/safety/**`
- `docs/execution/forge-workstream.md` and explicitly assigned FORGE reports

FORGE owns application behaviour and API contracts. It does not own persistence models/migrations, shared DB fixtures, platform configuration, frontend or CI.

### PIXEL owns
- Entire `frontend/**`

PIXEL owns the frontend package manifest, lockfile, routes, components, client-side state, styles, assets and frontend tests. It does not own backend APIs, authentication implementation, database, root Docker/Compose, CI or infrastructure.

### SENTINEL owns
- `backend/app/db/**`
- `backend/app/core/**`
- `backend/app/evaluation/**`
- `backend/tests/platform/**` (SENTINEL-owned platform authentication/security tests)
- `backend/tests/conftest.py`
- `backend/tests/integration/test_migrations.py`
- `backend/tests/integration/test_postgres_rls.py`
- `backend/tests/evaluation/**`
- `backend/pyproject.toml`
- `backend/Dockerfile`
- `docker-compose.yml`
- `infra/**`
- `.github/workflows/**`
- `Makefile`
- `.env.example`
- platform-specific scripts and SENTINEL-owned docs/reports

SENTINEL owns database/platform implementation, not application routes, services, workers, LLM/TMS integration or frontend.

### Contract specialists — documentation/review scope only

IDENTITY, MESSAGING, RECEIPTS and INSIGHTS own their respective versioned contract proposals and review reports, not runtime implementation paths. PHASE4-COORD owns coordination artifacts and review tracking only. Their merged PRs #72–#75 remain **PROPOSED** until the project owner accepts the decisions. Schema/migration implementation remains SENTINEL-owned; application routes/services/workers remain FORGE-owned; frontend remains PIXEL-owned. No specialist may change another agent's exclusive paths or infer implementation authorization from a merged proposal.

### Shared and protected paths

The following files are canonical project-level records. Agents must not independently rewrite them:

- `README.md`
- `docs/execution/current-status.md`
- `docs/execution/engineering-log.md`
- `docs/execution/phase-wise-execution-plan.md`
- `docs/evidence-and-assumptions.md`
- Shared architecture specifications and accepted ADRs

Agents can propose changes in their workstream issue or provide a focused patch for orchestrator integration. The orchestrator reconciles canonical status and engineering history after evidence is verified.

### Test ownership

- FORGE: unit, contract and safety tests for application behaviour.
- SENTINEL: shared test configuration, schema/migration/RLS, platform authentication/security tests under `backend/tests/platform/**`, and evaluation infrastructure tests.
- PIXEL: all frontend tests.
- Mixed integration test changes require prior agreement in GitHub, with one named owner per file.

## 4. Git, branch and pull request protocol

1. Work begins only after a bounded workstream/milestone is authorized by the project owner or explicitly delegated in the control tower.
2. Inspect current `main`, open issues/PRs and relevant files before branch creation.
3. Create a dedicated branch from the latest accepted `main`. Record exact base SHA in the workstream issue.
4. Suggested branch naming:
   - `agent/forge-<issue>-<scope>`
   - `agent/pixel-<issue>-<scope>`
   - `agent/sentinel-<issue>-<scope>`
5. One branch per complete authorized workstream/milestone. Keep implementation, tests, documentation, formatting and corrections together.
6. Never push directly to `main`, force-push, rewrite shared history, delete another agent's branch or merge your own PR.
7. Do not branch from an unaccepted agent branch or use an unmerged PR as a dependency.
8. Open one consolidated PR only when the authorized workstream is implemented and verified. Do not create a PR for every commit or small correction.
9. Link the primary issue and all cross-agent dependency issues in the PR.
10. The project owner reviews, accepts and merges. An open PR is not acceptance.

If a branch's base changes, inspect merge base and full diff. Never blindly rebase, merge or cherry-pick.

## 5. Communication and handoff format

Use issue comments for material updates and cross-agent communication. Every request must identify the receiving agent and include:

- Requirement and business reason.
- Exact interface/data contract needed.
- Affected paths or components.
- Acceptance criteria and expected response.
- Security/privacy implications.
- Whether the request blocks current work.

Every meaningful update must include:
- Status: NOT STARTED / IN PROGRESS / BLOCKED / READY FOR REVIEW.
- Authorized scope and base commit.
- Branch and latest SHA, if applicable.
- Completed work and changed files.
- Commands/tests run and exact results.
- CI run/job links and whether they tested the exact head.
- Dependencies, risks and owner decisions required.
- Next step.

A test not run must be marked **NOT RUN**, with a reason. Never fabricate evidence or overstate progress.

## 6. Decision and documentation policy

Important information must remain visible and durable in the repository.

### Where decisions belong

| Decision type | Canonical location |
|---|---|
| Accepted architecture/security decision | New or updated ADR under `docs/execution/`, after owner acceptance |
| Proposed architecture or unresolved question | Clearly labelled **PROPOSED** in the relevant workstream issue and/or workstream document |
| API request/response/error contract | A versioned contract document in `docs/contracts/` or the approved OpenAPI source; FORGE owns API semantics, PIXEL reviews consumer needs |
| Database schema/constraints/migration contract | `docs/database-schema.md` and migration/model implementation; SENTINEL owns schema details |
| Auth/session/platform contract | SENTINEL workstream documentation and accepted ADR if it changes security architecture |
| Agent-specific plan/progress | `docs/execution/<agent>-workstream.md` plus primary issue |
| Current overall project status | `docs/execution/current-status.md`, maintained by orchestrator |
| Chronological engineering decisions and evidence | `docs/execution/engineering-log.md`, maintained by orchestrator |
| Phase objectives and gates | `docs/execution/phase-wise-execution-plan.md`, maintained by orchestrator |

### Required documentation discipline

- A significant decision must not exist only in an agent's private context or an ephemeral chat.
- An issue comment may introduce a decision, but link the durable document when the decision is accepted.
- Distinguish **IMPLEMENTED**, **TESTED-UNIT**, **TESTED-INTEGRATION**, **TESTED-OFFLINE**, **TESTED-SANDBOX**, **OBSERVED-IN-PROVIDER**, **DOCUMENTED**, **ASSUMED** and **UNVERIFIED**.
- Never describe a proposal as accepted.
- Never describe a mock as real integration or an offline result as provider evidence.
- Record why a decision was made, alternatives considered, consequences, security implications, owner acceptance and links to verification.
- Do not copy customer datasets or raw pilot ZIP contents into GitHub.

## 7. Phase 3B durable action dispatcher — ACCEPTED / MERGED

Phase 3B was accepted by the project owner through [PR #37](https://github.com/Praneeth0910/RelayX/pull/37).

- Accepted main / merge commit: `e4af83d8b3343eac1023dfe004fdf24b9340a129`.
- Tested PR head: `d83f8280ef546b4c452b348c9f3103291d6c16ed`.
- Phase 0 offline run [51631809020](https://github.com/Praneeth0910/RelayX/actions/runs/51631809020): Ubuntu and Windows passed; 20 offline proxy tests on each OS plus documentation validation.
- Phase 1/PostgreSQL run [51631808916](https://github.com/Praneeth0910/RelayX/actions/runs/51631808916): strict compile/lint/format, fresh PostgreSQL 16 migration, repeat upgrade, Alembic head, RLS and patch checks passed; **220 tests passed, 1 warning**.
- Phase 2/TMS run [51631809017](https://github.com/Praneeth0910/RelayX/actions/runs/51631809017): strict compile/lint/format, TMS unit/contract suite and patch checks passed; **182 tests passed, 1 warning**.
- No live TMS request, real shipment write, webhook registration or actual customer message was performed. Runtime write defaults remain disabled and dry-run remains enabled.

The merged Action/Outbox/permit/worker interface is now the only permitted TMS write-execution path. Do not edit the merged migration `0003_action_dispatch_runtime`, rewrite accepted migrations or create a competing dispatcher. Future schema evolution must use a new revision after contract review and owner authorization.

## 8. Current bounded work authorizations

These authorizations are deliberately limited to the named workstream and do not authorize unrelated identity, provider or production decisions.

### FORGE — Phase 4 conversation engine and backend contracts

- Phase 4 implementation is authorized from current accepted main `e4af83d8b3343eac1023dfe004fdf24b9340a129`.
- Owns conversation application logic, multilingual intent/entity extraction, prompt/response handling, deterministic policy integration, API contracts/routes, and service/worker implementation within FORGE-owned paths.
- Must publish versioned API contracts and coordinate persistence requests with SENTINEL #30 and UI consumption with PIXEL #28.
- Must use the accepted Phase 3B dispatcher for all operational TMS writes; no direct TMS bypass or live external operations.
- Operator route integration must wait until SENTINEL's operator principal interface and tests are reviewed/accepted.
- Customer-scoped conversation grants/BFF are not approved; do not expose enumerable or unscoped customer APIs. Keep such contracts PROPOSED until separately accepted.

### PIXEL — M1 frontend foundation

- M1 remains authorized under `frontend/**`: design tokens, route shells, accessible primitives, responsive navigation, neutral empty/loading/error/pending states, frontend tooling and tests.
- Approved stack: Next.js App Router, React, strict TypeScript, Tailwind semantic tokens, accessible primitives, Vitest/React Testing Library and Playwright.
- No mock business records, fake metrics, simulated conversations, API calls, authentication/session, customer grants or operational action controls in M1.
- M1 is NOT READY FOR REVIEW until a reproducible lockfile and clean `npm ci` exist and exact-head lint, typecheck, unit, browser and production build checks pass.
- PIXEL owns the lockfile and all `frontend/**`; SENTINEL owns frontend CI under `.github/workflows/**`.
- **Owner-accepted M1 exception (PR #53):** the owner merged `.agents/skills/frontend-design/**` and root `skills-lock.json` with the M1 foundation. This one-time exception does not transfer general ownership of `.agents/**` or root skill management to PIXEL; future changes to those paths require explicit owner authorization or a separate ownership assignment.

### SENTINEL — bounded operator-auth platform core

- The project owner explicitly authorized the provider-neutral OIDC/JWKS operator-token verifier on 2026-12-24 (verbatim approval recorded in Issue #30).
- Authorized scope: disabled-by-default operator access-token verification against owner-configured HTTPS JWKS URL, exact issuer/audience, reviewed asymmetric algorithm allowlist, immutable tenant-bound operator principal with closed permissions, permission dependency, and transaction-local RLS database session.
- SENTINEL owns `backend/app/core/**`, `backend/app/db/session.py`, platform configuration/Compose and `backend/tests/platform/**`.
- Preserve the existing HS256 tenant verifier and transaction-local RLS semantics.
- Explicit exclusions: no IdP selection or login/token issuance, no browser BFF/cookie session, no customer conversation grant issuance/revocation, no CORS changes in FORGE-owned `backend/app/main.py`, no KMS/secret-manager selection, no Phase 3B changes, and no schema/migration change in this increment.
- Tests must use an injected fake JWKS client; no external IdP/network is used in tests. The principal/session contract must be published for FORGE and PIXEL before integration.



## 9. Product and security invariants

All agents preserve:
- TMS is authoritative for shipment state.
- LLM interprets and drafts; deterministic code authorizes.
- No route, frontend component or LLM can bypass the TMS adapter.
- Every external write uses the accepted durable Action/Outbox/dispatcher pathway.
- No exactly-once claim without provider evidence.
- Ambiguous writes are not blindly retried with a new key.
- STOP suppresses queued/future communication; it is distinct from operational action authorization.
- Human takeover pauses automation; only explicit server-authorized release resumes it.
- No success state is displayed before authoritative backend confirmation.
- No raw credentials, `.env`, real customer data or unmasked PII in GitHub.
- Runtime database credentials do not bypass RLS or hold migration privileges.
- Evaluation endpoints remain flag-gated and must not become authentication bypasses.

## 10. Review and acceptance checklist

A workstream is **READY FOR REVIEW** only when:
- Scope and path ownership were respected.
- The exact base and tested commit SHAs are recorded.
- Required implementation and tests are complete.
- Formatting, lint, type/build checks pass.
- Applicable integration/security tests pass.
- CI has completed on the exact PR head.
- Critical/high findings are resolved or clearly disclosed as a blocker.
- Documentation and decision records are updated.
- Limitations and unverified assumptions are explicit.
- One consolidated PR is open and linked to its workstream issue.

Only the project owner can mark work ACCEPTED and merge it.

## 11. Stop conditions

Stop and report BLOCKED if authorization is missing, a contract is unclear, work overlaps another agent's files, a critical security/data-integrity issue appears, an unsafe provider assumption is required, a destructive migration is proposed, or verification cannot prove the acceptance criteria.

When blocked, write the exact question and the smallest required decision in the appropriate GitHub issue. Do not solve blockers by creating duplicate systems, changing ownership, removing safety controls or silently expanding scope.


## Current authorized parallel workstreams (2026-12-25)

**Current accepted main:** `41f3446652e0cd2fc34679aee08a36392bedbd12` (PR #91 merge; PR #92 integration-readiness report also merged).

- **FORGE:** PR #68 detail-read API increment is complete/accepted. Provide the requested read-only API/service review in merged PR threads #72–#75. Do not begin further messaging, consent, provider, timeline or worker implementation until the relevant contracts and a bounded owner authorization exist.
- **PIXEL:** M1 PR #53 and synthetic-only M2 PR #89 are accepted. Final selector/mobile correction PR #91 is merged at `41f3446652e0cd2fc34679aee08a36392bedbd12`; exact-head Frontend Validation #51741649354 and required aggregate gate #51741649327 passed, including desktop/tablet/mobile Playwright. The UI remains disconnected; no auth/API/live data/operational controls. The legacy feature branch has a divergent two-commit reduced-mock follow-up (2 ahead / 15 behind) and must not be merged over the richer PR #89 implementation.
- **SENTINEL:** PR #69 tenant-read-isolation increment and PR #40 platform verifier are accepted. Review schema/RLS/auth/secret-custody implications in merged PR threads #72–#75; no new migration, runtime or deployment task is inferred.
- **IDENTITY:** PR #72 proposal is merged but remains PROPOSED; resolve routed security/API/browser review findings and prepare the owner decision packet in the PR #72 discussion.
- **MESSAGING:** PR #73 proposal is merged but remains PROPOSED; resolve routed persistence/API/consent review findings and cross-align with PR #74 in the PR #73 discussion.
- **RECEIPTS:** PR #74 proposal and eight offline fixtures are merged but remain PROPOSED; validate provider evidence and fixture coverage in the PR #74 discussion.
- **INSIGHTS:** PR #75 proposal is merged but remains PROPOSED; validate source fields and metric definitions in the PR #75 discussion.
- **PHASE4-COORD:** integration-readiness report [PR #92](https://github.com/Praneeth0910/RelayX/pull/92) is merged at `dc2d348cc082b8095fe2984569dee1eaf566e022`; report path `docs/execution/phase4-contract-integration-review.md`. Maintain the owner decision register only; no production code or merge authority.

### Phase 4 specialist branch checkpoint — 2026-12-25

- IDENTITY: `709e1f68f730ba72131c67be7f85f9d34aea99ed`, 2 ahead / 46 behind; branch diff still carries five out-of-date `.cursor/agents/*.md` files plus the customer-access contract.
- MESSAGING: `d0e17dfef8298740515ddf7579240943697490c3`, 1 ahead / 45 behind.
- RECEIPTS: `14fb08b120f97ccaa9653159102efbab18a4c706`, 3 ahead / 16 behind; seven synthetic edge-case fixtures (09–15) are present on this branch only.
- INSIGHTS: `09bc9e3c332f4ad8cf0e9e926cd4382dc1e0b064`, 1 ahead / 45 behind.
- Reviewer/specialist-authored line-by-line dispositions were not visible in the canonical PR #72–#75 threads at this check. A branch commit is progress evidence, not completed review acknowledgement.
- All four contracts remain PROPOSED. Each specialist must sync main normally, retain a narrow one-contract diff, resolve outstanding semantics and submit a consolidated revision PR. No runtime/schema/provider work is authorized until the owner accepts the relevant contract and issues a bounded implementation assignment.
