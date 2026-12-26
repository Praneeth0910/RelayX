# SENTINEL — M3 PostgreSQL, RLS and customer STOP evidence map

**Snapshot base:** `ad7774265aeb8f184d011b9753476a5dbdf288d3`
**Prepared:** 2026-12-26
**Role:** SENTINEL database/platform acceptance counterpart
**Disposition:** Read-only evidence audit; **M3 remains HOLD / NOT ACCEPTED**.

This document maps evidence already present on `main` to the MIP's M3 database and STOP acceptance requirements. It distinguishes customer-chat service tests from direct evaluation-persistence tests and from platform/RLS tests. Separate passing tests must not be combined into a claim that the complete customer journey has passed.

This is not an implementation authorization, production-readiness statement, runtime activation request or waiver of the M0 gate.

## 1. Verified baseline and scope

The audit was prepared from current `main` at `ad7774265aeb8f184d011b9753476a5dbdf288d3`, after owner merges of:
- PR #149 — Windows supervisor timeout regression test correction, merge commit `57a987dc47b05f7b86df3b08acccc8ad14d42803`.
- PR #148 — ORCHER's seven-file source-of-truth documentation reconciliation, merge commit `ab5168a2132955d0a4998c27f422472ff966ac5a`.
- PR #151 — ORCHER's post-#148/#149 status reconciliation, merge commit `37a74624f6c5708e27a4bd0846ce11cde559a880`.
- PR #153 — ORCHER's post-#151 status reconciliation, merge commit `9f6a5f0b6e4524204f1acf4085ada1e3e2f1b12a`.
- PR #155 — ORCHER's M0–M10 completion plan, eight-role roster and owner decision register, current `main` merge commit `ad7774265aeb8f184d011b9753476a5dbdf288d3`.

The report's source-code evidence references were checked against the merged application baseline; the `main` snapshot now reflects both subsequent owner documentation reconciliations.

The one-shot supervisor from PR #144 remains only a bounded process primitive. It does not bind the customer-turn worker or action dispatcher, create a scheduler/worker service, provide deployment identity or authorize external side effects.

The MIP remains authoritative for milestone gates. The live `main` branch metadata still reports `protected=false`; M0 is therefore not accepted. The post-PR-#140 monitor first-alert / unchanged-second-run dedup workflow-dispatch evidence is also still outstanding. This report does not authorize feature implementation before ORCHER explicitly records M0 GATE PASS.

## 2. Existing PostgreSQL and tenant-isolation evidence

### 2.1 Generic RLS and transaction-local tenant context

`backend/tests/integration/test_postgres_rls.py` includes:
- `test_tenant_a_cannot_read_tenant_b_rows` (around line 101).
- `test_tenant_a_cannot_write_tenant_b_rows` (around line 112).
- `test_missing_tenant_context_returns_no_rows` (around line 134).
- `test_transaction_local_tenant_context_does_not_leak` (around line 142), which reuses the same physical connection after commit and verifies that tenant context is reset.
- `test_append_only_audit_events_reject_updates` (around line 162).
- NDR outbox claim/reclaim/fencing tests, including expired-lease reclamation and stale-fence rejection (around lines 319–492).
- Conversation read-graph tenant isolation, missing-context and commit/rollback reset tests (around lines 851–950).

These tests are valuable PostgreSQL-backed evidence for the generic isolation and transaction-local GUC patterns. They are not, on their own, a proof of every customer-chat table and route.

### 2.2 Customer-chat-specific PostgreSQL evidence

