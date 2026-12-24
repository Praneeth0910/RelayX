# RelayX — Phase 1 Backend Foundation Report

- **Phase:** 1 — Backend foundation
- **Status:** IMPLEMENTED; CI VERIFIED; DRAFT PR FOR OWNER REVIEW
- **Branch:** `phase/1-backend-foundation`
- **Base main SHA:** `ce3798fc761cce5a46e14a0ddb3012be12cd9f13`
- **Authorized:** 2026-12-24, after owner acceptance of ADR-002 and ADR-004
- **Live TMS:** Not used; A/B/C explicitly deferred

## Owner decisions carried into implementation

- ADR-002 accepted with provider experiments P0-TMS-A/B/C deferred for the initial build. Provider idempotency, same-key conflict, concurrency and reconciliation guarantees remain UNVERIFIED.
- ADR-004 accepted; nine active and three terminal conversation statuses are the persistence/API contract.
- Phase 0 accepted via an offline-only exit. The decision permits local service and schema implementation, not live TMS writes.

## Phase 1 scope

1. Typed environment configuration and startup validation.
2. FastAPI application factory and versioned API structure.
3. Request ID propagation and structured redaction-aware logging.
4. PostgreSQL SQLAlchemy models and session/transaction boundary.
5. Alembic baseline migration including tenant RLS and durable action/outbox scaffolding consistent with ADR-002.
6. Signed JWT tenant context; no caller-controlled tenant header and no token-issuance endpoint.
7. Liveness/readiness endpoints and a tenant-scoped self-inspection endpoint.
8. Docker Compose/local developer setup and CI against real PostgreSQL.
9. Unit/integration/security tests plus documentation, experiment and benchmark records.

## Explicit exclusions

No TMS HTTP client, webhook/polling ingestion, customer message delivery, outbox dispatcher, action worker, retries, reconciliation worker, LLM call, competition evaluation endpoint, frontend, Redis dependency or production deployment is implemented in this phase. In particular, creating Action/Outbox tables does not mean actions are executed.

No live TMS API call, synthetic shipment, external write or customer-data fixture is permitted as part of Phase 1.

## Acceptance criteria

- Clean dependency install from backend project metadata.
- Fresh PostgreSQL database upgrades from empty state to Alembic head.
- Liveness endpoint works independently of PostgreSQL; readiness accurately reflects database availability.
- Verified JWT claims produce a tenant context; missing/invalid/expired/wrong issuer/wrong audience tokens fail closed.
- RLS blocks cross-tenant reads and writes even when application query filters are omitted.
- Tenant context uses transaction-local `set_config` and does not leak across pooled connections.
- Sensitive config values and raw request bodies/query strings are not logged.
- Docker Compose starts PostgreSQL and backend with health dependency.
- CI runs migration, test suite, lint/format checks and diff whitespace validation.
- Report includes exact SHA, commands, environment, counts, duration, failed attempts and limitations.

## Experiment and benchmark plan

| ID | Experiment | Method | Status |
|---|---|---|---|
| P1-BOOT-001 | Liveness without DB | TestClient `/health/live` while DB unavailable | Pending |
| P1-DB-001 | Fresh migration | `alembic upgrade head` against empty PostgreSQL 16 | Pending |
| P1-DB-002 | Migration idempotent head check | `alembic upgrade head` twice, `alembic current` | Pending |
| P1-TEN-001 | JWT tenant authentication | valid, missing, malformed, expired, issuer/audience mismatch | Pending |
| P1-RLS-001 | Cross-tenant read isolation | two tenants; query tenant B under tenant A context | Pending |
| P1-RLS-002 | Cross-tenant write isolation | insert/update tenant B row under tenant A context | Pending |
| P1-RLS-003 | Connection context reset | alternate tenant sessions through same pool | Pending |
| P1-LOG-001 | Secret/request-data redaction | synthetic bearer/password/API-key/phone/long numeric canaries | Pending |
| P1-READY-001 | Database readiness | ready with DB up, 503 when unavailable | Pending |

No benchmark result is claimed until commands run on an identified commit.

## Work log

Initial branch created from the latest `main` on 2026-12-24. Implementation and verification entries are appended as work proceeds.


## 7. Implementation progress — 2026-12-24

### Committed foundation

