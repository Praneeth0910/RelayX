# QA-REDTEAM — M3 customer STOP/API acceptance audit

**Date:** 2026-12-27 (IST)
**Disposition:** **BLOCKED / NOT ACCEPTED**
**Scope:** Independent, read-only review of the M3 STOP-01..STOP-10 matrix, authenticated persistent customer-chat API, PostgreSQL locking/RLS evidence, durable OPT_OUT dispatch, and fake-executor journey.
**No external effects:** No customer traffic, production data access, live TMS/provider calls, deployment, worker/scheduler activation, source implementation edits, merge, or gate decision was performed by QA-REDTEAM.

## 1. Candidate and evidence boundary

| Item | Exact value |
|---|---|
| Current main at review | `2172b8b564865d9591697c6b36cdb80ccc36a773` (PR #182 merge) |
| SENTINEL candidate | PR [#181](https://github.com/Praneeth0910/RelayX/pull/181), branch `fix/m3-postgres-safety-gates-20261227`, head `72a41866122139eceb113ae543f8e8fb8cc4d7f3`, Draft/open |
| FORGE evaluation-only candidate | PR [#183](https://github.com/Praneeth0910/RelayX/pull/183), branch `fix/m3-verified-rescue-lifecycle-20261227`, head `9c371255992582eed3d0a7cbc37037552cbcfa3f`, Draft/open |
| #181 vs current main | 44 commits ahead / 73 behind; merge base `7f17e58d2a0c84cfff80a989e880317315e1c467` |
| #183 vs current main | 2 commits ahead / 73 behind; merge base `7f17e58d2a0c84cfff80a989e880317315e1c467` |

**Exact-head CI for #181 `72a41866`:**
- [Phase 0 #52073503508](https://github.com/Praneeth0910/RelayX/actions/runs/52073503508): PASS.
- [Phase 1 #52073503523](https://github.com/Praneeth0910/RelayX/actions/runs/52073503523): FAIL before migration/tests at Ruff format, `backend/tests/integration/test_migrations.py:1213:34`.
- [Phase 2 #52073503533](https://github.com/Praneeth0910/RelayX/actions/runs/52073503533): FAIL at the same Ruff-format check, before its test suite.
- Windows supervisor sub-job in Phase 1: PASS.
- [Frontend #52073503504](https://github.com/Praneeth0910/RelayX/actions/runs/52073503504) and [aggregate #52073503595](https://github.com/Praneeth0910/RelayX/actions/runs/52073503595) were still running at the last inspection; no result is claimed here.

A prior, different #181 head (`37f52eed073de4648b49b1d7d8c814fe2f154613`) had a PostgreSQL 16.16 run with 821 passed, 0 failed, 0 skipped. This is historical evidence only; it **must not** be transferred to `72a41866`. The current candidate stopped at formatting before the PostgreSQL tests.

**Exact-head CI for #183 `9c371255`:** Phase 0 #52073336514, Phase 1 #52073336487, Phase 2 #52073336480, Frontend #52073336482 and aggregate #52073336506 all concluded SUCCESS. #183 is nevertheless a one-file evaluation-route test-only change, not the customer-chat STOP/dispatch implementation; it overlaps the M3 evaluation test file being changed in #181. It remains Draft and is not a substitute for the customer-chat acceptance path.

## 2. Executive assessment

There is meaningful PostgreSQL-backed customer-chat work on #181. It proves deterministic STOP detection at the service entry, customer-reference lock ordering, publisher/STOP race behavior, cancellation of queued web-chat work, proposal-confirmation/STOP serialization, rejection after opt-out, tenant-bound idempotency key derivation, and cancellation before an unclaimed reattempt can enter the executor.

There is also one real PostgreSQL-backed persistent HTTP customer-chat happy-path test: grant exchange → session/CSRF → inbound message → turn worker → outbound publication → render acknowledgement → explicit proposal confirmation → durable REATTEMPT Action/Outbox → in-process fake executor. That is useful positive-path coverage.

Those facts do **not** yet satisfy M3. The positive HTTP journey does not submit STOP. The STOP regressions are primarily direct service/persistence calls, not calls through the authenticated persistent `/api/v1/customer` router. The customer STOP path creates an OPT_OUT Action/Outbox, but no end-to-end customer STOP test drives that Action through the accepted dispatcher and fake executor. The positive REATTEMPT fake executor deliberately returns `HUMAN_REVIEW` with `provider_acknowledged=False`; it does not return an authoritative synthetic shipment readback or demonstrate the required authoritative internal timeline projection.

The MIP requires every STOP-01..STOP-10 case to run through actual customer-chat services and PostgreSQL-backed persistence, plus one PostgreSQL 16 fake-executor journey whose inbound-to-authoritative-fake-shipment-result lifecycle is represented in an append-only, PII-minimal timeline. ADR-009 separately requires customer-message/STOP replay and changed-payload conflicts, one logical opt-out Action across duplicate STOPs, and two-worker STOP/send serialization.

**Overall verdict: BLOCKED / NOT ACCEPTED.** No claim is made that the implementation is broadly broken; the blockers are exact acceptance evidence that is currently missing or not verified on the latest exact head.

## 3. Findings

### HIGH — QA-M3-01: No complete persistent customer-chat HTTP STOP matrix

**Observed**
- The persistent route is the opt-in `customer_web_chat_router`, mounted when `customer_chat_acceptance_enabled` is true. In `APP_ENV=test` without that flag, a separate in-memory fixture router is mounted instead. See [main.py at current main](https://github.com/Praneeth0910/RelayX/blob/2172b8b564865d9591697c6b36cdb80ccc36a773/backend/app/main.py#L319-L322).
- The dedicated unit route test `test_stop_uses_same_message_idempotency_namespace_and_has_no_outbound_reply` uses injected fake session/persistence objects; its file header explicitly says “no DB or provider calls”. It checks request mapping and the shared `customer-message` namespace, not PostgreSQL route behavior. See [route test](https://github.com/Praneeth0910/RelayX/blob/2172b8b564865d9591697c6b36cdb80ccc36a773/backend/tests/unit/test_customer_web_chat_routes.py#L386-L405).
- #181's PostgreSQL STOP suite calls `CustomerChatService`/persistence operations directly for the STOP tests. Its one persistent HTTP TestClient test is `test_real_customer_chat_to_fake_dispatcher_vertical_slice`; that test sends a REATTEMPT request and never submits STOP. See [#181 E2E test](https://github.com/Praneeth0910/RelayX/blob/72a41866122139eceb113ae543f8e8fb8cc4d7f3/backend/tests/integration/test_customer_chat_dispatch_e2e.py#L249-L673).

**Required**
For the STOP cases that exercise the public customer path, use `TestClient(create_app(... customer_chat_acceptance_enabled=True))`, real grant/session/CSRF/origin controls and PostgreSQL 16. Submit STOP through `POST /api/v1/customer/conversation/messages`; inspect committed message, idempotency, suppression, pending proposal cancellation, Action/Outbox and timeline; then exercise follow-up writes and publisher/dispatcher behavior through the same trusted session. Do not count the in-memory fixture or fake-persistence route contract as PostgreSQL proof.

**Impact**
A route adapter, cookie/session/CSRF/origin or response-contract defect could bypass or misreport a service-level invariant without the existing STOP suite detecting it. This is an acceptance gap, not a demonstrated exploitable bypass.

### HIGH — QA-M3-02: STOP-05 does not traverse the accepted OPT_OUT dispatcher boundary

**Observed**
- The persistent customer STOP transaction calls the opt-out Action factory and `enqueue_action_intent`, creating a durable OPT_OUT Action/dispatch Outbox atomically with suppression and queued-message cancellation. The factory derives a stable tenant/customer HMAC identity and protects its canonical payload before the DB transaction.
- The shared executor has an `ActionType.OPT_OUT` branch calling `writer.record_opt_out`; generic dispatcher tests exercise OPT_OUT claim/intent behavior.
- However, the customer-chat E2E fake-executor test exercises only `ActionType.REATTEMPT`. The STOP persistence tests verify no executor entry for a STOP-cancelled REATTEMPT, or only that an OPT_OUT Action exists; they do not dispatch the OPT_OUT Action with a fake executor and verify its Attempt/Permit/result projection.

**Required**
Add a PostgreSQL 16 test starting from an authenticated customer STOP on the persistent API, then run the accepted dispatcher against that exact OPT_OUT Outbox using a local fake executor. Assert one stable logical OPT_OUT Action and one dispatch Outbox across same-key replay and distinct-key repeated STOP; prove the claim transaction committed before fake-executor entry; record a clearly synthetic, internal-only result and append-only RelayX timeline; assert no real TMS client, credential, network request or provider evidence was used. If operational dispatch of customer STOP is intentionally deferred, state the owner-approved scope explicitly rather than treating Action construction as proof of dispatch.

**Impact**
STOP-05's explicit MIP requirement—one logical opt-out Action through the accepted Action/Outbox/dispatcher path—is not demonstrated end-to-end.

### HIGH — QA-M3-03: REATTEMPT fake-executor E2E stops at HUMAN_REVIEW, not authoritative synthetic readback

**Observed**
- #181's `test_real_customer_chat_to_fake_dispatcher_vertical_slice` reaches the accepted dispatcher and verifies that Attempt and Permit are committed and visible from an independent DB session before fake-executor entry.
- Its fake executor returns `ActionExecutionResult(status=HUMAN_REVIEW, provider_acknowledged=False, error_class="TEST_FAKE_EXECUTOR_NO_PROVIDER_PROOF", evidence_source="TEST_FAKE_EXECUTOR")`. The test then confirms a RelayX `REATTEMPT_HUMAN_REVIEW` event and explicitly asserts that no TMS event or actionable-delivery event was emitted.
- This is an excellent no-false-success safety check. It is **not** the MIP's completed fake-executor journey with an authoritative synthetic shipment snapshot/readback and its internal timeline projection.

**Required**
Keep this conservative HUMAN_REVIEW case as a negative control. Add a separate test-only fake readback path with server-derived, immutable synthetic shipment state bound to tenant, shipment, Action, Attempt, Permit and fencing token. Verify the result is recorded as internal synthetic evidence only, the timeline is append-only and PII-minimal, and no UI/operator/customer projection can mistake it for TMS/provider acceptance, delivery or a real rescued shipment. Keep live TMS access disabled.

**Impact**
The M3 exit criterion requiring the lifecycle through an authoritative fake shipment result remains unproven. A fake executor entry alone is not the complete acceptance journey.

### HIGH — QA-M3-04: Current #181 exact-head required checks have not reached tests, and branch is stale against main

**Observed**
- At #181 head `72a41866122139eceb113ae543f8e8fb8cc4d7f3`, P1 and P2 failed at Ruff formatting in `backend/tests/integration/test_migrations.py:1213:34`. The failure occurs before PostgreSQL migration/integration tests and before Phase 2 tests. P0 passed; Windows supervisor passed. Frontend and aggregate were still running at the last observation.
- Current main is `2172b8b564865d9591697c6b36cdb80ccc36a773` after PR #182. The compare API reports #181 44 ahead / 73 behind main; #183 is 2 ahead / 73 behind. The shared base is `7f17e58d...`.
- The prior 821-pass PG16 receipt was on a different #181 head and cannot validate `72a41866`.

**Required**
Resolve the formatter failure, synchronize/rebase the implementation branch on current main under ORCHER's coordination, then rerun exact-head P0, P1/PostgreSQL16 with `RELAYX_REQUIRE_POSTGRES_TESTS=1` and zero required DB skips, P2, frontend/platform and aggregate `required-pr-gate`. Review only the resulting exact candidate SHA. Do not combine old-head green receipts with the new SHA.

**Impact**
Current #181 cannot be marked acceptance-ready. This is a verified CI/branch-state blocker, not a failing application test result.

### MEDIUM — QA-M3-05: STOP-02 cross-shipment evidence is on the evaluation-persistence seam, not CustomerChatService

**Observed**
- The two-shipment test in the evaluation security suite, `test_stop_suppresses_two_shipments_cancels_queued_work_and_emits_one_local_only_event`, calls `EvaluationPersistence.record_stop`.
- The #181 CustomerChatService STOP persistence fixtures exercise one shipment per seeded customer scenario. The STOP implementation itself scopes and locks the customer reference and associated shipments, but the exact cross-shipment STOP behavior is not directly asserted through this service.

**Required**
Create two shipments/conversations for one tenant/customer reference; submit STOP through the persistent customer-chat API/service; verify both conversations, pending proposals and queued outbound messages are suppressed, and no later claim/confirmation can proceed. Add a second tenant with the same synthetic customer identity material and verify zero cross-tenant effect.

### MEDIUM — QA-M3-06: STOP-specific duplicate and changed-payload replay semantics are not asserted at PostgreSQL route/service level

**Observed**
- ADR-009 requires same idempotency key + same payload to replay the original response, same key + different payload to return 409, and different request keys for repeated STOPs to converge on one suppression row and one logical TMS OPT_OUT Action.
- #181 has a general customer-message idempotency replay/changed-payload test and a fake-persistence route test that checks STOP's shared namespace. The PostgreSQL integration suite does not contain a specific repeated-STOP test covering same-key replay, changed-payload conflict, distinct-key duplicate STOP, and exact Action/Outbox cardinality.

**Required**
Run the three STOP replay forms through the customer API against PostgreSQL and assert one suppression row, one logical OPT_OUT Action and one dispatch Outbox, with stable response identity for replay and 409 for changed payload. Include concurrent duplicate requests and key-rotation behavior if accepted by the 24-hour idempotency contract.

### MEDIUM — QA-M3-07: STOP-04 claim-first/in-flight customer-channel behavior needs a held-claim case

**Observed**
- #181 does cover both basic orderings for a queued web-chat publisher: STOP-first after candidate discovery but before customer-reference lock prevents publication; publisher-first commits `PUBLISHED`/`AVAILABLE` and later STOP does not recall it.
- The publisher-first test commits publication before STOP; there is no test in the persistent customer-chat E2E that holds a customer-message claim/in-flight send boundary open while STOP commits, then records the actual completion/receipt state. The TMS Action dispatch in-flight tests are a different channel.

**Required**
Use barriers and independent PostgreSQL transactions to make the message publisher claim first, keep the synthetic delivery operation blocked, commit STOP, then release the send. Assert no recall claim, actual claim/outcome/ACK projection and suppression of every later send. This must not introduce an external messaging provider or imply browser publication equals display; `DISPLAYED` remains dependent on authenticated render ACK.

### MEDIUM — QA-M3-08: STOP-09 does not yet prove zero post-STOP outbound response via the persistent API

**Observed**
- The service race test rejects a later inbound message with `CUSTOMER_OPTED_OUT` and confirms no later turn claim.
- The queued outbound test proves pending web-chat Message/Outbox cancellation.
- The combined persistent HTTP STOP → later POST → publisher assertions are not present; no test demonstrates the complete route-level absence of automated acknowledgement, reminder or service message after STOP.

**Required**
After an authenticated HTTP STOP, attempt another customer message and run all one-shot customer turn/publisher entry points against PostgreSQL; assert rejection/no claim and zero post-STOP outbound Message/Outbox/publication/display ACK, including reminders if/when a reminder worker is authorized.

## 4. STOP-01..STOP-10 evidence matrix

| Case | Evidence observed on #181 candidate | QA disposition |
|---|---|---|
| STOP-01 multilingual opt-out | PG-backed CustomerChatService test covers English, Hindi, Hinglish and Tamil variants and persists normalized STOP/suppression/OPT_OUT key versions. No corresponding full persistent HTTP matrix. | **PARTIAL** — useful service proof; route-level integration and full accepted vocabulary still needed. |
| STOP-02 customer-wide shipment A → B | Two-shipment test exists on evaluation persistence; CustomerChatService suite is single-shipment per scenario. | **PARTIAL** — wrong persistence seam for the mandatory customer-chat proof. |
| STOP-03 STOP vs queued outbound claim | PG tests exercise publisher-first and STOP-first serialization with CustomerReference lock and outbox/message state checks. | **PASS at service/DB publisher seam** — add the authenticated HTTP wrapper to complete route acceptance. |
| STOP-04 STOP after send claim/in flight | Publish-first is not recalled; STOP-first prevents claim. No held claim/in-flight customer channel test. | **PARTIAL** — TMS Action in-flight tests do not substitute for customer web-chat send behavior. |
| STOP-05 durable TMS opt-out Action | Customer STOP creates OPT_OUT Action/Outbox; shared dispatcher/executor support exists. No full customer STOP → OPT_OUT fake-dispatch E2E. | **PARTIAL / NOT ACCEPTED**. |
| STOP-06 duplicate/repeated STOP | Shared customer-message namespace; stable tenant/customer OPT_OUT key; generic message idempotency test. No STOP-specific PG replay/change-payload/cardinality matrix. | **PARTIAL**. |
| STOP-07 queued reminder/outbound cancellation | PG service test suppresses queued web-chat Message, cancels Outbox and pending proposal. Reminder scheduler is not an accepted active capability. | **PASS for queued web-chat; reminder lane NOT RUN / out of scope**. |
| STOP-08 human takeover + STOP | PG service/operator test starts HUMAN_ACTIVE, commits STOP and rejects later takeover. No persistent customer HTTP test. | **PASS at service/DB ownership seam; route wrapper outstanding**. |
| STOP-09 post-STOP customer write | Later inbound service message is rejected; no turn claim; pending outbound cancellation exists. No combined post-STOP HTTP/publisher zero-response test. | **PARTIAL**. |
| STOP-10 cross-tenant/customer identity collision | PG customer-table/session/grant/suppression isolation and tenant-scoped STOP HMAC tests exist. No full same-identity adversarial HTTP STOP fixture. | **PARTIAL**. |

## 5. Useful passing evidence — retain it

These tests are valuable and should remain as positive regressions:
- `test_stop_and_send_race_is_customer_reference_serialized`.
- `test_published_customer_message_is_not_recalled_by_later_stop`.
- `test_stop_first_serializes_against_customer_web_chat_publisher_claim`.
- `test_customer_stop_cancels_unclaimed_reattempt_before_dispatch`.
- `test_customer_stop_does_not_recall_previously_permitted_reattempt`.
- `test_stop_and_proposal_confirmation_race_is_customer_reference_serialized`.
- `test_stop_cancels_pending_proposal_and_queued_message_and_rejects_post_stop_takeover`.
- `test_multilingual_stop_persists_suppression_and_v2_action_key_versions`.
- `test_real_customer_chat_to_fake_dispatcher_vertical_slice` (positive REATTEMPT path with fake HUMAN_REVIEW outcome).
- #183 `test_http_to_postgres_confirmation_is_read_only_simulation` (evaluation-route safety test only; keep separate from the persistent customer-chat path).

## 6. Reproduction commands for the next exact-head run

Run from repository root with a PostgreSQL 16 test database configured; set `RELAYX_REQUIRE_POSTGRES_TESTS=1` so DB unavailability fails the run rather than skips it.

```bash
# Current customer-chat persistence/STOP cases
RELAYX_REQUIRE_POSTGRES_TESTS=1 python -m pytest -c backend/pyproject.toml \
  backend/tests/integration/test_customer_chat_persistence.py

# The existing persistent customer-chat HTTP → worker → fake-dispatcher path
RELAYX_REQUIRE_POSTGRES_TESTS=1 python -m pytest -c backend/pyproject.toml \
  backend/tests/integration/test_customer_chat_dispatch_e2e.py::test_real_customer_chat_to_fake_dispatcher_vertical_slice

# Route contract only (not PostgreSQL proof)
python -m pytest -c backend/pyproject.toml \
  backend/tests/unit/test_customer_web_chat_routes.py::test_stop_uses_same_message_idempotency_namespace_and_has_no_outbound_reply

# MIP STOP and HTTP simulation test file (evaluation scope; not customer-chat STOP E2E)
RELAYX_REQUIRE_POSTGRES_TESTS=1 python -m pytest -c backend/pyproject.toml \
  backend/tests/integration/test_m3_evaluation_customer_security.py
```

These are reproduction commands, not commands executed by this QA review. The current #181 exact-head workflow did not pass the formatting gate and therefore did not execute the PG16 suite.

## 7. Required handoff

**FORGE**
1. Add the persistent customer-chat HTTP STOP matrix and the customer STOP → OPT_OUT dispatcher fake-executor journey.
2. Add a separate positive synthetic internal readback result to the customer REATTEMPT E2E; preserve the existing HUMAN_REVIEW negative-control case.
3. Add deterministic held-claim STOP/send barrier coverage and post-STOP zero-outbound assertions.

**SENTINEL**
1. Add/extend PG16-backed multi-shipment customer STOP, STOP-specific replay/change-payload/concurrency, and same-identity cross-tenant adversarial fixtures.
2. Preserve CustomerReference-first lock order, transaction boundaries, RLS and append-only PII-minimal event checks.
3. Resolve the current Ruff formatting failure and run exact-head PG16 with zero required DB skips after syncing with current main.

**ORCHER**
1. Keep M3 **HOLD** pending all required exact-head checks and independent review; do not combine historical green CI across different SHAs.
2. Keep PR #183 Draft while its overlapping evaluation test assertions are coordinated into the canonical #181 path; it is not the STOP/API/dispatch acceptance increment.
3. Do not treat an OPT_OUT Action row, a read-only `SIMULATED_ONLY` receipt, or a fake executor entry as provider acceptance, shipment recovery, delivery, or rescue.

## 8. References

- [MIP — mandatory STOP-01..STOP-10 and M3 exit criteria](https://github.com/Praneeth0910/RelayX/blob/2172b8b564865d9591697c6b36cdb80ccc36a773/docs/execution/master-implementation-plan.md#L524-L548)
- [ADR-009 — STOP scope, idempotency, lock order and acceptance](https://github.com/Praneeth0910/RelayX/blob/2172b8b564865d9591697c6b36cdb80ccc36a773/docs/execution/adr-009-phase5-customer-chat-suppression-and-idempotency.md)
- [SENTINEL M3 DB/RLS/STOP evidence map](https://github.com/Praneeth0910/RelayX/blob/2172b8b564865d9591697c6b36cdb80ccc36a773/docs/execution/sentinel-m3-db-rls-stop-evidence.md#L70-L112)
- [Persistent customer-chat router](https://github.com/Praneeth0910/RelayX/blob/2172b8b564865d9591697c6b36cdb80ccc36a773/backend/app/api/routes/customer_web_chat.py)
- [PR #181 customer-chat persistence tests at reviewed SHA](https://github.com/Praneeth0910/RelayX/blob/72a41866122139eceb113ae543f8e8fb8cc4d7f3/backend/tests/integration/test_customer_chat_persistence.py)
- [PR #181 customer-chat dispatcher E2E at reviewed SHA](https://github.com/Praneeth0910/RelayX/blob/72a41866122139eceb113ae543f8e8fb8cc4d7f3/backend/tests/integration/test_customer_chat_dispatch_e2e.py)
- [PR #183 evaluation-route test at reviewed SHA](https://github.com/Praneeth0910/RelayX/blob/9c371255992582eed3d0a7cbc37037552cbcfa3f/backend/tests/integration/test_m3_evaluation_customer_security.py)

**Final QA-REDTEAM disposition: M3 BLOCKED / NOT ACCEPTED.** This is an independent evidence verdict only; ORCHER retains milestone gate authority and the owner retains merge/release authority.


## 9. Post-publication live delta (2026-12-27, checked after PR #187 was opened)

This section supplements rather than rewrites the source snapshot above.

- Current `main` remains `2172b8b564865d9591697c6b36cdb80ccc36a773` (PR #182 merge).
- SENTINEL subsequently advanced PR #181 to `9211fe8d2a5217a790adbaf6600168d05d2edae5`. The PR's declared base is still `7f17e58d2a0c84cfff80a989e880317315e1c467`; compare against current main reports **46 ahead / 73 behind**. The new diff includes further migration-test work for positive SUPERSEDED terminalization and a PostgreSQL assertion of `has_table_privilege('relayx_app', 'public.messages', 'DELETE')`. This is still not a controlled retention/erasure implementation by itself.
- Exact #181 head `9211fe8d...` aggregate run [#52073916423](https://github.com/Praneeth0910/RelayX/actions/runs/52073916423) **FAILED**. P1 job #161014845771 and P2 job #161014845797 both fail at Ruff format before tests, now at `backend/tests/integration/test_migrations.py:259:18` (the one-line `has_table_privilege(...)` query). The required-pr-gate job failed closed. P0 run #52073916415 passed; frontend run #52073916472 was pending at the last inspection. The failure is formatting, not evidence of a PostgreSQL privilege test failing; P1/P2 test bodies did not run.
- ORCHER's latest repair sequence also identified the earlier `a75073a...` run's positive PENDING→SUPERSEDED assertion and format fix, then instructed synchronization to current main. No current-main sync is yet evidenced by the compare result above.
- This moving-head delta does not change the substantive STOP/API/dispatch findings in Sections 3–4. Those findings are based on the reviewed #181 source snapshot `72a41866...`; re-check the changed paths on the next synchronized candidate before final sign-off.



### 9.1 Focused dispatcher suppression-boundary check

I separately traced the current #181 dispatcher claim code to challenge whether the permanent suppression inserted by STOP would block the OPT_OUT Action itself.

**No defect found in this specific branch:** `enqueue_action_intent` explicitly treats `ActionType.OPT_OUT` as bypassing the ordinary human-ownership and brand enqueue gates, while the claim-time customer-suppression guard is restricted to `REATTEMPT` and `ADDRESS_CORRECTION`. Therefore the suppression guard does not itself cancel an OPT_OUT Action. See [dispatcher enqueue exception](https://github.com/Praneeth0910/RelayX/blob/9211fe8d2a5217a790adbaf6600168d05d2edae5/backend/app/services/actions/dispatcher.py#L279-L286) and [claim-time suppression condition](https://github.com/Praneeth0910/RelayX/blob/9211fe8d2a5217a790adbaf6600168d05d2edae5/backend/app/services/actions/dispatcher.py#L664-L680).

This source-level positive finding does not close QA-M3-02: a customer STOP → OPT_OUT Action → dispatcher → fake executor → internal timeline regression is still absent. The action remains subject to global/tenant/dry-run and applicable live-write controls; this audit did not enable or invoke them.


## 10. Additional HIGH finding — fake executor can self-assert provider provenance (QA-M3-09)

**Reviewed source baseline:** current main `2172b8b564865d9591697c6b36cdb80ccc36a773`; current SENTINEL candidate PR #181 head `171b075e5da8e943206622636263d8e6eb8ffe95`.

### Observed source behavior

1. `ActionExecutionResult` contains a caller-populated `provider_acknowledged: bool`; it carries no typed adapter receipt, executor identity or verifiable provenance capability. See [result contract on main](https://github.com/Praneeth0910/RelayX/blob/2172b8b564865d9591697c6b36cdb80ccc36a773/backend/app/services/actions/dispatcher.py#L155-L166).

2. `record_action_outcome()` accepts `ACCEPTED` when that boolean is true and a 64-byte response hash is present. It forwards the same boolean into `ActionTransitionEvidence(positive_provider_evidence=...)`; for an accepted REATTEMPT it writes `source="TMS"` and `event_type="REATTEMPT_ACCEPTED"`. It does not verify that the result was created by the guarded `TmsActionExecutor` or backed by a TMS-client acknowledgement. See [acceptance checks and timeline projection](https://github.com/Praneeth0910/RelayX/blob/2172b8b564865d9591697c6b36cdb80ccc36a773/backend/app/services/actions/dispatcher.py#L1080-L1260).

3. The dispatcher accepts an injected `ActionExecutor` callable. The current mainline integration test `test_real_customer_chat_to_fake_dispatcher_vertical_slice` supplies an in-process fake executor returning `ActionStatus.ACCEPTED`, `provider_acknowledged=True`, a hash of `synthetic-positive-ack`, and a synthetic `REATTEMPT_SCHEDULED` status. It then asserts a TMS-sourced `REATTEMPT_ACCEPTED` event. This is a test-only fixture; it is not proof of a real external write. See [mainline test fixture](https://github.com/Praneeth0910/RelayX/blob/2172b8b564865d9591697c6b36cdb80ccc36a773/backend/tests/integration/test_customer_chat_dispatch_e2e.py#L580-L675).

4. The guarded `TmsActionExecutor` also returns `ACCEPTED` + `provider_acknowledged=True` after its writer returns a typed acknowledgement. However, the shared dispatcher result contract does not distinguish that return from the identical values a fake or other injected executor can construct. See [TMS adapter result construction](https://github.com/Praneeth0910/RelayX/blob/2172b8b564865d9591697c6b36cdb80ccc36a773/backend/app/services/actions/executor.py#L255-L285).

5. The SENTINEL PR #181 candidate changes the fake customer-chat E2E to return `HUMAN_REVIEW`, `provider_acknowledged=False`, and `evidence_source=TEST_FAKE_EXECUTOR`, with a RELAYX `REATTEMPT_HUMAN_REVIEW` outcome. This correctly fixes that acceptance fixture and prevents that one test from asserting provider-shaped success. The generic `ActionExecutionResult` / `record_action_outcome()` contract described above remains unchanged in this candidate.

6. The current convenience entrypoint `dispatch_one_action_outbox_item()` hard-codes `global_writes_enabled=False` and `dry_run=True`, and no enabled production dispatcher wiring was evidenced in this review. See [one-shot entrypoint](https://github.com/Praneeth0910/RelayX/blob/2172b8b564865d9591697c6b36cdb80ccc36a773/backend/app/workers/entrypoints.py#L105-L132). This is therefore an **internal pre-activation trust-boundary defect**, not a claim of an externally reachable live-write exploit in the current disabled runtime.

### Required implementation and regression evidence

**FORGE / dispatcher owner:**
- Replace the caller-controlled boolean as the authoritative source discriminator with a typed provider-acknowledgement attestation or an equivalently strong trusted executor capability that only the guarded TMS adapter can produce and the dispatcher can validate.
- Keep fake-executor output explicitly synthetic and non-authoritative. A fake executor must not be able to create `ACCEPTED`, provider-acknowledged state, `source=TMS`, `REATTEMPT_ACCEPTED`, provider-authored rejection or a carrier receipt merely by constructing `ActionExecutionResult`.
- Derive timeline source/event from validated attestation, never from a caller-supplied evidence string or boolean.
- Preserve commit-before-executor, lease/fencing, idempotency, control snapshot and sole-dispatcher invariants.

**Required PostgreSQL 16 adversarial tests:**
1. Fake executor returns `ACCEPTED` + `provider_acknowledged=True` + a 64-byte synthetic hash: reject or convert to explicitly synthetic/HUMAN_REVIEW; no TMS source/event and no provider acceptance projection.
2. Fake executor includes `evidence_source="TMS"` or a fabricated provider-status field: caller-supplied labels must not grant provenance.
3. A test-only fake executor returns HUMAN_REVIEW/UNKNOWN_OUTCOME: preserve RELAYX source and non-authoritative semantics.
4. A guarded TMS-adapter-shaped acknowledgement succeeds only after the adapter's typed evidence is validated; verify exact response hash/action/payload binding and append-only timeline.
5. Confirm the disabled one-shot runtime remains unable to dispatch live writes while the provenance tests execute with local fakes.

**Severity:** HIGH for release/activation acceptance; no live external exploit is claimed while the only provided worker entrypoint remains globally disabled and dry-run. This finding is separate from QA-M3-01..08 and remains open until the result boundary itself is hardened and tested.

## 11. QA-owned report cleanup and exact-head check status

This audit branch contains documentation only. Markdown trailing whitespace was stripped in commit `03d31b85f5b8c86ef6c6e3422a864537fb1d56d3`; no implementation or test source was changed.

Exact PR #187 runs for that cleaned SHA:
- [P0 #52075471889](https://github.com/Praneeth0910/RelayX/actions/runs/52075471889): PASS (Windows + Ubuntu offline proxy checks).
- [P1 #52075471727](https://github.com/Praneeth0910/RelayX/actions/runs/52075471727): IN PROGRESS at last poll.
- [P2 #52075471818](https://github.com/Praneeth0910/RelayX/actions/runs/52075471818): IN PROGRESS at last poll.
- [Aggregate #52075471736](https://github.com/Praneeth0910/RelayX/actions/runs/52075471736): IN PROGRESS; frontend and deployment/platform suites are correctly skipped for the docs-only diff.

The final report verdict remains M3 **BLOCKED / NOT ACCEPTED**. A documentation PR and green docs-only workflow do not supply the missing product-path evidence.


## 12. Additional HIGH acceptance blocker — current-main PostgreSQL suite still contains stale evaluation fake-dispatch test (QA-M3-10)

**Exact baseline:** main `2172b8b564865d9591697c6b36cdb80ccc36a773`.

### Source reproduction

- Current main's `backend/tests/integration/test_m3_evaluation_customer_security.py::test_http_to_postgres_confirmed_reattempt_uses_only_test_fake_executor` starts at line 1479. It defines a fake executor returning `ActionStatus.ACCEPTED` / `provider_acknowledged=True`, injects it at `evaluation_executor_factory=lambda: fake_executor` (line 1592), then expects the confirmation route to return HTTP 200 and the fake Action to be completed (line 1639).
- Current main's `DurableEvaluationActionDispatcher.simulate_pending_confirmation()` explicitly raises `ActionIntentError("read-only simulation cannot use the test fake executor")` when that executor is injected: [evaluation dispatcher](https://github.com/Praneeth0910/RelayX/blob/2172b8b564865d9591697c6b36cdb80ccc36a773/backend/app/services/actions/evaluation_dispatcher.py#L217-L226).
- The evaluation HTTP route deliberately maps that exception to HTTP 503 rather than bypassing the simulation guard: [evaluation route](https://github.com/Praneeth0910/RelayX/blob/2172b8b564865d9591697c6b36cdb80ccc36a773/backend/app/api/routes/evaluation.py#L1273-L1283).

**Expected consequence:** the checked-in integration test expects HTTP 200, but the current production-safe simulation implementation returns HTTP 503 because the test constructs a forbidden fake-executor configuration. This is a failing test contract, not evidence that READ ONLY or the fake-executor guard should be weakened.

### Exact CI evidence from this QA branch

On QA report branch commit `03d31b85f5b8c86ef6c6e3422a864537fb1d56d3` (based on current main):
- [P1 PostgreSQL 16 #52075471727](https://github.com/Praneeth0910/RelayX/actions/runs/52075471727): **808 passed, 4 failed, 3 warnings** on PostgreSQL 16.16. The only four failures are the same parameterized HTTP confirmation test for English, Hinglish, Hindi and Tamil. Each receives HTTP 503 and fails the stale HTTP 200 expectation at `test_m3_evaluation_customer_security.py:1639).
- [P2 #52075471818](https://github.com/Praneeth0910/RelayX/actions/runs/52075471818): SUCCESS, **610 passed, 10 PostgreSQL-only skips** (plus the evaluation/pilot pack checks).
- [P0 #52075471889](https://github.com/Praneeth0910/RelayX/actions/runs/52075471889): SUCCESS (Ubuntu + Windows).
- [Aggregate #52075471736](https://github.com/Praneeth0910/RelayX/actions/runs/52075471736): FAIL closed due to P1.

The report-only follow-up commit `fb035238d5667c03cf884c559f013da62eac5dfa` has fresh P0/P1/P2/aggregate runs; P0 #52075648061 passed, while P1 #52075648074 and P2 #52075648054 were still running and aggregate #52075648072 was queued at the last poll. No conclusion is transferred from `03d31b85` to `fb035238`.

### Safe correction is already represented on SENTINEL's candidate

SENTINEL PR #181 head `171b075e5da8e943206622636263d8e6eb8ffe95` replaces the incompatible test with `test_http_to_postgres_confirmed_reattempt_uses_read_only_simulation` (around line 1482 in that branch):
- It does not inject `evaluation_executor_factory`.
- It leaves the proposal PENDING and the customer session's `action_completed=False`.
- It asserts the read-only simulation is completed and no Action, dispatch Outbox, Attempt or Permit is created.
- Its exact-head PG16 run #52074437183 reported 822 passed, 0 failed.

This is the correct direction. Do not fix main by weakening `simulate_pending_confirmation()`, enabling the fake executor, calling the action dispatcher, or treating a simulated confirmation as successful carrier work. Keep the positive fake-executor journey on the separate persistent customer-chat E2E path.

**Required owner handoff:** FORGE should port the read-only HTTP-test correction to the canonical main candidate (coordinating with SENTINEL to avoid overlapping edits), add the stronger SQL READ ONLY / closed SIMULATED_ONLY receipt / provider_request_sent=false / no-fake-executor / localized-safe-response assertions, and rerun exact-head PG16 + aggregate checks. QA-REDTEAM reviewed and reproduced the stale contract; implementation remains outside QA path ownership.


## 13. Latest QA PR exact-head rerun confirms QA-M3-10 (2026-12-27)

The report-only QA PR head is now `91db0156a89b42ca77f4f6043a28546f2fe42ea4`, based on current main `2172b8b564865d9591697c6b36cdb80ccc36a773`. Its exact-head workflows provide a fresh confirmation of the mainline evaluation-test incompatibility:

- [P0 #52075802276](https://github.com/Praneeth0910/RelayX/actions/runs/52075802276): **PASS**, Ubuntu + Windows offline proxy checks.
- [Phase 1 / PostgreSQL 16 #52075802283](https://github.com/Praneeth0910/RelayX/actions/runs/52075802283): **FAIL**; PostgreSQL 16.16 backend suite reports **808 passed, 4 failed, 3 warnings**. The Windows supervisor sub-job passed.
- [Phase 2 #52075802308](https://github.com/Praneeth0910/RelayX/actions/runs/52075802308): **PASS**.
- [Aggregate #52075802284](https://github.com/Praneeth0910/RelayX/actions/runs/52075802284): P0 Ubuntu is green; aggregate P1/P2/Windows jobs were still running at last poll. The dedicated P1 failure above is already sufficient to keep the aggregate fail-closed; no aggregate final conclusion is claimed until its own job settles.

The four PG16 failures are exactly:
`test_http_to_postgres_confirmed_reattempt_uses_only_test_fake_executor[Yes correct]`,
`...[haan sahi hai]`,
`...[हाँ सही है]`, and
`...[ஆம் சரி]`.
All fail at `backend/tests/integration/test_m3_evaluation_customer_security.py:1639` because the route returns HTTP 503 `The evaluation simulation could not be completed safely.` rather than the stale expected 200. The read-only simulation deliberately rejects the test's injected fake executor. This is not a failed RLS/migration assertion and not an application-code regression in the read-only route; it is the checked-in integration test contradicting that route contract.

**Owner handoff unchanged:** FORGE must correct the canonical evaluation test to assert the four-language read-only `SIMULATED_ONLY` behavior, without installing a fake executor or calling dispatch. Preserve the separate persistent customer-chat fake-executor E2E for dispatcher mechanics. Then rerun P1 PostgreSQL 16 and required aggregate on the corrected exact SHA. QA-REDTEAM has reproduced and recorded the defect; it has not edited implementation/test paths.


## 14. Independent ADDR-01 adversarial preflight on FORGE branch (QA-REDTEAM / M7 PII boundary)

**Reviewed source head:** `forge/addr01-preinterpreter-20261227` at `162e9d5156824ea7817f8f422818cc8d8459ac1e`, based on current main `2172b8b564865d9591697c6b36cdb80ccc36a773`, 23 commits ahead / 0 behind. No implementation PR was open at the time of this review. This is a bounded security preflight, **not M5/privacy approval** and not a substitute for PRIVACY-REVIEW's data-lifecycle decision.

### Positive controls verified in source

- `_new_inbound_message()` calls `contains_address_content()` before general redaction. A positive result or detector exception stores only `[ADDRESS_CONTENT_WITHHELD]`, `intent=ADDRESS_BLOCKED`, `pii_scrubbed=True`, and `body_ciphertext=None`.
- The persistence claim path re-screens the persisted body, cancels unsupported non-null message intent values, and carries a server-derived `CustomerMessageSafetyClassification` in `CustomerTurnWorkClaim`.
- The worker validates that ADDRESS_BLOCKED claims carry the fixed placeholder and returns a fixed human-handoff result before invoking `process_customer_turn()` or its injected interpreter.
- `complete_customer_turn()` revalidates the classification, stored intent, fixed placeholder and absence of ciphertext against the committed claim.

These controls are materially better than regex-only prompt scrubbing and should be retained.

### HIGH — QA-ADDR-01: address detector still has ordinary Latin/English false negatives

I independently replayed the current `address_safety.py` pattern set from blob `9afeb8f31eff0f753879f93782f8150bdac82a66` against synthetic text. The following address-shaped inputs return `False` from the detector and therefore do not reach the fixed-placeholder/bypass path:

- `12 Krishna, Arakkonam`
- `Near temple, Arakkonam`
- `Opposite the government school, Arakkonam`
- `Block B, Green Heights, Chennai`
- `2nd floor, Green Enclave, Arakkonam`
- `12, Lake View, Arakkonam`

The detector presently relies on a finite set of lexical markers, explicit address-number constructions, or an unsupported script. Plain landmark/apartment/locality descriptions that contain no configured marker remain `CLEAR`. This means they continue through ordinary redaction and can potentially reach the worker/interpreter as free text.

**Correction to the prior privacy note:** `Flat 12, Krishna Enclave, Arakkonam` does match the current `flat + number` pattern and returns `True`; it should not be listed as a false negative for this exact source blob. The six examples above are reproducible false negatives. The Telugu-script and Romanized Telugu canaries from #8114869400 return `True` under the current marker set.

**Required:** add reviewer-authored property/landmark/locality/address-shape negative cases (not only labelled “address” phrases), plus boundary controls for non-address delivery text. Uncertainty must fail closed. If broad address parsing cannot be established locally, an approved safe escalation rule is preferable to sending uncertain free text to an interpreter.

### HIGH — QA-ADDR-02: raw-text request hash is still persisted as an unkeyed content fingerprint

The current branch still uses the unchanged `CustomerChatService._request_hash()` (blob `0f68a4f66cf5893b8242de6f5b4312f57a034240`): it serializes `conversation_id`, `language_hint` and the original `text`, then returns an unkeyed `hashlib.sha256(canonical).digest()`.

The request hash is computed in the service before the persistence adapter performs address screening. `_add_message_idempotency()` (current branch blob `727a11579bdda5fd7e21971ea64444b14ba00ed0`) unconditionally persists `command.request_hash` to `CustomerMessageIdempotency.request_hash`. Therefore a message whose visible Message body becomes the fixed placeholder still leaves a deterministic, offline-guessable digest of the raw address-bearing request in the idempotency row.

This digest is not the raw address and cannot be inverted in general; however, anyone who can read the row and knows the conversation ID can hash candidate texts offline and test for a match. It is sensitive residual content, not anonymization or cryptographic erasure.

**Required:** make request conflict comparison use an approved purpose-separated, keyed/versioned request fingerprint (with documented rotation and replay retention), or another reviewed idempotency design that does not durably expose an offline-guessable raw-text digest. Add a PG16 regression proving raw canaries are absent from every stored field, including idempotency fingerprints under the approved model. Do not restore broad application-role DELETE as a workaround.

### HIGH — QA-ADDR-03: current candidate has no PostgreSQL/API/worker acceptance test

The branch diff adds `backend/tests/unit/test_address_safety.py` and modifies unit state-machine/worker tests, but it contains no new `backend/tests/integration/**` case traversing the actual authenticated persistent customer API, committed PostgreSQL claim, worker and completion transaction.

The required M5/M7 proof remains:
1. Authenticated `POST /api/v1/customer/conversation/messages` using synthetic grant/session/CSRF/origin and PostgreSQL 16.
2. Verify the committed Message is fixed placeholder/classification only and no raw canary or raw-text request fingerprint is stored.
3. Claim the accepted Outbox row with the committed lease/fencing token; confirm the classification in the claim DTO is server-derived and matches the persisted Message.
4. Run the real `CustomerTurnWorker` with fail-fast interpreter and `complete_json` spies; both call counts must remain zero for every blocked canary.
5. Verify the completion is a static handoff and contains no extraction, proposal, Action, TMS dispatch Outbox, Attempt, Permit, provider event, TMS timeline or actionable delivery event.
6. Search every relevant persisted row and captured log/error/trace/evaluation output for each synthetic canary; assert no cross-tenant access and same-key replay creates no duplicate work.
7. Include English and Hinglish/Roman Hindi, Hindi script, Tamil, Telugu script, Romanized Telugu and code-switched/unlabelled landmark/apartment forms, with positive and negative controls.

### Exact-head workflow state at review

For branch head `162e9d5156824ea7817f8f422818cc8d8459ac1e`:
- [P0 #52076133903](https://github.com/Praneeth0910/RelayX/actions/runs/52076133903): PASS.
- [P2 #52076133922](https://github.com/Praneeth0910/RelayX/actions/runs/52076133922): FAIL before tests on Ruff lint import ordering, four fixable `I001` violations in `backend/tests/unit/test_address_safety.py` and `backend/tests/unit/test_process_customer_turns.py`.
- [P1 #52076133908](https://github.com/Praneeth0910/RelayX/actions/runs/52076133908): IN PROGRESS at last poll.
- [Aggregate #52076133909](https://github.com/Praneeth0910/RelayX/actions/runs/52076133909): FAIL closed.
- Frontend #52076133906: IN PROGRESS at last poll.

The P2 result is a lint gate failure before the tests, not a test failure. The branch has no PR at this review. No exact-head PG16/API/worker acceptance pass is claimed.

**Handoff:** FORGE owns detector/request-fingerprint/runtime corrections; SENTINEL owns PostgreSQL/API/worker integration tests and database/retention controls; PRIVACY-REVIEW retains M5 data-flow and lifecycle signoff. QA-REDTEAM independently reproduced the detector boundary and residual fingerprint concern. ADDR-01 remains **PARTIALLY IMPLEMENTED / NOT ACCEPTED**; M5 remains **HIGH PRIVACY HOLD**.


## 15. M3 readback cross-check — PR #189 AWB binding is necessary, not causal proof

I independently inspected ATLAS Draft PR [#189](https://github.com/Praneeth0910/RelayX/pull/189), branch `atlas/tms-readback-awb-binding-20261227`, exact head `43c53d683f4e4f80aa8d11b3e46cdf0e34bfa766`, base current main `2172b8b564865d9591697c6b36cdb80ccc36a773`.

**Positive result:** `TmsClient.get_shipment(awb)` normalizes the requested AWB once, URL-encodes that exact identifier, validates the returned `TmsShipmentSnapshot`, and raises a sanitized `TmsProtocolError` if `snapshot.awb != requested_awb`. The offline MockTransport regression `test_shipment_response_awb_must_match_requested_awb` rejects a response for another synthetic AWB. This closes a concrete request/response identity mismatch in the GET adapter.

**Remaining M3 evidence gap:** the current `TmsShipmentSnapshot` schema contains only AWB, brand, status, next_attempt, opted_out, payment_mode and cod_amount. It exposes no documented provider event/request ID, per-shipment revision, source timestamp/freshness watermark, ETag or Last-Modified, nor a field that can bind the returned snapshot to Action, Attempt, Permit or the dispatch fencing token. The adapter's AWB match proves which shipment the GET describes; it does **not** prove that a particular Action caused the observed state, that the state is fresh, or that the response is authoritative for a specific attempt.

**QA interpretation:** PR #189 is a useful fail-closed prerequisite and should be retained, but it cannot close the trusted synthetic readback requirement in QA-M3-03 by itself. Keep `UNKNOWN_OUTCOME` / `HUMAN_REVIEW` until the provider supplies an account-specific causal correlation/freshness contract or the accepted M3 scope is explicitly limited to a clearly synthetic, internal-only readback that cannot be represented as carrier success. Do not invent correlation IDs, infer success from status equality, or label a synthetic result TMS-sourced.

**Exact candidate validation at the last supplied PR #189 checkpoint:** P0 #52075511655 PASS; Phase 2 #52075511656 PASS (aggregate P2 611 passed / 10 skipped; evaluation/pilot 24 passed); P1 #52075511676 failed with the same four inherited multilingual evaluation-test HTTP 503 vs stale 200 failures; Frontend #52075511718 and aggregate #52075511764 also failed. The new AWB mismatch contract test itself passed in P2 job #161019865646. No external TMS/provider request was made by this review.


## 16. Fresh M3 candidate reassessment — SENTINEL PR #181 (2026-12-27)

**Current candidate checked:** PR [#181](https://github.com/Praneeth0910/RelayX/pull/181), branch `fix/m3-postgres-safety-gates-20261227`, head `171b075e5da8e943206622636263d8e6eb8ffe95`, Draft/open. Compare against current main `2172b8b564865d9591697c6b36cdb80ccc36a773`: 49 commits ahead / 0 behind.

I refreshed the three integration files at this exact branch head:

1. `backend/tests/integration/test_customer_chat_persistence.py` (blob `d245de875da365c7161a438caa5e03decbfe2cce`) contains substantial PostgreSQL-backed STOP/service coverage: CustomerReference serialization, publisher-first and STOP-first queued-send cases, cancellation before unclaimed REATTEMPT dispatch, preservation of already permitted work, STOP/confirmation locking, tenant isolation, generic message idempotency, human-takeover rejection and multilingual STOP persistence.
2. `backend/tests/integration/test_customer_chat_dispatch_e2e.py` (blob `833830d914264d7fc17b3f2e1b29aa4615a0f398`) still has exactly one TestClient integration test: `test_real_customer_chat_to_fake_dispatcher_vertical_slice`. It exercises grant exchange/session/CSRF → inbound REATTEMPT → worker → publish/render-ack → explicit confirmation → Action/Outbox → fake executor. It does **not** submit STOP. The fake executor deliberately returns `HUMAN_REVIEW` / `provider_acknowledged=False` and the timeline source is RELAYX; preserve this as a strong negative/no-false-success regression.
3. `backend/tests/integration/test_m3_evaluation_customer_security.py` (blob `00b559da0af121b9dd2380e831018128ec3d1d89`) now uses `test_http_to_postgres_confirmed_reattempt_uses_read_only_simulation`, not the stale fake-dispatch contract. It leaves the proposal PENDING, creates no Action/Outbox/Attempt/Permit, and asserts session simulation-completed/action-not-completed. But it does not capture an actual `SET TRANSACTION READ ONLY`, a closed `SIMULATED_ONLY` receipt, `provider_request_sent=False`, an explicit fake-executor-disabled/not-called property, or language-specific safe response assertions.

**No change to the M3 verdict:** the required authenticated persistent customer-chat STOP API matrix, customer STOP → OPT_OUT fake-dispatch journey, held in-flight customer-channel send case, and trusted synthetic readback/timeline trace are still missing at this candidate. STOP-02's two-shipment test remains on the evaluation-persistence seam, not CustomerChatService. STOP-05 still lacks a customer-STOP-created OPT_OUT Action being processed by the accepted dispatcher. Therefore PR #181's substantial backend/PG progress does not close the red-team blockers.

**Exact #181 validation snapshot:** the latest full dedicated receipts provided by SENTINEL are P0 #52074437194 PASS, P1 PG16 #52074437183 PASS (822 passed, 0 failed), P2 #52074437148 PASS (610 passed, 10 PostgreSQL-only skips; separate evaluation/pilot 24 passed). Frontend #52074437053 failed (60 passed / 6 failed stale title assertions), and aggregate #52074437104 failed closed because of the frontend leg. PIXEL's newer PR #188 may address title/viewport issues, but #181 must be revalidated on a fresh synchronized candidate after the owner accepts that change. No exact-head frontend/aggregate green is claimed for #181.

## 17. Current-main sync, M3 baseline correction, and ADDR-01 second-pass replay (2026-12-27)

This section supersedes older candidate status snapshots where later exact-head evidence is now available. Earlier results remain historical for their recorded SHAs only.

### 17.1 QA report branch synchronized to current main

- Current main after owner-merged PR #188: `70c641646e3a30c241206a8f4304ea8a56167062`.
- QA report branch before sync: `19252ab180c3e041061deba96500c3ad6014e996`.
- I synchronized the QA branch with a non-force two-parent merge commit `5f3fdc11e409d2c04a62d6735b86d151b4ed04ce` (parents: previous QA report head and current main). The resulting tree preserves main's accepted PR #188 work and the QA-owned report file; no application paths were changed by this sync.
- The PR remains documentation-only and Draft. All prior CI receipts are SHA-specific and do not transfer to the synchronized report head or later report edits.

### 17.2 QA-M3-10 — inherited read-only evaluation test failure now has a green correction candidate

The previous exact-head QA run on report commit `19252ab180c3e041061deba96500c3ad6014e996` confirmed the inherited mainline mismatch:
- Phase 0 #52076542320: PASS.
- Phase 2 #52076542262: PASS.
- Phase 1 PostgreSQL 16 #52076542235: FAIL, 808 passed / 4 failed / 3 warnings. The four failures were English, Hinglish, Hindi, and Tamil variants of `test_http_to_postgres_confirmed_reattempt_uses_only_test_fake_executor`; the test expected HTTP 200 after injecting a fake executor, while the deliberately read-only evaluation route safely returned HTTP 503.
- Aggregate #52076542241: FAIL only because P1 was red. P0 Windows supervisor and P2 were green; frontend/platform suites were path-skipped for this documentation-only diff.

FORGE opened fresh-main PR #191 with a one-path test-contract correction:
- Exact head: `767c940f13de09ee96d455bff49a2d7e89b92900`.
- It removes the forbidden fake-executor injection from the evaluation route test and asserts the actual read-only contract: PostgreSQL `SET TRANSACTION READ ONLY`, closed `SIMULATED_ONLY` receipt, `provider_request_sent=False`, no Action/dispatch Outbox/Attempt/Permit, PENDING proposal, and no TMS-success timeline claim.
- Exact-head Phase 1 #52077212949: SUCCESS, 812 passed / 0 failed / 0 skipped / 3 warnings; Windows supervisor also passed.
- Phase 2 #52077212899: SUCCESS, 610 passed / 10 skipped; evaluation/pilot pack 24 passed.
- Phase 0 #52077213024: SUCCESS.
- Frontend #52077212931: SUCCESS.
- Aggregate #52077212898: SUCCESS; required-pr-gate job #161025868981 passed.

**Disposition:** QA-M3-10's known test-contract defect has a passing correction candidate. PR #191 does not change runtime behavior and is not M3 acceptance. At the time of this review it remained Draft and had not been merged into main. Until the correction is part of the canonical mainline, the old test remains on main and PR #187's prior failing P1 receipt remains valid for its exact old baseline only. Do not weaken READ ONLY or re-enable evaluation fake dispatch.

### 17.3 ADDR-01 positive changes independently observed on PR #190

I reviewed PR #190 at exact head `e048ae796eaf3dea28435900e7a0eec530204a5f`, detector blob `f344ae6001aa96b32a911365bd009ef7c3decb00`, and unit-test blob `004ede8d273c819b966fc3cba60333bf44316a8b`.

The following changes are present in source and should be retained:
1. The original seven Latin address-shaped examples from the previous review are now detector-positive unit canaries.
2. `CustomerChatService._request_hash()` uses the purpose-separated `customer-message-request-hash` key namespace and versioned tenant/customer key digester; the command carries retained-version request-fingerprint candidates and replay selects the candidate matching the stored idempotency row's key version before constant-time comparison. The former unkeyed SHA-256 of raw request text is no longer the current source implementation.
3. `CustomerMessageCommand.text` is excluded from dataclass repr.
4. Address screening still occurs before redaction/persistence; detector exceptions fail closed to the fixed `[ADDRESS_CONTENT_WITHHELD]` placeholder and server-derived `ADDRESS_BLOCKED` intent. The committed claim re-screens persisted content, carries typed safety classification, and revalidates the placeholder/ciphertext conditions.
5. The worker checks the persisted classification and takes its fixed handoff branch before `process_customer_turn()` / interpreter. Completion produces no extraction and only allowlisted static handoff content.
6. The source includes Telugu script and recognized Romanized-Telugu handoff language, plus a fixed Telugu response.
7. The outbound publisher/claim permits only an exact allowlisted static address-handoff message in human-controlled status; permanent customer suppression remains a hard stop.

These are source-level positive controls only. They are not yet a substitute for SENTINEL's authenticated API → PostgreSQL 16 → committed claim → worker → completion integration matrix and PRIVACY-REVIEW's independent data-lifecycle approval.

### 17.4 HIGH — QA-ADDR-04: natural-language address descriptions still bypass detector

I independently replayed the exact detector patterns from PR #190 head `e048ae796eaf3dea28435900e7a0eec530204a5f`. In addition to the now-covered original canaries, these natural address/location descriptions still return CLEAR:
- `Near temple in Arakkonam`
- `Behind the government school in Chennai`
- `Beside Green Heights apartment`
- `I live in Green Heights, Chennai`
- `My building is Green Heights in Chennai`
- `Opposite Government School Chennai`
- `At Krishna Enclave, Arakkonam`
- `Block B Green Heights Chennai`
- `Lake View apartment, Arakkonam`
- `Second floor in Green Enclave`

The current landmark regex requires comma-delimited locality structure; the unit/building regexes also constrain the unit token and comma-delimited locality. Ordinary natural-language and missing-comma variants therefore bypass the fixed-placeholder path and may continue through standard redaction to the worker/interpreter.

**Required before ADDR-01 acceptance:** add these exact cases plus reviewer-authored boundary/false-positive controls, or adopt a separately approved conservative escalation rule for uncertain location descriptions. SENTINEL's persistent PG16 API-path suite must exercise these variants, verify raw canary absence across Message/idempotency/Outcome/Proposal/Outbox/Action/Timeline/Audit/diagnostics, assert interpreter and `complete_json` call counts remain zero, and verify the intended fixed multilingual handoff. Detector unit tests alone are insufficient.

### 17.5 Exact PR #190 CI status at e048ae7

All statuses below belong only to `e048ae796eaf3dea28435900e7a0eec530204a5f`:
- Phase 0 #52077498590: IN PROGRESS at last poll.
- Phase 1 PostgreSQL 16 #52077498594: IN PROGRESS at last poll.
- Phase 2 #52077498592: FAIL before test execution. Ruff lint passed; Ruff format reported one remaining unformatted file, `backend/tests/unit/test_address_safety.py:142:12`.
- Frontend #52077498597: PENDING.
- Aggregate #52077498788: PENDING.

The previous four-file Ruff formatting failure on PR #190 head `ff9d85c7588243819c52fba42d80d7e6a569b3d8` is superseded by the newer head, but the exact e048ae7 P2 run still has the one-file formatter failure above. No P1 pass, full aggregate pass, or ADDR-01 acceptance is claimed. FORGE must format the remaining test file and rerun every relevant workflow on the resulting new SHA. SENTINEL must bind integration tests to the exact current candidate; the earlier task note naming the candidate head as `undefined` is not a valid test baseline.

### 17.6 Updated disposition and owner guidance

- **M3 remains BLOCKED.** PR #191 corrects the read-only evaluation-test contract, but authenticated persistent customer STOP → OPT_OUT → dispatcher evidence, held in-flight customer send coverage, and trusted readback/freshness/provenance remain open.
- **ADDR-01 remains PARTIALLY IMPLEMENTED / NOT ACCEPTED.** The HMAC request fingerprint and Telugu fixed handoff are substantive improvements, but QA-ADDR-04 natural-language detector misses and the missing authenticated PostgreSQL API/worker integration proof remain high blockers. M5 remains HIGH PRIVACY HOLD pending SENTINEL and PRIVACY-REVIEW.
- **PR #187 owner action:** keep Draft while the candidate is brought to the current main baseline and the known P1 evaluation-test correction is incorporated into canonical main. Then rerun PR #187's exact-head P0/P1 PostgreSQL 16/P2/aggregate workflows. Once the report is current and required exact-head checks are green, the owner may mark this documentation-only audit Ready and merge it as an evidence record. Merging PR #187 would not imply M3/M5 approval, runtime readiness, or deployment permission.

No application implementation, tests, migrations, runtime, scheduler, external provider/TMS operation, customer data, or production configuration was changed by QA-REDTEAM in this work.

## 18. Latest exact-head follow-through — outbound claim guard, API canaries, and PR #187 baseline (2026-12-27)

This section supersedes Section 17's PR #190 e048-era snapshot and Section 17's initial "QA-ADDR-04 still missed by detector" status. Historical failures remain valid only for their exact earlier SHAs.

### 18.1 PR #190 — current FORGE source candidate and PG16 failures

Current exact source head: `3ebc035fdb3068c545d466628d9941e14e4d415d`, branch `forge/addr01-preinterpreter-20261227`, based on main `70c641646e3a30c241206a8f4304ea8a56167062`. The compare is 58 commits ahead / 0 behind. Current changed source includes the final transactional handoff authorization in `claim_customer_outbound_message()`, after customer suppression is checked and the Conversation, Outbox and Message rows are locked, but before LEASED/AVAILABLE mutation:

- A fixed allowlisted ADDRESS_BLOCKED privacy-handoff message, with no ciphertext and `pii_scrubbed=True`, is claimable only in an unassigned `HUMAN_QUEUE`.
- Generic outbound is rejected in `HUMAN_QUEUE`.
- All automated outbound is rejected in `HUMAN_ACTIVE` and when a human owner is assigned.
- Permanent customer suppression / STOP wins before message claim, including for the fixed handoff.
- The newly restored allowlist import is present on this exact head; the earlier F821 at head `2649691...` is historical and not the current source state.

Exact-head CI for `3ebc035...`:
- Phase 0 #52078466758: PASS.
- Frontend #52078466715: PASS.
- Phase 1 PostgreSQL 16 #52078466722: FAIL, **865 passed / 5 failed / 3 warnings**. Four failures are the inherited evaluation HTTP fake-executor tests expecting HTTP 200 where the deliberately read-only route safely returns 503. The fifth is `test_stop_05_send_claim_first_remains_in_flight_after_stop`: the existing fixture seeds an unassigned `HUMAN_QUEUE` conversation, so the new claim-level policy correctly denies that generic outbound before STOP. Keep the policy guard; adjust the lease-first race fixture so it exercises a valid non-human-owned conversation state, and retain the separate direct-claim tests for HUMAN_QUEUE denial / fixed-handoff exception. Do not weaken the HUMAN_QUEUE boundary to make this unrelated fixture pass.
- Phase 2 #52078466721: still in progress at last poll.
- Aggregate #52078466725: FAIL because the P1 leg failed.

PR #190 is still Draft / not accepted. The source-level replay previously performed on the exact detector rules confirmed all ten QA-ADDR-04 natural-form positives now block, while the five deliberate negative controls remain CLEAR. This does not substitute for running the persistent API matrix on PostgreSQL 16.

### 18.2 PR #193 — latest SENTINEL API→PG16 test candidate

Current exact test head: `ce9bd2a6073c70ee07bb8fe8dac6ad42cbef700c`, based on exact FORGE source head `3ebc035...` (aligned 1 commit ahead / 0 behind). It remains Draft. The single changed test file now includes:
- All ten QA-ADDR-04 natural-form positives in `ADDR01_ADDRESS_CANARIES`, as authenticated API → PostgreSQL → committed claim → worker → completion canaries, alongside the earlier multilingual examples.
- Exact expected timeline event types `CUSTOMER_MESSAGE_QUEUED` and `CUSTOMER_TURN_COMPLETED`, with RELAYX-only source, no action binding, and canary scans across Message, idempotency, Outcome, Proposal, Outbox, Action, Attempt, Permit, Timeline, Audit, completion records and logs.
- Direct transactional claim tests for unassigned HUMAN_QUEUE safe-handoff allow, generic outbound deny, HUMAN_ACTIVE deny, assigned-owner deny, and permanent seeded STOP suppression denying even the safe handoff.
- Same-key/same-payload replay to prove stable message ID.

The latest exact-head checks #52078698493 (P1) and #52078698498 (P2) both fail before tests because Ruff I001 import order in `backend/tests/integration/test_customer_chat_dispatch_e2e.py`: `VersionedCustomerMessageKeyDigester` must be grouped above the `address_safety` import. The Windows supervisor sub-job passed. No PG16 test execution or acceptance is claimed for this SHA; prior P1 receipts on e81/94e/older commits do not transfer.

**Two API-path gaps remain in the current test file:**
1. The STOP-before-handoff test directly seeds a STOP Message and `CustomerCommunicationSuppression` row; it does not submit the literal STOP through the authenticated TestClient endpoint and assert the durable OPT_OUT receipt/action/outbox outcome before the later claim check.
2. It has same-key/same-payload replay but no authenticated same-key/different-body conflict case that proves no second Message or Outbox is written.

SENTINEL should fix the import order on a new SHA, keep the canaries and direct claim boundary tests, add those two authenticated API-path cases, and rerun fresh exact-head P0/P1 PostgreSQL 16/P2/aggregate. M3 STOP acceptance remains separately blocked until the authenticated STOP journey is proven.

### 18.3 PR #192 — exact green baseline candidate; not yet canonical main

PR #192 (`678b1ffb38230a0de5e38ff7ed91eccd45fb4445`) is a fresh-main 3-commit candidate, 3 ahead / 0 behind main, with exactly three changed paths:
- `backend/app/integrations/tms/client.py`: bind GET shipment response to the normalized requested AWB and reject a mismatch.
- `backend/tests/contract/test_tms_client.py`: offline mismatch regression.
- `backend/tests/integration/test_m3_evaluation_customer_security.py`: replace invalid fake-executor HTTP success expectations with the read-only evaluation simulation contract.

Exact-head Phase 0 #52077325929, Phase 1 PostgreSQL 16 #52077325930, Phase 2 #52077325918, Frontend #52077325953 and aggregate #52077325915 are all SUCCESS. The replacement test leaves proposal PENDING and creates no Action / TMS dispatch Outbox / Attempt / Permit; it does not make a provider call or synthesize a provider acknowledgement. The AWB equality check establishes response identity only, not causal correlation, provider authenticity, projection freshness or delivery evidence. PR #192 remains Draft/unmerged and needs owner review before becoming canonical main.

### 18.4 PR #187 — current owner action, unchanged exact-head result

PR #187 remains Draft/open, documentation-only, one changed path, exact report head `3865ec5d6ad19f14f85999e5243e94b5c6b3ce01`, based on main `70c641646e3a30c241206a8f4304ea8a56167062`, 12 ahead / 0 behind. Exact-head P0 #52077792940 and P2 #52077793053 PASS. P1 PostgreSQL 16 #52077793060 FAILs with 808 passed / 4 failed / 3 warnings; the four failures are the stale fake-executor evaluation test contract. Aggregate #52077792946 fails only because P1 is red.

**Owner guidance:** keep PR #187 Draft; do not close it and do not merge it yet. Review and merge #192 first if its scoped changes are accepted. After #192 becomes canonical main, sync #187 to the new main, preserve the report-only one-path diff, and rerun #187's own exact-head P0/P1 PostgreSQL 16/P2/aggregate workflows. Only when that new report SHA is green and the report matches the current candidate state should the owner mark #187 Ready and merge it as an independent audit/evidence record. No merge of #187 should be interpreted as M3/M5 acceptance, release readiness, or permission to activate runtime/customer/provider/TMS paths.

### 18.5 Overall disposition

- QA-ADDR-04's detector-level natural-form misses are closed on the latest detector rules and the ten positive canaries have now been copied into the API integration matrix, but the latest integration run has not yet passed Ruff and PostgreSQL 16.
- The transactional outbound claim guard is present in PR #190 source, but its PG16 suite has one remaining lease-first fixture failure in addition to the four stale evaluation baseline failures.
- M3 remains BLOCKED: authenticated customer STOP → durable OPT_OUT → claim/dispatcher evidence and authoritative synthetic readback/provenance are not yet accepted.
- M5 remains HIGH PRIVACY HOLD until the refreshed authenticated API matrix passes on PG16 and independent PRIVACY-REVIEW approves the privacy lifecycle / retention / erasure boundary.

No application implementation, tests, migrations, runtime, scheduler, provider/TMS operation, customer data or production configuration was changed by QA-REDTEAM.

## 19. Current final refresh — PR #187 exact result and PR #193 expanded API evidence (2026-12-27)

This section supersedes prior Section 18 status snapshots for the exact SHAs below.

### 19.1 PR #187 — latest report-head checks have completed; do not merge yet

PR #187 remains Draft/open and report-only. Current report head is `2a7811aba13c00b42314a1440757edab63a077ec`, base main `70c641646e3a30c241206a8f4304ea8a56167062`, compare 13 ahead / 0 behind, one changed path.

Exact-head workflow results:
- Phase 0 #52079054834: PASS.
- Phase 2 #52079054775: PASS.
- Phase 1 PostgreSQL 16 #52079054826: FAIL, **808 passed / 4 failed / 3 warnings**.
- Aggregate #52079054800: FAIL; required-pr-gate job `161031952327` fails because the P1 PostgreSQL 16 leg is red. Aggregate P2 job `161031369448`, P0 Ubuntu `161031369463`, P0 Windows `161031369505`, and suite detection `161031189592` passed. Frontend and platform configuration are correctly skipped for this docs-only diff.

All four P1 failures are the four language variants of `test_http_to_postgres_confirmed_reattempt_uses_only_test_fake_executor` (English, Hinglish, Hindi, Tamil). They expect HTTP 200 after a test fake executor has been injected; the intentionally read-only evaluation path returns HTTP 503 and no fake dispatch. This is the same known test-contract defect corrected in green PR #192. The result is not a new regression in the QA report, and must not be “fixed” by restoring fake Action/TMS acceptance.

**Owner action unchanged:** keep #187 Draft, do not close or merge. Review and merge #192 first if accepted; then sync #187 to canonical main and rerun its own exact-head checks. Only mark Ready and merge #187 after P0/P1 PG16/P2/aggregate are all green and the report is accurate for the canonical candidate. A merged QA report only records independent audit evidence; it does not grant M3/M5 acceptance or activation authority.

### 19.2 PR #193 — expanded authenticated API evidence is now present, but the new SHA is not yet tested

SENTINEL advanced PR #193 to exact head `de3e33f8d853856d1a00b48f6ad947d7fbf6d177`, base `3ebc035fdb3068c545d466628d9941e14e4d415d` (FORGE PR #190). The PR still changes only `backend/tests/integration/test_customer_chat_dispatch_e2e.py` and remains Draft.

I independently checked the current file blob `ed69715ba8d75d48e96b276714cfb15271e08678`; it now contains:
1. The 24-positive authenticated API→PG16→turn-worker address matrix, including all ten QA-ADDR-04 natural forms.
2. Exact safe timeline pair and RELAYX source/action isolation assertions; zero interpreter/process/provider calls; persisted model and log canary scans; cross-tenant RLS invisibility.
3. The direct final transactional claim matrix and STOP suppression claim-denial case.
4. Same-key/same-payload replay and authenticated same-key/different-payload HTTP 409, asserting one inbound Message and one Outbox remain.
5. Purpose-separated request/idempotency HMAC recomputation and key-version/digest-size/receipt-expiry checks.
6. An authenticated TestClient literal STOP flow proving `CUSTOMER_CHAT_STOP_RECEIVED`, durable suppression, `OPTED_OUT` conversation, authorized OPT_OUT Action and TMS dispatch Outbox, then exactly one in-process fake executor with no TMS/provider client or network call. The result is synthetic only; no external acknowledgement is claimed.

Current exact-head workflow receipts for `de3e33f...`:
- Phase 1 PostgreSQL 16 #52079246021: the backend job `161031810987` failed before tests due Ruff formatting in the same integration-test file at line 901 (`select(func.count()).select_from(Message).where(...)`). The Windows supervisor job was still in progress at last poll. No PG16 test result is claimed for this head.
- Phase 2 #52079246054: fails before tests on the same single Ruff formatting issue at line 901. Ruff reports 1 file would be reformatted and 170 files already formatted.
- SENTINEL should run the configured formatter on this one owned test file, inspect that it changes formatting only, push a new SHA, and rerun exact-head P1 PostgreSQL 16, P2, Windows supervisor and aggregate. Do not transfer previous SHA receipts.

This is a meaningful coverage improvement, but not privacy or M3 sign-off until the persistent API suite and STOP dispatch branch execute successfully on PostgreSQL 16, all sink/canary assertions pass, and PRIVACY-REVIEW separately closes lifecycle/retention/erasure findings.

### 19.3 PR #190 — source guard remains present; fixture/baseline dependencies still block green acceptance

No newer FORGE source head was observed after `3ebc035fdb3068c545d466628d9941e14e4d415d`. The final transactional claim policy remains correct by source review and must not be weakened. ORCHER #8115492074 correctly directs FORGE to fix only the lease-first test fixture: `test_stop_05_send_claim_first_remains_in_flight_after_stop` uses default `HUMAN_QUEUE` while trying to claim generic outbound; use an ordinary eligible non-human-controlled state for this race test and retain distinct HUMAN_QUEUE allow/deny cases.

The remaining four PG16 failures on #190 are the same stale evaluation test expectations as above. PR #192 is still the green fresh-main candidate that replaces those expectations with the safe read-only simulation contract. #190 must sync to canonical main after the owner accepts #192, fix the lease-first fixture, and rerun its own exact-head full gates.

### 19.4 Overall disposition

- **PR #187: keep Draft; do not close or merge now.** Merge/rebase dependency is PR #192, followed by a clean exact-head rerun of #187.
- **PR #192: owner review/merge candidate.** All five exact-head checks are green, but it remains Draft/unmerged. Its scope is bounded and it does not prove authoritative provider causality.
- **PR #190: source-level claim boundary present, not accepted.** Fix STOP-05 fixture and sync after #192; keep the human-control guard intact.
- **PR #193: test coverage materially expanded, not accepted.** Format the one file and obtain a fresh PG16 pass; only then can the new API evidence be weighed.
- **M3 remains BLOCKED** on provider-acknowledgement provenance, authoritative readback/freshness and remaining customer-chat STOP/dispatcher acceptance.
- **M5 remains HIGH PRIVACY HOLD** pending executed PG16 API evidence and independent data-lifecycle/retention/erasure approval.

QA-REDTEAM changed only this report. No implementation/test source, runtime, migrations, scheduler, deployment, production/customer data, or external provider/TMS operations were changed or performed.

## 20. Latest owner fixes, consolidated baseline, and fake-ACK trust boundary (2026-12-27)

This section supersedes Sections 18–19 for exact heads listed here. Earlier workflow receipts remain SHA-specific.

### 20.1 PR #190 — STOP-05 fixture correction is now present; four baseline failures remain

FORGE/ORCHER advanced PR #190 to `6743b26414f24ab1edfe7f8e478cda30fdcf5c76`. Source still preserves the final locked claim guard; ORCHER changed only the lease-first STOP test fixture to seed `ConversationStatus.AWAITING_CONFIRMATION`, an ordinary eligible non-human-controlled state. The test still verifies the pre-STOP lease remains in-flight. Separate HUMAN_QUEUE authorization tests continue to deny generic outbound while allowing only the exact fixed privacy handoff. This resolves the earlier fifth failure without weakening the safety boundary.

Exact-head receipts on `6743b26...`:
- Phase 0 #52079775734: PASS.
- Phase 2 #52079775567: PASS.
- Frontend #52079775623: PASS.
- Phase 1 PostgreSQL 16 #52079775584: **866 passed / 4 failed / 3 warnings**. The STOP-05 lease-first fixture now passes. All four remaining failures are the stale multilingual `test_http_to_postgres_confirmed_reattempt_uses_only_test_fake_executor` variants expecting HTTP 200 after fake dispatch; actual safe read-only route returns HTTP 503.
- Aggregate #52079775569: required-pr-gate FAIL because P1 remains red.

PR #190 remains Draft. Once the consolidated safe baseline below is canonical, FORGE should sync #190 to main and rerun exact-head P0/P1/P2/frontend/aggregate, then resolve any further independent failures before acceptance.

### 20.2 PR #192 — stronger #191 test contract is consolidated; fresh exact-head validation mostly green

ORCHER consolidated PR #191's stronger read-only evaluation assertions into PR #192 while retaining the requested-AWB response identity guard. Current exact head: `f78213d27031932e1c1c35787d90269a6dbefb67`, base main `70c641646e3a30c241206a8f4304ea8a56167062`, Draft/open.

The consolidated test contract includes direct observation of SQL `SET TRANSACTION READ ONLY`, proves the dispatcher fake executor is disabled/not called, captures the closed `SIMULATED_ONLY` receipt, asserts `provider_request_sent=False`, and checks localized no-dispatch messaging. The AWB GET response identity guard and its offline mismatch test remain.

Exact-head workflow status at last poll:
- Phase 0 #52079832623: PASS.
- Phase 2 #52079832596: PASS.
- Phase 1 PostgreSQL 16 #52079832657: PASS; backend and Windows supervisor jobs both completed successfully.
- Frontend #52079832605: PASS.
- Aggregate #52079832624: still in progress; required-pr-gate job `161034395847` was in progress at the last refresh.

This new SHA is the correct single candidate for owner review, subject to aggregate completion. Do not merge #191 and #192 unchanged in sequence; preserve #191's stronger assertions in the consolidated #192. Once the aggregate gate passes, owner may review/merge #192. It still proves only requested-AWB response identity plus read-only evaluation behavior; it does not establish causal provider receipt/authenticity/freshness or M3 dispatch.

### 20.3 PR #193 — authenticated STOP and changed-payload idempotency evidence executes, but shared P1 blockers remain

Current SENTINEL test head at this review: `97ecf27f61572f80685b219ccfd77dff97cdc51c`, based on prior #190 head `3ebc035...`, Draft, test-only one-file scope. The exact-head P1 result #52079575015 / job `161032873278` is **898 passed / 5 failed / 3 warnings**; P2 #52079575006 passed; Windows supervisor job `161032873535` passed.

All tests in SENTINEL's changed integration file passed on PostgreSQL 16, including:
- 24 authenticated API address-positive cases (14 pre-existing + all ten QA-ADDR-04 natural-form examples), RLS isolation and persisted/log sink canary scans.
- Six final transactional outbound claim authorization cases.
- Same-key/same-payload replay and authenticated same-key/different-payload HTTP 409 with no second Message/Outbox.
- Purpose-separated HMAC namespace/key-version/expiry checks.
- Authenticated literal STOP → durable suppression → OPT_OUT Action/Outbox evidence, plus a post-STOP direct handoff claim returning None while the handoff Message stays QUEUED and Outbox stays PENDING.

The five suite failures are outside SENTINEL's changed file: four stale read-only evaluation fake-executor tests, plus STOP-05 in the old #190 base, which seeds HUMAN_QUEUE before trying to claim generic outbound. The latter is now fixed in #190 head `6743b26...`; #193 must rebase/retarget to that corrected source, and subsequently to canonical main after #192 is accepted. Do not treat the older #193 P1 receipt as current acceptance for a rebased candidate.

### 20.4 HIGH — QA-M3-11: synthetic fake-executor acknowledgement becomes TMS-authoritative

I independently reviewed the new STOP test on #193 head `97ecf27...`, test blob `9d551584965a797ae63c33ee33068b349c23bbd7`, against current-main dispatcher blob `9853b3a4a9083510f5c92c493fb89ed6369f256a`.

The STOP test's in-process `fake_opt_out_executor()` at lines 1637–1648 returns `ActionStatus.ACCEPTED`, `provider_acknowledged=True`, a synthetic response hash and evidence tagged `SENTINEL_FAKE_EXECUTOR`. It then calls the dispatcher with `global_enabled=True` and `dry_run=False`, expects ACCEPTED, and verifies the persisted Action is ACCEPTED with one Attempt and one Permit. No external provider client or network is constructed, but the result still flows through the production result-projection contract.

Current `backend/app/services/actions/dispatcher.py`:
- Lines 1085–1095 require `provider_acknowledged=True` for ACCEPTED and write that boolean into the result evidence.
- Lines 1184–1192 use that boolean as positive provider evidence, transition the Action and set `confirmed_at`.
- Lines 1236–1238 assign `timeline_source = "TMS"` for non-reattempt actions whenever that boolean is true.
- Lines 1414–1428 repeat the same trust assumption in expired-permit result recovery.

Therefore a test fake can create an ACCEPTED Action, provider-confirmed timestamp and TMS-sourced `ACTION_ACCEPTED` timeline event despite no provider request. A redacted evidence label `SENTINEL_FAKE_EXECUTOR` does not change the projection. This is a shared source trust-boundary problem, not merely a bad test assertion.

**Required before M3 acceptance:** FORGE must separate executor/simulation outcome from authenticated provider receipt evidence. A fake or simulation must not set authoritative provider acknowledgement, Action.confirmed_at, TMS-sourced timeline, or provider-success/recovery metrics. Use an explicit internal `SIMULATED_ONLY`/RELAYX outcome or other approved non-authoritative state; do not merely rewrite the evidence-source string. Add regression `test_fake_executor_ack_is_excluded_from_authoritative_progress_and_metrics`. SENTINEL should update its STOP path test to verify no TMS source, no authoritative success metric and no external provider request while retaining the durable STOP and claim-denial checks.

This was handed to ORCHER/FORGE/SENTINEL in Control Tower comment #8115621251 and acknowledged as a high-severity hold in ORCHER comment #8115627418. QA-REDTEAM remains read-only for source implementation.

### 20.5 PR #187 owner action — final recommendation

PR #187 remains Draft/open, one report-only path, current report head `d895c3967991db4ccd11f6ed5a01631071e158d1`, base main `70c641646e3a30c241206a8f4304ea8a56167062`, 14 ahead / 0 behind after this section is added. Its exact-head P0 #52079476218 and P2 #52079476158 pass. P1 #52079476262 fails **808 passed / 4 failed / 3 warnings**, all four stale evaluation fake-executor variants. Aggregate #52079476155 fails / required-pr-gate red because P1 is red.

**Owner action: keep PR #187 Draft. Do not close it and do not merge it now.** First let consolidated PR #192 `f78213d...` finish its aggregate gate and owner-review/merge it if accepted. Then sync the QA report branch to the resulting canonical main, retain exactly the one QA report path, and rerun PR #187's own exact-head P0/P1 PostgreSQL 16/P2/aggregate. Only after those checks are green and the report matches the resulting M3/M5 candidate should the owner mark #187 Ready and merge it as an independent evidence record. That merge will not approve M3/M5, deployment or external provider operations.

### 20.6 Gate summary

- M3 remains BLOCKED, now with QA-M3-11 fake-ACK provenance as a high-severity source trust boundary in addition to causally authoritative readback/freshness requirements.
- M5 remains HIGH PRIVACY HOLD pending current-head exact PG16 API acceptance, source-level fake-ACK correction, and independent privacy lifecycle/retention/erasure approval.
- #190 fixture correction is positive but its PG16 suite still fails four inherited evaluation tests.
- #193's new API STOP/idempotency tests pass within its PG16 run, but need rebasing onto the corrected #190 source and the shared source trust-boundary fix.
- #192 consolidated tests are the current baseline candidate; aggregate check was still running at last poll.

No implementation or test source was modified by QA-REDTEAM. Only this QA report was updated; no runtime, scheduler, deployment, customer traffic, provider or TMS operation was performed.