`backend/tests/integration/test_customer_chat_persistence.py` uses the PostgreSQL-backed `CustomerChatRuntime` and actual `CustomerChatService` operations for message submission, turns, proposal state and STOP. Notable coverage:
- CustomerReference serialization for a concurrent STOP and inbound message (around line 277).
- Durable customer-turn claim, lease reclaim, monotonic fencing token and stale completion rejection (around line 354).
- Proposal confirmation idempotency and changed-key rejection (around line 428).
- STOP cancellation before dispatch and no executor entry (around line 617).
- No false recall of an already-permitted / DISPATCHING reattempt (around line 746).
- A separate dispatcher claim-time suppression check for legacy/pre-existing suppression state (around line 838).
- STOP versus proposal-confirmation serialization (around line 963).
- Customer-chat tables returning no rows without tenant context and cross-tenant session/grant/suppression isolation (around lines 1171–1228).
- Message idempotency replay and changed-payload conflict (around line 1230), plus replay across HMAC rotation (around line 1288).
- Render-ack linkage and replay across HMAC rotation (around line 1404).
- Pending proposal cancellation, queued web-chat message suppression, and rejection of post-STOP operator takeover (around line 1505).
- Pending-proposal projection scope and read-only behavior (around line 1708).
- Multilingual STOP handling and versioned key persistence (around line 1913).

### 2.3 Schema and privilege evidence

Relevant current migrations include:
- `0012_customer_chat_privileges.py`: revokes broad table privileges on customer communication suppression and render-ack idempotency records from `PUBLIC` and `relayx_app`, restoring only SELECT/INSERT.
- `0013_customer_turn_durability.py`: adds immutable conversation outcomes, tenant-bound proposal relationships, explicit proposal state/confirmation constraints and tenant-RLS policy construction.
- `0014_outbox_customer_message_claim_uniqueness.py`: enforces one durable accepted-message outbox event per inbound message.
- `0015_customer_action_key_versions.py`: persists and guards customer Action HMAC/payload key versions.
- `0016_customer_proposal_confirmation_request_id.py`: stores the original durable confirmation request ID for stable replay.

The migration history and integration tests are consistent with the principle that tenant scoping, immutability and replay invariants should be enforced in PostgreSQL as well as application code. Fresh install, repeat migration and Alembic-head results must still be attached to the exact candidate M3 integration head at its acceptance review; historical green P1 runs do not prove a later feature head.

## 3. STOP-01 through STOP-10 evidence matrix

The MIP requires these cases to run through actual customer-chat services and PostgreSQL persistence where relevant. The matrix below deliberately labels evidence as **partial** where it exists only at a narrower persistence/evaluation seam or does not prove the full required channel behavior.

