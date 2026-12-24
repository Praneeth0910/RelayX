# RelayX — Current Engineering Status

**Last updated:** 2026-12-24
**Repository:** [Praneeth0910/RelayX](https://github.com/Praneeth0910/RelayX)

## At a glance

| Workstream | Status | Evidence |
|---|---|---|
| Phase 0 baseline and offline hardening | ACCEPTED / MERGED | PRs #2, #3 and #4 on main |
| ADR-002 — durable action execution | ACCEPTED | Owner approved; TMS provider experiments A/B/C remain deferred/unverified |
| ADR-004 — canonical conversation states | ACCEPTED | Nine active and three terminal statuses; documentation validator in CI |
| ADR-005 — backend technology and tenant boundary | ACCEPTED | Implemented in Phase 1 |
| Phase 1 backend foundation | ACCEPTED / MERGED | PR #5 merged at fccdc98d0d8a370cee8e87b2483ae19d807e5da1 |
| Phase 1 migration and tenant isolation | PASS-CI | PostgreSQL 16.16 fresh migration, idempotent upgrade, Alembic head, RLS tests |
| Phase 1 test baseline | PASS-CI | 36 passed, 1 deprecation warning, 0 failures/errors |
| Phase 2A read-only TMS client | PASS-CI / READY FOR REVIEW | Branch phase/2-tms-read-client; 59 tests passed; draft PR pending |
| Phase 2B webhook + persistent polling ingestion | NOT STARTED / BLOCKED ON CONTRACTS | Webhook auth/event ID unresolved; stable NDR identity and PII normalization need design |
| Phase 3 durable action execution runtime | NOT STARTED | Schema exists; no dispatcher or TMS write path |
| Conversation engine / LLM | NOT STARTED | No customer conversation implementation |
| Frontend / Operations console | NOT STARTED | Scaffolds only |
| 300-case evaluation harness | NOT STARTED | Dataset is described; no runnable evaluator claimed |
| Live TMS experiments A/B/C | DEFERRED / UNVERIFIED | No live TMS operation authorized or used in Phase 2A |

## Repository and merge state

- **Current main:** 013c600637d5358affe3b3bb0e68d672abf4c657 (includes five documentation-only follow-up commits after Phase 1 merge).
- **Phase 1:** PR [#5](https://github.com/Praneeth0910/RelayX/pull/5) merged on 2026-12-24.
- **Phase 1 merge commit:** fccdc98d0d8a370cee8e87b2483ae19d807e5da1.
- **Reviewed PR head:** 620bb51ae7fe32b3c31776e51931cda842404f42.
- **Phase 1 verification:** [Phase 1 push CI](https://github.com/Praneeth0910/RelayX/actions/runs/51567414062), [PR CI](https://github.com/Praneeth0910/RelayX/actions/runs/51567421063), [Phase 0 regression CI](https://github.com/Praneeth0910/RelayX/actions/runs/51567421044) — all succeeded.
- **Current work branch:** phase/2-tms-read-client; synchronized with current main by merge commit `2a72999d29e3ea31b8e1b449b660ef682a9860cc` (main `e92e4000fc6f08d45d65f11f3c25178ffabfaac1` is the second parent). Compare: 55 ahead, 0 behind.
- **Latest sync-head CI:** [51573522410](https://github.com/Praneeth0910/RelayX/actions/runs/51573522410) — success; 59 tests passed.
- No open pull requests existed when Phase 2 work began.

## Phase 1 delivered

- Python 3.11 / FastAPI / Pydantic backend foundation and validated configuration.
- Fixed-algorithm HS256 JWT verification; no token-issuance endpoint or caller-selected tenant header.
- Request ID middleware and structured, redaction-aware logging.
- PostgreSQL SQLAlchemy domain schema, transaction-scoped tenant context and RLS ENABLE + FORCE.
- Restricted runtime role and separate privileged migration role.
- Frozen initial Alembic schema snapshot, durable Action/Attempt/AttemptEvent/DispatchPermit/Outbox tables, append-only history and immutable Action identity.
- Liveness/readiness and tenant self-inspection endpoints.
- Docker Compose, environment template, Makefile and Phase 1 CI.
- 36 unit/PostgreSQL integration tests, including migration immutability, RLS, tenant-context reset, readiness, JWT tenant precedence and log redaction.

Phase 1 did **not** implement TMS HTTP integration, webhook or polling ingestion, TMS writes, conversation orchestration, LLM, UI, evaluation hooks or production deployment.

## Phase 2A — read-only TMS foundation

**Branch:** phase/2-tms-read-client
**Base:** fccdc98d0d8a370cee8e87b2483ae19d807e5da1

Implemented on the branch:
- TMS HTTPX client with HTTPS-only origin, redirects disabled and explicit tenant API credential.
- GET-only methods for NDR page, shipment summary and pincode lookup.
- Minimal allow-listed response DTOs; customer/address/courier remark/item/free-form timeline fields are dropped.
- Typed, sanitized transport/protocol/auth/rate-limit/server errors.
- Bounded GET retries with full jitter; 429 honors Retry-After and surfaces delays beyond the local wait budget.
- 24 requests per rolling 60 seconds per API-key fingerprint. Current limiter is process-local; it is not cross-process/distributed.
- next_page traversal with cycle, backward cursor and max-page guards.
- MockTransport contract/fault tests using synthetic data.

No live TMS request, key, synthetic shipment, webhook registration, database ingestion or write is used.

## Known blockers before Phase 2B ingestion

1. Webhook authentication/signature mechanism, tenant binding, event ID and replay semantics are not established.
2. Tenant.tms_secret_ref exists, but a trusted secret resolver/KMS interface is not implemented.
3. NdrEvent.external_ndr_id is nullable; the stable/fallback fingerprint needs verified provider identity and timestamp semantics before it is used for durable deduplication.
4. Raw TMS NDR fields include customer/address/courier remark data. Redaction and field-level retention/encryption must be designed before persistence.
5. The current rate limiter is process-local. A shared coordinator is required before multiple processes/replicas poll with the same TMS key.
6. No live sandbox credentials or authorization for synthetic shipment provisioning or write experiments are part of this phase.

## Current Phase 2A verification

- **Tested code head:** 5a7b0571079ac27492baf9caaa2a900a1a375bc5.
- **CI:** [51571877302](https://github.com/Praneeth0910/RelayX/actions/runs/51571877302) — 59 passed, 1 warning; compile/Ruff/diff-check all PASS.
- **CI:** [51571877302](https://github.com/Praneeth0910/RelayX/actions/runs/51571877302) — SUCCESS.
- Compile, Ruff lint, Ruff format and full-history diff-check: PASS.
- Contract + backend unit tests: 59 passed, 1 warning, 0 failures/errors in 0.76s.
- Security contracts: HTTPS-only origin, no URL credentials/path/query/fragment, redirects disabled, explicit Bearer header, bounded 2 MiB response body, PII-dropping DTOs, sanitized errors, HTTPX AWB/key log suppression.
- Runtime guarantees not established: provider schema completeness, real TMS rate behavior, multi-process rate coordination, webhook authentication and stable event identity. No live TMS call was made.

**Phase 2A disposition: READY FOR OWNER REVIEW; implementation and CI are verified on the tested head.** Phase 2B remains blocked on the contract/security decisions above.

## Phase 3+ dependencies

- Do not implement TMS write dispatch in Phase 2A. Phase 3 is the first write-capable phase and must implement ADR-002's durable attempt, one-shot permit, fencing, fail-closed ambiguous outcome and reconciliation semantics.
- Do not start conversation/LLM behavior before Phase 3 is accepted.
- Do not start Phase 4 or production/pilot deployment from the current partial adapter.
