# RelayX Agent Operating Instructions

This repository is the single source of truth for the RelayX multi-agent engineering team.

Before changing code, read:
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

Cross-agent dependencies must be requested through GitHub issues. Never edit another agent's owned paths without an explicit owner-approved reassignment. SENTINEL exclusively owns `backend/tests/platform/**` for platform authentication/security tests; FORGE retains `backend/tests/unit/**`, contract and safety tests. Shared files and ownership details are defined in the coordination agreement.

## Communication

GitHub is the only inter-agent communication channel:
- Use one primary workstream issue per agent.
- Use linked issues/comments for cross-agent contracts and blockers.
- Link decisions, branches, commits, PRs and CI evidence.
- Do not claim another agent received a message unless it appears in GitHub.
- Do not rely on private agent channels or external chat.

Coordination hub: [Issue #32](https://github.com/Praneeth0910/RelayX/issues/32)

Workstreams:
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

## Current authorized parallel workstreams (2026-12-24)

- **FORGE:** Phase 4 conversation-engine and backend-contract work is authorized from current `main` `e4af83d8b3343eac1023dfe004fdf24b9340a129`. Use the accepted Phase 3B dispatcher. Operator-auth route integration waits for SENTINEL's tested and accepted principal contract; customer access grants/BFF remain unapproved.
- **PIXEL:** M1 frontend foundation remains active under `frontend/**`; no lockfile or exact-head frontend verification has been reported yet. No real API/auth or operational controls in M1.
- **SENTINEL:** bounded provider-neutral OIDC/JWKS operator-token verifier is owner-authorized on #30. It is not login, an IdP selection, browser session/BFF or customer-grant implementation. Tests belong in `backend/tests/platform/**`.
