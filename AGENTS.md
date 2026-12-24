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
| **SENTINEL** | Database and platform reliability | `backend/app/db/**`, `backend/app/core/**`, `backend/app/evaluation/**`, DB/evaluation tests, backend packaging, Docker/Compose, `infra/**`, `.github/workflows/**`, platform scripts |

Cross-agent dependencies must be requested through GitHub issues. Never edit another agent's owned paths without an explicit owner-approved reassignment. Shared files and ownership details are defined in the coordination agreement.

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

The Phase 3B durable action dispatcher is not accepted. The branch `phase/3b-durable-action-dispatcher` is an orchestration-owned critical path. Do not edit it, duplicate its migration/dispatcher, or implement dependent action execution until it is accepted and merged. See the coordination agreement and Issue #32 for the latest gate.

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