# RelayX — Phase 2A Read-only TMS Foundation Report

- **Phase:** 2 — TMS integration and NDR event ingestion
- **Increment:** 2A — read-only TMS transport and pagination
- **Status:** PHASE 2A ACCEPTED / MERGED via PR #6; Phase 2B design preflight started
- **Branch:** phase/2-tms-read-client
- **Base main SHA:** fccdc98d0d8a370cee8e87b2483ae19d807e5da1
- **Authorized:** 2026-12-24 after owner confirmed Phase 1 was merged and approved the next plan
- **Live TMS:** Not used; no credentials required for MockTransport tests

## 1. Phase 1 merge and repository audit

- PR #5 merged on 2026-12-24 at fccdc98d0d8a370cee8e87b2483ae19d807e5da1.
- The merge commit has the exact PR-reviewed head 620bb51ae7fe32b3c31776e51931cda842404f42 as its first parent; compare confirms no PR changes were omitted.
- Phase 1 CI had passed on the reviewed PR head: 36 backend/PostgreSQL tests, fresh migration, repeat Alembic upgrade, head verification, Ruff and diff check. PR-triggered and push workflows were green; Phase 0 proxy/docs regression was green on Ubuntu and Windows.
- The merged TMS client, pagination, retry, reconciliation, schema, webhook and polling-worker paths existed as zero-byte placeholders, not working code.
- Existing Tenant.tms_secret_ref has no secret resolver yet. Webhook authentication/event identity are documented as open provider questions. NDR event persistence requires a stable external ID or an approved fingerprint, tenant-scoped shipment mapping, and PII-safe normalization.

## 2. Phase 2A scope

Build the read-only HTTP adapter and offline contract tests. Do not implement persistent ingestion or webhooks in this increment.

### Implemented on this branch

- HTTPS-only TMS origin validation; redirects disabled; default TLS verification retained.
- Tenant API credential is passed explicitly as SecretStr; no environment/global tenant key and no secret resolver are invented.
- GET-only methods for NDR page, shipment summary and pincode lookup.
- Typed allow-listed response models drop unknown fields including customer objects, addresses, courier remarks, items and free-form timeline details.
- Sanitized error taxonomy; provider response bodies and Pydantic error inputs are not included in exception messages.
- Bounded GET retries for transport failures and 5xx; 429 uses Retry-After (delta or HTTP date) and never retries earlier than instructed.
- Strict 24-per-60-second sliding-window per-key limiter using a SHA-256 fingerprint. The limiter is process-local and shared by default clients in one process; not a distributed limiter.
- NDR pagination follows next_page with cycle/backward-cursor and max-page guards.
- MockTransport contract/fault tests cover reads, pagination, retries, rate-limit behavior, errors, URL safety and PII omission.

## 3. Explicit exclusions

- No POST/PUT/PATCH/DELETE TMS calls.
- No live TMS request, sandbox credential, tenant provisioning or synthetic shipment.
- No webhook receiver/signature validation/registration.
- No polling worker/checkpoint, database ingestion, shipment projection upsert or NDR deduplication persistence.
- No PII retention, raw provider payload persistence or courier-remark normalization.
- No distributed rate-limit coordination, worker orchestration or automatic TMS writes.
- P0-TMS-A/B/C remain deferred and unverified under ADR-002.

## 4. Acceptance gate for this increment

1. Compile, Ruff lint and Ruff format pass.
2. Offline contract tests pass on Python 3.11.
3. Test coverage includes pagination completion/cycle/max-pages; safe GET retries; Retry-After; per-key rolling rate budget; sanitized failures; and omitted PII fields.
4. Current branch diff passes git diff --check against main.
5. Engineering log, experiment registry, benchmark register and ADR-006 capture exact tested SHA, environment, command, result and limitations.
6. PR review records independent review and owner disposition.

Phase 2A was accepted by owner merge of PR #6 at `4910d726f3f2b7335f4f082a02c73d4001462c48`. Phase 2B internal persistence core is owner-authorized and under implementation; provider-facing webhook/poll ingress remains blocked on authentication, tenant binding, event identity, secret resolution, PII retention, polling completeness and distributed rate-limit decisions.


## 5. Final Phase 2A verification snapshot

