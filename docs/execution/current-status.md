# RelayX — Current Engineering Status

**Last updated:** 2026-12-24
**Repository:** [Praneeth0910/RelayX](https://github.com/Praneeth0910/RelayX)

## At a glance

| Workstream | Status | Evidence |
|---|---|---|
| Product discovery and architecture | Documented | Existing `docs/*.md` |
| ADR-001 domain model | Accepted design decision | One active conversation per NDR event |
| Phase-wise execution process | Merged | PR #1 |
| Phase 0 baseline / ADR-002 proposal | Merged to main | PR #2; merge SHA `d9a4c38652d4b804f89a67f8e8c801ede96d362f` |
| Phase 0 offline proxy/security hardening | Merged and CI verified | PR #3; merge SHA `0abee682f8ee6fe763881a37920fd12dad16f0bd` |
| ADR-002 durable action execution | Accepted 2026-12-24 | `docs/execution/adr-002-durable-action-execution.md`; A/B/C provider experiments deferred/unverified |
| ADR-004 conversation state vocabulary | Accepted 2026-12-24 | `docs/execution/adr-004-canonical-conversation-states.md` |
| Backend implementation | Phase 1 in progress | Branch `phase/1-backend-foundation`; foundation implementation underway |
| Database migrations | Phase 1 in progress | Initial Alembic baseline being implemented and verified |
| Frontend implementation | Not started | Frontend source files remain scaffolds |
| Evaluation harness / 300-case corpus | Not started | Dataset described in docs, not present as runnable repo data |
| Live TMS validation A/B/C | Blocked / unverified | No live test authorization or credentials used in this workstream |

## Current repository state

- **Main after PR #4:** `ce3798fc761cce5a46e14a0ddb3012be12cd9f13`.
- **Phase 1 branch:** `phase/1-backend-foundation`, created from that exact `main` snapshot.
- **Merged PR:** [#3 — Phase 0 proxy hardening and canonical conversation state contract](https://github.com/Praneeth0910/RelayX/pull/3).
- **PR #3 tested head:** `727d2d9c6d13820f6d31b08238fe2cd78b4c777f`.
- **Push CI:** [51547936155](https://github.com/Praneeth0910/RelayX/actions/runs/51547936155) — Ubuntu and Windows succeeded.
- **PR CI:** [51547940083](https://github.com/Praneeth0910/RelayX/actions/runs/51547940083) — Ubuntu and Windows succeeded.
- The Phase 0 security-hardening branch was merged with squash; its changes are now in `main`.

## What is complete

- Repository and experiment-harness baseline was documented.
- ADR-002 conservative durable-action proposal was published; it is not yet accepted.
- Proxy now rejects fragment-bearing request targets and redacts their contents in evidence.
- Proxy redaction tests cover synthetic query/header/fragment credential canaries.
- Python offline network audit checks DNS, bind, connect, connect_ex, sendto and sendmsg where available, including instrumented child Python processes.
- Python guard limitations are explicitly documented; it is not an OS-level sandbox.
- Canonical conversation statuses are aligned across the schema draft, workflow, diagrams and Ops Console.
- ADR-004 defines nine non-terminal and three terminal conversation states; Action uncertainty remains a separate lifecycle.
- A documentation contract validator and unit tests catch schema/workflow status drift.
- Cross-platform CI is in place for compile, documentation tests, status validation, offline proxy tests and whitespace checks.
- Engineering log, experiment registry, benchmark register, current status and Phase 0 report are maintained.

## Final PR #3 verification snapshot

At tested head `727d2d9c6d13820f6d31b08238fe2cd78b4c777f`, on both Ubuntu 26.04 / Python 3.11.18 and Windows Server 2025 / Python 3.11.9:

- Compileall: PASS.
- Documentation contract tests: 4/4 passed.
- Direct conversation status validator: PASS (9 active / 3 terminal).
- Offline proxy/network-audit tests: 20/20 passed.
- Observed network hosts: `127.0.0.1`, `::1` only.
- `sendmsg`: enabled and tested on Ubuntu; unavailable on Windows.
- `git diff --check origin/main...HEAD`: PASS.
- Proxy test runtime: 9.997s Ubuntu; 12.198s Windows.

These are offline correctness tests. They are not application performance benchmarks, live TMS sandbox evidence, staging evidence, or production results.

## Phase 0 disposition — accepted offline-only exit

The owner approved ADR-002 and ADR-004 on 2026-12-24 and explicitly deferred TMS experiments A/B/C for the initial build. Provider idempotency, payload-conflict and concurrency semantics remain UNVERIFIED. The residual-risk decision is recorded in ADR-002 and the Phase 0 report. No live TMS write is authorized by this decision.

## Phase 1 — Backend foundation

**Authorized and in progress.** Branch: `phase/1-backend-foundation`, based on main `ce3798fc761cce5a46e14a0ddb3012be12cd9f13`.

Phase 1 is implementing configuration, logging/request correlation, PostgreSQL access, versioned migrations, tenant JWT context + database RLS, health/readiness, setup files and automated tests. See [phase-1-report.md](phase-1-report.md).

No live TMS calls, synthetic shipments or customer data are used in Phase 1.

## Next phase

**Phase 1 — Backend foundation is NOT STARTED.** It must not begin until the Phase 0 architecture/ADR acceptance gate is recorded. The Phase 1 branch must be created from the latest accepted `main`, with a fresh phase report, test evidence, and PR.
