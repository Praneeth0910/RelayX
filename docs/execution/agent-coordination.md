# RelayX Multi-Agent Coordination Agreement

- **Status:** Active engineering operating agreement
- **Created:** 2026-12-24
- **Repository:** [Praneeth0910/RelayX](https://github.com/Praneeth0910/RelayX)
- **Coordination hub:** [Issue #32](https://github.com/Praneeth0910/RelayX/issues/32)
- **Authority:** Project owner retains final product, architecture acceptance and merge authority.

This document is the shared operating contract for FORGE, PIXEL, SENTINEL and the technical orchestrator. It is intentionally repository-visible so agents can independently inspect the same boundaries, decisions and evidence.

## 1. Operating model

All agents work in one repository and communicate only through GitHub. The repository is the shared source of truth; no agent should rely on private chat, hidden context or assumptions about another agent's work.

The team is:

| Identity | Role | Primary responsibility |
|---|---|---|
| FORGE | Backend & AI Engineering | Backend APIs, domain/application logic, conversation intelligence, integrations and workflow workers |
| PIXEL | Frontend & Product Experience | Customer chat, operations console, design system, client-side API integration and frontend QA |
| SENTINEL | Database & Platform Engineering | PostgreSQL, RLS, migrations, backend platform primitives, infrastructure, CI/CD, evaluation infrastructure and observability |
| Technical orchestrator | Architecture, integration and review | Maintain the roadmap, coordinate contracts, inspect diffs/CI, resolve cross-agent ambiguity, maintain canonical project records |
| Project owner | Product and final technical authority | Authorize scope, accept ADRs and PRs, approve risky changes and merge |

The orchestrator communicates with agents through GitHub issues, PRs, commits and review comments only. Agents must do the same.

## 2. Workstream issue index

Each agent has exactly one primary workstream issue. Substantial cross-agent requests use linked dependency issues or comments.

- [FORGE — Backend & AI Engineering (#27)](https://github.com/Praneeth0910/RelayX/issues/27)
- [PIXEL — Frontend & Product Experience (#28)](https://github.com/Praneeth0910/RelayX/issues/28)
- [PIXEL → SENTINEL — Authentication, session & runtime contract (#29)](https://github.com/Praneeth0910/RelayX/issues/29)
- [SENTINEL — Database & Platform Engineering (#31)](https://github.com/Praneeth0910/RelayX/issues/31)
- [Project control tower and decision index (#32)](https://github.com/Praneeth0910/RelayX/issues/32)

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
- SENTINEL: shared test configuration, schema/migration/RLS and evaluation infrastructure tests.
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

## 7. Phase 3B critical gate

At the last verified coordination baseline:

- `main`: `f7a7bca355b0a6d0f783d6a831e7892cf575d654`
- Active Phase 3B branch: `phase/3b-durable-action-dispatcher`
- Phase 3B head: `ccbfe5d5c0a287dbba3f792a51802caf46548e4b`
- The exact-head Phase 1/PostgreSQL and Phase 2 TMS workflows failed at the Ruff format check. The logs reported 18 backend files requiring formatting; downstream migrations and tests were not reached in those runs.

**Disposition: BLOCKED / NOT ACCEPTED.**

The Phase 3B dispatcher and migration are owned by the existing orchestration closeout. No agent may:
- Edit that branch.
- Create a competing dispatcher.
- Duplicate or replace migration `0003_action_dispatch_runtime`.
- Start action-dependent conversation implementation.
- Assume its database integration passed.
- Bypass the durable action interface.

The orchestrator will update Issue #32 and the canonical status after inspecting fresh exact-head workflow evidence. Once Phase 3B is accepted and merged by the owner, dependent workstreams must re-read the actual merged code and contracts and start from the updated `main`.

## 8. Current bounded work authorizations

These are coordination boundaries, not permission to skip phase gates.

### FORGE
- Read-only reconnaissance is complete.
- May prepare draft API contract proposals and application persistence requirements in GitHub.
- Must not implement conversation/action features that depend on Phase 3B until that phase is accepted and merged.
- Must coordinate storage requirements with SENTINEL and API consumption with PIXEL.

### PIXEL
- May implement the frontend foundation and product shell under `frontend/**`.
- Approved direction: Next.js App Router, React, strict TypeScript, Tailwind CSS with project-owned semantic tokens, accessible primitives (use Radix only where useful), Vitest/React Testing Library and Playwright for browser journeys.
- May use explicitly labelled synthetic/mock fixtures for UI development.
- Must not claim real API integration or protected customer/operator access while FORGE/SENTINEL contracts are pending.
- Real action controls must wait for the accepted dispatcher and backend authorization contracts.

### SENTINEL
- Read-only reconnaissance and platform contract work are authorized.
- May work on the PIXEL #29 auth/session/runtime dependency and publish proposals for owner acceptance.
- Must not change the unaccepted Phase 3B migration/models or implement an unapproved identity provider, token issuer, encryption/KMS provider or destructive schema change.
- May propose independent CI/development-environment work after confirming it does not conflict with PIXEL's selected toolchain.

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