- **Tested head:** `5a7b0571079ac27492baf9caaa2a900a1a375bc5`.
- **GitHub Actions:** [51571877302](https://github.com/Praneeth0910/RelayX/actions/runs/51571877302) — SUCCESS.
- **Environment:** Ubuntu, Python 3.11.18.
- **Commands:** dependency installation from `backend/pyproject.toml`, `python -m compileall -q backend/app backend/tests`, `ruff check --config backend/pyproject.toml backend`, `ruff format --check --config backend/pyproject.toml backend`, `python -m pytest -c backend/pyproject.toml backend/tests/unit backend/tests/contract -v`, fetch main and `git diff --check origin/main...HEAD`.
- **Tests:** 59 passed, 1 warning, 0 failures/errors in 0.76s.
- **One warning:** Starlette TestClient's HTTPX deprecation recommendation to use httpx2; no tests failed. This is tracked as a separate compatibility follow-up.
- **Additional security checks:** HTTPS-only origin validation; redirect refusal; header-only tenant credential; PII-dropping DTOs; safe errors; 2 MiB bounded streaming; HTTPX AWB/key request log suppression; 24/minute process-local per-key rate limiter.
- **No live provider evidence:** all HTTP tests used synthetic HTTPX MockTransport fixtures. Provider schema completeness, 30 RPM compliance under real conditions, webhook authentication, event identity, tenant secret resolution and cross-process rate limiting remain unverified.
- **Disposition:** Phase 2A read-only foundation was accepted and merged by the owner in PR #6. No live TMS request or write was performed. Phase 2B is tracked in [ADR-007](adr-007-ndr-ingestion-contract.md); its approved internal persistence core is detailed in [the Phase 2B core report](phase-2b-core-report.md).


## 6. Current-main synchronization and final revalidation

Phase 2A was synchronized with the six documentation-only updates on main after its original start point. Merge commit `2a72999d29e3ea31b8e1b449b660ef682a9860cc` has Phase 2 branch head `db94bc817517ae0f650614a37ace9d357edf18e0` as first parent and current main `e92e4000fc6f08d45d65f11f3c25178ffabfaac1` as second parent. The merged tree preserves main's updated Phase 1 report and the Phase 2 read-only implementation/docs. Compare: 55 ahead, 0 behind.

Latest pre-merge sync CI [51573522410](https://github.com/Praneeth0910/RelayX/actions/runs/51573522410) passed on the synchronized branch head: compile, Ruff lint/format, all 59 tests (1 warning, 0 failures/errors), base fetch and whitespace check. PR #6 was then merged at `4910d726f3f2b7335f4f082a02c73d4001462c48`; merge-triggered Phase 2 push/PR, Phase 1 PR, and Phase 0 PR workflows all succeeded (51574000688, 51574002529, 51574002511, 51574002517). No live TMS call or write was made. Phase 2A is accepted/merged.


## 7. Phase 2A merge and Phase 2B preflight start — 2026-12-24

PR #6 is merged. The exact main merge commit is `4910d726f3f2b7335f4f082a02c73d4001462c48`; its second parent is PR head `67ad00db59b7b3a6971281017f6be0bd2504f1d9`. Merge-triggered Phase 2, Phase 1 and Phase 0 workflows passed (runs 51574000688, 51574002529, 51574002511 and 51574002517). Phase 2 test suite: 59 passed, one non-blocking deprecation warning, zero failures.

Phase 2B design preflight has begun on `phase/2b-ingestion-contracts`. See [ADR-007](adr-007-ndr-ingestion-contract.md) and [the preflight report](phase-2b-preflight-report.md). Runtime implementation is still blocked; no webhook or polling worker has been enabled.


## 8. Phase 2B approval and implementation handoff — 2026-12-24

PR #7 merged into main at 12f176949e3420c8e4b6f3b78cfbd3e129a3c0b7. The owner reviewed ADR-007 and explicitly approved the Phase 2B contract. Implementation is isolated on phase/2b-durable-ingestion-core and submitted in PR #8.

The first core adds a versioned tenant-scoped event fingerprint, an append-only PII-minimal source receipt, a dedicated NDR ingestion outbox, forced tenant RLS, least-privilege table grants, and a transaction-owned persistence service. It preserves accepted/duplicate/conflict dispositions and creates exactly one outbox item only for a newly accepted NDR event. The existing Action/Message outbox is unchanged.

Provider authentication, trusted endpoint-to-tenant resolution, stable external event identity/fallback field composition, secret-manager integration, raw PII/quarantine retention, stable polling cursor/completeness, distributed rate limiting and poller leases remain unverified and are not enabled. No live provider request, customer message, or TMS write was performed.


## 9. Phase 2B merge and CI status — 2026-12-24

PR #8 merged the approved persistence core at `5e559456e6ec00a554a82a7d8517841ad55bc949`; PR #9 merged the first import-order/RLS test correction at `ef784a2977d4c4f2067729e6038fe17db2b43ee0`. The former backend checks failed Ruff lint; the latter passed lint but failed Ruff formatting. Neither reached the new unit or PostgreSQL migration tests.

PR #10 is the final formatting follow-up, exact head `b7a3c536ec7de3febae10c37b498023dc7bfafc4`; fresh Phase 1/PostgreSQL and Phase 2 workflows were queued (51580744544 and 51580744554). Do not mark Phase 2B accepted until those exact-head workflows and all tests/migrations pass.


## 11. Phase 2B persistence core accepted and next queue slice — 2026-12-24

PR #10 merged at `f3ee0d4db03171a6b8e996939e0ae45e50a465e1` after its exact tested head `bfe56029e5e6fbb376f434784ea4a2bf9a4f9038` passed PostgreSQL/backend (78 tests), Phase 2 (69 tests), and Phase 0 Ubuntu/Windows checks.

The next internal increment, on `phase/2b-outbox-lease-lifecycle`, implements database-clock lease claims, `FOR UPDATE SKIP LOCKED`, fencing-token recovery, guarded completion, retry scheduling and dead-letter handling. This remains queue-state machinery only; no downstream consumer or external side effect is enabled.


## 12. Public provider-contract review and adapter disposition — 2026-12-24

The internal Phase 2B persistence and outbox lease/recovery increments are merged and CI-validated. Public Delhivery B2C documentation has been reviewed, but does not resolve the account-specific webhook trust/replay, stable event identity, NDR read-feed/cursor or secret-resolution requirements. The public NDR API is documented as an asynchronous action API returning a UPL ID, not as the page-number read feed in the local RelayX TMS spec. The CloudFront endpoint's role remains unconfirmed.

See [Phase 2B provider-contract evidence](phase-2b-provider-contract-evidence.md). No webhook receiver, poller, secret resolver or live provider call has been implemented. Keep adapters disabled until authoritative account-specific documentation is supplied and reviewed.
