# RelayX — Phase 2B Ingestion Contract Preflight

- **Phase:** 2 — TMS integration & NDR event ingestion
- **Increment:** 2B design preflight — webhook trust and durable ingestion
- **Status:** IN PROGRESS — design proposal only; runtime implementation blocked
- **Branch:** `phase/2b-ingestion-contracts`
- **Base:** Phase 2A merge commit `4910d726f3f2b7335f4f082a02c73d4001462c48`
- **Related PR:** [#6](https://github.com/Praneeth0910/RelayX/pull/6), merged 2026-12-24
- **Provider calls:** None; no credentials or live TMS access used

## 1. Phase 2A merge verification

- PR #6 is closed and merged. Merge commit `4910d726f3f2b7335f4f082a02c73d4001462c48` is the current `main` ref.
- PR head: `67ad00db59b7b3a6971281017f6be0bd2504f1d9`.
- Merge commit parents: base `e92e4000fc6f08d45d65f11f3c25178ffabfaac1`, PR head `67ad00db59b7b3a6971281017f6be0bd2504f1d9`.
- Merge-triggered CI on the PR head passed:
  - [Phase 2 TMS read client push run 51574000688](https://github.com/Praneeth0910/RelayX/actions/runs/51574000688) — SUCCESS.
  - [Phase 2 TMS read client PR run 51574002529](https://github.com/Praneeth0910/RelayX/actions/runs/51574002529) — SUCCESS.
  - [Phase 1 backend foundation PR run 51574002511](https://github.com/Praneeth0910/RelayX/actions/runs/51574002511) — SUCCESS.
  - [Phase 0 offline validation PR run 51574002517](https://github.com/Praneeth0910/RelayX/actions/runs/51574002517) — SUCCESS.
- Phase 2 contract job passed compile, Ruff lint/format, 59 unit+contract tests, fetch main, and `git diff --check`. The test suite reported 59 passed, 1 existing Starlette/httpx deprecation warning, 0 failures/errors.
- A Copilot review request returned an insufficient-quota notice. No Copilot review was completed; this is not counted as independent code review.

## 2. Repository facts relevant to Phase 2B

- `backend/app/api/routes/webhooks.py` and `backend/app/workers/poll_ndr.py` are empty placeholders.
- `Tenant.tms_secret_ref` exists, but no trusted secret resolver is implemented.
- `NdrEvent` already has nullable `external_ndr_id`, a required `dedupe_fingerprint`, source and payload hash. The partial unique index scopes external IDs to a tenant; the fingerprint unique constraint scopes to tenant+shipment.
- `outbox_events` requires exactly one `action_id` or `message_id`. It cannot represent an NDR-ingestion event without changing its invariant. A dedicated ingestion outbox or a reviewed generalized domain-event outbox is needed.
- The current read API exposes page-number pagination with `next_page`, but no verified immutable snapshot token, cursor, ordering, or `updated_since` watermark.
- The Phase 2A rate limiter is process-local, so multiple pollers/replicas do not share a per-key budget.
- TMS payloads can contain AWB, customer, address, and courier remark fields. The Phase 2A DTO omits most of them; AWB remains in memory for shipment lookup and must not be logged or copied into NDR/outbox records.

## 3. Design work started

ADR-007 proposes a single normalized webhook/poll ingestion service, trusted pre-RLS tenant binding, separate TMS and webhook credentials, stable event identity distinct from payload equality, versioned HMAC fallback identity, strict PII minimization, a dedicated ingestion outbox, a shared rate-limit coordinator, and provider-backed polling completeness requirements.

The design explicitly avoids assuming a webhook signature format, delivery ID, replay policy, ack matrix, event-ID stability, pagination snapshot semantics, or KMS vendor. These remain provider/owner decisions.

## 4. Phase 2B runtime gates

1. Provider webhook authentication, exact signed bytes, tenant binding, stable event/delivery ID, replay behavior and acknowledgement/retry matrix.
2. Trusted tenant secret resolver and separate secret references/rotation for outbound TMS bearer credentials and inbound webhook verification.
3. Stable `ndr_id` behavior across poll/webhook, or provider-confirmed fallback identity fields and a key-version/rotation design.
4. Approved PII allow-list, AWB-to-shipment HMAC lookup, courier-remark disposition and any encrypted quarantine/TTL process.
5. Atomic `NdrEvent` + ingestion receipt + dedicated ingestion outbox transaction under tenant RLS.
6. Stable polling snapshot/cursor/watermark or an owner-accepted, measurable completeness bound.
7. Shared per-key rate limiting and a single-active-poller lease before multiple workers/replicas.

## 5. Out of scope / safety boundary

- No live TMS GET or POST requests were performed in this preflight.
- No webhook receiver was enabled or registered.
- No API keys, webhook secrets, raw customer payloads, AWBs, phone numbers or addresses were used.
- No database model or migration was changed.
- No customer messages, TMS writes, synthetic shipments, payment changes, RTO or opt-out actions.
- P0-TMS-A/B/C remain deferred and unverified under ADR-002.

## 6. Next gate

Obtain owner/engineering review of ADR-007 and resolve provider-dependent questions with authoritative contract evidence. After that, implement the smallest Phase 2B slice with offline fixtures and PostgreSQL tests. Keep webhook and poll workers disabled until the acceptance matrix in ADR-007 is met.


## 7. Design-branch validation — 2026-12-24

Tested branch head: `0278b36ba3e7296ae14b2cff4364b8734c0ebe4e`.

- **Phase 2 TMS read-client CI:** [run 51574864858](https://github.com/Praneeth0910/RelayX/actions/runs/51574864858) — SUCCESS; compile, Ruff lint/format, 59 unit/contract tests (1 warning, 0 failures/errors), base fetch and diff check all passed.
- **Phase 1 PostgreSQL CI:** [run 51574864816](https://github.com/Praneeth0910/RelayX/actions/runs/51574864816) — SUCCESS; fresh PostgreSQL 16 migration, idempotence, Alembic head, compile, Ruff, 67 unit/PostgreSQL tests (1 warning, 0 failures/errors), base fetch and diff check passed.
- **Phase 0 offline regression:** [run 51574864730](https://github.com/Praneeth0910/RelayX/actions/runs/51574864730) — SUCCESS on Ubuntu and Windows. Each platform passed 4 documentation contract tests, canonical-state validator, 20 loopback-guarded proxy tests, and diff check.
- The warnings are existing toolchain deprecations (Starlette/httpx in Python tests and GitHub Actions Node.js 20 deprecation); no test failures.
- These checks validate repository compatibility and existing foundations only. They do not establish webhook trust, provider event identity, polling completeness, secret-manager behavior, live TMS rate compliance or PII handling against real provider payloads.

**Disposition:** PR #7 is ready for design review. Phase 2B runtime implementation remains blocked pending provider/owner decisions listed in ADR-007.
