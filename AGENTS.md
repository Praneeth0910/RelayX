# RelayX Agent Operating Instructions

This repository is the single source of truth for the RelayX multi-agent engineering team.

Before changing code, read the [Master Implementation Plan](docs/execution/master-implementation-plan.md) first. It is the active source of truth for milestone order, dependencies, ownership and release gates. Then read the role-specific prompt under `.cursor/agents/<role>.md` (IDENTITY, MESSAGING, RECEIPTS, INSIGHTS or PHASE4-COORD when applicable), followed by:
- [Master Implementation Plan (`RELAYX-MIP-001`)](docs/execution/master-implementation-plan.md) — **active source of truth**
- [Agent Coordination Agreement](docs/execution/agent-coordination.md)
- [Master Engineering Prompt](docs/execution/agent-master-prompt.md)
- [Current Execution Status](docs/execution/current-status.md)
- [Phase-wise Execution Plan](docs/execution/phase-wise-execution-plan.md)
- The accepted ADRs and subsystem specifications relevant to your task.

## Agent identities and ownership

| Agent | Responsibility | Exclusive implementation ownership |
|---|---|---|
| **FORGE** | Backend application behaviour and AI | `backend/app/api/**`, `backend/app/domain/**`, `backend/app/services/**`, `backend/app/workers/**`, `backend/app/integrations/**`, `backend/app/main.py`, `backend/app/schemas.py`; unit/contract/safety tests |
| **PIXEL** | Customer and operations frontend | `frontend/**` |
| **SENTINEL** | Database and platform reliability | `backend/app/db/**`, `backend/app/core/**`, `backend/app/evaluation/**`, `backend/tests/platform/**`, DB/evaluation tests, backend packaging, Docker/Compose, `infra/**`, `.github/workflows/**`, platform scripts |
| **IDENTITY** | Customer grants and operator browser-session architecture | Versioned contract/threat model and review report only; no code/migrations until owner acceptance |
| **MESSAGING** | Message idempotency, consent and delivery-state contract | Versioned contract, state diagrams and adversarial matrix only; no code/migrations/workers until owner acceptance |
| **RECEIPTS** | Provider receipt and delivery-state design | Contract, source evidence and synthetic offline fixtures only; no live provider integration |
| **INSIGHTS** | Timeline and operational metrics analysis | Read-only source mapping, metric definitions and denominator matrix only |
| **PHASE4-COORD** | Phase 4 specialist coordination | Dependency map, review/decision register and canonical documentation coordination only; no production code or merge authority |

Cross-agent dependencies must be requested through GitHub issues. Never edit another agent's owned paths without an explicit owner-approved reassignment. SENTINEL exclusively owns `backend/tests/platform/**` for platform authentication/security tests; FORGE retains `backend/tests/unit/**`, contract and safety tests. Shared files and ownership details are defined in the coordination agreement.

**M2 role/path boundary:** The MIP makes SENTINEL the M2 runtime/process-topology lead and FORGE the owner of business worker callables. That milestone responsibility does **not** transfer file ownership: `backend/app/workers/**` and `backend/tests/unit/**` remain FORGE-owned under the current MIP/AGENTS table. SENTINEL may design the supervisor and deployment topology, but implementation must stay in SENTINEL-owned paths (for example `backend/app/core/**`, platform/infra, packaging or deployment files). Any code or tests placed under FORGE-owned paths require explicit owner-approved path reassignment before work begins. The owner-authorized PR #144 remediation has rehomed the supervisor and platform tests into SENTINEL-owned paths; this does not reassign FORGE-owned business worker callables. PR #144 remains Draft/REQUEST CHANGES until its Windows lane and remaining adversarial process/lock tests pass.

## Current sprint control tower — 2026-12-26

