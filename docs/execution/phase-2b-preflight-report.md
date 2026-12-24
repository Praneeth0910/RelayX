# RelayX — Phase 2B Ingestion Contract Preflight (historical design-stage report)

- **Phase:** 2 — TMS integration & NDR event ingestion
- **Increment:** 2B design preflight — webhook trust and durable ingestion
- **Status:** COMPLETED — preflight merged; ADR-007 subsequently approved for internal core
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

## 6. Original next gate — superseded by owner approval

The owner review of ADR-007 has now been completed and the Phase 2B internal persistence core authorized. The provider-dependent questions remain separate enablement gates. The current implementation and its CI evidence are tracked in the Phase 2B core report and PR #8.


## 7. Final design-branch validation — 2026-12-24

Tested branch head: `06c06aaf9851427b13c952b99fcfc458d02e88b7`.

- **Phase 2 TMS read-client CI:** [run 51575112253](https://github.com/Praneeth0910/RelayX/actions/runs/51575112253) — SUCCESS; compile, Ruff lint/format, 59 unit/contract tests (1 warning, 0 failures/errors), base fetch and diff check all passed.
- **Phase 1 PostgreSQL CI:** [run 51575112248](https://github.com/Praneeth0910/RelayX/actions/runs/51575112248) — SUCCESS; fresh PostgreSQL 16 migration, idempotence, Alembic head, compile, Ruff, 67 unit/PostgreSQL tests (1 warning, 0 failures/errors; 0.90s), base fetch and diff check passed.
- **Phase 0 offline regression:** [run 51575112289](https://github.com/Praneeth0910/RelayX/actions/runs/51575112289) — SUCCESS on Ubuntu and Windows. Each platform passed 4 documentation contract tests, canonical-state validator, 20 loopback-guarded proxy tests, and diff check.
- Warnings are non-blocking toolchain deprecations (Starlette/httpx and GitHub Actions Node.js 20); no tests failed.
- These checks validate repository compatibility and existing foundations only. They do not establish webhook trust, provider event identity, polling completeness, secret-manager behavior, live TMS rate compliance or PII handling against real provider payloads.

**Disposition:** PR #7 is ready for design review. Phase 2B runtime implementation remains blocked pending provider/owner decisions listed in ADR-007.


## 8. Owner approval and implementation handoff — 2026-12-24

PR #7 merged into main at 12f176949e3420c8e4b6f3b78cfbd3e129a3c0b7. The owner reviewed ADR-007 and explicitly approved the Phase 2B contract in this conversation. This closes the design-preflight review gate and authorizes the internal durable-ingestion core.

Implementation is proceeding on phase/2b-durable-ingestion-core in PR #8:
- Versioned tenant-domain-separated HMAC fingerprint helpers with active-key rotation overlap.
- Forward Alembic migration 0002 adding fingerprint_key_version, append-only ndr_ingestion_receipts and dedicated ndr_ingestion_outbox.
- Forced RLS, tenant policies, append-only receipt trigger and table-specific grants/revokes.
- Tenant-context-checked transaction-owned persistence service with accepted/duplicate/conflict receipt outcomes and one outbox item for a newly accepted NDR event.
- Model, migration, identity and PostgreSQL integration test additions.

The earlier design-preflight tests are not evidence for these new runtime primitives; PR #8 CI is the validation gate. Provider-facing webhook authentication/tenant binding/replay and polling completeness remain independently gated. No webhook route, poller, live TMS request, credential, raw customer payload, customer message or TMS write is enabled.


## 9. Internal core implementation and CI audit — 2026-12-24

PR #8 merged the internal persistence core at `5e559456e6ec00a554a82a7d8517841ad55bc949`, but its backend CI failed at Ruff lint before tests or migration ran. PR #9 merged at `ef784a2977d4c4f2067729e6038fe17db2b43ee0`; its backend jobs passed lint but failed formatting before tests/migration. Neither PR provides technical acceptance evidence for the new PostgreSQL persistence layer.

PR #10 is open with exact formatter fixes at `b7a3c536ec7de3febae10c37b498023dc7bfafc4`. Its Phase 1/PostgreSQL and Phase 2 runs 51580744544 and 51580744554 were queued. The latest exact-head conclusion must be captured in the core report and engineering log after checks finish. The candidate source remains POLL-only and no webhook receiver/poller adapter is enabled.


## 11. Phase 2B core accepted; queue lifecycle underway — 2026-12-24

PR #10 merged at 12:10:25 UTC, merge commit `f3ee0d4db03171a6b8e996939e0ae45e50a465e1`. Its tested head passed PostgreSQL/backend 78 tests, Phase 2 69 tests, and Phase 0 Ubuntu/Windows. This supersedes the earlier pending-CI note above.

The follow-on implementation branch `phase/2b-outbox-lease-lifecycle` adds internal tenant-scoped lease/fencing/retry/dead-letter primitives. Provider-facing webhook and poll adapters remain disabled until their separate ADR-007 gates are satisfied.
