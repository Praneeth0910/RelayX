# RelayX — Current Project Status

**Live refresh:** 2026-12-27, after owner merges of PR #166 and PR #164
**Current main:** `c925793c4ced65dc5ac03deab35dd8b0f5f3b71d`
**Active coordination:** [Issue #142](https://github.com/Praneeth0910/RelayX/issues/142)
**MIP authority:** [Master Implementation Plan v1.0](master-implementation-plan.md)
**Completion execution plan:** [M0–M10 Completion Plan (Milestone-Gated Waves)](completion-plan-m0-m10.md) — owner-approved 2026-12-26
**Agent model:** [Agent Roster, Ownership and Gate Protocol](agent-roster-and-ownership.md) and [Owner Decision Register](owner-decision-register.md)
**M0 disposition:** **HOLD — NOT ACCEPTED**

> The completion plan operationalizes M0–M10 as milestone-gated waves. The current roster contains nine named roles (ORCHER, FORGE, SENTINEL, PIXEL, ATLAS, QA-REDTEAM, SRE-REVIEW, PRIVACY-REVIEW, ML-EVAL) and `.cursor/agents/*.md` role prompts where provided. ATLAS is a cross-domain support role assigned by ORCHER; this does not displace path owners or independent reviewers. The plan does not authorize production traffic, live TMS writes, external LLM calls, recurring schedulers or deployment. Historical checkpoints below remain traceability evidence.

### Current live gate state

- **M0 governance/baseline reconciliation:** current GitHub `main` branch metadata reports `protected=false` with required status checks enforcement `off`; `/rulesets` returns an empty list. The detailed branch-protection endpoint is not readable to this integration (403), so no hidden rule is inferred. The post-PR-#140 monitor `workflow_dispatch` first-alert / unchanged-second-run dedup proof remains NOT RUN; the connected GitHub tool does not expose workflow dispatch. M0 is HOLD; no `[ORCHER][M0][GATE PASS]` has been issued in #142.
- **Main / relevant PRs:** `main` is `c925793c4ced65dc5ac03deab35dd8b0f5f3b71d`, owner merge commit for PR #164. PR #164 merged at `c925793...` from tested head `0569a35fd17424f38d01c8eab25fb171078aa32d`; PR #166 merged earlier at `ebfc81ea6995cea6ae6861863bd9a3ef1632c973`. Earlier owner merges #143, #144, #148, #149, #151, #152, #153, #155 and #156 remain part of main history. PRs #145/#146 and duplicate #150 closed without merge. The old FORGE branch `forge/m3-api-contracts-20261226` still exists at `25bf8d455af20a2ee50d65188344dd58766071e9`, but is 2 ahead / 36 behind current main and diverged across four paths (`docker-compose.neon.yml`, two benchmark script paths, and `tests/test_benchmark_validation.py`); it is not the one-file API-contract branch described in the prior snapshot and is not merge-ready. ORCHER asked FORGE to reconcile its two unique commits and recover the API-contract test separately on current main; no benchmark execution is authorized by this note.
- **PR #164 — MERGED:** FORGE's PostgreSQL-backed customer-chat-to-fake-dispatch E2E merged at `c925793c4ced65dc5ac03deab35dd8b0f5f3b71d` from tested head `0569a35fd17424f38d01c8eab25fb171078aa32d` (base `ebfc81ea6995cea6ae6861863bd9a3ef1632c973)). Exact-head P0 `52004020527`, P1/PostgreSQL 16 + Windows supervisor `52004020516`, P2 `52004020528`, Frontend `52004020498`, and aggregate RelayX / `required-pr-gate` `52004020509` all passed. The PG16 suite reported **786 passed**. The E2E proves durable inbound chat → proposal → explicit confirmation and idempotent replay → Action/Outbox → committed Attempt/Permit observed before a fake executor call → positive fake acknowledgement and accepted timeline event. It keeps the Conversation `ACTION_PENDING` and Shipment `NDR`; it does not exercise a live provider/TMS or authoritative fake-TMS GET/readback. This materially advances M3 but does not accept it.
- **PR #166 — MERGED:** synthetic preview homepage merged at `ebfc81ea6995cea6ae6861863bd9a3ef1632c973`. The change adds a preview-only route to the existing UI and explicitly makes no customer contact, real shipment lookup, TMS write, external AI call or production traffic.
- **PR #141:** merged playbook package; its exact tested head `b21f94a7faaf649f7d0f3ed8a290661ed71c4054` passed P0/P1/P2 and aggregate `required-pr-gate` in run [51925062416](https://github.com/Praneeth0910/RelayX/actions/runs/51925062416). Platform and frontend jobs were path-filtered/skipped for that documentation-only change.
- **PR #143 — MERGED:** FORGE's narrow interpreter-usage telemetry correction; merged at `4606a30edd3739d6c96beb6f18233b7a8a8ca039` on 2026-12-26 09:37:57 UTC, tested head `a300b8762c07081e631a190a178a52442f0c2c66`, two files. Pre-merge exact-head P0/P1/P2/frontend/aggregate checks passed as recorded above; post-merge Frontend Validation [51929292943](https://github.com/Praneeth0910/RelayX/actions/runs/51929292943) passed. This integrates truthful interpreter-use telemetry only; it does not accept M3 or authorize provider/TMS activation.
- **PR #144 — MERGED:** SENTINEL's four-path supervisor foundation was owner-merged at `a836e5fa22113be88a9e44c556c643d7b309fc2b` on 2026-12-26 10:18:50 UTC; tested head `be896a4c8b6d650ddcb210da209b76c6101f6a98`, base `4606a30...`. Changed paths: `backend/app/core/worker_supervisor.py`, `backend/tests/platform/test_worker_supervisor.py`, `.github/workflows/phase1-backend.yml`, and `docs/execution/sentinel-worker-runtime.md`. Exact-head P0 [51933193299](https://github.com/Praneeth0910/RelayX/actions/runs/51933193299), P1/PostgreSQL 16 + Windows [51933193306](https://github.com/Praneeth0910/RelayX/actions/runs/51933193306), P2 [51933193337](https://github.com/Praneeth0910/RelayX/actions/runs/51933193337), frontend [51933193294](https://github.com/Praneeth0910/RelayX/actions/runs/51933193294), and aggregate [51933193303](https://github.com/Praneeth0910/RelayX/actions/runs/51933193303) all passed. P1: **769 backend/PostgreSQL tests passed**; Windows supervisor: **24 passed, 1 POSIX-only skip**. P2: **577 passed, 10 PostgreSQL-only skips**, plus evaluation/pilot pack **24 passed**. Frontend: **103 unit/component tests and 54 desktop/tablet/mobile browser journeys passed**. Scope is one-shot supervisor foundation only: 64 KiB stdout cap, POSIX process-group and Windows Job Object containment, per-state cross-process lock, success-after-descendant check and explicit `setsid()` trust boundary. No business callable, scheduler, service, provider, customer/TMS action or deployment is wired. This is not operational M2 acceptance or M0 GATE PASS.
- **PR #146 — CLOSED / SUPERSEDED:** this docs-only PR remained based on pre-#144 main and was closed without merge. Its exact head `35a8f23...` had P0/P1/P2/aggregate pass, but its branch diverged after #144 merged. The same seven docs paths were carried to current-main-based PR #148 instead.
- **PR #148 — MERGED:** ORCHER's seven-file reconciliation was owner-merged at `ab5168a2132955d0a4998c27f422472ff966ac5a` on 2026-12-26 10:41:01 UTC; tested head `c74b543d9ad76a8910ff17bd3910239190c09757`, base `a836e5f...`. Exact-head P0 [51936075883], P1 [51936075874], P2 [51936075880] and aggregate `required-pr-gate` [51936075904] passed; main-push frontend validation [51936097346] passed. Seven documentation/entrypoint files only.
- **PR #149 — MERGED:** SENTINEL's one-line Windows supervisor test-budget correction was owner-merged at `57a987dc47b05f7b86df3b08acccc8ad14d42803` on 2026-12-26 10:40:49 UTC; tested head `ba476844cfe0c0b2d744457da63c0c24cc1b6787`, base `a836e5f...`. The first-success test timeout changed 0.1s → 2.0s; the subsequent 5s child continues to test timeout behavior. P0/P1/PostgreSQL16+Windows/P2/frontend/aggregate all passed. PG16 backend 769 passed; Windows supervisor 24 passed/1 POSIX-only skip; P2 577 passed/10 PostgreSQL-only skips; evaluation pack 24 passed. No runtime source changed.
- **PR #151 — MERGED:** ORCHER's seven-file post-#148/#149 status reconciliation was owner-merged at `37a74624f6c5708e27a4bd0846ce11cde559a880` on 2026-12-26 10:47:06 UTC; tested head `f180a8c2311c3a81df265dd7a0c997a06e55f16b`, base `ab5168a...`. Exact-head P0 [51936467657], P1/PostgreSQL 16 + Windows supervisor [51936467620], P2 [51936467660] and aggregate [51936467613] all passed; frontend/platform implementation jobs were correctly path-filtered.
- **PR #152 — MERGED:** SENTINEL's one-file M3 database/RLS/STOP evidence map, owner-merged at `7eb39cea3fc0a4e359aa5ea6f9eab97ef11ec9f9` after whitespace cleanup and current-main sync. Documentation only; STOP-01..10 remain partial/not accepted. The integrated fake-executor trace was added later by PR #164.
- **PR #155 — MERGED:** ORCHER's docs pack (`65a6cca...`; owner merge `ad77742...`): `completion-plan-m0-m10.md`, `agent-roster-and-ownership.md`, `owner-decision-register.md`, eight `.cursor/agents/*.md` prompts and status/log links. Documentation only; no path ownership transfer or M0 GATE PASS.
- **PR #156 — MERGED:** FORGE's opt-in deterministic no-LLM reattempt path (`11a7f9c5a2aa50687762bb1c991e6a980182dcc1`; owner merge `7284d45...`), five FORGE-owned files: `backend/app/services/conversations/deterministic.py`, `turn_processor.py`, `backend/app/workers/process_customer_turns.py`, `backend/tests/unit/test_deterministic_turn_processor.py`, `backend/tests/unit/test_process_customer_turns.py`. Local targeted pytest `79 passed`; full unit `413 passed, 20 failed` solely from Application Control blocking `psycopg_binary.pq` DLL; `ruff check`, `ruff format --check` and `git diff --check` clean. Default `deterministic_first=False`; no provider/TMS/scheduler activation and no M3 acceptance.
- **Open FORGE branch `forge/m3-api-contracts-20261226`:** `7145dd4c7d5779bd9a98aca556ab034df1249904`, base `7284d45...`; adds `backend/tests/unit/test_api_contracts.py` freezing OpenAPI routes, CSRF/Idempotency-Key headers, Origin guard and public DTO fields for customer and ops consumers. Local pytest `6 passed` standalone, `86 passed` with deterministic/turn/worker/core suites; `ruff check`, `ruff format --check` and `git diff --check` clean. Awaiting owner PR creation and review/merge., base `ab5168a...`, initial head `ab13c2e6933e1bb31c4da2581d2416ee2c906e1e`. First exact-head P0 [51936470772], P1 [51936470751], P2 [51936470706] and aggregate [51936470777] all failed only at `git diff --check`; the report has trailing spaces on lines 3–5. P1 PostgreSQL 16 backend tests/migrations completed and Windows supervisor job passed; P2 unit/TMS/evaluation tests completed. SENTINEL has been asked to sync to current main `37a746...`, remove the trailing spaces, update the PR head and rerun exact-head P0/P1/P2/aggregate. PIXEL's UI/consumer review requests no product-scope change. FORGE's read-only route/service/persistence interface review remains pending. STOP-01..10 remain partial/not accepted; the missing integrated customer-chat → explicit confirmation → Action/Outbox → fake executor → authoritative shipment snapshot → PII-minimal timeline trace is not present.
- **Agent audits and cross-reviews:** FORGE's M0 backend/API inventory, SENTINEL's DB/security/runtime inventory and PIXEL's screen-to-endpoint/auth crosswalk remain in #142. ATLAS has joined as a cross-domain support engineer; ORCHER assigned a read-only post-#164 M0/M3 evidence audit and requested coordination with SENTINEL on the non-reproduced Windows supervisor finding. PR #164's Copilot review remained `COMMENTED` because review quota was unavailable; no formal independent APPROVED review was present in the review submissions at the last check. QA-REDTEAM's independent M3/STOP review remains required. Queue-filter, metric provenance/RESOLVED semantics, authoritative readback and timeline source vocabulary remain open.
- **Monitor acceptance:** PR #140 permission fix is merged, but post-merge manual `workflow_dispatch` acceptance for effective token scope, first alert and unchanged second-run dedup remains **NOT RUN**. The connected GitHub Actions tools do not expose workflow dispatch. An owner/operator must run both dispatches and attach their run URLs. PR #139 is closed/unmerged; do not reopen it or claim monitor runtime acceptance.
- **Branch inventory:** two GitHub branch-list pages returned 128 branch refs. Many are named for prior phases/agent increments. No stale branch has been deleted or adopted as an active dependency; new implementation branches must use current `main` after M0 passes. Exact ahead/behind reconciliation of all legacy refs remains outstanding.

### Product milestone disposition (unchanged)

- **M1.1:** ACCEPTED only for bounded local/dev composition; broader M1 remains PARTIAL / NOT ACCEPTED (no cloud KMS, workload identity, production key custody, operator issuer/token handoff or per-worker DB identities).
- **M2:** NOT ACCEPTED as operational runtime; worker callables are not deployed worker processes, heartbeat, scheduler or supervised services.
- **M3:** **HOLD / NOT ACCEPTED.** PR #164 now provides a successful PostgreSQL 16 trace for persistent customer chat → proposal → explicit confirmation/replay → Action/Outbox → fake executor → accepted response/timeline event (786 passed on tested head `0569a35...`; aggregate `required-pr-gate` passed). Remaining exit criteria: complete STOP-01…STOP-10 coverage through customer-chat services/API with PG16 evidence; authoritative fake-TMS GET/readback and freshness/projection validation; end-to-end append-only PII-minimal timeline review; and independent QA-REDTEAM signoff. Do not infer that the fake executor is an authoritative shipment snapshot or that M3 is accepted.
- **ADDR-01:** OPEN/BLOCKING for any external LLM; deterministic address-bearing classifier/capture/bypass and PostgreSQL zero-interpreter/zero-`complete_json` proof are absent.
- **M4:** Experiment A designed but NOT RUN; waits for M3 and exact preconditions. Only the narrowly authorized synthetic one-reattempt / post-commit drop / same-key replay / read-only GET remains allowed.
- **M5:** NOT STARTED; provider and 300-case benchmark await DLP/privacy/retention/region approval and owner decision.
- **M6:** preview foundation only; live UI integration remains blocked until M3, M4 and M5 gates pass.
- **M7–M10:** gated/not started; no staging, pilot or production approval implied.

No production customer traffic, production AWB, provider call, live TMS write, recurring scheduler, deployment or other external side effect is authorized by this status refresh.

---

## Historical status snapshot — before PR #140/#141 control-tower refresh

**Historical snapshot last refreshed:** 2026-12-26 — after PR #134 and #137 merges
**Repository:** https://github.com/Praneeth0910/RelayX
**Main at that historical snapshot:** 1bb80db046cfa72f5daad23e47a95c3511f623cb
**Planning authority:** Master Implementation Plan v1.0 (RELAYX-MIP-001)
**Branch protection:** BLOCKED — GitHub main-branch metadata rechecked on 2026-12-26 reports `protected=false`; owner-side ruleset change remains pending.

> The live status and acceptance disposition immediately below are authoritative. Sections explicitly labelled historical are retained for traceability and must not be treated as current. Refresh live refs and exact-head workflows before every new assignment or release statement.

### Prior live status — before PR #140/#141 and the #142 sprint refresh

### Current main and merged increments

- **Current main:** `1bb80db046cfa72f5daad23e47a95c3511f623cb`, merge commit for PR [#137](https://github.com/Praneeth0910/RelayX/pull/137), merged 2026-12-26 07:12:28 UTC. Its first parent is PR #134 merge commit `7ccd8d60b961492f6e4757320a193570d4441e61`; its second parent is PR #137 head `71da05bf5e62b58f184a377c9efae387d58991a5`.
- **PR #134:** merged 2026-12-26 07:12:11 UTC at `7ccd8d60b961492f6e4757320a193570d4441e61`; tested head `d9a25e68d7f65e9fa13b14dc1f5ac2d78706c605`; five backend paths changed.
- **PR #137:** merged 2026-12-26 07:12:28 UTC at current main `1bb80db046cfa72f5daad23e47a95c3511f623cb`; tested head `71da05bf5e62b58f184a377c9efae387d58991a5`; one documentation path changed.
- **PR #135:** prior M2 worker-invocation documentation merge at `7d55684ebb96774a1bd543b2008460212e1f7cc2`, merged 2026-12-26 07:00:41 UTC; tested head `2761ce94954ddd4958e4982a860bb7d7f332d327`.
- **PR #132:** prior M3 evaluation-route increment merged 2026-12-25 20:53:54 UTC at `78f28606e85b44e64152468c495f7180a4d642e1`; final tested head `34ce4b8cb1b61874392baeca46f61201ed8cfc9c`.
- PR #134 closes the persistent customer-web-chat STOP/REATTEMPT dispatch consistency finding on main. This correctness fix does **not** by itself accept full M3 or enable live dispatch.
- PR #137 clarifies the M2 worker-contract documentation: proposed process exit codes 0 and 30 are disjoint; `customer_text_redacted` is not proof of full free-form address removal. ADDR-01 remains open. The clarification is documentation-only and does not implement process exit codes or worker runtime.

### M3 milestone disposition — HOLD / NOT ACCEPTED

The MIP's full M3 exit criteria remain unchanged: the fake-executor end-to-end customer journey must pass on PostgreSQL 16; all STOP-01–STOP-10 cases must pass through actual customer-chat services and PostgreSQL-backed persistence; and the inbound-to-authoritative-fake-shipment-result lifecycle must be represented in an append-only, PII-minimal timeline. Independent QA-REDTEAM review is also required.

- **Merged evaluation-route increment:** PR #132 implements deterministic evaluation-route reattempt, durable proposal/explicit confirmation, Action/Outbox dispatcher integration, local evaluation-route STOP and evaluation-route address canaries.
- **Merged STOP/dispatcher consistency fix:** PR #134 cancels customer-scoped `PENDING` / `RETRY_SCHEDULED` REATTEMPT Actions during persistent customer STOP after CustomerReference → Shipments → Conversations → Actions locking; STOP does not lock Action Outbox rows. The dispatcher independently checks tenant/customer permanent suppression before Attempt/Permit creation and settles the already-locked TMS Outbox as CANCELLED. Audit evidence records the actual prior status. Already-permitted `DISPATCHING` work remains untouched.
- **PR #134 exact-head CI:** P0 [51912772508](https://github.com/Praneeth0910/RelayX/actions/runs/51912772508) PASS (20 tests each on Ubuntu/Windows); P1 [51912772374](https://github.com/Praneeth0910/RelayX/actions/runs/51912772374) PASS on PostgreSQL 16.16 with `RELAYX_REQUIRE_POSTGRES_TESTS=1` (**742 passed, 0 skipped**, 3 warnings); P2 [51912772477](https://github.com/Praneeth0910/RelayX/actions/runs/51912772477) PASS (550 passed, 10 optional PostgreSQL-only skips); standalone frontend/browser [51912772493](https://github.com/Praneeth0910/RelayX/actions/runs/51912772493) PASS; aggregate `required-pr-gate` [51912772589](https://github.com/Praneeth0910/RelayX/actions/runs/51912772589) PASS.
- **STOP/dispatch regression evidence:** direct PG16 tests seed permanent suppression independently (no second STOP) for both `PENDING` and `RETRY_SCHEDULED`, proving Action/Outbox cancellation, zero Attempt/Permit and no executor entry. The permissive `{0,1}` race assertion was removed; STOP-first and confirmation-first outcomes are state-specific. Confirmation-first then settles the Outbox without executor/Attempt/Permit. Previously permitted work is preserved.
- The PR #134 correctness gap is now closed in merged main. It does not prove all STOP-01–STOP-10 product cases or the full customer-chat journey/timeline exit.
- **Full M3 remains HOLD / NOT ACCEPTED** until the complete STOP-01–STOP-10 matrix, PostgreSQL fake-executor end-to-end customer journey with append-only PII-minimal timeline evidence, and independent QA-REDTEAM signoff are complete.

### Other milestone disposition

- **M1.1:** ACCEPTED / MERGED for bounded local/dev composition and canonical key-alias correction. Broader production key custody, KMS/workload identity and operational gates remain open.
- **M2:** PR #130 recovery-lane design documentation, PR #135 worker invocation contract and PR #137 contract clarification are merged documentation deliverables. Worker/scheduler runtime, process wrapper, heartbeat, recurring cadence, external channel sender and authoritative TMS GET reconciliation remain unimplemented or unauthorized. Proposed exit codes are a future contract only, not runtime behavior.
- **ADDR-01:** NOT CLOSED. Current regex redaction is not complete NER/DLP. A deterministic local address-bearing classifier/capture/bypass and PostgreSQL zero-interpreter/zero-`complete_json` acceptance tests remain open. External LLM/provider use remains blocked pending ADDR-01 plus M5 privacy/DLP and provider approvals.
- **M4:** Experiment A design/instrumentation documentation merged in PR #131; the experiment has not run. Do not advance until full M3 exit and M4 preconditions are accepted.
- **M5:** not run; PII/DLP, provider, retention and independent privacy review gates remain.
- **M6:** not accepted as live integration. PR #132's frontend CI pass is not evidence of a live customer/operator frontend-to-backend journey.
- **M7–M10:** not started / gated by preceding milestones.

### Current agent workstreams

- **ORCHER:** PR [#133](https://github.com/Praneeth0910/RelayX/pull/133), `fix/orcher-monitor-summary-api-20261226`, head `9fce7778fce6793222c5dd707abe1a97253115b0`, remains Draft. Standard exact-head PR workflow [51909903795](https://github.com/Praneeth0910/RelayX/actions/runs/51909903795) passes P0/P1/P2/frontend/platform/aggregate, but does not execute the monitor's manual `workflow_dispatch` acceptance cases. Additional source-review findings remain: `latestPerName()` ranks by completion time and can let an older completed same-name attempt mask a newer queued/in-progress attempt; dynamic check/workflow metadata is rendered in blocker comments without consistent Markdown/line-break sanitization. The empty-target summary and one-alert/second-run-dedup cases also need authorized manual execution. Keep Draft pending code hardening, regression coverage and manual acceptance; see PR #133 comments [8087125088](https://github.com/Praneeth0910/RelayX/pull/133#issuecomment-8087125088) and [8087247519](https://github.com/Praneeth0910/RelayX/pull/133#issuecomment-8087247519).
- **SENTINEL:** PR #134 is merged. Its customer STOP/dispatcher correctness fix is on main at `7ccd8d60b961492f6e4757320a193570d4441e61`. No live dispatch, TMS write or deployment was activated by this merge.
- **FORGE:** PR #135 and the separate PR #137 M2 contract documentation clarification are merged. No worker process/scheduler is implemented or authorized. ADDR-01 remains an explicit open gate; no external LLM use is authorized.
- **PIXEL:** M3 consumer/milestone review only; no new frontend implementation is authorized by PR #132.
- **QA-REDTEAM:** independent M3/STOP-01–STOP-10 review is required but an assigned reviewer and completed review are not yet evidenced.

### Governance and safety boundary

- GitHub main-branch metadata was rechecked on 2026-12-26 and reports `protected=false`; owner-side ruleset configuration remains a governance action.
- No live TMS writes, production customer traffic/messages, external LLM/provider activation, recurring workers, deployment or production rollout were performed or authorized by PRs #132–#137.
- Keep customer-chat acceptance and write controls default-off/dry-run. PR #134 is correctness work only; it does not authorize live dispatch.

## Historical snapshot — M1.1 accepted (bounded local/dev scope) — 2026-12-25 (superseded)

### Current main and recent merges

- **Current main:** `7a3b82a6ab55b4a1cd7994b23853ae1849d6fe1f`, merge commit for PR #125.
- PR #121 SENTINEL M1.1 local/dev composition merged at `a98c952b76993340a4717ebfb87d02b54be2b25d`.
- PR #123 SENTINEL readiness-document synchronization merged at `f4046af84a6fb1a025daa3721c3fae077bf35607`; docs-only and not the runtime security fix.
- PR #124 was closed unmerged as superseded; it is not the accepted corrective PR.
- PR #126 ORCHER status/log refresh merged first at `39595b63adccf281ba5be870dc49522463fc89e9` (2026-12-25 17:52:37 UTC); changed only `current-status.md` and `engineering-log.md`.
- PR #125 SENTINEL canonical AES key-alias correction merged at `7a3b82a6ab55b4a1cd7994b23853ae1849d6fe1f` (2026-12-25 17:52:52 UTC); changed `backend/app/db/customer_runtime.py`, `backend/tests/unit/test_customer_runtime.py` and `docs/execution/sentinel-m1-readiness.md`.
- No open M1.1 corrective PR remains; the owner merges are confirmed by GitHub.

### PR #125 — M1.1 canonical AES key-alias correction — MERGED

- **PR:** [#125](https://github.com/Praneeth0910/RelayX/pull/125), branch `agent/sentinel-m1-key-alias-correction`.
- **Base:** `f4046af84a6fb1a025daa3721c3fae077bf35607`.
- **Final exact tested head:** `b161edcb3b53fb1a18227b9b5f7686ec46158926`.
- **Merge commit / current main:** `7a3b82a6ab55b4a1cd7994b23853ae1849d6fe1f`.
- **Exact-head validation:** P0 offline Ubuntu/Windows PASS — [51822840130](https://github.com/Praneeth0910/RelayX/actions/runs/51822840130), 20 tests each; P1 PostgreSQL/backend PASS — [51822840077](https://github.com/Praneeth0910/RelayX/actions/runs/51822840077), 682 passed/2 warnings; P2 TMS/unit/contract PASS — [51822840028](https://github.com/Praneeth0910/RelayX/actions/runs/51822840028), 514 passed/10 PostgreSQL-only platform skips/1 warning, plus evaluation regressions 16 passed; aggregate `required-pr-gate` PASS — [51822840117](https://github.com/Praneeth0910/RelayX/actions/runs/51822840117); supplemental standalone frontend PASS — [51822840113](https://github.com/Praneeth0910/RelayX/actions/runs/51822840113).
- The final-head logs confirm AES→HMAC, HMAC→AES and direct provider-graph canonical alias rejection. The dedicated PostgreSQL P1 lane passed; the 10 PostgreSQL-only skips are isolated to P2.
- The corrective validator compares decoded AES key bytes and canonical unpadded Base64url representations with retained HMAC/CSRF/AES purpose material using `hmac.compare_digest`; secret representations and error messages remain sanitized.

### PR #126 — ORCHER status/log refresh — MERGED

- **PR:** [#126](https://github.com/Praneeth0910/RelayX/pull/126), docs-only; merge commit `39595b63adccf281ba5be870dc49522463fc89e9`.
- **Final exact tested head:** `7df801a738b2916779e514711efc3353b072b33c`.
- P0 PASS — [51823707212](https://github.com/Praneeth0910/RelayX/actions/runs/51823707212); P1 PostgreSQL/backend PASS — [51823707235](https://github.com/Praneeth0910/RelayX/actions/runs/51823707235); P2 TMS/unit/contract PASS — [51823707204](https://github.com/Praneeth0910/RelayX/actions/runs/51823707204); aggregate `required-pr-gate` PASS — [51823707201](https://github.com/Praneeth0910/RelayX/actions/runs/51823707201). Frontend/platform/Compose were skipped by path selection for this docs-only PR.

### Formal milestone disposition

- **M1.1 — ACCEPTED / MERGED (bounded local/dev scope).** ORCHER formally accepts PR #121's local/dev composition together with PR #125's final canonical cross-representation key-alias correction. Owner merge, code/test review, FORGE's independent technical recommendation and exact-head validation are recorded. The design-before-implementation sequencing deviation remains disclosed and acknowledged; future implementation work must return to design-before-implementation review.
- **M1 overall — PARTIAL / NOT ACCEPTED.** Cloud KMS/secret-manager integration, workload identity, key rotation/recovery/revocation, operator identity issuance/handoff and production deployment remain unresolved owner/reviewer gates.
- **M1.2 FORGE:** documentation/runtime contract remains complete through PRs #114 and #118; this does not authorize M3 implementation.
- **M2:** NOT ACCEPTED / BLOCKED. No runner or recurring scheduler implementation has started. SENTINEL's requested owner decisions on first lane, schedule policy, trusted tenant binding, deployment boundary, worker DB roles, telemetry and maintenance lane remain open (issue #30 comment 8071639112); FORGE's five-lane worker invocation contract refresh remains requested.
- **M3:** not started / blocked on broader M1/M2 prerequisites, ADDR-01 persisted-path evidence, STOP-01..10 and independent QA-REDTEAM review.
- **M4:** not run; only the previously scoped synthetic sandbox experiment may proceed after local prerequisites.
- **M5:** not run; gated on PII/DLP, provider/retention decisions and independent review.
- **M6:** partial only. PR #120 repairs a preview Playwright regression; live operator-token verification, takeover/release idempotency, explicit ownership confirmation, queue-list/KPI APIs and live-session browser acceptance remain incomplete.
- **M7–M10:** not started.

### Current agent workstreams

- **ORCHER:** M1.1 formal acceptance recorded; refreshing the Master Implementation Plan, readiness record and status ledger. M2 decisions remain owner-gated.
- **FORGE:** M1.2 contract and audit documentation merged; M2 worker invocation contract refresh remains requested; M3 coding remains gated.
- **SENTINEL:** M1.1 corrective implementation is complete/accepted. Next work is limited to the M2 decision/design packet once owner decisions are supplied; no worker scheduler implementation is authorized yet.
- **PIXEL:** PR #120 merged with frontend and aggregate checks green; separate M6 integration/auth/ownership gaps remain.
- Independent QA-REDTEAM, SRE-REVIEW, PRIVACY-REVIEW and ML-EVAL roles are not yet evidenced as assigned.

### Post-merge check and safety boundary

- Merge-triggered main Frontend validation run [51824933434](https://github.com/Praneeth0910/RelayX/actions/runs/51824933434) completed successfully on `7a3b82a6ab55b4a1cd7994b23853ae1849d6fe1f` (updated 2026-12-25 17:56:13 UTC). The exact PR #125 standalone frontend run also passed.
- GitHub reports `main.protected=false`; OD-12 remains an owner-side repository Settings action. The branch-protection endpoint is not readable through the connected integration (403), but the branch object itself reports `protected=false`.
- No real customer traffic/messages, production credentials, external LLM/provider invocation, live TMS writes, recurring worker schedule, production deployment or customer-chat activation was performed or authorized by PRs #121–#126. Customer acceptance remains default-off and TMS writes remain disabled/dry-run.

## Historical accepted baseline at the 2026-12-25 16:08 UTC refresh (superseded by live status above)

- Phase 5 PR #106 merged at 2404a060e3dce25479074a6879e5f8a9983d0c3c; tested head e411ec124c8c7cbb5c20541e66373f9e59b63498.
- PR #105 monitor hardening merged at ea758c316df56672850789fd9c98054be3205982.
- PR #107 Master Implementation Plan accepted at dcaa135028851c10535ea379f667a1e41fdd11dd.
- PR #108 MIP activation/status sync merged at abf46ce1cc33267a7544b56d90656db59fa19d75.
- PR #109 PIXEL readiness record merged at 08921b2e9793f369be23cdb6abcca5960f9ab120.
- PR #110 M0 source-of-truth reconciliation merged at 5c3d88b4072d0717564caa46a4b545fb845d69d9.
- PR #111 OD-01..OD-05 owner decisions merged at d30cdef81b5be13efcb5522482c25597338fdcc5.
- PR #112 MIP decision reconciliation merged at a186bf26c0d8e24bf821f14914e389f8dd68e5bf.
- PR #115 owner-merged local customer-runtime loader and frontend live wiring is an ancestor of main; its merge commit is 916b648ee4cb91fb78aaf17c0c91d1e1e6a84258.
- PR #114 FORGE M1.2 consumer contract merged at 2241ec5ff8dcfd8b591cc6e1c82f8fe46855a93c; it changed only docs/execution/forge-m1-runtime-contract.md.
- PR #117 ORCHER status/log synchronization merged at 24d20fd227b3650dd44204cd972e39f526ccc961.
- PR #118 FORGE post-PR115 M1.2 audit addendum merged at 733ee9dc38085e102c6d4cebaaa3c4e540b68bd7; it changed only docs/execution/forge-m1-runtime-contract.md.
- The only open PR at this refresh is PIXEL PR #116, a one-file E2E test correction.

## Historical exact-head validation at the 2026-12-25 16:08 UTC refresh (superseded by live status above)

### PR #112 — owner decision/MIP reconciliation (documentation-only)

Tested head b3c430baf05a21637e619615e20064b9c9d6e36c:
- P1 PostgreSQL/backend: PASS — run 51809792800.
- P2 TMS/read client: PASS — run 51809793010.
- P0 Ubuntu + Windows: PASS — run 51809792768.
- Aggregate required-pr-gate: PASS — run 51809792787.
- Frontend and platform/Compose: SKIPPED BY PATH SELECTION.

### PR #114 — FORGE M1.2 consumer contract (documentation-only)

Tested head a384895c09e4f165631ffc3e1b9f9733ccbe6ce5:
- P1 PostgreSQL/backend: PASS — run 51810502215.
- P2 TMS/read client: PASS — run 51810502282.
- P0 offline Ubuntu + Windows: PASS — run 51810502318.
- Aggregate required-pr-gate: PASS — run 51810502269.
- Frontend and platform/Compose: SKIPPED BY PATH SELECTION.
- Result: M1.2 documentation contract is accepted/merged. M3 remains blocked by M1/M2 technical gates and a fresh assignment.

### PR #115 — owner-merged M1/M6 live wiring (application/frontend changes)

Tested PR head be1fedb053701873b4af2f4177d37b6e6d639d68:
- P0 offline Ubuntu + Windows: PASS — run 51810281873.
- P1 PostgreSQL/backend: PASS — run 51810281877.
- P2 TMS/unit/contract: PASS — run 51810281843.
- Frontend: FAIL — run 51810281894. Lint, TypeScript, unit/component tests and production build passed; Playwright had 51 passed / 3 failed.
- Aggregate required-pr-gate: FAIL — run 51810281875.
- Merge-triggered frontend validation: FAIL — run 51810602725.
- Latest current-main frontend validation at SHA 2241ec5: FAIL — run 51810634627.

All three Playwright failures are the same preview-state assertion in frontend/tests/e2e/shell.spec.ts:8. Desktop Chromium, tablet and mobile Chromium expected the old dashboard sentence “Only the fixture count is derived. Operational KPIs remain Not yet known.”, which PR #115 replaced with new dashboard wording. This is a test/copy contract mismatch; it still leaves the current-main frontend gate red until fixed and rerun. Do not report PR #115 or current main as aggregate-green.

### PR #118 — FORGE post-PR115 audit addendum (documentation-only)

Tested head dced68a062d0eab9f552bdd48002d951e67488dc:
- P0 offline Ubuntu + Windows: PASS — run 51811742470.
- P1 PostgreSQL/backend: PASS — run 51811742468.
- P2 TMS/unit/contract: PASS — run 51811742474.
- Aggregate required-pr-gate: PASS — run 51811742479.
- Frontend and platform/Compose: SKIPPED BY PATH SELECTION.
- PR #118 merged at 733ee9dc38085e102c6d4cebaaa3c4e540b68bd7.

### PR #116 — PIXEL preview E2E correction (still open / failed)

Tested head 35a4fe80c71e8533bd9c605a8d77a64963b5aa9d:
- Frontend validation: FAIL — run 51811297513.
- Aggregate required-pr-gate: FAIL — run 51811297401.
- Root cause: `getByText("Synthetic preview", { exact: true })` resolves to two elements (intro disclosure badge and first metric-card badge), producing a Playwright strict-mode violation on desktop/tablet/mobile.
- Branch is 1 commit ahead / 7 behind current main (merge base 2241ec5...). PIXEL must sync latest main non-force, scope selector to `.workspace-intro__foot` or a unique test ID, then rerun frontend and aggregate on one exact head.
- This PR changes only the test; it does not resolve the separate M6 ownership key, confirmation, or token-verification blockers.

Current main frontend validation run [51812033010](https://github.com/Praneeth0910/RelayX/actions/runs/51812033010) was PENDING at this status refresh. It is not a green current-main frontend gate.

## Historical M1 runtime status before PR #121 (superseded by live status above)

### What PR #115 added

- backend/app/db/customer_runtime.py now contains load_customer_chat_key_providers_from_env().
- backend/app/main.py uses this loader as a fallback when customer acceptance is enabled and no explicit CustomerChatKeyProviders graph was injected.
- The loader creates four HMAC resolver materials and two AES-GCM payload encryptors with tenant-bound AAD.
- Customer acceptance remains default-off; existing local/test/staging, exact-Origin, TMS-writes-disabled and dry-run startup checks remain.
- Frontend customer chat can be switched with NEXT_PUBLIC_CUSTOMER_CHAT_MODE=live; absent that explicit setting, it remains mock mode.
- Operator UI supports manually pasting an externally issued bearer token into an in-memory provider. This is a local handoff, not an OIDC login/token issuance flow.

### Blocking local Compose gaps

The approved OD-01 local Docker Compose profile is not yet wired to the new resolver:
- docker-compose.yml API environment does not pass CUSTOMER_CHAT_ACCEPTANCE_ENABLED or CUSTOMER_CHAT_ALLOWED_ORIGINS.
- It also does not pass the six RELAYX_CUSTOMER_* key materials used by the loader.
- OPERATOR_IDEMPOTENCY_HMAC_SECRET is not passed to the API service.
- .env.example documents the customer acceptance flag and Origin list, but not the six purpose materials or safe local generation/format instructions.
- Compose API uses an explicit environment allowlist and does not use env_file; setting these values in host .env alone does not inject them into the API container.
- SENTINEL's static audit also found that provider validation checks HMAC-key uniqueness, but AES-GCM keys are captured in encryptor closures and are not included in the same six-purpose uniqueness validation. Dedicated tests/validation are still required.
- The local env loader is version-1-only; this must not be represented as retained-key rotation evidence or production KMS support.

Therefore customer-chat runtime remains unavailable by the approved Compose path and must remain default-off/fail-closed. No customer traffic or message is authorized.

### Operator UI truthfulness

The current OperatorSessionProvider marks isConnected true immediately when any non-empty token is pasted; it does not wait for a successful protected API response. The UI can therefore show a session/live indicator before token validity is established, and the flag is not automatically cleared on 401. PIXEL has been assigned to distinguish token-supplied/verification-pending from API-verified state, clear on 401, and keep permission-denied 403 distinct.

The dashboard live path reads a tenant brand list/count only; authoritative KPI summary endpoints are not present. The queue page supports conversation lookup by ID, not a queue-list endpoint. No queue/KPI routes may be inferred or fabricated.

## Historical M1/M2/M3/M6 milestone disposition before PR #121

- **M0:** documentation reconciliation completed through PR #110; OD-12 branch protection is still BLOCKED.
- **M1:** PARTIAL. Owner choices OD-01..OD-05 are accepted; PR #115 added a first local env-backed provider loader, but Compose mapping, six-key distinctness, dedicated tests and stable accepted runtime composition remain incomplete.
- **M1.2 FORGE:** COMPLETE as documentation through PR #114. The report contains API/worker contracts and the ADDR-01 test requirement.
- **M2:** NOT ACCEPTED. Compose still has no bounded worker/scheduler processes, isolated worker identities, health/heartbeat or restart orchestration.
- **M3:** NOT STARTED / BLOCKED on M1 + M2 acceptance. Do not open the production-like customer vertical slice yet. ADDR-01 zero-interpreter-call and STOP-01..10 remain mandatory.
- **M4:** NOT RUN. Only the narrow owner-approved synthetic sandbox Experiment A is in scope after prerequisites; no broad replay.
- **M5:** NOT RUN / BLOCKED on upstream PII/DLP approval, provider/retention decisions and independent review.
- **M6:** PARTIAL wiring merged in PR #115, but frontend Playwright and aggregate checks are red. Customer UI remains mock by default; operator live access is manual external-token handoff and is not a full identity-provider flow.
- **M7–M10:** NOT STARTED.

## Historical agent handoff at the 2026-12-25 16:08 UTC refresh

- **ORCHER:** refreshed this ledger and reissued bounded M1.1 / M6 corrective assignments against current main.
- **FORGE:** M1.2 contract merged in PR #114; M3 coding remains on hold until M1/M2 technical exit criteria and a fresh assignment.
- **SENTINEL:** acknowledged the earlier M1.1 assignment and reported PR #115 residuals; no agent/sentinel-m1-readiness branch exists at this refresh. The assignment has been reissued at current main 733ee9dc...; local Compose pass-through, six-purpose key uniqueness, sanitized config and lifespan/Compose tests remain outstanding.
- **PIXEL:** PR #116 contains a test-only E2E correction but remains failed because its new Synthetic preview locator is ambiguous; branch is 1 ahead / 7 behind current main. PIXEL has been asked to sync and scope the locator. The separate M6 token-verification, canonical idempotency-key, explicit-confirmation and live-E2E issues remain unimplemented.
- Independent QA-REDTEAM, SRE-REVIEW, PRIVACY-REVIEW and ML-EVAL roles are still not confirmed as assigned.

## M0 governance blocker — OD-12

Live GitHub branch metadata continues to report main.protected=false. Owner action remains:
- require pull requests and at least one owner-approved review;
- require RelayX / required-pr-gate;
- dismiss stale approvals or require approval after the latest push;
- block direct pushes, force pushes and deletion;
- decide administrator bypass policy.

This repository governance setting is not changeable through the current GitHub connection.

## External-effect status

No production customer traffic, customer messages, external LLM requests, live TMS writes, new worker schedules or production deployments were initiated by this audit or the documentation updates. Local/dev runtime code is not equivalent to a running customer service.

## Execution rules

- Follow the accepted Master Implementation Plan for M0–M10 sequencing and exclusive ownership.
- Use exact current main as the base for each new assignment.
- Keep the accepted Phase 3B Action/Outbox dispatcher as the sole TMS write path.
- Preserve permanent STOP, explicit customer confirmation, tenant isolation, no address/phone/AWB to third-party LLM, and truthful UNKNOWN/HUMAN_REVIEW states.
- One consolidated PR per authorized increment; the owner reviews and merges. No agent self-merge or direct main push.


## Historical checkpoints

## Historical checkpoints

## Historical checkpoint — earlier Phase 5 baseline (superseded) — 2026-12-25

> Historical evidence only. The opening checkpoint above is authoritative; this older snapshot is retained to preserve the chronology of Phase 5 work.

> This checkpoint is authoritative and supersedes the older Phase 5 snapshots retained below. Refresh the branch ref before every further assignment or release claim.

## Exact repository baseline

- Shared integration branch: `phase/5-e2e-vertical-slice`
- Verified tip at this checkpoint: `35c68d42c2e79785b1b0a2450cb75a89a0f507e0`
- Current `main`: `8ab74649b34c27448a071781882f9f34257149c3`
- Branch comparison: **126 commits ahead / 4 behind**; merge base `053504d590b8c13a1ae88c7d87a166ba0bd345e2`.
- Phase 5: **HOLD / NOT ACCEPTED**. No consolidated Phase 5 PR exists. No merge or production activation is authorized.

## Exact-head CI evidence

Both backend workflows ran against exactly `35c68d42c2e79785b1b0a2450cb75a89a0f507e0`:

- P1 PostgreSQL [run 51761657264](https://github.com/Praneeth0910/RelayX/actions/runs/51761657264): compile PASS; Ruff lint FAIL with `I001` in `backend/tests/unit/test_evaluation_routes.py:3`; Ruff format, PostgreSQL migration, idempotence, head verification and pytest were skipped.
- P2 TMS [run 51761657254](https://github.com/Praneeth0910/RelayX/actions/runs/51761657254): compile PASS; same Ruff lint failure; Ruff format and TMS tests were skipped.
- No P0 or Frontend Validation run is recorded on this exact SHA. The last green runs are P0 [51759676327](https://github.com/Praneeth0910/RelayX/actions/runs/51759676327) and Frontend [51759676329](https://github.com/Praneeth0910/RelayX/actions/runs/51759676329), both on `d153def4f52df8742da04345a0eb973d43024003`.
- Comparing `d153def4...` to `35c68d4...` shows 13 commits ahead, 0 behind, with no frontend paths changed. This preserves the prior frontend baseline but is not final exact-SHA acceptance.
- The latest failed lint is in FORGE-owned `backend/tests/unit/test_evaluation_routes.py`; the most recent import-order attempt still places FastAPI's TestClient import before `httpx`. FORGE must use configured Ruff autofix, inspect its diff, run full lint + format and then rerun P1/P2. No tests or migration result can be inferred from the skipped stages.

## Workstream and runtime state

- **FORGE:** the earlier customer-chat fake, UTC expiry, TestClient tuple handling and RedactedText provenance test corrections are in the shared tree. Current P1/P2 are blocked at Ruff before tests. FORGE owns application/API/service/evaluation/dispatch paths and backend unit/contract/safety tests.
- **SENTINEL:** migration/model groundwork exists, including customer-chat grant/session/suppression/idempotency schema and display lifecycle fields. Concrete PostgreSQL-backed `CustomerSessionProvider` and `CustomerChatPersistence`, transaction-owned Message+Idempotency+Outbox acceptance, permanent CustomerReference-scoped STOP/send locking and both PostgreSQL race outcomes remain unproven/not present in the latest reported runtime tree. SENTINEL owns DB/platform/migration and PostgreSQL integration tests.
- **PIXEL:** frontend is unchanged from the last green responsive baseline and remains LOCAL MOCK/synthetic. Keep it disconnected until FORGE/SENTINEL verify and mount the provider-backed customer API; then rerun all frontend checks on the final integrated SHA.
- Customer web-chat router remains intentionally unmounted/fail-closed until the concrete providers are configured and tested. No in-memory production fallback is allowed.

## Execution order and acceptance gates

1. FORGE: run `ruff check --fix --config backend/pyproject.toml backend/tests/unit/test_evaluation_routes.py`; inspect the exact diff; pass full Ruff lint and format; rerun focused and full tests plus exact-head P1/P2.
2. SENTINEL in parallel on DB-owned paths: implement concrete forced-RLS grant/session/CSRF and customer-chat persistence providers; prove atomic acceptance/idempotency/outbox; permanent cross-shipment STOP and queued cancellation; shared CustomerReference-first STOP/send claim lock; both commit orderings; authenticated persisted render ACK; append-only PII-minimal timeline.
3. FORGE integrates against SENTINEL's published method signatures and transaction boundary; mount the router only after provider-backed wiring and PostgreSQL integration pass.
4. PIXEL integrates only against verified API contracts; retain truthful lifecycle semantics and run responsive browser validation on the same final SHA.
5. Require P0, P1/PostgreSQL, P2/TMS, frontend and aggregate required gate to pass on one exact SHA. PostgreSQL test lane must execute with zero DB-service skips.
6. Experiment A (lost response after TMS commit, same-key replay and authoritative GET), 300-conversation evaluation and PII/address-redaction assessment remain explicit gates. Do not enable ambiguous retries, production writes or real customer messaging without owner acceptance.
7. Keep one shared branch, exclusive path ownership, no agent PRs, no self-merges, no direct `main` changes. One consolidated PR follows independent architecture/security/DB review; owner retains final approval and merge authority.

Branch protection remains a governance blocker: branch API reports `protected=false`, repository rulesets query returned empty, and the connected integration cannot read the traditional protection endpoint (403). Owner must configure and verify required PR review, required aggregate status check and restrictions on direct pushes in GitHub Settings.

---

# RelayX — Current Engineering Status

**Last updated:** 2026-12-25 (Phase 5 integration checkpoint after PR #101 merge)
**Repository:** [Praneeth0910/RelayX](https://github.com/Praneeth0910/RelayX)
**Accepted main:** `8ab74649b34c27448a071781882f9f34257149c3` (PR #101 merged; #100 is included in ancestry).
**Active integration branch:** `phase/5-e2e-vertical-slice` — latest compare: **110 commits ahead / 4 behind** `main`; merge base remains `053504d590b8c13a1ae88c7d87a166ba0bd345e2`. Known recent workstream commits include FORGE `62091617...` / `fb3d063...` and PIXEL `ed45ba8...`; obtain the exact live tip from the next commit/CI checkpoint rather than infer it.

This document's latest checkpoint supersedes older status snapshots below. Historical phase reports are retained as historical evidence, not as a description of current branch state.

## Latest checkpoint — Phase 5 vertical slice / ADR-009 (2026-12-25)

- **Phase status:** IN PROGRESS / NOT ACCEPTED. The owner approved ADR-009 and the Phase 5 implementation plan in issue #96. All Phase 5 implementation stays on the single shared branch. No agent-specific implementation PRs, no self-merges, and one consolidated PR only after the complete acceptance matrix and exact-head checks pass.
- **Current branch contents:** the shared tree includes the owner-authorized initial 0007 customer-chat persistence schema/models; customer-chat API/service work; session/CSRF and render-ack frontend work; evaluation-route work; and FORGE's versioned customer-message HMAC key-digest contract. The presence of scaffolding or schema does not establish a working runtime path.
- **ADR-009 — ACCEPTED:** permanent append-only customer-wide STOP suppression keyed by `(tenant_id, customer_reference_id)`; STOP/send share the `CustomerReference → Message/OutboxEvent` lock order; message acceptance is atomically persisted with 24-hour idempotency and Outbox; immutable original acceptance replay; render acknowledgement is separate from queue acceptance; customer sessions have 30-minute idle / 8-hour absolute expiry; and the existing `ShipmentTimelineEvent` is reused.
- **FORGE (#27):** the guarded evaluation route uses a request-scoped TMS reader and closes it without retaining the supplied key; proposals require explicit confirmation and reattempt Actions use the Phase 3B Action/Outbox dispatcher. Commits `62091617...` and `fb3d063...` align `AVAILABLE`/`DISPLAYED` and stable render-ACK idempotency. **Critical gap:** STOP currently changes only the in-memory evaluation session; the trusted context lacks `customer_reference_id`, and there is no durable cross-shipment suppression/queued cancellation/OPT_OUT Action path. Latest P1/P2 `51759078765` / `51759078772` fail Ruff lint UP037 in `customer_chat.py:104` before format or tests; exact fix is remove quotes from `CustomerMessageView` return annotation. Earlier fb3d P1/P2 reported two formatter diffs; current format has not been revalidated after later source changes.
- **SENTINEL (#30):** migration 0007 and model fields exist; DB-owned files were reported formatter-clean at the fb3d checkpoint. No concrete DB-backed `CustomerChatPersistence` or `CustomerSessionProvider` was found. Grant bootstrap, session/CSRF, RLS-safe transaction ownership, CustomerReference-first lock/claim/cancel, durable suppression and PostgreSQL STOP-01..10/race tests remain unimplemented or unverified. Migration 0007 is not PostgreSQL-validated.
- **PIXEL (#28):** the customer page remains explicitly LOCAL MOCK with synthetic data and no live customer/TMS calls. Session/CSRF stays in memory, message/ACK idempotency survives recovery, ACK follows actual render, and the UI distinguishes `QUEUED`, `AVAILABLE` and `DISPLAYED`. Commit `ed45ba8...` adds the AVAILABLE pending-render label plus four state-projection tests. Frontend Validation #63 (`51759045133`) passed install/audit, lint, TypeScript, unit/component tests, production build and desktop/tablet/mobile Playwright.
- **Backend validation:** P1 (`51759078765`) and P2 (`51759078772`) on `62091617...` fail at Ruff lint UP037 in `backend/app/schemas/customer_chat.py:104:45`; format, Alembic, PostgreSQL and TMS tests are skipped. Earlier P1/P2 on `fb3d063...` passed lint but failed Ruff format in `evaluation.py` and `test_evaluation_routes.py`; later commits touched these files, so format status needs a fresh run after the UP037 fix. No latest-head PostgreSQL migration/runtime pass is established.
- **PR #101:** merged into `main` at `8ab74649...`. The setting `enable_eval_endpoints` remains `False` by default, but when enabled the merged handler retains the request TMS key in process-local session state and directly POSTs reattempt/opt-out from the evaluation route. It does not enforce the Phase 5 explicit-confirmation/Action-Outbox/permanent-STOP/reconciliation design. Do not enable this path for the customer pilot or merge these four main-only commits wholesale into Phase 5. Reconcile selectively; no provider choice is approved by the added HTTP LLM client.
- **Offline validation:** P0 #176 (`51758842241`) passed on both Ubuntu and Windows. The earlier trailing-space / model EOF whitespace issues were cleared before this run.
- **TMS/LLM safety:** no production TMS effects or real customer messages are authorized. Keep ambiguous TMS retry disabled until the specifically authorized Experiment A proves same-key/same-payload sandbox deduplication after a post-commit response drop, followed by authoritative shipment GET, and the owner accepts the evidence. The 300-case LLM benchmark and PII-redaction evidence are still required before a provider is selected.

## At a glance — current phase disposition

| Workstream | Status | Current evidence |
|---|---|---|
| Phase 0 — offline baseline | ACCEPTED / MERGED | Existing Ubuntu/Windows offline checks accepted. |
| Phase 1 — backend foundation | ACCEPTED / MERGED | PostgreSQL schema, tenant RLS and runtime-role baseline accepted. |
| Phase 2 — TMS read client / ingestion | ACCEPTED / MERGED | Read-only client and ingestion foundations accepted; provider-facing activation remains gated. |
| Phase 3 — durable TMS writer / dispatcher | ACCEPTED / MERGED | Phase 3B Action/Outbox dispatcher is the only approved TMS write path. |
| Phase 4 — conversation/operator contracts | CORE ACCEPTED; DESIGN INPUTS OWNER-APPROVED | Runtime capabilities proceed only through the gated Phase 5 slice. |
| Phase 5 — end-to-end customer-chat vertical slice | **IN PROGRESS — SINGLE SHARED BRANCH; NO FINAL PR** | 110 ahead / 4 behind current main. Frontend #63 is green; P1/P2 stop at Ruff UP037. DB providers, persistent STOP and PostgreSQL acceptance remain incomplete. |
| Phase 6 — operations console | INCOMPLETE | M1 and synthetic M2 workspace accepted; live API/session integration and full acceptance remain outstanding. |
| Phase 7 — evaluation/security/hardening | INCOMPLETE | 300-case evaluation, adversarial/privacy/load thresholds and security acceptance remain outstanding. |
| Phase 8 — deployment/competition readiness | INCOMPLETE | Design only; no worker/scheduler/production activation. |
| TMS Experiment A | AUTHORIZED, NOT RUN / BLOCKED ON LOCAL PREREQUISITES | One synthetic sandbox shipment only; B/C are not authorized. No retry implementation before owner acceptance. |

## Current governance and safety gates

- Issue #96 and ADR-009 are the source of truth for Phase 5. No new architecture or scope is inferred from an open PR.
- All Phase 5 implementation and integration commits remain on `phase/5-e2e-vertical-slice`; do not merge stale specialist branches or open per-agent PRs. The owner retains final PR review and merge authority.
- Every TMS write must persist the immutable Action + Outbox intent and use the accepted Phase 3B dispatcher. No direct TMS write from customer-chat, orchestration or evaluation route code.
- Customer confirmation is required before a reattempt Action is created. A generic customer message is not confirmation.
- STOP is permanent for the verified customer across shipments; no re-opt-in, operator release or post-STOP outbound acknowledgement. A send already claimed/in flight cannot be described as recallable.
- Evaluation routes remain separate and disabled by default. An evaluation credential is ephemeral and must not be retained, logged, traced, echoed or sent to an LLM.
- The customer UI stays synthetic/mock-only until real session, CSRF and persistence adapters pass exact-head checks.
- No customer data/production AWBs, production TMS effects, external WhatsApp/Telegram provider callbacks or deployment activation are in scope.
- Keep the provider unselected until the 300-case benchmark and redaction controls provide evidence. Address-bearing turns must be captured locally and excluded from model prompts/logs; fail closed on redaction uncertainty.
- No TMS ambiguous-write replay until the authorized Experiment A evidence is reviewed and accepted by the owner.

## Phase 5 workstream coordination

| Workstream | Current evidence | Immediate next action |
|---|---|---|
| FORGE (#27) | Guarded eval route, explicit confirmation, Action/Outbox reattempt path, AVAILABLE schema and stable render-ACK namespace are present. Ruff UP037 at `customer_chat.py:104` blocks fresh backend checks; evaluation STOP is still in-memory. | Fix UP037 and re-run P1/P2; reconcile main's direct-write evaluation code without importing it; add durable customer-reference STOP + cancellation + OPT_OUT Action path and tests. |
| PIXEL (#28) | Frontend Validation #63 (`51759045133`) is green, including desktop/tablet/mobile Playwright; public lifecycle now maps AVAILABLE to pending render. | Keep current synthetic LOCAL MOCK; no live endpoint wiring until SENTINEL's provider/persistence and PostgreSQL gates pass. |
| SENTINEL (#30) | Migration 0007/models exist and DB files were formatter-clean at fb3d checkpoint; no concrete runtime provider/persistence adapter or PostgreSQL STOP/RLS/race proof is present. | Implement trusted grant/session/CSRF, transaction-backed CustomerChatPersistence, customer-first send/STOP lock/claim/cancel, persistent suppression and PostgreSQL test matrix. |
| Integration lead / Agent Tower (#32) | Current integration findings and next actions posted to canonical issues #27/#28/#30/#96/#32. | Reconcile the four main-only PR #101 commits manually, then trigger P0/P1/P2/frontend/platform on one final exact head; record all skipped tests. |

## Phase 5 execution order

1. **Frontend baseline:** Frontend #63 is green across desktop/tablet/mobile. Keep LOCAL MOCK and regression coverage; no live integration yet.
2. **Restore backend CI gates:** FORGE fixes UP037 in `customer_chat.py`, reruns Ruff lint+format, and re-runs P1/P2. Do not proceed to migration claims until the exact-head jobs reach Alembic/PostgreSQL.
3. **SENTINEL persistence:** finish trusted session/grant/CSRF providers and transaction-backed Message+Idempotency+Outbox, STOP and render-ACK persistence; validate migration 0007 and STOP-01..10 against PostgreSQL/RLS.
4. **FORGE service integration:** retain explicit confirmation and dispatcher-only Action/Outbox; add durable CustomerReference-scoped STOP. Current evaluation STOP is process-local and must fail closed until the permanent suppression/queued-cancel/OPT_OUT Action transaction is wired.
5. **Exact-head validation:** run P0, P1/PostgreSQL, P2/TMS, Frontend and platform/required-gate checks on one final shared SHA; record every skipped/not-run test explicitly.
6. **Sandbox evidence:** run only authorized Experiment A when local credentials/endpoints are available; if unavailable, report BLOCKED and do not simulate a pass or activate retries.
7. **Closeout:** independently review code, security, migration and evidence; open one consolidated Phase 5 PR only when all acceptance criteria pass. Owner reviews and merges.

## Phase 1 delivered

- Python 3.11 / FastAPI / Pydantic backend foundation and validated configuration.
- Fixed-algorithm HS256 JWT verification; no token-issuance endpoint or caller-selected tenant header.
- Request ID middleware and structured, redaction-aware logging.
- PostgreSQL SQLAlchemy domain schema, transaction-scoped tenant context and RLS ENABLE + FORCE.
- Restricted runtime role and separate privileged migration role.
- Frozen initial Alembic schema snapshot, durable Action/Attempt/AttemptEvent/DispatchPermit/Outbox tables, append-only history and immutable Action identity.
- Liveness/readiness and tenant self-inspection endpoints.
- Docker Compose, environment template, Makefile and Phase 1 CI.
- 36 unit/PostgreSQL integration tests, including migration immutability, RLS, tenant-context reset, readiness, JWT tenant precedence and log redaction.

Phase 1 did **not** implement TMS HTTP integration, webhook or polling ingestion, TMS writes, conversation orchestration, LLM, UI, evaluation hooks or production deployment.

## Phase 2A — read-only TMS foundation

**Branch:** phase/2-tms-read-client
**Base:** fccdc98d0d8a370cee8e87b2483ae19d807e5da1

Implemented on the branch:
- TMS HTTPX client with HTTPS-only origin, redirects disabled and explicit tenant API credential.
- GET-only methods for NDR page, shipment summary and pincode lookup.
- Minimal allow-listed response DTOs; customer/address/courier remark/item/free-form timeline fields are dropped.
- Typed, sanitized transport/protocol/auth/rate-limit/server errors.
- Bounded GET retries with full jitter; 429 honors Retry-After and surfaces delays beyond the local wait budget.
- 24 requests per rolling 60 seconds per API-key fingerprint. Current limiter is process-local; it is not cross-process/distributed.
- next_page traversal with cycle, backward cursor and max-page guards.
- MockTransport contract/fault tests using synthetic data.

No live TMS request, key, synthetic shipment, webhook registration, database ingestion or write is used.

## Provider-facing gates before enabling webhook and polling adapters

1. Webhook authentication/signature mechanism, tenant binding, event ID and replay semantics are not established.
2. Tenant.tms_secret_ref exists, but a trusted secret resolver/KMS interface is not implemented.
3. NdrEvent.external_ndr_id is nullable; the stable/fallback fingerprint needs verified provider identity and timestamp semantics before it is used for durable deduplication.
4. Raw TMS NDR fields include customer/address/courier remark data. Redaction and field-level retention/encryption must be designed before persistence.
5. The current rate limiter is process-local. A shared coordinator is required before multiple processes/replicas poll with the same TMS key.
6. No live sandbox credentials or authorization for synthetic shipment provisioning or write experiments are part of this phase.

## Current Phase 2A verification

- **Tested code head:** 5a7b0571079ac27492baf9caaa2a900a1a375bc5.
- **CI:** [51571877302](https://github.com/Praneeth0910/RelayX/actions/runs/51571877302) — 59 passed, 1 warning; compile/Ruff/diff-check all PASS.
- **CI:** [51571877302](https://github.com/Praneeth0910/RelayX/actions/runs/51571877302) — SUCCESS.
- Compile, Ruff lint, Ruff format and full-history diff-check: PASS.
- Contract + backend unit tests: 59 passed, 1 warning, 0 failures/errors in 0.76s.
- Security contracts: HTTPS-only origin, no URL credentials/path/query/fragment, redirects disabled, explicit Bearer header, bounded 2 MiB response body, PII-dropping DTOs, sanitized errors, HTTPX AWB/key log suppression.
- Runtime guarantees not established: provider schema completeness, real TMS rate behavior, multi-process rate coordination, webhook authentication and stable event identity. No live TMS call was made.

**Phase 2A disposition: ACCEPTED / MERGED by owner PR #6.** PR #7 merged the Phase 2B design preflight. The owner subsequently approved ADR-007 and authorized the internal Phase 2B persistence core. Provider-facing ingress remains gated by the unresolved items below.

## Phase 2B implementation and source-adapter gates

- Accepted contract: [ADR-007](adr-007-ndr-ingestion-contract.md); preflight evidence: [Phase 2B report](phase-2b-preflight-report.md); implementation details: [Phase 2B core report](phase-2b-core-report.md).
- PR #7 is merged into main. Owner approval authorizes the internal persistence slice only.
- PR #8 merged the fingerprint-key version, append-only receipt ledger, dedicated NDR ingestion outbox, RLS policies, least-privilege grants, identity helpers and transaction-owned persistence service. The existing action/message outbox is unchanged.
- PR #8 backend runs `51578989197` and `51578989081` failed Ruff lint before tests/migrations; PR #9 runs `51580307073` and `51580307036` passed lint but failed Ruff format before tests/migrations. PR #10 exact-head runs are queued; acceptance remains pending.
- Webhook authentication/tenant binding/replay; provider ndr_id stability; trusted secret resolution; raw-payload/PII retention; polling snapshot/completeness; and cross-process rate limiting remain gates before provider-facing adapters can be enabled.
- No webhook route, poller, live TMS call, API credential, customer message or TMS write is introduced by this implementation slice.

## Phase 3+ dependencies

- Do not implement TMS write dispatch in Phase 2A. Phase 3 is the first write-capable phase and must implement ADR-002's durable attempt, one-shot permit, fencing, fail-closed ambiguous outcome and reconciliation semantics.
- Do not start conversation/LLM behavior before Phase 3 is accepted.
- Do not start Phase 4 or production/pilot deployment from the current partial adapter.


## Phase 2B merge audit and present gate — 2026-12-24

PR #5, #6, #7, #8 and #9 are all merged. Current main is `ef784a2977d4c4f2067729e6038fe17db2b43ee0`. PR #8 added the internal durable ingestion core. PR #8's backend checks failed at Ruff lint; PR #9's backend checks failed at Ruff formatting. Neither PR ran the new persistence tests or fresh Phase 2B migration end-to-end.

PR #10 contains the last formatting correction at `b7a3c536ec7de3febae10c37b498023dc7bfafc4`. Its fresh Phase 1/PostgreSQL run `51580744544` and Phase 2 run `51580744554` were queued at this update. Do not label the Phase 2B core accepted until both workflows finish green on the exact reviewed head. The repository has no required-branch-check protection currently.

Current candidate ingress is POLL-only. Webhook and polling source adapters, secret resolution, trusted tenant endpoint binding, stable provider event identity, polling completeness, shared rate limiting, customer messaging and TMS write paths remain gated.


## Phase 2B persistence core accepted — 2026-12-24

PR #10 was merged by the owner at 12:10:25 UTC. Current main is `f3ee0d4db03171a6b8e996939e0ae45e50a465e1`. The exact tested PR head `bfe56029e5e6fbb376f434784ea4a2bf9a4f9038` passed PostgreSQL/backend 78 tests, Phase 2 69 tests, and Phase 0 Ubuntu/Windows workflows. PostgreSQL migration from fresh state, repeat-upgrade, Alembic head, RLS, compile, Ruff and patch checks all passed.

The next slice is in progress on `phase/2b-outbox-lease-lifecycle`: internal NDR outbox claim/lease/fencing/completion/retry/dead-letter operations with PostgreSQL locking and recovery tests. No consumer or external side effect is enabled.


## Phase 2B outbox lifecycle merge exception — 2026-12-24

PR #11 merged at 12:20:23 UTC with head `21709a663c31ea80c5f259eceb9875ae3adb3991`; main merge commit is `11ae270bb7af1fe2e546041cb2571289684b260e`. Its Phase 2 and Phase 1/PostgreSQL runs failed at Ruff format after compile/lint passed, so the lease-specific and database tests were skipped. Phase 0 run 51583634306 passed.

PR #12 is open/draft with the exact formatting correction `47b330753e50b8ad49e2542bd2851a45a89a5877`. Fresh Phase 1/PostgreSQL run 51583965224 and Phase 2 run 51583965230 were queued on that head. The lease lifecycle is **not technically accepted**. It must pass new exact-head CI before owner merge.

Main branch protection and required checks remain disabled; this explains why PR #11 could merge with a red backend workflow. No branch setting was modified.


## Outbox lease/recovery merge and validation gate — 2026-12-24

PR #11 merged at 12:20:23 UTC with head `21709a663c31ea80c5f259eceb9875ae3adb3991`, merge commit `11ae270bb7af1fe2e546041cb2571289684b260e`. Both backend workflows compiled and passed Ruff lint but failed Ruff format, so unit/contract tests and PostgreSQL migration/lease integration tests were skipped. Phase 0 run 51583634306 passed.

PR #12 merged at 12:22:18 UTC with head `47b330753e50b8ad49e2542bd2851a45a89a5877`, merge commit `a83f9ce64e3510085d04a1bc927ee4a1e4a5b815`. Its backend workflows again failed Ruff format, now narrowed to one extra blank line before `_seed_outbox_item`; tests and migration steps were skipped.

PR #13 is the current draft validation follow-up. Its head at PR creation was `79c4ea474cdd22ba424f067e14ad786a9bedcd5a`; it contains the final blank-line correction plus documentation reconciliation. The current docs commit will advance that head again, and fresh CI must be recorded against the final resulting head. Do not accept the lease lifecycle until PostgreSQL lease/recovery tests, Phase 2 and Phase 0 Ubuntu/Windows all pass.


## Outbox lease/recovery validation — exact-head CI passed — 2026-12-24

PR #13 exact head `89aacbaf7d5cd7b71219a1ff2c1d10a487091ff7` passed the full check matrix:
- Phase 1/PostgreSQL run [51584572129](https://github.com/Praneeth0910/RelayX/actions/runs/51584572129): compile, Ruff lint/format, fresh PostgreSQL 16 migration, repeat-upgrade, Alembic head, RLS and patch check all passed; **82 tests passed**, one warning.
- Phase 2 run [51584572121](https://github.com/Praneeth0910/RelayX/actions/runs/51584572121): compile, Ruff lint/format, patch check; **69 tests passed**, one warning.
- Phase 0 run [51584572131](https://github.com/Praneeth0910/RelayX/actions/runs/51584572131): Ubuntu and Windows offline suites passed.

The outbox lease/recovery implementation is ready for owner review. PR #13 remains open; it has not been merged. Do not enable a consumer or external side effect until the owner accepts this PR and the later consumer's idempotency/fencing contract is separately reviewed.


## Provider-contract evidence gate — 2026-12-24

The internal Phase 2B persistence and outbox lease/recovery increments are accepted, merged and CI-validated. Public Delhivery B2C documentation has been reviewed, but it does not establish all account-specific contracts required to enable the source adapters. See [Phase 2B provider-contract evidence report](phase-2b-provider-contract-evidence.md).

A material interface mismatch needs owner confirmation: the repository's local TMS spec describes a CloudFront base URL, Bearer authentication and page-number NDR read feed; the public Delhivery B2C NDR page describes an asynchronous action API returning a UPL ID, while the public webhook page describes AWB-level shipment scan push. The CloudFront service may be an intentional proxy or sandbox wrapper; this must be confirmed rather than guessed.

**Current disposition:** no webhook receiver, poller or secret resolver is enabled. Provider authentication, tenant binding, delivery/replay semantics, stable event identity, NDR read-source/feed and polling completeness remain BLOCKED pending account-specific documentation from the Delhivery POC. No live calls, credentials, webhook registration, customer messages or TMS writes were used.


## Supplied Dellivery pilot pack v1.1 — evaluation work started

The supplied ZIP is now the working source for the hackathon contract and data. It contains 2,000 NDR records and 300 labelled customer conversations. The local auditor validates unique NDR IDs/AWBs and conversation IDs, required fields, all nine gold outcome classes, and the 11 cases with an intentionally invalid pincode that must be rejected before the corrected address is written.

The raw ZIP and extracted customer turns are not committed. The evaluator emits aggregate distributions and case IDs/failure codes only. Provider-specific behaviour is grounded in the supplied brief, kickoff transcript and existing repository sandbox observations; unresolved webhook semantics are not a reason to block polling-based development because the kickoff explicitly warns that webhook deliveries can be dropped.


## NDR polling runner — hackathon pack implementation — 24 Dec 2026

PR [#17 — full-sweep NDR polling runner](https://github.com/Praneeth0910/RelayX/pull/17) adds a read-only orchestration layer over the supplied page-number feed. It defaults to 50 records per page, follows next_page, validates the supplied NDR ID and timezone-aware attempt timestamp before handing a row to the tenant-scoped ingestion callback, and returns aggregate counters only.

Every run starts at page one. This is intentional because the kickoff says webhook deliveries may be dropped and the supplied interface does not define a stable snapshot cursor. Repeated observations must be deduplicated by the already-merged ingestion service. This full-sweep strategy is a recovery mechanism, not a claim of lossless completeness when the underlying page set changes during a scan.

The callback owns shipment matching, tenant RLS transaction, fingerprint/key resolution, record_ndr_event, and commit. A callback or pagination failure aborts the run; a partially completed run must be retried as a full sweep. No raw provider record is logged or persisted by the poll runner. No scheduler, live credential resolver, webhook receiver, customer messaging or TMS write is enabled by this increment.


## Tenant-scoped NDR ingestion callback — implementation increment — 24 Dec 2026

PR #19 adds the local bridge from the page-number poll runner into the accepted Phase 2B persistence core:
- Tenant-domain-separated HMAC-SHA256 for AWB lookup, using a trusted injected SecretStr key; no plaintext AWB is stored by this adapter.
- Shipment resolution is restricted to tenant_id + awb_lookup_hmac under transaction-local PostgreSQL RLS.
- A canonical fallback fingerprint is built from the opaque AWB lookup token, reason code, attempt number and timezone-aware attempted_at. The current provider ndr_id is intentionally not stored as external_ndr_id until its cross-source stability is verified.
- Each callback runs one DB transaction, sets the supplied trusted tenant context, writes through record_ndr_event, and returns only ACCEPTED/DUPLICATE/CONFLICT/UNMATCHED after commit.
- Key material is provided through a TenantNdrKeyResolver interface; no plaintext/global environment fallback or fake secret-manager implementation is added.

The poll runner now admits records when fallback identity fields (attempt number + timezone-aware attempted_at) are present. It does not require ndr_id, because ADR-007's HMAC fallback is the current identity path while cross-source ndr_id stability remains unverified.

This does not implement secret-manager/KMS integration, shipment provisioning/reindexing, a scheduler, shared per-key rate limiting, durable poll cursor, or production activation. The full-sweep page-number strategy remains a bounded reconciliation approach, not a lossless completeness guarantee. No live TMS calls, customer messages or writes are performed.


## Per-tenant poll composition — implementation increment — 24 Dec 2026

PR #21 adds poll_tenant_ndr_feed, a one-invocation composition entry point that accepts a pre-authenticated read-only TMS page reader, a trusted tenant UUID, a session factory and the injected tenant NDR key resolver. It constructs the transaction-owning ingestion callback and passes it into the existing full-sweep poll runner.

This closes the code-wiring gap between read pagination and durable per-record ingestion for tenants whose Shipment rows are already provisioned with the matching AWB HMAC. It deliberately does not:
- resolve Tenant.tms_secret_ref or instantiate a client from credentials;
- provision shipments or encrypt/store raw AWBs;
- schedule repeated polls, provide a shared rate limiter or single-poller lease;
- claim lossless pagination while the source pages are mutating;
- start an outbox consumer, conversation, customer message or TMS write.

The new PostgreSQL integration case injects a fake page reader and fake key resolver, then proves that two repeated page observations produce one NDR event, two source receipts and one ingestion outbox item. This is an integration test of the database pipeline, not a live Delhivery call.

## ADR-008 — tenant key custody and shipment bootstrap — 24 Dec 2026

PR #22 records the open security/deployment decisions required before concrete secret resolution or shipment provisioning. It separates the TMS API token, AWB encryption DEK, AWB lookup HMAC key, NDR fingerprint keyring and future webhook signing key. No concrete cloud secret manager or KMS provider is selected.

The current callback remains usable only for Shipment rows already provisioned with a matching tenant AWB HMAC. `Shipment.awb_ciphertext` has no approved encryption writer yet; the AWB lookup HMAC has no key-version column, so the current lookup key must remain stable until a reindex strategy is reviewed.

Production poll activation remains gated on selected secret-manager/KMS integration, secure shipment bootstrap, bounded feed reconciliation, shared per-key throttling and a single-active-poller lease.

---

## 2026-12-24 implementation update — code-first lifecycle slice

- Baseline before implementation: `main` at `d0e17e22134a5a4d9bd7c529288cc2a9c7f08e8c`; PR #22 merged, no open PRs observed.
- Added canonical Python lifecycle enums and pure conversation/action transition guards.
- Added recovery classification with explicit provider-evidence requirements. Unknown results enter `UNKNOWN_OUTCOME`; transport failures, malformed 2xx responses, 5xx, redirects and non-proven 4xx/429 outcomes are treated conservatively.
- Added fail-closed write controls: dry-run, global enablement, tenant enablement and action-type allowlist.
- Runtime defaults: `TMS_WRITES_ENABLED=false`, `TMS_DRY_RUN=true`.
- The existing read-only `TmsClient` remains unchanged; no outbound write network call is enabled by this slice.
- This is a pure domain/policy slice, not yet a database-backed dispatcher. Action persistence, one-shot permits, leases/fencing, endpoint write adapters, reconciliation worker wiring and full PII integration remain subsequent work.
- Tests were added for status vocabulary alignment, state transitions, safe retry evidence, response classification, reconciliation and write-control defaults. Exact CI results will be attached to the PR after workflows complete.

---

## 2026-12-24 implementation update — PR #23 merged; Phase 3A underway

- PR #23 merged into `main` at `945c937d4e673a9a131de94cd785de7d076b98e7`.
- Merged implementation includes canonical domain enums, conversation/action transition guards, recovery classification, fail-closed write controls, and tests.
- Current feature branch: `feat/guarded-tms-write-adapter`.
- Phase 3A adds a separate HTTP write adapter for the five documented local TMS endpoints. It performs one attempt per call, shares the process-local per-key budget with the read client, validates action-specific acknowledgements, and sends ambiguous outcomes to reconciliation.
- Runtime defaults remain `TMS_WRITES_ENABLED=false` and `TMS_DRY_RUN=true`; tenant permission and action-type allowlisting are also mandatory. No live request is issued by tests.
- The adapter is not a dispatcher. Durable claim/permit/lease/fencing transactions, outbox worker, authorization/consent integration, and reconciliation worker remain pending.
- CI/test results for the exact PR #24 head will be recorded after GitHub checks run.
## PR #24 validation note

PR #24 merged at `7918814a03f1ceded9660d3c2532b9e2d7167904` from tested head `91b6732cfb911fb4d1335b7813bc3c99d233f16f`.

- Offline proxy tests: Ubuntu **PASS**, Windows **PASS**.
- Backend foundation / PostgreSQL job: **FAILED at Ruff lint** before tests.
- Read-only TMS contract/fault job: **FAILED at Ruff lint** before tests.
- The reported causes were import sorting (`I001`) and `UP035` in the recovery registry; no behavioral test failure was reported because the affected jobs did not reach their test steps.
- PR #25 carries import-only corrections. Full backend/contract test status remains unverified until those checks run against the corrected head.
## PR #26 follow-up — final third-party import grouping

PR #25's second CI run narrowed the remaining backend Ruff failures to two `I001` findings: `pydantic` was still placed after RelayX first-party imports in the TMS writer and its contract test. PR #26 moves those imports into the third-party block. The correction changes no behavior. Exact-head CI for PR #26 is the acceptance gate.
## Phase 3B implementation checkpoint — 2026-12-24

- **Base:** `main` at `f7a7bca355b0a6d0f783d6a831e7892cf575d654`.
- **Single phase branch:** `phase/3b-durable-action-dispatcher`.
- **Schema:** new Alembic revision `0003_action_dispatch_runtime` adds optimistic `actions.version`, binds a dispatch permit to its exact outbox row and action version, and adds unique/composite constraints for one permit per outbox item and same-action linkage.
- **Runtime:** action intent/outbox atomic enqueue, idempotency-key deduplication, accepted ADR-002 conflict matrix, shipment-level serialization, `FOR UPDATE SKIP LOCKED` claim, STARTED attempt + one-shot permit, commit-before-network worker, fenced outcome persistence, expired-permit recovery, and explicit human-authorized same-key retry.
- **Safety:** the existing TMS read client remains GET-only; the separate writer still requires runtime/global, tenant and action allowlist gates. No live network write is enabled or exercised by integration tests.
- **Reconciliation limitation:** the current local read contract does not establish fresh correlated lookup evidence for every action. Expired ambiguous writes therefore become `UNKNOWN_OUTCOME` and are routed to `HUMAN_REVIEW`; no blind retry is implemented.
- **Validation:** PostgreSQL integration tests and model/migration contract tests have been added. They have not yet run on this branch; do not treat the phase as validated until exact-head CI is green.

## Phase 3A CI follow-up

On PR #26 head `ea9262f1fb0f8992aff68a80a768a44e14f93ea9`, Ubuntu and Windows offline proxy jobs passed. Backend/PostgreSQL and TMS contract jobs failed at two Ruff `I001` import-order findings in `write_client.py` and `test_tms_write_client.py`, before test execution. The import-order correction is included in the Phase 3B branch so the consolidated PR can restore the lint gate.
## Phase 3B test expansion — 2026-12-24

Additional tests cover the ADR-002 database conflict gate (an unresolved shipment action blocks a second dispatch), opt-out deduplication per shipment, immutable payload-hash verification before TMS calls, and the prepaid protected payment-link sink. The implementation also serializes same-key Action creation with a transaction-scoped advisory lock and applies consistent outbox/action/attempt row-lock ordering for result recording and lease reaping.

## Phase 3B policy gates — 2026-12-24

Live dispatch now requires agreement from every policy layer: process/global writes enabled, dry-run disabled, the tenant JSONB flag `tms_writes_enabled` literally set to true, the shipment brand's `allowed_actions` list containing the ActionType, and the trusted caller snapshot allowing that same type. The brand allowlist is checked at intent creation and re-read during dispatch/preflight. Empty/default tenant configuration fails closed.

Tests cover tenant and brand database controls overriding an otherwise permissive caller snapshot. The pre-closeout validation state above is superseded by the strict validation checkpoint below.

## Phase 3B accepted and merged — 2026-12-24

**Disposition: ACCEPTED / MERGED by the project owner.**

- PR [#37 — durable action dispatcher](https://github.com/Praneeth0910/RelayX/pull/37) merged at 2026-12-24 17:11:45 UTC.
- Merge commit and current main at this snapshot: `e4af83d8b3343eac1023dfe004fdf24b9340a129`.
- Exact tested PR head: `d83f8280ef546b4c452b348c9f3103291d6c16ed`.
- Phase 0 offline run [51631809020](https://github.com/Praneeth0910/RelayX/actions/runs/51631809020): Ubuntu and Windows passed; 20 loopback-guarded proxy tests per OS, zero failures/errors, and documentation validation passed.
- Phase 1/PostgreSQL run [51631808916](https://github.com/Praneeth0910/RelayX/actions/runs/51631808916): strict compile/Ruff lint/Ruff format, fresh PostgreSQL 16 migration, repeat upgrade, Alembic head, backend/PostgreSQL tests (**220 passed, 1 warning**) and patch check passed.
- Phase 2/TMS run [51631809017](https://github.com/Praneeth0910/RelayX/actions/runs/51631809017): strict compile/Ruff lint/Ruff format, TMS unit/contract tests (**182 passed, 1 warning**) and patch check passed.
- The warnings are the existing Starlette TestClient/httpx deprecation warning.
- No live TMS requests, real shipment writes, webhook registrations, customer messages or provider credentials were used. Runtime write defaults remain disabled and dry-run remains enabled.

The earlier candidate-validation checkpoint below this point has been superseded by the accepted PR merge above. Phase 4 is now authorized to proceed through FORGE using the merged dispatcher; SENTINEL's bounded operator-token verifier and PIXEL M1 remain separate workstreams with their own acceptance gates.
