# RelayX — Phase 2B NDR Outbox Lease Lifecycle

- **Phase:** 2 — TMS integration and NDR event ingestion
- **Increment:** Internal outbox claim, lease, fencing and recovery
- **Status:** IMPLEMENTATION IN PROGRESS; exact-head CI pending
- **Base main:** `f3ee0d4db03171a6b8e996939e0ae45e50a465e1`
- **Branch:** `phase/2b-outbox-lease-lifecycle`
- **Current code/docs head before this report:** `87ac08cd92b90e1497a4eb30647cf01449ade3aa`
- **PR:** to be opened after final tests and diff review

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

These tests are authored but have not yet run in CI. Fresh PostgreSQL, Phase 2 and Phase 0 workflows on the final PR head remain mandatory.

## 5. Explicitly not implemented

- Worker loop/scheduler, consumer dispatch, message/conversation creation, customer contact, webhook adapter, poller, secret resolver, raw payload retention or any TMS write.
- Distributed polling coordination or provider API rate-limit changes.
- A downstream idempotency contract beyond the outbox lease fence. Future consumer side effects must implement their own idempotency/fencing boundary.

## 6. Next steps

1. Run Ruff/compile and inspect final diff.
2. Pass fresh PostgreSQL migration/RLS/outbox concurrency tests and Phase 2/Phase 0 regression CI.
3. Open a reviewable stacked PR after PR #10, keeping its exact base dependency explicit.
4. After this slice is merged, design the downstream internal consumer separately; do not enable webhook/polling or customer messaging before ADR-007 gates are satisfied.
