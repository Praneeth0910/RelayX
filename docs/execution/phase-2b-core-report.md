# RelayX — Phase 2B Durable NDR Ingestion Core Report

- **Phase:** 2 — TMS integration and NDR event ingestion
- **Increment:** 2B internal durable persistence core
- **Status:** IMPLEMENTATION SUBMITTED FOR REVIEW; CI evidence pending
- **Authorization:** Owner reviewed ADR-007 and explicitly approved Phase 2B implementation on 2026-12-24
- **Base main SHA:** 12f176949e3420c8e4b6f3b78cfbd3e129a3c0b7
- **Branch:** phase/2b-durable-ingestion-core
- **PR:** #8 (to be created after documentation synchronization)
- **Tested head:** To be filled after final documentation commit and CI execution

## 1. Repository audit and merge verification

The repository was re-audited from the current main pointer. PR #5, PR #6 and PR #7 are merged. PR #7 merged at 2026-12-24 11:31:41 UTC; its merge commit is 12f176949e3420c8e4b6f3b78cfbd3e129a3c0b7. Its reviewed head had green Phase 2 (59 tests), Phase 1/PostgreSQL (67 tests), and Phase 0 Ubuntu/Windows offline regression workflows. These checks belong to the PR head; no separate push workflow run was present for the merge commit itself.

The main branch is not protected. Implementation remains isolated on a feature branch. No direct write to main, forced ref update, or PR merge was performed.

## 2. Scope implemented

- Added fingerprint_key_version to NdrEvent via a forward-only migration. Historical migration 0001_phase1 and the frozen Phase 1 schema snapshot are unchanged.
- Added NdrIngestionReceipt, a tenant-scoped append-only table containing source, accepted/duplicate/conflict disposition and a hash of the normalized projection only.
- Added NdrIngestionOutbox separate from the Action/Message outbox, with event reference, status, attempts, availability, lease/fence fields and completion timestamp.
- Added tenant RLS ENABLE + FORCE and relayx_tenant_isolation policies for both tables.
- Added an append-only database trigger for ingestion receipts and table-specific least-privilege grant/revoke statements.
- Added versioned tenant-domain-separated HMAC fingerprint helpers; the caller supplies canonical identity bytes assembled only from provider-confirmed stable fields. Active key versions can be compared during rotation.
- Added normalized projection SHA-256 helper with timestamp normalization to UTC. Payload hash is an equality/conflict signal, not event identity.
- Added NdrIngestionCandidate validation and a transaction-owned record_ndr_event service. It checks the RLS tenant context, uses active fingerprint versions and only permits an external ID when a trusted adapter explicitly marks its provider contract verified, writes source receipts, and creates one NDR outbox item only for a newly accepted event. It never commits.
- Added model/migration/identity unit tests and PostgreSQL RLS/service integration tests.

## 3. Accepted engineering decisions

1. Do not reuse outbox_events: its exactly-one-Action-or-Message constraint remains unchanged.
2. The first Phase 2B increment is storage and deterministic intake only; provider adapters are not embedded in the persistence service.
3. The HMAC namespace includes tenant UUID and key version. Key rotation compares all configured active versions before insertion; new inserts store the primary version.
4. Every source observation can append a receipt. Duplicate and conflicting observations do not create another NDR outbox item.
5. Same identity plus same normalized projection is DUPLICATE. A matching identity with different shipment or payload data is CONFLICT; accepted NDR data is not overwritten.
6. The caller owns the database transaction and any acknowledgement/checkpoint. No acknowledgement may precede a successful commit.
7. RLS context must match the candidate tenant. Composite foreign keys enforce same-tenant shipment/event references.
8. Phase 3 remains the first TMS-write-capable phase.

## 4. Explicitly not implemented

- Webhook receiver, signature verification, timestamp/nonce replay validation, trusted endpoint-to-tenant resolver, webhook registration or delivery acknowledgement.
- Trusted secret manager/KMS resolver or outbound/inbound secret rotation workflow.
- Provider-confirmed canonical identity fields or stability of TMS ndr_id.
- AWB lookup adapter, shipment upsert/creation, raw payload quarantine or retention system.
- Polling worker, durable poll cursor/checkpoint, snapshot guarantee, distributed rate limiter or single-poller lease.
- Downstream ingestion-outbox consumer, conversation creation, customer messaging, TMS write or production deployment.
- Live TMS calls, API credentials, real shipments or customer data.

These omissions are intentional. Provider-specific gates in ADR-007 remain unresolved and source adapters must stay disabled.

## 5. Verification and review

CI status: pending for the final PR head. Required checks:
- compileall, Ruff lint/format and git diff --check;
- fresh PostgreSQL 16 migration, repeat upgrade, Alembic current/head;
- ORM metadata, forced RLS, duplicate/conflict/append-only/tenant-isolation tests;
- Phase 0 and Phase 2 regressions.

Any CI failure must be fixed and final SHA plus run links recorded here. An open PR or earlier design-preflight CI is not acceptance evidence for this implementation.

## 6. Security and privacy review

- RLS and composite tenant foreign keys apply to new records.
- Receipts and outbox store no raw provider body, AWB, customer name, phone, address, courier remark or credential.
- Receipt ledger is append-only at database trigger level and via app-role grant restriction.
- HMAC output is keyed and tenant-domain-separated; raw AWB must never be used directly as canonical identity bytes by a future adapter.
- This service is not an authentication boundary. A trusted adapter must authenticate the source, resolve endpoint/tenant binding, validate allow-listed fields and match the shipment before calling it.
- No external side effects were performed.

## 7. Recommendation and next steps

- PR #8 should remain unmerged until all CI checks pass and the owner reviews the exact tested SHA.
- After core merge, implement provider contract verification and secret-resolver design in a separately reviewed adapter increment. Do not switch on webhook/poller by default.
- Polling must not be scheduled until a stable cursor/snapshot or owner-approved completeness bound and shared per-key coordination are available.
- After Phase 2B acceptance, implement the downstream ingestion-outbox consumer; do not introduce customer messages or TMS writes before their later phase gates.