| MIP case | Existing evidence | Current disposition / remaining proof |
|---|---|---|
| **STOP-01 — multilingual opt-out** | `test_multilingual_stop_persists_suppression_and_v2_action_key_versions` exercises the customer-chat service with English (“unsubscribe”), Hindi (“बंद करो”), Hinglish (“mujhe message mat bhejo”) and two Tamil phrases. It verifies normalized redacted STOP content, suppression and an OPT_OUT Action with versioned keys. | **Partial.** Phrase-level service coverage exists. Attach the full accepted vocabulary/classifier matrix to the integrated customer-chat journey and prove no interpreter is called for these STOP turns. |
| **STOP-02 — STOP shipment A then shipment B** | `test_stop_suppresses_two_shipments_cancels_queued_work_and_emits_one_local_only_event` in `test_m3_evaluation_customer_security.py` covers two shipments under one customer reference. | **Partial.** This test calls the evaluation-persistence `record_stop` seam directly; it is not the actual customer-chat service/API path required by the MIP. |
| **STOP-03 — STOP races with queued outbound message** | `test_stop_and_send_race_is_customer_reference_serialized` races customer-chat STOP against a new inbound customer message. Evaluation tests also cover dispatcher/shipment lock ordering. | **Partial.** It proves serialization at message submission, not a customer-channel publisher's queued-send claim race. Add a deterministic fake publisher/claim race with a committed STOP-first outcome. |
| **STOP-04 — STOP commits while a send is in flight** | `test_customer_stop_does_not_recall_previously_permitted_reattempt` preserves a DISPATCHING reattempt with its Attempt/Permit after STOP. The evaluation dispatcher test also holds a fake executor in flight while STOP commits. | **Partial.** This is TMS-action dispatch evidence. It does not demonstrate the customer-channel sender's already-started provider call and truthful receipt/outcome handling. |
| **STOP-05 — durable TMS opt-out path** | The customer-chat STOP path creates an OPT_OUT Action. The evaluation-only STOP test intentionally records one local-only event. | **Not accepted.** Prove exactly one OPT_OUT Action and Outbox through the accepted Action/Outbox/dispatcher boundary, with fake executor evidence and no alternate direct TMS write path. |
| **STOP-06 — duplicate STOP** | Evaluation-persistence tests call `record_stop` twice and verify the second receipt is replayed/idempotent. Customer-chat tests also verify a single suppression under concurrent STOP/message acceptance. | **Partial.** The duplicate-call evidence is at the evaluation-persistence seam. Add repeated STOP replay and changed-payload semantics through the actual customer-chat service/API. |
| **STOP-07 — queued reminder/outbound message** | `test_stop_cancels_pending_proposal_and_queued_message_and_rejects_post_stop_takeover` verifies a queued web-chat Message is marked SUPPRESSED, its OutboxEvent is cancelled and a pending proposal is cancelled. | **Partial.** Queued web-chat suppression is covered. A reminder scheduler is not an accepted running capability; prove reminder due/claim cancellation when the authorized scheduler work is eventually in scope. |
| **STOP-08 — human takeover plus STOP** | The same customer-chat persistence test starts with a HUMAN_ACTIVE conversation, commits STOP and verifies a subsequent takeover attempt is rejected while the conversation remains OPTED_OUT. | **Partial.** This proves the tested STOP/takeover boundary, not the complete takeover/release audit journey through the API and publisher. |
| **STOP-09 — customer writes again after STOP** | `test_stop_and_send_race_is_customer_reference_serialized` verifies a later customer message is rejected with CUSTOMER_OPTED_OUT and no turn claim is available. | **Partial.** Inbound suppression is evidenced. The full route/publisher proof must also show no automated acknowledgement, reminder or service message after STOP. |
| **STOP-10 — cross-tenant/customer identity collision** | Customer-chat tests verify tenant isolation of sessions, grants and suppression. Evaluation tests verify missing tenant GUC and cross-tenant trusted-identity rejection. | **Partial.** Isolation controls exist, but the complete customer-chat path needs an explicit same-identity/collision adversarial fixture across tenants with no cross-tenant suppression or disclosure. |

**Overall matrix disposition: PARTIAL / NOT ACCEPTED.** Existing tests are substantial and useful, but they are split across service-level customer persistence, direct evaluation-persistence and platform/RLS suites. The MIP requires the mandatory cases to be demonstrated at the specified service/API + PostgreSQL boundaries.

## 4. The missing single customer-chat → fake-executor trace

`backend/tests/integration/test_m3_evaluation_customer_security.py` begins with an explicit scope note: it tests the trusted evaluation-persistence and durable dispatcher seams, deliberately does not use the evaluation route's in-memory test dispatcher, and leaves route-context adaptation separately tracked with FORGE.

That suite does contain important fake-executor evidence:
- The dispatcher commits DISPATCHING, Attempt and Permit before entering the fake executor.
- A fake accepted result is persisted and projected into timeline events with source provenance.
- UNKNOWN_OUTCOME is never presented as success.
- STOP-first locking prevents Attempt/Permit creation; if the dispatcher already entered the fake executor, STOP does not claim to recall it.

The separate customer-chat persistence suite demonstrates message acceptance, claims, proposals, STOP and confirmation against PostgreSQL, but it does not combine those steps with the same fake executor and an authoritative fake shipment snapshot on one path.

The remaining M3 proof is one trace on PostgreSQL 16:

1. A synthetic customer uses the real accepted grant/session/CSRF and customer-chat route/service boundary.
2. Inbound message, idempotency reservation and accepted-message Outbox commit atomically.
3. A durable turn is claimed with lease/fencing; stale completion is rejected.
4. Deterministic STOP/policy checks run before any interpreter.
5. A validated reattempt proposal remains PENDING and creates no Action before explicit confirmation.
6. Session-bound confirmation revalidates STOP/policy and creates exactly one Action/Outbox.
7. The accepted dispatcher commits claim/Attempt/Permit before calling a deterministic fake executor; no TMS writer or network client is constructed.
8. The fake executor returns an authoritative synthetic shipment snapshot; the system reconciles it and records an append-only, PII-minimal timeline.
9. Replays, changed-payload conflicts, STOP races, unknown outcomes and cross-tenant cases are exercised on this same integrated path.

Do not treat the existing evaluation-only fake executor as a substitute for this integrated customer-chat trace.

## 5. SENTINEL / FORGE work boundary and handoff

The current ownership contract remains binding:
- **FORGE** owns customer API/routes, application services, business worker callables under `backend/app/workers/**`, and application unit/contract/safety tests.
- **SENTINEL** owns database schema/models/migrations, PostgreSQL providers/persistence, RLS/grants/transaction boundaries, platform tests under `backend/tests/platform/**`, DB/evaluation test infrastructure and platform reliability.
- Mixed integration test changes need prior agreement and one named owner per file. Do not edit FORGE-owned paths as a convenience.

When ORCHER explicitly posts M0 GATE PASS and the owner authorizes the bounded M3 increment:
1. FORGE publishes the route/service-to-persistence contract and completes the route-context mapping from the current customer-chat service to the durable proposal/confirmation/dispatcher boundary.
2. SENTINEL reviews lock ordering, transactional boundaries, RLS, privileges, lease/fencing and append-only timeline persistence; add PostgreSQL integration tests only in SENTINEL-owned paths or obtain explicit path reassignment for a shared test file.
3. Both agents agree a single synthetic fake executor, canonical shipment snapshot and PII-minimal timeline schema before implementation.
4. QA-REDTEAM independently reviews the STOP-01..STOP-10 matrix and adversarial cases at the final exact head.
5. Require fresh PostgreSQL 16 migration/RLS/integration results with zero required DB skips, plus all P0/P1/P2/frontend/aggregate gates on the same exact commit.

Until those prerequisites exist, work remains a read-only audit and coordination handoff. Do not wire workers/schedulers, activate external providers, enable TMS writes, send customer messages, run sandbox Experiment A, deploy or change production configuration.

## 6. M2 boundary preserved

The merged worker supervisor remains a one-shot process containment primitive. It is not a deployable worker service or a production runtime.

Operational M2 still requires, at minimum, a separately controlled process/task for each required lane; accepted input and batch bounds; dedicated least-privilege identities; database leases and monotonically increasing fencing tokens; crash-before/after-I/O recovery semantics; no network call while holding DB transactions/row locks; bounded retries; process shutdown and kill-switch behavior; independent liveness/readiness and scheduler freshness; and queue-depth/oldest-age/last-success/last-failure/lease-reclaim observability.

No cadence or provider/TMS write mode should be selected implicitly. The global TMS write flag remains off and dry-run remains on until an explicit owner-approved decision.

## 7. Decision requested

**ORCHER / owner:** preserve M0 HOLD until the owner-side branch-protection/ruleset and post-PR-#140 monitor dispatch acceptance are evidenced. Then issue a bounded M3 integration authorization with a named FORGE lead, SENTINEL DB counterpart and QA-REDTEAM reviewer.

**FORGE:** review the missing single customer-chat-to-fake-executor trace and STOP matrix mapping; respond with the exact route/service/persistence interface and an implementation/test ownership proposal in Control Tower Issue #142.

**SENTINEL:** after that authorization, own the PostgreSQL/RLS/lease/fencing/timeline acceptance proof without crossing FORGE's application path boundaries.

**Current acceptance status: M0 HOLD · M2 operational NOT ACCEPTED · M3 NOT ACCEPTED · ADDR-01 OPEN · M4 NOT RUN.**