- Python project metadata and dependency pins.
- Pydantic settings with a mandatory 32-character minimum JWT secret, issuer/audience validation, timezone validation and TMS rate-limit ceiling.
- FastAPI app factory, request-ID propagation, JSON logs and credential redaction.
- Liveness and PostgreSQL readiness endpoints.
- Fixed-algorithm HS256 tenant JWT verification; no tenant header override or token-issuance endpoint.
- Transaction-scoped RLS context through transaction-local set_config('relayx.tenant_id', ..., true).
- SQLAlchemy domain models for the Phase 1 schema, including canonical conversation states, immutable Action identity fields, STARTED attempts, append-only attempt events, one-shot permits and leased outbox structures.
- Alembic baseline with FORCE RLS policies, append-only triggers and an immutable Action-identity trigger.
- Docker Compose with separate privileged migrations and restricted API runtime roles.
- Unit tests and PostgreSQL integration tests for configuration, JWT, logging, health, schema and RLS.

### Verification state

- Initial CI run 51557046818 failed at Ruff import-order checks. Compile succeeded; migration and test steps were not reached. This is recorded as a failed attempt, not a pass.
- Import-order fixes and the restricted database role split are committed. A fresh CI run on the newest branch head is required for migration/test evidence.
- No migration, application behavior, tenant isolation or benchmark is considered verified until CI reports a successful run against the final branch head.

### Security boundary

Postgres bootstrap/migration credentials are separated from the app runtime connection. The API process receives relayx_app, which must have neither superuser nor BYPASSRLS privileges. CI asserts those flags and exercises RLS against PostgreSQL 16. SQLite is not accepted as RLS evidence.


### 2026-12-24 — Frozen migration snapshot and validation gate updates

- Alembic revision 0001 now imports backend/app/db/migrations/phase1_schema.py, a frozen copy of the Phase 1 SQLAlchemy metadata. It no longer imports the live application models. Future schema changes must be represented by new Alembic revisions.
- Added migration immutability tests for revision import isolation, baseline table set and separate metadata registry.
- Added model metadata tests for same-shipment timeline FKs, parent Action payload-hash linkage, ConsentRecord source message/customer linkage, conversation closed_at and Outbox lease-state consistency.
- Updated docs/database-schema.md so the physical schema description matches these constraints.
- Run 51563408611 on SHA 6fcbb73 failed only at Ruff import ordering; the run did not reach Ruff format, migration or tests. Fix is in 44d2398.
- Run 51563415127 on SHA 44d2398 passed compile and Ruff lint but failed Ruff format on two new test files. Fixes are in d7bd8f7 and d908738.
- Runs 51564011286 and 51564005561 were queued for latest head d90873889ce16c2ba4edf104c82e6e23724ba667. Do not claim success until both the latest relevant run and all required DB/test steps complete.
- P1-DB-001/002, tenant authentication, RLS, pool reset, log canary and readiness experiments are not yet PASSED. No live TMS or customer operations occurred.


### 2026-12-24 — PostgreSQL naming convention correction

