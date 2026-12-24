# RelayX — Phase 2B Durable NDR Ingestion Core Report

- **Phase:** 2 — TMS integration and NDR event ingestion
- **Increment:** 2B internal durable persistence core
- **Status:** CORE ACCEPTED / MERGED VIA PR #10
- **Authorization:** Owner reviewed ADR-007 and explicitly approved Phase 2B implementation on 2026-12-24
- **Base main SHA:** 12f176949e3420c8e4b6f3b78cfbd3e129a3c0b7
- **Branch:** phase/2b-durable-ingestion-core
- **PR #8 merge:** `5e559456e6ec00a554a82a7d8517841ad55bc949` (11:51:40 UTC; tested head `bb05b0d61a0be5163f836f424cc78b637d140b00`)
- **PR #9 merge:** `ef784a2977d4c4f2067729e6038fe17db2b43ee0` (12:00:26 UTC; tested head `2a575daaacaf8be7468302d7d121f8ffc12d1a79`)
- **PR #10 validation follow-up:** merged at 12:10:25 UTC, merge commit `f3ee0d4db03171a6b8e996939e0ae45e50a465e1`; tested head `bfe56029e5e6fbb376f434784ea4a2bf9a4f9038`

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

PR #8 backend CI failed Ruff lint before tests/migrations. PR #9 backend CI passed lint but failed Ruff format before tests/migrations. PR #8's Phase 0 offline run passed on Ubuntu/Windows but is not database evidence. PR #10 is the active validation gate; its exact-head Phase 1/PostgreSQL run 51580744544 and Phase 2 run 51580744554 were queued at the time this report was updated. Required checks:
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

- PR #8/#9 are already merged. Keep PR #10 open until all CI checks pass and the owner reviews the exact tested SHA. The repository currently lacks required-branch-check protection.
- After core merge, implement provider contract verification and secret-resolver design in a separately reviewed adapter increment. Do not switch on webhook/poller by default.
- Polling must not be scheduled until a stable cursor/snapshot or owner-approved completeness bound and shared per-key coordination are available.
- After Phase 2B acceptance, implement the downstream ingestion-outbox consumer; do not introduce customer messages or TMS writes before their later phase gates.


## 8. Merge exception and final validation follow-up — 2026-12-24

PR #8 merged at 11:51:40 UTC. Its backend jobs stopped at Ruff lint import-order errors, so compile passed but Ruff format, tests, migration and PostgreSQL checks were skipped. PR #9 merged at 12:00:26 UTC; its backend jobs passed Ruff lint but stopped at Ruff format in seven files. Neither run proves the Phase 2B migration or service tests pass.

PR #10 is the required final validation follow-up, exact head `b7a3c536ec7de3febae10c37b498023dc7bfafc4`. Run IDs 51580744544 (Phase 1/PostgreSQL) and 51580744554 (Phase 2) were queued. Replace this pending statement only after fetching exact conclusions and job steps. If either fails, fix on a fresh PR head and repeat the gate.

The persistence service only accepts POLL candidates at present. Webhook source records remain a future schema capability, not an enabled runtime input. Provider authentication, trusted tenant binding, replay/acknowledgement and stable polling completeness remain unresolved.


## 9. Next internal increment: outbox leases and recovery

The next implementation branch is `phase/2b-outbox-lease-lifecycle`, based on main at f3ee0d4db03171a6b8e996939e0ae45e50a465e1. It adds internal claim/lease/fencing/completion/retry/dead-letter services and PostgreSQL tests. This is not a worker loop or downstream consumer. No side effects are triggered. See [Phase 2B outbox lease lifecycle report](phase-2b-outbox-lease-report.md).


## 10. Follow-on outbox lease work — merge/validation exception

The outbox lease lifecycle was submitted in PR #11 and merged at `11ae270bb7af1fe2e546041cb2571289684b260e`. Its backend CI stopped at Ruff format before lease-specific PostgreSQL or unit/integration tests ran. PR #12 is the open validation follow-up carrying formatter corrections; do not treat the lease lifecycle as accepted until fresh exact-head CI passes.


## 11. Follow-on outbox lease/recovery status

The follow-on lease lifecycle merged in PR #11 and formatting correction PR #12, but their backend workflows failed at Ruff formatting before the lease tests or migrations ran. PR #13 is the current validation follow-up. This does not affect the accepted/green persistence core described above; it means the outbox lease/recovery increment remains unvalidated.


## 12. Outbox lease/recovery validation result

The follow-on outbox lease/recovery increment passed exact-head CI in PR #13 at `89aacbaf7d5cd7b71219a1ff2c1d10a487091ff7`: PostgreSQL/backend 82 tests, Phase 2 69 tests and Phase 0 Ubuntu/Windows passed. See [lease lifecycle report](phase-2b-outbox-lease-report.md). PR #13 remains open for owner review/merge; the accepted persistence core remains separate and already merged.
