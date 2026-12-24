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
| Phase 2A read-only TMS client | ACCEPTED / MERGED | PR #6 merged at `4910d726f3f2b7335f4f082a02c73d4001462c48`; 59 tests passed, merge CI green |
| Phase 2B ingestion contract preflight | IN PROGRESS — DESIGN ONLY | Branch `phase/2b-ingestion-contracts`; ADR-007 proposed; runtime remains blocked on provider evidence and owner decisions |
| Phase 3 durable action execution runtime | NOT STARTED | Schema exists; no dispatcher or TMS write path |
| Conversation engine / LLM | NOT STARTED | No customer conversation implementation |
| Frontend / Operations console | NOT STARTED | Scaffolds only |
| 300-case evaluation harness | NOT STARTED | Dataset is described; no runnable evaluator claimed |
| Live TMS experiments A/B/C | DEFERRED / UNVERIFIED | No live TMS operation authorized or used in Phase 2A |

## Repository and merge state

- **Current main:** `4910d726f3f2b7335f4f082a02c73d4001462c48` (PR #6 merge commit).
- **Phase 1:** PR [#5](https://github.com/Praneeth0910/RelayX/pull/5) merged on 2026-12-24.
- **Phase 1 merge commit:** fccdc98d0d8a370cee8e87b2483ae19d807e5da1.
- **Reviewed PR head:** 620bb51ae7fe32b3c31776e51931cda842404f42.
- **Phase 1 verification:** [Phase 1 push CI](https://github.com/Praneeth0910/RelayX/actions/runs/51567414062), [PR CI](https://github.com/Praneeth0910/RelayX/actions/runs/51567421063), [Phase 0 regression CI](https://github.com/Praneeth0910/RelayX/actions/runs/51567421044) — all succeeded.
- **Phase 2A PR:** [#6](https://github.com/Praneeth0910/RelayX/pull/6) merged on 2026-12-24. Merge commit `4910d726f3f2b7335f4f082a02c73d4001462c48` is the main ref and has PR head `67ad00db59b7b3a6971281017f6be0bd2504f1d9` as second parent.
- **Merge-triggered validation:** Phase 2 push [51574000688](https://github.com/Praneeth0910/RelayX/actions/runs/51574000688), Phase 2 PR [51574002529](https://github.com/Praneeth0910/RelayX/actions/runs/51574002529), Phase 1 PR [51574002511](https://github.com/Praneeth0910/RelayX/actions/runs/51574002511), and Phase 0 PR [51574002517](https://github.com/Praneeth0910/RelayX/actions/runs/51574002517) all succeeded. The Phase 2 contract job ran 59 tests with one warning and zero failures.
- **Current work branch:** `phase/2b-ingestion-contracts`, branched from the Phase 2A merge commit. This branch contains design/preflight documentation only; no runtime ingestion code.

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

**Phase 2A disposition: ACCEPTED / MERGED by owner PR #6.** Phase 2B design preflight is in progress on `phase/2b-ingestion-contracts`; runtime ingestion remains blocked on provider/owner gates documented in ADR-007.

## Phase 2B design preflight

- Proposed contract: [ADR-007](adr-007-ndr-ingestion-contract.md).
- Preflight findings: [Phase 2B report](phase-2b-preflight-report.md).
- Key issues: webhook trust and tenant binding are unverified; `ndr_id` stability and fallback identity semantics are unverified; tenant secret resolver is absent; `outbox_events` cannot represent NDR ingestion under its current action/message XOR constraint; page-number pagination has no proven snapshot/watermark semantics; rate limiting is process-local.
- Phase 2B implementation, migration, webhook enablement and poller scheduling remain blocked until these are resolved or a bounded residual risk is explicitly approved. No live TMS calls or writes are authorized by this design branch.

## Phase 3+ dependencies

- Do not implement TMS write dispatch in Phase 2A. Phase 3 is the first write-capable phase and must implement ADR-002's durable attempt, one-shot permit, fencing, fail-closed ambiguous outcome and reconciliation semantics.
- Do not start conversation/LLM behavior before Phase 3 is accepted.
- Do not start Phase 4 or production/pilot deployment from the current partial adapter.