Run [51564259591](https://github.com/Praneeth0910/RelayX/actions/runs/51564259591) on `59688ba1651be4c1559eac8493c1f4b3c0c7a64f` passed compilation, Ruff lint and formatting. Fresh PostgreSQL migration failed because two `ActionAttempt` foreign keys to `actions` received the same generated name. The two-column FK was redundant: the retained three-column FK `(tenant_id, action_id, payload_hash)` guarantees tenant/action identity and parent payload-hash equality. Removed the redundant constraint from both live ORM metadata and the frozen schema snapshot, then added a metadata unit test to reject duplicate named constraints before migration. The subsequent run on the latest head is required; no migration or integration tests have passed yet.


### PostgreSQL migration and integration test evidence — partial pass

Run [51564582261](https://github.com/Praneeth0910/RelayX/actions/runs/51564582261), tested SHA `12d2ccf6debfa24427bd0d8dccc2609af57272c7`:

- PostgreSQL 16.16 fresh migration applied revision `0001_phase1`.
- `alembic current` reported `0001_phase1 (head)`.
- Backend unit and PostgreSQL integration suite: 32 passed, 1 warning, 0 failures/errors (0.65s).
- The warning is Starlette TestClient's deprecation warning recommending `httpx2` in place of `httpx`.
- Expected denied cross-tenant INSERT and append-only audit UPDATE were emitted in server logs; corresponding tests passed.
- The workflow still concluded FAIL because the final whitespace check referenced `origin/main`, which the workflow checkout had not fetched. The CI file now explicitly fetches the main ref before running the check.
- This run predates the additional duplicate-constraint-name metadata guard (commit `44b05b5`). A green run on the latest source head is still required. This evidence is a partial pass, not Phase 1 acceptance.


### CI whitespace gate and metadata guard — 2026-12-24

The first full PostgreSQL run [51564582261](https://github.com/Praneeth0910/RelayX/actions/runs/51564582261) confirmed that the fresh migration, Alembic current revision and 32 then-current tests succeeded. The workflow failed only because `origin/main` was unavailable to the whitespace check. The workflow now fetches the main branch explicitly before `git diff --check` (commit `ef50723`).

That run predates the duplicate constraint name guard test. Subsequent intermediate runs failed Ruff format because the guard test's list comprehension was not formatted according to Ruff; fixed in `98f7bbe`. A fresh full run on the current head is pending and required before Phase 1 is ready for review.


### Full backend path — first end-to-end pass, final whitespace check pending

Run [51565420059](https://github.com/Praneeth0910/RelayX/actions/runs/51565420059), tested commit `0c7de8b4163d01b73d3f5939e7ed2dfbff4bb40a`:

- Compile: PASS.
- Ruff lint and format: PASS.
- Restricted application role setup: PASS.
- Fresh PostgreSQL 16.16 migration: PASS; revision `0001_phase1` applied.
- Alembic current: `0001_phase1 (head)`.
- Unit + PostgreSQL integration tests: 33 passed, 1 warning, 0 failures/errors in 0.68s.
- The only final failure was `git diff --check` reporting two trailing spaces on line 3 of `docs/execution/current-status.md`. Those spaces have been removed.
- The warning is the Starlette TestClient deprecation notice for `httpx`; test outcomes passed.
- RLS negative-path server errors (cross-tenant write and append-only audit mutation) are expected and were asserted by passing tests.

This is not yet a green workflow because the final diff-check failed. Rerun the whitespace-clean head before proposing the Phase 1 PR.


## 9. Final Phase 1 validation snapshot — 2026-12-24

- Tested commit: 1347def5af6bea19e46ddd91143c9cf6f1a9d21c.
- CI: [51566364537](https://github.com/Praneeth0910/RelayX/actions/runs/51566364537) — complete success.
- Environment: Ubuntu 26.04 / Python 3.11.18 / PostgreSQL 16.16.
- Dependencies installed; compile, Ruff lint and Ruff format passed.
- Fresh database migrated to 0001_phase1; second alembic upgrade head passed; alembic current returned 0001_phase1 (head).
- Backend unit and PostgreSQL integration tests: 36 passed, 1 warning, 0 failures/errors in 0.70s.
- Final full-history base fetch and git diff --check origin/main...HEAD passed.
- Added direct tests for /health/ready success/503 behavior and the JWT signed tenant claim taking precedence over an unsigned X-Tenant-ID header.
- Existing database tests cover RLS cross-tenant reads and writes, missing tenant context, same-connection transaction-local context reset, append-only audit mutation rejection, runtime role flags, forced RLS and schema tables.
- Frozen migration snapshot is separate from mutable runtime ORM metadata, and duplicate constraint names are checked in both registries.

### Known warning / deferred work

- Starlette TestClient reports a deprecation warning for its httpx integration and recommends httpx2. It does not fail the suite. Dependency compatibility should be addressed in a separate controlled change.
- No API tenant provisioning flow, TMS adapters, workers, message delivery, conversation/LLM engine, frontend, evaluation harness, observability dashboard or deployment was implemented in Phase 1.
- TMS provider experiments P0-TMS-A/B/C remain deferred and unverified under the owner's accepted risk decision. No live TMS operation was performed.

### Phase 1 disposition

The backend foundation increment is READY FOR OWNER REVIEW on the tested head above. It is not merged or owner-accepted. The next phase remains blocked pending your review of the Phase 1 PR and evidence.


## 10. Review boundary

The defined Phase 1 backend-foundation scope has passed CI on tested code head 1347def5af6bea19e46ddd91143c9cf6f1a9d21c. Documentation-only follow-up commits update the engineering/status records. This does not mean the whole RelayX product is ready: TMS ingestion/dispatch, conversation intelligence, UI, evaluation and deployment remain future phases. The draft PR requests owner review; no merge or Phase 2 work is authorized by this report.


### Latest PR-head cross-check

The Phase 1 branch's exact PR head `620bb51ae7fe32b3c31776e51931cda842404f42` was revalidated after the documentation updates:

- Push workflow [51567414062](https://github.com/Praneeth0910/RelayX/actions/runs/51567414062) — PASS.
- PR workflow [51567421063](https://github.com/Praneeth0910/RelayX/actions/runs/51567421063) — PASS.
- Phase 0 regression workflow [51567421044](https://github.com/Praneeth0910/RelayX/actions/runs/51567421044) — PASS on Ubuntu and Windows.
- Phase 1 full backend test run: 36 passed, 1 warning, 0 failures/errors in 0.93s; fresh PostgreSQL migration, repeated upgrade, Alembic head and final diff-check passed.
- PR #5 remains draft/open and unmerged pending owner review.
