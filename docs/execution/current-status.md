# RelayX — Current Engineering Status

**Last updated:** 2026-12-24
**Repository:** [Praneeth0910/RelayX](https://github.com/Praneeth0910/RelayX)

## At a glance

| Workstream | Status | Evidence |
|---|---|---|
| Phase 0 baseline and offline hardening | Accepted via offline-only exit | PR #3 and PR #4 merged to main |
| ADR-002 — durable action execution | Accepted 2026-12-24 | Provider experiments A/B/C deferred and unverified; conservative controls mandatory |
| ADR-004 — canonical conversation states | Accepted 2026-12-24 | Nine active and three terminal statuses; docs validator merged |
| ADR-005 — backend technology and tenant boundary | Accepted for Phase 1 | Python 3.11, FastAPI, Pydantic v2, SQLAlchemy 2.1, psycopg 3, Alembic, PostgreSQL RLS |
| Phase 1 backend foundation | MERGED to main; CI verified; owner merged PR #5 | Merge `fccdc98d0d8a370cee8e87b2483ae19d807e5da1`; PR #5 |
| Fresh PostgreSQL migration | PASS-CI | Fresh PostgreSQL 16.16 migration to 0001_phase1 |
| Migration idempotence | PASS-CI | Second alembic upgrade head passed |
| Alembic head | PASS-CI | alembic current reported 0001_phase1 (head) |
| Backend unit / PostgreSQL integration tests | PASS-CI | 36 passed, 1 deprecation warning, 0 failures/errors |
| Frontend | Not started | Scaffold only |
| Phase 2A read-only TMS client | CI verified; ready for owner review | [Run 51571877302](https://github.com/Praneeth0910/RelayX/actions/runs/51571877302): 59 passed; streamed response cap and MockTransport contracts |\n| Phase 2B webhook/polling ingestion | Blocked on contracts and data boundaries | Webhook authentication/event ID, trusted secret resolution, stable dedupe identity, PII-safe persistence and distributed rate limit unresolved |
| Conversation / LLM engine | Not started | No customer conversation implementation |
| 300-case evaluation harness | Not started | Dataset described in docs; no runnable evaluator claimed |
| Live TMS validation A/B/C | Deferred / unverified | No live TMS calls or writes used in Phase 1 |

## Repository and branch

- **Main base for Phase 1:** ce3798fc761cce5a46e14a0ddb3012be12cd9f13.
- **Working branch:** phase/1-backend-foundation.
- **Latest tested code head:** 1347def5af6bea19e46ddd91143c9cf6f1a9d21c.
- **Latest branch head:** 3b58b10db55234590c6267668d998f756d952838 (documentation-only changes after the tested code head).
- **CI:** [51566364537](https://github.com/Praneeth0910/RelayX/actions/runs/51566364537) — success on the exact tested code head.
- **PR:** [#5](https://github.com/Praneeth0910/RelayX/pull/5), merged 2026-12-24 10:39:48 UTC.
- **Main merge commit:** `fccdc98d0d8a370cee8e87b2483ae19d807e5da1`; its first parent is the reviewed PR head `620bb51ae7fe32b3c31776e51931cda842404f42`.
- **Post-merge verification:** Phase 1 workflow run [51567714895](https://github.com/Praneeth0910/RelayX/actions/runs/51567714895) succeeded on documentation-only branch revision `fc3fe368f6bc975442c5a8e0edcdfb2089bdd8e1`; reviewed code head `1347def5af6bea19e46ddd91143c9cf6f1a9d21c` passed 36 backend/PostgreSQL tests, fresh migration, idempotence and Alembic head checks.
- **Merge verification:** `main` ref resolves to the exact PR #5 merge commit.

## Phase 1 implementation scope

The branch contains:
- Python backend package, FastAPI app factory, typed Pydantic settings and startup validation.
- JWT verification with fixed HS256 algorithm, required claims and configured issuer/audience.
- No token-issuance endpoint and no public tenant-selection header.
- Request ID propagation and structured logging with credential redaction.
- PostgreSQL SQLAlchemy domain models and transaction-scoped tenant context using transaction-local set_config.
- Liveness, database readiness and tenant self-inspection endpoints.
- PostgreSQL RLS ENABLE + FORCE policies, restricted relayx_app runtime role and separate privileged migration role.
- Frozen Alembic revision-0001 metadata snapshot, Action/Attempt/AttemptEvent/DispatchPermit/Outbox foundation, append-only triggers and immutable Action identity guard.
- Docker Compose, role bootstrap SQL, environment example, Makefile and PostgreSQL CI.
- Unit and PostgreSQL integration tests.

This is backend foundation only. It does not implement TMS access, customer messaging, LLM, webhook/polling ingestion, dispatch workers, UI or competition evaluation endpoints.

## Final Phase 1 verification

**Tested code head:** 1347def5af6bea19e46ddd91143c9cf6f1a9d21c
**GitHub Actions:** [51566364537](https://github.com/Praneeth0910/RelayX/actions/runs/51566364537)

- Environment: Ubuntu 26.04, Python 3.11.18, PostgreSQL 16.16.
- Dependencies installed; compileall, Ruff lint and Ruff format passed.
- Restricted runtime role setup passed.
- Fresh PostgreSQL migration passed and applied revision 0001_phase1.
- Second alembic upgrade head passed, demonstrating idempotent no-op at current head.
- alembic current reported 0001_phase1 (head).
- Backend unit and PostgreSQL integration tests: 36 passed, 1 warning, 0 failures/errors, 0.70s.
- Coverage includes signed-token validation, unsigned tenant-header rejection, config, log redaction, liveness/readiness healthy and unavailable paths, migration immutability and unique constraint names, RLS cross-tenant reads/writes, missing tenant context, transaction-local connection reset, runtime role flags, forced RLS and append-only audit protection.
- Full-history fetch of main and git diff --check origin/main...HEAD passed.

**Known warning:** Starlette TestClient reports that its httpx integration is deprecated and recommends httpx2. It is a warning only; all tests passed. Do not upgrade the test stack in this PR without a separate compatibility check.

## Security and deployment boundaries

- Database runtime role is not superuser and does not bypass RLS; migrations use a separate privileged role.
- JWT tokens must be provisioned by a trusted external identity/operator process. No token minting endpoint exists.
- Tenant provisioning/bootstrap is not implemented as a public API; it needs a trusted onboarding path before a real pilot.
- P0-TMS-A/B/C remain deferred. Provider idempotency scope/TTL, changed-payload conflict, concurrent duplicate behavior and reconciliation correlation are unverified.
- No live TMS, synthetic shipment, customer message, payment operation, production data or external write was used for this Phase 1 work.

## Phase 1 acceptance

**Accepted by owner merge of PR #5 on 2026-12-24.** The merge commit is `fccdc98d0d8a370cee8e87b2483ae19d807e5da1`; the reviewed PR head is its first parent. The defined backend-foundation scope passed 36 tests, PostgreSQL 16 migration/idempotence, Alembic head, Ruff and diff-check. This is not product completion.

## Phase 2A status — read-only TMS foundation

- Branch: `phase/2-tms-read-client` (based on the Phase 1 merge commit; synchronizing latest documentation-only `main` updates before PR handoff).
- Tested code head: `5a7b0571079ac27492baf9caaa2a900a1a375bc5`.
- [Latest full green CI run 51571877302](https://github.com/Praneeth0910/RelayX/actions/runs/51571877302): compile, Ruff, 59 tests (1 warning, 0 failures/errors), base fetch and diff-check passed.
- Scope: GET-only NDR page, shipment projection and pincode reads; allow-listed PII-minimal DTOs; HTTPS-only origin; redirects disabled; bounded retries/Retry-After; next-page guards; process-local 24-per-minute per-key limiter; sanitized errors; 2 MiB default streamed response cap.
- No live TMS requests, credentials, webhooks, polling persistence, shipment writes, customer messages or synthetic shipments were used.
- Phase 2A is ready for owner review, not accepted. Phase 2B remains blocked pending webhook trust/event identity, secret resolution, stable deduplication, PII-safe persistence and distributed rate limiting. Phase 3 remains the first write-capable phase under ADR-002.
