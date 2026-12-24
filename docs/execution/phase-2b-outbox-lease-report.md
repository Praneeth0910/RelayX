# RelayX — Phase 2B NDR Outbox Lease Lifecycle

- **Phase:** 2 — TMS integration and NDR event ingestion
- **Increment:** Internal outbox claim, lease, fencing and recovery
- **Status:** PR #13 EXACT-HEAD CI PASSED; READY FOR OWNER REVIEW
- **Base main:** `f3ee0d4db03171a6b8e996939e0ae45e50a465e1`
- **Branch:** `phase/2b-outbox-lease-lifecycle`
- **PR #11 merge:** `11ae270bb7af1fe2e546041cb2571289684b260e` (merged at 12:20:23 UTC; tested head `21709a663c31ea80c5f259eceb9875ae3adb3991`)
- **PR #12 merge:** `a83f9ce64e3510085d04a1bc927ee4a1e4a5b815` (merged at 12:22:18 UTC; tested head `47b330753e50b8ad49e2542bd2851a45a89a5877`)
- **PR #13 validation follow-up:** open/draft; PR creation head `79c4ea474cdd22ba424f067e14ad786a9bedcd5a`

## 1. Goal and boundary

Provide reliable internal queue-state primitives for the dedicated NDR ingestion outbox. This increment does not run a worker loop, consume events, send customer messages, call the TMS, or create actions. It is an internal state-transition service only.

## 2. Implemented

- Claim eligible PENDING or expired LEASED records with tenant filtering and PostgreSQL `FOR UPDATE SKIP LOCKED`.
- Use the database clock by default, avoiding worker-clock skew for lease expiry and retry timestamps.
- Require a caller-owned active transaction and exact transaction-local `relayx.tenant_id` match.
- Increment attempt count and fencing token on each claim; a reclaimed lease gets a strictly higher token.
- Validate worker identifiers, batch limits (1–100), lease TTL (1 second–1 hour), retry limits and delay bounds.
- Complete only while row status, worker owner, fencing token and lease expiry remain current. Completion sets timestamp and clears lease metadata.
- Retry only when explicitly classified retryable; deterministic exponential delay is capped. Non-retryable or exhausted items are dead-lettered. No error text or provider payload is stored.
- Service functions never commit. Caller must commit the lease before any later consumer starts work.

## 3. Recovery and concurrency invariants

1. Two workers cannot claim the same currently locked row: `SKIP LOCKED` returns disjoint candidates without waiting on the first worker.
2. An expired lease can be reclaimed. The new claim increments `fencing_token` and `attempts`.
3. An old worker cannot complete/retry after reclaim because its fencing token/owner no longer matches.
4. An expired worker cannot complete even if no replacement worker has claimed the row.
5. Completion, retry and dead-letter transitions clear both lease fields to satisfy database checks.
6. All reads and writes are tenant-scoped and rely on forced RLS as an additional boundary.
7. No commit is hidden inside the service; the transaction owner controls atomicity.

## 4. Test coverage added

PostgreSQL integration tests cover:
- concurrent sessions and `SKIP LOCKED` contention;
- no re-claim before lease expiry;
- expired-lease reclamation and fencing-token increase;
- stale worker completion rejection;
- valid completion and lease metadata clearing;
- bounded exponential retry timing and max-attempt dead-lettering;
- non-retryable dead-lettering;
- tenant-context mismatch rejection.

These tests are authored but did not run in either PR #11 or #12 CI because Ruff format failed before test steps. PR #11 runs 51583634260/51583634267 and PR #12 runs 51583965224/51583965230 are red at Ruff format; no new lease or migration test passed in those runs. PR #13 is the current validation gate. Its final head must pass PostgreSQL, Phase 2 and Phase 0 Ubuntu/Windows before this increment is accepted.

## 5. Explicitly not implemented

- Worker loop/scheduler, consumer dispatch, message/conversation creation, customer contact, webhook adapter, poller, secret resolver, raw payload retention or any TMS write.
- Distributed polling coordination or provider API rate-limit changes.
- A downstream idempotency contract beyond the outbox lease fence. Future consumer side effects must implement their own idempotency/fencing boundary.

## 6. Next steps

1. PR #11 and #12 merged while formatting checks were failing; their lease tests and migration suite were skipped.
2. PR #13 is the current formatting/validation follow-up. Confirm all fresh exact-head workflows are green, including PostgreSQL concurrency/recovery tests.
3. Keep PR #13 open for owner review; do not merge based only on prior PR state.
4. After this slice is merged, design the downstream internal consumer separately; do not enable webhook/polling or customer messaging before ADR-007 gates are satisfied.


## 7. Merge/validation exception record — 2026-12-24

PR #11 merged at 12:20:23 UTC with head `21709a663c31ea80c5f259eceb9875ae3adb3991`, merge commit `11ae270bb7af1fe2e546041cb2571289684b260e`. Phase 2 and Phase 1/PostgreSQL workflows compiled and passed Ruff lint but failed Ruff format in two files; test, migration and RLS steps were skipped. Phase 0 Ubuntu passed; this does not establish lease correctness.

PR #12 carries the exact formatting corrections at `47b330753e50b8ad49e2542bd2851a45a89a5877`. Phase 1/PostgreSQL run 51583965224 and Phase 2 run 51583965230 were queued. Replace this pending status only after exact-head job conclusions and test counts are fetched.


## 8. PR #11/#12 validation exception and PR #13 gate — 2026-12-24

PR #11 merged head `21709a663c31ea80c5f259eceb9875ae3adb3991` at 12:20:23 UTC (merge commit `11ae270bb7af1fe2e546041cb2571289684b260e`). Its backend compile/lint passed, but Ruff format failed in two files; tests and migration steps were skipped. Phase 0 run 51583634306 passed.

PR #12 merged head `47b330753e50b8ad49e2542bd2851a45a89a5877` at 12:22:18 UTC (merge commit `a83f9ce64e3510085d04a1bc927ee4a1e4a5b815`). Its backend workflows again passed compile/lint but failed Ruff format, now narrowed to one extra blank line before `_seed_outbox_item`; tests and migration steps were skipped.

PR #13 exact tested head `89aacbaf7d5cd7b71219a1ff2c1d10a487091ff7` passed all checks: PostgreSQL/backend 82 passed (one warning), Phase 2 69 passed (one warning), and Phase 0 Ubuntu/Windows passed. Run links: [51584572129](https://github.com/Praneeth0910/RelayX/actions/runs/51584572129), [51584572121](https://github.com/Praneeth0910/RelayX/actions/runs/51584572121), [51584572131](https://github.com/Praneeth0910/RelayX/actions/runs/51584572131). PR #13 remains open for owner review/merge; the tested head is not merged.


## 9. Exact-head validation result — 2026-12-24

- Final tested head: `89aacbaf7d5cd7b71219a1ff2c1d10a487091ff7`.
- PostgreSQL/backend run 51584572129: fresh migration, repeat-upgrade, Alembic head, RLS, compile, Ruff and diff check passed; 82 tests passed, one warning.
- Phase 2 run 51584572121: compile, Ruff lint/format, 69 tests passed, one warning; diff check passed.
- Phase 0 run 51584572131: offline/docs/proxy tests passed on Ubuntu and Windows.
- PR #13 is ready for owner review. No consumer, worker loop, customer messaging, provider ingress or TMS operation is enabled.
