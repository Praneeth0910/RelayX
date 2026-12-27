# RelayX — Preliminary M5 Privacy Review

| Field | Value |
|---|---|
| Review role | PRIVACY-REVIEW — independent source/data-flow evidence review |
| Review date | 2026-12-27 |
| Status | **BLOCKED — NOT A PRIVACY APPROVAL / NOT A LEGAL OPINION** |
| Latest main | `2172b8b564865d9591697c6b36cdb80ccc36a773` |
| Latest SENTINEL candidate | PR #181, `79a0a7fd04a4019205ee9a2872e64d736c14f569` |
| Coordination | [Issue #142](https://github.com/Praneeth0910/RelayX/issues/142) |
| Evidence update | [PRIVACY-REVIEW comment #8114572578](https://github.com/Praneeth0910/RelayX/issues/142#issuecomment-8114572578) |

> This report is a source-level engineering privacy assessment. It is not a qualified legal/privacy sign-off, does not authorize a provider, and does not close OD-18 or OD-20. The repository's PRIVACY-REVIEW playbook requires a human or qualified independent reviewer for final privacy approval.

## Latest checkpoint — current-head refresh (2026-12-27 12:48 IST)

This checkpoint supersedes the prior PR #181 candidate status and its test interpretation.

- Current main: `2172b8b564865d9591697c6b36cdb80ccc36a773` (PR #182 merge; diff from reviewed `7f17e58...` is frontend-only).
- Current SENTINEL PR #181 head: `79a0a7fd04a4019205ee9a2872e64d736c14f569`. Compare against current main `2172b8b...`: 48 commits ahead / 0 behind. This candidate is now based on the current-main ancestry.
- Current migration 0018 blob: `ed94aa453351943abb030146d6fcb30dfe1442cf`; migration test blob: `a0cffcaaa78437b3791f92861210bddc33771b98`.
- Migration 0018 now enforces one-way PENDING→CANCELLED/EXPIRED/SUPERSEDED terminalization for legacy address proposals, rejects terminal reopening, and keeps all non-status fields immutable. The real migration fixture contains three synthetic legacy proposals, positive SUPERSEDED, and reverse-transition rejection.
- PR #181 migration 0018 now also executes `REVOKE DELETE ON TABLE public.messages FROM relayx_app`. The migration test adds `test_application_role_cannot_delete_customer_messages`, asserting `has_table_privilege('relayx_app','public.messages','DELETE')` is false. Source search found no accepted application Message-delete path; a `session.delete()` search match was a test deleting a suppression fixture. This is a source improvement, not a proof of a complete erasure workflow.
- Exact-head runs on 79a0a7f are newly queued/pending: Phase 1 #52074142836, Phase 2 #52074142679, Phase 0 #52074142684, frontend #52074142670, aggregate #52074142693. No current-head CI result is available yet.
- Previous PR #181 head 9211fe8 had P1 #52073916431 and P2 #52073916428 fail at Ruff format before tests; P0 #52073916415 passed. Those outcomes do not apply to the newer 79a0a7f head.
- Prior 00bb05c green receipts (821 P1 tests, 610 P2 tests + 24 evaluation cases, P0/frontend/aggregate) remain historical for that SHA only.
- FORGE has announced ADDR-01 implementation work in Issue #142 comment #8114619535, but the reviewed PR #183 remains a test-only evaluation-route change; no detector/worker bypass source or exact PG16 worker/API-path test was verified here.

M5 remains HIGH PRIVACY HOLD. The message-table least-privilege direction is now present in candidate migration/test source, but it is not yet executed on the latest exact head and it does not provide retention, data-subject erasure, backup deletion or cryptographic erasure. ADDR-01 and external-provider data controls remain unresolved.

## 1. Executive disposition

**M5 remains HIGH PRIVACY HOLD. ADDR-01 is NOT CLOSED. External LLM/provider use remains BLOCKED.**

PR #181 has delivered meaningful database containment and exact-head PostgreSQL evidence. It does not implement the upstream address detector/capture/bypass, encrypt persistent inbound customer message bodies, remediate historical address-bearing proposal rows, provide a controlled retention/erasure workflow, or evidence provider-side processing controls.

The core unresolved privacy failure is an address-bearing customer message being stored as ordinary `Message.body_redacted` text and then passed through a worker path that may call an injected interpreter after incomplete regex redaction. The fact that the field is named `body_redacted` or that a redactor has run is not proof that it contains no address or other PII.

The following gates are not evidenced as passed:

- **ADDR-01:** no deterministic local address-bearing classifier/capture/bypass with PostgreSQL 16 proof of zero interpreter calls and zero `complete_json` calls.
- **Data at rest:** inbound customer message body is stored without ciphertext; legacy `CustomerProposal.payload_redacted` address JSONB remains unencrypted.
- **Retention and erasure:** no approved lifecycle for pending, confirmed, cancelled, expired, source message, backups, exports or provider records; status/TTL is not erasure.
- **Least privilege:** migration history grants `relayx_app` DELETE on `messages` through the broad baseline grants; later migrations do not revoke it. This is not a dedicated retention lane.
- **Provider controls:** no evidence of provider retention/training/logging, processing region, subprocessors, data-processing terms or deletion settings.
- **Benchmark provenance and methodology:** dataset source bytes, source identity reconciliation, frozen conversation-level split, pre-registered thresholds and reproducible model benchmark remain unverified.

No customer dataset or address was accessed. No external model/provider call, TMS request/write, production deployment or live customer interaction was made.

## 2. Exact scope and candidate evidence

### 2.1 Repository baseline and candidate

- Main baseline at review: `7f17e58d2a0c84cfff80a989e880317315e1c467`.
- SENTINEL PR #181: [fix/security: guard legacy address proposals and strengthen PostgreSQL M3 invariants](https://github.com/Praneeth0910/RelayX/pull/181).
- Latest candidate head: `a75073a15701cab4a2eb35b3a07e4ee2d9952636`; Draft/open, still based on prior main `7f17e58...` and behind current main `2172b8b...`.
- PR #181 is a containment and test candidate, not privacy approval.

### 2.2 Exact-head CI evidence

**Current PR #181 head: `79a0a7fd...`**

| Check | Exact run | Current state |
|---|---|---|
| Phase 1 PostgreSQL 16 | [#52074142836](https://github.com/Praneeth0910/RelayX/actions/runs/52074142836) | QUEUED at last refresh; no migration/backend test result yet. |
| Phase 2 TMS/unit/contract | [#52074142679](https://github.com/Praneeth0910/RelayX/actions/runs/52074142679) | QUEUED at last refresh; no unit/TMS/evaluation result yet. |
| Phase 0 offline | [#52074142684](https://github.com/Praneeth0910/RelayX/actions/runs/52074142684) | PENDING at last refresh. |
| Frontend validation | [#52074142670](https://github.com/Praneeth0910/RelayX/actions/runs/52074142670) | PENDING at last refresh. |
| Aggregate required gate | [#52074142693](https://github.com/Praneeth0910/RelayX/actions/runs/52074142693) | PENDING at last refresh. |

**Prior exact-head evidence only:**
- Head `9211fe8...`: Phase 1 #52073916431 and Phase 2 #52073916428 failed at Ruff format before the migration/unit/TMS suites; P0 #52073916415 passed. These failures do not apply to 79a0a7f.
- Head `00bb05c...`: P1 821 passed / 0 failed / 0 skipped, P2 610 passed / 10 non-PG skips plus evaluation/pilot-pack 24 passed, P0 and frontend passed, and aggregate #52073077463 completed SUCCESS. These results remain valid only for 00bb05c.

The current candidate source includes both the one-way terminalization rule and the `relayx_app` message DELETE revoke/privilege assertion. Neither has an exact-head successful PG16 migration-test run on 79a0a7f yet.

The PR #181 comparison against current main `2172b8b...` is 48 ahead / 0 behind. No application Message-delete callsite was found by searches for common SQLAlchemy/raw-SQL patterns; search results included only a test fixture deleting a suppression record. This is bounded source-search evidence, not a formal static-analysis proof.

## 3. Data-flow review

### 3.1 Persistent customer web-chat path

Reviewed source:

- `backend/app/db/customer_chat_persistence.py`, blob `a6f474f48c42a549ff9ed5265ca599bb64d7a303`.
- `backend/app/integrations/llm/redaction.py`, blob `c0ca1bdd04e422681a71e3f4df4d13562a6bc63c`.
- `backend/app/workers/process_customer_turns.py`, blob `9f8ca886a6b24a4fa24ea30da6d1b9734e6a8eb1`.
- `backend/app/services/conversations/turn_processor.py`, blob `eb29e351d04762d6baaef9c6bd9ea7d169c1e353`.
- `backend/app/integrations/llm/client.py`, blob `80b775f60f241551dc8f4be18fbd164510d27d5e`.

Observed sequence:

1. `_new_inbound_message()` applies `redact_customer_text(body)`.
2. It stores the resulting string in `Message.body_redacted` and sets `Message.body_ciphertext=None`.
3. The message claim exposes `customer_text_redacted`; the context carries no address fields or validated pincode.
4. `CustomerTurnWorker.run_once()` invokes `process_customer_turn()` with `sensitive_values=()`.
5. The turn processor applies the regex helper again. If deterministic extraction does not resolve the message and policy does not otherwise suppress the turn, it calls the injected interpreter.
6. `ConversationInterpreter` includes `customer_text_redacted` in the user prompt and invokes provider `complete_json`.

**Finding — HIGH / ADDR-01 blocker:** the worker does not have a mandatory local address-bearing classifier/capture/bypass before interpreter invocation. A free-form address that is not recognized by the regex patterns can remain in the ordinary-text Message column and continue into the injected interpreter. The current tests manually provide known sensitive values in selected redactor canaries; they do not prove the actual inbound API/DB → claim → worker → completion pipeline emits zero interpreter calls and zero `complete_json` calls for address-bearing inputs.

### 3.2 Redactor coverage and language gaps

The redactor documents its own limitation: its patterns are not complete NER/DLP and a deployment must not enable an external provider until an approved upstream detector is integrated.

Current pattern families include selected English address forms and selected Tamil and Hindi markers. There is no Telugu-script address family. A Telugu-script address without a numeric pincode/phone signal may be missed by this detector.

The repository's future Telugu evaluation request must remain a separately versioned cohort (Telugu script, Telugu-English code-switching and Romanized Telugu), but the upstream address privacy gate cannot wait for model-language rollout. ADDR-01 canaries need Telugu-script and transliterated address examples before any external interpreter is accepted.

**Required positive proof:** on PostgreSQL 16, for synthetic address-bearing messages in English, Hinglish, Hindi, Tamil, Telugu script and transliterated/code-switched Telugu, capture/parse locally and bypass the interpreter. Assert zero interpreter invocations, zero provider `complete_json` invocations, and no raw address in Message, Proposal, Outbox, Action, Timeline, logs, traces, exceptions, evaluation artefacts or rendered projections. Redaction uncertainty must fail closed to a safe clarification/escalation.

### 3.3 Separate evaluation address route

Current `backend/app/api/routes/evaluation.py` returns an unavailable response for the `address_update` action rather than persisting the locally extracted address. PR #181's `EvaluationPersistence` adapter and ORM scope are also REATTEMPT-only and reject new ADDRESS_CORRECTION persistence.

This is useful containment for that evaluation path. It is not a replacement for the persistent customer web-chat worker's ADDR-01 gate and does not remediate historical proposal rows.

### 3.4 Provider boundary

Gemini and Groq provider adapters pass system and user prompts to external SDK methods. A worker interpreter is explicitly injected; source inspection found a `build_interpreter()` factory capable of constructing provider adapters from environment configuration, but no actual external provider call was observed in this review.

No provider account settings or contractual evidence were available for retention, training use, provider logs, processing region, subprocessors, data-processing terms or deletion. No provider request was made. Treat all provider-side privacy properties as **NOT VERIFIED**, not as safe by default.

## 4. Storage, privileges, retention and erasure

### 4.1 Inbound Message storage

`Message.body_redacted` is ordinary text; inbound persistence sets `body_ciphertext=None`. It may therefore contain residual customer PII when regex redaction misses it. The name `pii_scrubbed=True` is an application assertion and does not provide evidence of complete detector coverage.

The current customer-message schema does not demonstrate purpose-separated, tenant-bound encryption of the original inbound content or an approved safe projection + ciphertext/key-reference envelope.

### 4.2 Legacy address proposals

Current `CustomerProposal.payload_redacted` is ordinary JSONB with no address ciphertext, key reference or key-version fields. The old evaluation path could persist structured clear address values. The migration 0018 candidate explicitly leaves old rows untouched.

STOP and EXPIRED transitions update status only; the address payload remains present. Expiry checks before confirmation do not erase storage. The new synthetic migration test itself verifies that the old JSONB payload remains unchanged after CANCELLED/EXPIRED terminalization.

Adjacent AES-GCM mechanisms are used for separate STOP/action payloads and the REATTEMPT Action path; they do not establish encryption of the original address proposal JSONB or `Message.body_redacted`.

### 4.3 Application-role DELETE privilege on messages — candidate fix added, current-head proof pending

Privilege-history source review established that migration `0001_phase1_foundation.py` broadly grants SELECT/INSERT/UPDATE/DELETE on public tables and default privileges to `relayx_app`; migration 0007 added a Message UPDATE guard but did not revoke Message DELETE. This was the original source-derived least-privilege finding.

**New correction in PR #181 current source:** migration `0018_block_unprotected_address_correction.py` now executes `REVOKE DELETE ON TABLE public.messages FROM relayx_app`. The same branch's `backend/tests/integration/test_migrations.py` adds `test_application_role_cannot_delete_customer_messages`, which asserts `has_table_privilege('relayx_app','public.messages','DELETE')` is false.

Repository searches for `db.delete(`, `session.delete(` and `DELETE FROM messages` found no accepted application Message-delete path; the only `session.delete()` result was test cleanup for a suppression fixture. This is bounded source-search evidence only.

**Status:** IMPLEMENTED IN CANDIDATE SOURCE / NOT YET TESTED ON CURRENT HEAD `79a0a7f...`. The exact-head Phase 1 job is queued; no successful PostgreSQL 16 execution of the new revoke + privilege assertion is yet available. Do not mark the role-level correction accepted until the exact-head PG16 suite runs and passes.

**Separate residual:** revoking `relayx_app` DELETE is least-privilege containment; it is not an erasure mechanism. The migration comment says future erasure belongs in a separate audited maintenance workflow, but no such message/address erasure workflow, scoped role/grant procedure, approval, backup handling or cryptographic-erasure proof is established by this PR. The application must not regain broad DELETE simply to implement erasure.

### 4.4 Missing lifecycle evidence

No approved data lifecycle was found for:
- pending, confirmed, cancelled, expired and superseded address proposals;
- original inbound Message content and safe projections;
- logs, traces, exceptions, evaluation output, benchmark artifacts and exports;
- provider request/response logs and provider-held data;
- backup retention, restore behavior, legal holds and verified deletion propagation.

A terminal status, an elapsed TTL or app-role DELETE privilege is not evidence of erasure. The owner must approve retention periods by data category, the privileged maintenance model, key custody/rotation/revocation and backup/restore handling. No arbitrary retention period is proposed in this report.

## 5. Logging, traces, exceptions and output projections

Positive limited evidence:

- `backend/app/core/logging.py`, blob `b0eb9e06f1bdc4bc632e156a3048ebb4de4511e8`, serializes a controlled message plus request ID and an allowlist of metadata; exception details are replaced by fixed explanatory text.
- `backend/app/main.py`, blob `b8499c7fa793d3d0a55ca4378771f04d8170a4c3`, logs route template, method, status and duration rather than request body/query. Customer/evaluation validation paths use sanitized errors.
- No explicit raw-prompt logger was found in the reviewed customer/LLM modules.

Limitations:

- `redact_log_text()` masks common credential patterns, not addresses, names, phones or AWBs.
- Current logging tests cover credential patterns and lack of raw query/body metadata, not a complete synthetic PII sweep through every log, trace, exception chain and exported artifact.
- SDK and provider telemetry configurations were not available for review.
- `RedactedText` and chained provider validation exceptions need regression coverage to ensure their repr/exception paths cannot expose message content in future diagnostics.

Status: **PARTIAL SOURCE CONTROLS / END-TO-END PII PROOF NOT RUN.**

## 6. Containment and test progress credited

PR #181 has made important improvements:

1. `EvaluationPersistence.record_proposal()` and candidate ORM scope are REATTEMPT-only; ADDRESS_CORRECTION is rejected before an application DB transaction.
2. Migration 0018 blocks new ADDRESS_CORRECTION rows, non-status mutation of legacy address proposal rows, and terminal status reopening.
3. Migration 0018 downgrade is intentionally irreversible.
4. Candidate migration 0018 revokes DELETE on `public.messages` from `relayx_app`; the candidate test asserts that grant is absent. Exact-head PG16 execution remains pending.
4. A real PostgreSQL/Alembic 0017→0018 test exercises synthetic legacy rows on the actual `customer_proposals` table, CANCELLED/EXPIRED status transitions, payload/action/identity/linkage mutation rejection, new insert rejection, and actual rejected downgrade with trigger/function and Alembic revision retained.
5. At the time reviewed, exact-head P1 and all individual component workflows passed on candidate `00bb05c...` as recorded in §2.2.

The earlier reverse-transition gap is closed in current PR #181 source head a75073a: only PENDING→CANCELLED/EXPIRED/SUPERSEDED is permitted; terminal→PENDING and other status changes are rejected, and the PostgreSQL test includes a third synthetic SUPERSEDED row plus reverse-transition attempts. This new behavior is NOT YET TESTED on a75073a because exact-head Ruff format failure prevented the migration/backend suite from running.

These are database containment/CI achievements, not evidence of address encryption, historical data erasure or a safe model boundary.

## 7. Benchmark and dataset status

The committed v1.1 manifest records source archive SHA-256 `29a1c5287bb14d4022de9d16c6a749442c14733f60bb28daef99e2c5bc58c1fb`, 300 labelled conversations and 499 turns. It expressly says the source README does not explicitly certify the conversations as synthetic. The raw archive was not available to this review; no raw conversations or source IDs were accessed.

No accepted model/provider benchmark was reproduced in this review. The current reported deterministic full-cohort baseline and the source-manifest hash have previously been found inconsistent by ML-EVAL; no dataset hash reconciliation, conversation-level held-out split, immutable label adjudication packet, pre-registered quality thresholds, or measured provider latency/token/cost evidence was available here. Model scores, business rescue counts and cost per rescued shipment must not be described as independently verified model results.

Telugu expansion must be separate from the frozen v1.1 300-case denominator: a separately versioned cohort with Telugu script, code-switch/transliteration, fluent-speaker labels, conversation-level held-out isolation and per-action safety coverage. Unsupported/unknown-language support must remain visible in metrics.

## 8. Required work and approval dependencies

| Owner | Required next action | Evidence needed |
|---|---|---|
| SENTINEL | Finish exact-head PG16 validation for the one-way terminalization rule and `messages` DELETE revoke/assertion; document a separate retention/erasure design. | 79a0a7f exact-head PostgreSQL test pass; app-role DELETE false; separately approved and audited erasure path/backup handling. |
| SENTINEL + FORGE | Implement/verify local address capture/classifier/bypass before interpreter invocation. | Synthetic PostgreSQL 16 worker-pipeline tests; zero interpreter and zero `complete_json`; no PII in durable or diagnostic outputs. |
| FORGE | Ensure address-bearing or uncertain turns take local safe clarification/escalation; never fall through to an external model. | API/worker integration test over persisted inbound Message→claim→worker→completion. |
| SENTINEL | Reconcile `relayx_app` message privilege and design a separate audited retention/erasure lane. | PG16 privilege test, role/grant design, controlled delete/crypto-erasure evidence, backup/restore and audit proof. |
| ORCHER / owner | Decide retention by data category, legal holds, backup handling, permitted metadata-only legacy inventory, encryption/key custody and erasure authority. | Written owner decisions; no broad app DELETE as substitute. |
| PRIVACY-REVIEW + owner / qualified reviewer | Review approved provider manifest and complete data-flow + data-processing controls. | Provider logs/retention/training, region, subprocessors, DPA/terms, deletion evidence; signed qualified privacy decision. |
| ML-EVAL + owner | Reconcile archive source identity and freeze the evaluation method. | Verified archive bytes/hash, conversation-level split, immutable adjudications, pre-registered thresholds and reproducible scorecard. |

## 9. Decision register and final status

- **OD-18 / ADDR-01:** BLOCKED — no upstream detector/capture/bypass or zero-interpreter/zero-`complete_json` PG16 proof.
- **OD-20 / external provider handling:** BLOCKED — no approved provider manifest or verified retention/training/logging/region/deletion evidence.
- **Legacy data storage and erasure:** BLOCKED — message and legacy address data protection/lifecycle incomplete.
- **Benchmark:** NOT RUN / NOT APPROVED — source bytes/hash reconciliation and accepted split/threshold/provider evidence missing.
- **M5 overall:** **HIGH PRIVACY HOLD**.
- **Provider activation:** **NOT AUTHORIZED**.
- **Production/pilot customer data:** **NOT AUTHORIZED** by this report.

A qualified independent human/privacy reviewer and the owner must make the final privacy decision. No “APPROVED” status is issued here.

## 10. Evidence index

- [PR #181 — SENTINEL containment candidate](https://github.com/Praneeth0910/RelayX/pull/181)
- [Issue #142 — PRIVACY-REVIEW detailed exact-head findings, #8114410657](https://github.com/Praneeth0910/RelayX/issues/142#issuecomment-8114410657)
- [Issue #142 — M5 follow-up, #8114539138](https://github.com/Praneeth0910/RelayX/issues/142#issuecomment-8114539138)
- [Issue #142 — message DELETE privilege finding, #8114556660](https://github.com/Praneeth0910/RelayX/issues/142#issuecomment-8114556660)
- [Issue #142 — exact-head CI/privacy recheck, #8114572578](https://github.com/Praneeth0910/RelayX/issues/142#issuecomment-8114572578)
- [Phase 1 PostgreSQL 16 CI #52073077422](https://github.com/Praneeth0910/RelayX/actions/runs/52073077422)
- [Phase 2 CI #52073077433](https://github.com/Praneeth0910/RelayX/actions/runs/52073077433)
- [Phase 0 offline CI #52073077577](https://github.com/Praneeth0910/RelayX/actions/runs/52073077577)
- [Frontend validation #52073077431](https://github.com/Praneeth0910/RelayX/actions/runs/52073077431)
- [Aggregate exact-head workflow #52073077463](https://github.com/Praneeth0910/RelayX/actions/runs/52073077463) — in progress at last review

---

*Prepared as a read-only source/evidence review. No source behavior, migration, test, dataset, provider setting, database row, secret, branch protection, runtime flag or external service was changed by this review.*
