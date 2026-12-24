# RelayX — Current Engineering Status

**Last updated:** 2026-12-24
**Repository:** [Praneeth0910/RelayX](https://github.com/Praneeth0910/RelayX)

## At a glance

| Workstream | Status | Evidence |
|---|---|---|
| Phase 0 baseline and offline hardening | Accepted via offline-only exit | PR #3 and PR #4 merged to main |
| ADR-002 — durable action execution | Accepted 2026-12-24 | Provider experiments A/B/C deferred; safeguards mandatory |
| ADR-004 — canonical conversation states | Accepted 2026-12-24 | Nine active and three terminal states; contract tests merged |
| ADR-005 — backend technology and tenant boundary | Accepted for Phase 1 | Python 3.11, FastAPI, Pydantic v2, SQLAlchemy 2.1, psycopg 3, Alembic, PostgreSQL RLS |
| Phase 1 backend foundation | In progress | Branch phase/1-backend-foundation |
| Initial PostgreSQL migration | In progress; not verified | Frozen schema snapshot created; PostgreSQL CI still being repaired |
| Backend unit / RLS tests | In progress; latest full run not green | Prior runs exposed issues; none counted as a full pass |
| Frontend | Not started | Scaffold only |
| Conversation engine / LLM | Not started | No runtime conversation implementation |
| TMS integration / action dispatch | Not started | Explicitly excluded from Phase 1 |
| 300-case evaluation harness | Not started | Dataset described in documents; no runnable evaluator claimed |
| Live TMS validation A/B/C | Deferred / unverified | No live TMS calls or writes used in Phase 1 |

## Repository and branch

- **Main base for Phase 1:** ce3798fc761cce5a46e14a0ddb3012be12cd9f13.
- **Working branch:** phase/1-backend-foundation.
- **Latest recorded code head:** d90873889ce16c2ba4edf104c82e6e23724ba667.
- **Work is not merged:** Phase 1 has no PR yet. Do not treat the branch as accepted.
- **Phase 1 report:** [phase-1-report.md](phase-1-report.md).
- **Technology decision:** [ADR-005](adr-005-backend-foundation-technology.md).
- **Accepted execution contract:** [ADR-002](adr-002-durable-action-execution.md).
- **Accepted conversation lifecycle:** [ADR-004](adr-004-canonical-conversation-states.md).

## Implemented on the Phase 1 branch (not yet fully verified)

- Python backend package metadata and dependency configuration.
- FastAPI app factory, typed Pydantic settings and startup validation.
- Fixed-algorithm HS256 JWT verification with issuer/audience checks; no caller-selected tenant header and no token-issuance endpoint.
- Request ID handling, JSON logging and credential/sensitive request-data redaction.
- PostgreSQL SQLAlchemy models and tenant-scoped transaction context through transaction-local set_config('relayx.tenant_id', ..., true).
- Liveness and database-readiness endpoints plus tenant-scoped self-inspection.
- PostgreSQL RLS policies with ENABLE + FORCE, a restricted runtime relayx_app role, and a separate privileged migration role.
- Initial Alembic baseline with append-only triggers, immutable Action identity guard and durable Action/Attempt/Permit/Outbox structures.
- Docker Compose, environment example, Makefile and CI.
- Frozen schema snapshot backend/app/db/migrations/phase1_schema.py; revision 0001 imports this snapshot instead of mutable live ORM metadata.
- Tests for migration immutability, tenant isolation, request/logging/auth and ORM constraint contracts.

These are branch contents. The migration, PostgreSQL RLS behavior and test suite are **not accepted as working** until CI passes on the reviewed final head.

## Current verification state

Recent CI has repeatedly exposed real issues. Failed runs remain recorded in the engineering log and experiment registry; they are not hidden or counted as passes.

- Completed CI failures include Ruff import/format errors and an initial frozen migration snapshot future-import error. Those exact issues have corrective commits.
- A PostgreSQL run applied migration 0001, verified Alembic head, and passed 32 tests (1 deprecation warning); it failed only at git diff-check because origin/main was not fetched. The CI now fetches main before that check.
- That run predates the added duplicate-constraint-name guard test; the newest source + workflow head still needs a clean full run.
- Runs 51564011286 and 51564005561 were queued for latest head d908738; their final outcomes must be verified.
- PostgreSQL migration, migration-head idempotence, the expanded unit suite and RLS tests are still pending a green run on the latest head.

## Phase 0 provider-risk disposition

The owner explicitly deferred P0-TMS-A/B/C for the initial build. The following remain UNVERIFIED: provider idempotency scope/TTL, changed-payload conflict handling, concurrent duplicate behavior, retryable status codes and correlation/freshness of reconciliation evidence.

Mandatory controls from ADR-002:
1. At most one TMS write in flight per shipment.
2. Persist immutable action identity and exact protected payload.
3. Persist a STARTED attempt and one-shot dispatch permit before any network I/O.
4. Ambiguous writes become UNKNOWN_OUTCOME and require reconciliation or HUMAN_REVIEW.
5. Never blindly retry an ambiguous write or mint a new idempotency key for the same logical action.

No Phase 1 test may contact the TMS sandbox or perform any TMS write.

## Phase 1 acceptance gate — open

Phase 1 is not ready for review until all of the following pass on one identified branch head:

1. Clean dependency install, compile, Ruff lint and Ruff format.
2. Fresh PostgreSQL 16 database migrates from empty state to Alembic head.
3. Re-running Alembic upgrade leaves the database at the same head with no errors.
4. Unit and PostgreSQL integration tests pass, including RLS cross-tenant read/write and connection-pool context reset.
5. Runtime role is verified NOSUPERUSER and NOBYPASSRLS; the app does not connect as the database bootstrap/migration administrator.
6. Sensitive-data canary tests pass.
7. Phase 1 report, engineering log, experiment registry and benchmark register contain the exact SHA, commands, outcomes, counts, durations and limitations.
8. Independent review is recorded and a PR is opened for owner review.

Phase 2 must not start until you review and accept Phase 1. No migrations or code from this branch have been merged into main.


- **Latest migration failure:** [51564259591](https://github.com/Praneeth0910/RelayX/actions/runs/51564259591) — duplicate PostgreSQL constraint name on ActionAttempt; correction is on current branch head.
- **Current CI:** a new run on head 44b05b5 is required; do not claim migration/test success yet.


- **Partial Phase 1 evidence:** [51564582261](https://github.com/Praneeth0910/RelayX/actions/runs/51564582261): fresh PostgreSQL migration PASS, Alembic head PASS, 32 tests PASS / 1 warning; workflow failed at diff-check only because origin/main was missing. CI fetch fix committed in ef50723.


## Final Phase 1 verification

- CI: [51566364537](https://github.com/Praneeth0910/RelayX/actions/runs/51566364537), tested commit 1347def5af6bea19e46ddd91143c9cf6f1a9d21c.
- Fresh PostgreSQL 16.16 migration: PASS.
- Second alembic upgrade head: PASS.
- Alembic current: 0001_phase1 (head).
- Tests: 36 passed, 1 warning, 0 failures/errors (0.70s).
- Readiness success/503 behavior and JWT tenant-header precedence have direct tests.
- Base fetch and git diff --check: PASS.

**Phase 1 disposition: READY FOR OWNER REVIEW, not merged or accepted.** Phase 2 remains NOT STARTED pending your review.
