# RelayX — Phase 1 Backend Foundation Report

- **Phase:** 1 — Backend foundation
- **Status:** IN PROGRESS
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