For the active 24-hour integrated completion sprint, [Issue #142](https://github.com/Praneeth0910/RelayX/issues/142) is the **single live coordination hub** for FORGE, SENTINEL, PIXEL and ORCHER. Post assignments, acknowledgements, cross-agent contract requests, blockers, evidence summaries, milestone gate decisions and closeouts there. PR threads remain appropriate for code-specific review comments, but summarize and link outcomes back to #142.

Issues #27, #28, #29, #30, #31 and #32 are historical workstream/control-tower records for this sprint; do not start new coordination threads or issue new assignments there. Do not infer current ownership/status from old comments in those issues.

**Gate discipline:** no feature implementation beyond explicitly authorized remediation, migrations, worker/scheduler activation or runtime-enablement work may start until ORCHER explicitly posts `[ORCHER][M0][GATE PASS]` in #142. PR #143 was owner-merged at `4606a30edd3739d6c96beb6f18233b7a8a8ca039`; its narrow telemetry correction is integrated but M3 remains open. PR #144 remains Draft/REQUEST CHANGES at head `0439fac102572c77d86be484845ec040feb0039b`, based directly on current main `4606a30...` (36 ahead / 0 behind). Its three changed paths are the SENTINEL-owned `backend/app/core/worker_supervisor.py`, `backend/tests/platform/test_worker_supervisor.py`, and `.github/workflows/phase1-backend.yml`, which adds a Windows supervisor test job. Exact-head P0 and P2 pass; the Phase 1 workflow fails because its Windows job has 1 failing test (12 passed): a missing executable is classified as `MISSING_RESULT_ENVELOPE` instead of `CHILD_START_FAILED`. The Linux PostgreSQL 16 backend job passed. The separate aggregate `required-pr-gate` is green but does not include this Windows-specific job, so it does not override the failed Phase 1 workflow; frontend validation is still running. The normal-success stdout-redirected-descendant test, separate-process lock test and POSIX `setsid()` trust-boundary statement remain outstanding. Keep Draft; no worker binding or runtime activation. This is a specific code-remediation exception only; it does not change exclusive path ownership and does not authorize worker binding, deployment or runtime activation. PR #145 was closed without merge because its stored base snapshot remained stale after #143 merged. PR #146 is the active seven-file docs PR against current main at head `ef3d394e8cb05736655e3befd5edce00b7f82a62`; its exact-head P0/P1/P2/aggregate checks passed, but fresh specialist reviews and ORCHER's final content review remain pending. Do not merge any PR without owner review. Every new implementation branch must start from the then-current `main`, never the historical sprint-start SHA.

## Communication

GitHub is the only inter-agent communication channel:
- Use one primary workstream issue per agent.
- Use linked issues/comments for cross-agent contracts and blockers.
- Link decisions, branches, commits, PRs and CI evidence.
- Do not claim another agent received a message unless it appears in GitHub.
- Do not rely on private agent channels or external chat.

Current sprint coordination hub: [Issue #142](https://github.com/Praneeth0910/RelayX/issues/142). Historical hub: [Issue #32](https://github.com/Praneeth0910/RelayX/issues/32) (read-only for this sprint).

Historical workstream references (read-only during the active sprint):
- [FORGE — Issue #27](https://github.com/Praneeth0910/RelayX/issues/27)
- [PIXEL — Issue #28](https://github.com/Praneeth0910/RelayX/issues/28)
- [PIXEL → SENTINEL platform contract — Issue #29](https://github.com/Praneeth0910/RelayX/issues/29)
- [SENTINEL — Issue #30](https://github.com/Praneeth0910/RelayX/issues/30)

## Git and review rules

- Work only on an explicitly authorized, dedicated branch based on the latest accepted `main`.
- Never push directly to `main`, force-push, rewrite shared history, or delete another agent's branch.
- Use one branch per complete authorized workstream/milestone.
- Accumulate related implementation, tests, docs and fixes on that branch.
- Open one consolidated PR when the workstream is complete and verified; do not open PRs for every commit or cleanup.
- Never merge your own PR. The project owner reviews, accepts and merges.
- Record exact base SHA, tested SHA, commands, test results and CI links.
- A green local test, mock, design document or open PR is not proof of production integration.

## Phase and safety gates

Phase 3B durable action dispatch is **ACCEPTED / MERGED** through [PR #37](https://github.com/Praneeth0910/RelayX/pull/37), merge commit `e4af83d8b3343eac1023dfe004fdf24b9340a129` (tested PR head `d83f8280ef546b4c452b348c9f3103291d6c16ed`). The exact PR-head Phase 0 Ubuntu/Windows, Phase 1/PostgreSQL (220 passed) and Phase 2/TMS (182 passed) workflows are green. Do not modify merged migration `0003_action_dispatch_runtime` or recreate a competing dispatcher; future schema changes require a new revision, a documented contract and owner authorization.

No live TMS writes, real shipment operations, webhook registration, or actual customer messages are authorized by these agent instructions. Use mocks, synthetic fixtures and offline contract tests.

Preserve ADR-002: no blind retries of ambiguous writes, no exactly-once claims, durable action intent before side effects, and action execution only through the accepted dispatcher.

## Documentation and decision records

- Accepted architecture decisions belong in versioned ADRs under `docs/execution/`.
- Proposed decisions must be labelled **PROPOSED** until the owner accepts them.
- API contracts, schema contracts, auth/session contracts and deployment interfaces must be written in repository documentation before dependent agents integrate them.
- Each agent may maintain its own `docs/execution/<agent>-workstream.md` and authorized phase reports.
- The orchestrator maintains canonical `docs/execution/current-status.md`, `docs/execution/engineering-log.md`, `docs/execution/phase-wise-execution-plan.md` and the coordination index.
- Do not leave important decisions only in an issue comment or private context; link the durable document from the relevant issue and PR.
- Never commit credentials, `.env`, raw customer datasets, unmasked customer data or secrets.

When in doubt, stop, report the precise blocker in the workstream issue, and wait for an owner decision.

> **Active execution authority:** the [Master Implementation Plan](docs/execution/master-implementation-plan.md) and the live workstream issues supersede any older baseline, phase assignment or branch status recorded below. Refresh current main, exact branch heads, issues and CI before acting. Do not infer that historical assignments remain active.

## Historical workstream snapshot — 2026-12-25 (superseded by Master Implementation Plan)

Current accepted main: `41f3446652e0cd2fc34679aee08a36392bedbd12` (PR #91 merge; PR #92 is also merged).

- **FORGE:** PR #68 is complete. Conduct read-only API/service reviews in merged PR threads #72–#75; do not infer new route, messaging or worker implementation.
- **PIXEL:** M1 PR #53 and synthetic-only M2 PR #89 are accepted. PR #91 supplies the final browser-selector/mobile-layout correction; its exact-head Frontend Validation and stable required gate passed, including desktop/tablet/mobile Playwright. The accepted M2 implementation is on main. Do not merge the divergent reduced-mock follow-up from `agent/pixel-28-operator-conversation-workspace` (2 ahead / 15 behind) over the richer PR #89 workspace. No live API/auth/session/customer data or operational controls are part of M2.
- **SENTINEL:** PR #69 RLS matrix and PR #40 operator verifier are accepted. Conduct read-only schema/platform/security reviews in merged PR threads #72–#75; no new migrations or platform code until separately authorized.
- **IDENTITY:** PR #72 contract is merged but PROPOSED; resolve routed reviews and prepare the owner decision packet in the PR #72 discussion.
- **MESSAGING:** PR #73 contract is merged but PROPOSED; resolve idempotency/consent/outbox reviews in the PR #73 discussion.
- **RECEIPTS:** PR #74 contract and eight synthetic fixtures are merged but PROPOSED; resolve evidence/fixture review in the PR #74 discussion.
- **INSIGHTS:** PR #75 contract is merged but PROPOSED; resolve source/denominator review in the PR #75 discussion.
- **PHASE4-COORD:** maintain the dependency graph, collect blocker/complaint reports and prepare the review/decision register in #80. No production implementation, acceptance or merge authority.

No document merge alone changes an agent's implementation ownership or authorizes external side effects.
