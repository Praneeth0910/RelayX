# RelayX — Preliminary M5 Privacy Review

| Field | Value |
|---|---|
| Review role | PRIVACY-REVIEW — independent source/data-flow evidence review |
| Review date | 2026-12-27 |
| Status | **BLOCKED — NOT A PRIVACY APPROVAL / NOT A LEGAL OPINION** |
| Latest main | `2172b8b564865d9591697c6b36cdb80ccc36a773` |
| Latest SENTINEL candidate | PR #181, `a75073a15701cab4a2eb35b3a07e4ee2d9952636` |
| Coordination | [Issue #142](https://github.com/Praneeth0910/RelayX/issues/142) |
| Evidence update | [PRIVACY-REVIEW comment #8114572578](https://github.com/Praneeth0910/RelayX/issues/142#issuecomment-8114572578) |

> This report is a source-level engineering privacy assessment. It is not a qualified legal/privacy sign-off, does not authorize a provider, and does not close OD-18 or OD-20. The repository's PRIVACY-REVIEW playbook requires a human or qualified independent reviewer for final privacy approval.

## Latest checkpoint — current-main and candidate-head refresh (2026-12-27 12:45 IST)

This refresh supersedes the report's previous current-head references. Comparison of prior main `7f17e58...` to current main `2172b8b...` shows PR #182 changed only `frontend/**`; the reviewed backend data-flow paths remain byte-identical to the reviewed baseline.

- Current main: `2172b8b564865d9591697c6b36cdb80ccc36a773` (PR #182 merge).
- PR #181 current head: `a75073a15701cab4a2eb35b3a07e4ee2d9952636`; base remains `7f17e58...`, so PR #181 has not yet synced with current main.
- Current candidate migration 0018 blob: `558fe93dd22b1576adf270fae8e3ddbe9be9d4c3`; migration-test blob: `5e510d6edbcaf09a28033c29f8bedfc27343aaa3`.
- Migration 0018 now permits only PENDING→CANCELLED/EXPIRED/SUPERSEDED for legacy ADDRESS_CORRECTION rows; it rejects terminal-to-PENDING reopening and every non-status mutation. The test now includes a third synthetic proposal for PENDING→SUPERSEDED and reverse-transition rejection. This source/test-design gap is closed, but the a75073a exact-head test has not run.
- Exact-head results for a75073a: Phase 0 #52073653750 passed Ubuntu/Windows; Phase 1 #52073653787 failed at Ruff format before PostgreSQL migration/backend tests; Phase 2 #52073653779 failed at Ruff format before unit/TMS/evaluation tests; aggregate #52073653774 failed closed; Frontend #52073653757 was queued. The Windows supervisor job passed, but there is no current-head PG16 or Phase 2 pass.
- Earlier head 00bb05c was fully green: P1 821 passed/0 failed/0 skipped, P2 610 passed/10 non-PostgreSQL-lane skips plus evaluation 24 passed, P0 and Frontend passed, aggregate #52073077463 completed SUCCESS. Those results remain valid for 00bb05c only.
- FORGE has announced ADDR-01 implementation work in Issue #142 comment #8114619535: local address detection and pre-interpreter bypass across English, Hinglish, Hindi, Tamil and Telugu script/transliteration, fixed placeholder + server-derived classification, and safe static reply. This is an announced implementation plan, not source/test evidence. PR #183 remains a test-only evaluation-route change and does not implement the detector or worker bypass.
- Message DELETE remains unresolved. The current PR #181 migration-test file contains `has_table_privilege` checks for other tables but no check for `messages`; no `REVOKE DELETE ON messages` or separate retention role was found in the candidate diff.

M5 remains HIGH PRIVACY HOLD. Do not carry the 00bb05c green CI receipts to a75073a or treat announced ADDR-01 work as delivered until the implementation and independent PG16 worker/API-path tests exist.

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

| Check | Exact run | Result |
|---|---|---|
| Phase 1 backend + PostgreSQL 16 | [#52073077422](https://github.com/Praneeth0910/RelayX/actions/runs/52073077422) | PASS — 821 passed, 0 failed, 0 skipped, 6 warnings. PostgreSQL 16.16. |
| Real Alembic 0017→0018 legacy-address migration test | Included in Phase 1 #52073077422 | PASS — synthetic rows, real table, actual migration, mutation rejection and rejected downgrade/guard persistence. |
| Windows supervisor tests | Included in Phase 1 #52073077422 | 24 passed, 1 expected POSIX-only skip. |
| Phase 2 TMS/unit/contract/platform | [#52073077433](https://github.com/Praneeth0910/RelayX/actions/runs/52073077433) | PASS — 610 passed, 10 PostgreSQL-only skips in this non-PG lane, 1 warning. |
| Evaluation brief/pilot-pack regressions | Included in Phase 2 #52073077433 | PASS — 24 passed, 3 warnings. |
| Phase 0 offline Windows/Ubuntu | [#52073077577](https://github.com/Praneeth0910/RelayX/actions/runs/52073077577) | PASS — both operating-system suites passed. |
| Frontend validation | [#52073077431](https://github.com/Praneeth0910/RelayX/actions/runs/52073077431) | PASS — lint/typecheck/build, 24/24 Vitest files, 103/103 tests, 60/60 Playwright, npm audit zero vulnerabilities. |
| Aggregate required PR gate | [#52073077463](https://github.com/Praneeth0910/RelayX/actions/runs/52073077463) | **Historical note:** this aggregate later completed SUCCESS on `00bb05c...` only. Do not transfer that result to newer candidate heads. |

The P1 job used the migration-admin URL for Alembic and a separately created restricted `relayx_app` role for application-path tests. The Phase 2 PostgreSQL-only skips are not P1 skips; P1 itself reported zero skips.

These results establish useful candidate CI and migration evidence. They do not demonstrate ADDR-01 because PR #181 does not change the inbound redactor, worker interpreter boundary, or message encryption.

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

### 4.3 Application-role DELETE privilege on messages

Privilege-history source review found:

- Migration `0001_phase1_foundation.py`, blob `725c5df66cb452a540b338846acf09ee8e6e3177`, grants SELECT/INSERT/UPDATE/DELETE on all public tables and matching default privileges to `relayx_app`. `messages` is not in the append-only table list.
- Migration `0007_customer_chat_persistence.py`, blob `ced6d4a79c15c5ee0d9098a304465e559cfe8b3b`, adds a message UPDATE lifecycle guard but no DELETE trigger or `REVOKE DELETE ON messages`. Its explicit DELETE revokes apply to other tables.
- Migrations `0012_customer_chat_privileges.py` and `0013_customer_turn_durability.py` narrow selected evidence tables, but do not revoke DELETE on `messages`.

Therefore, based on the committed migration chain, `relayx_app` retains table-level DELETE on `messages` unless an out-of-band database grant changes it. This is a source-derived privilege finding; no live production database privileges or message rows were queried. It does not mean the customer HTTP API exposes a direct delete operation.

**Required correction:** add exact PostgreSQL privilege assertions and review application-path dependencies. Revoke app-role DELETE on message rows if no accepted runtime path needs it. A real retention system should be a separate least-privilege, auditable maintenance/crypto-erasure path, not incidental broad app-role DELETE.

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
2. Migration 0018 blocks new ADDRESS_CORRECTION rows and non-status mutation of legacy address proposal rows.
3. Migration 0018 downgrade is intentionally irreversible.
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
| SENTINEL | Add reverse status-transition guard tests; report exact-head PG16 results. | CANCELLED/EXPIRED→PENDING rejected; exact-head tests and migration behavior. |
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
