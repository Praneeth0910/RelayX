# RelayX — Current Project Status

**Live refresh:** 2026-12-27, after PR #214 merge and exact-head validation
**Current main:** ae5c7b83934c45cf146a0e569c913b423abfabd2 — PR #214 merge commit
**Active coordination:** [Issue #142](https://github.com/Praneeth0910/RelayX/issues/142)
**MIP authority:** [Master Implementation Plan v1.0](master-implementation-plan.md)
**Completion execution plan:** [M0–M10 Completion Plan (Milestone-Gated Waves)](completion-plan-m0-m10.md) — owner-approved 2026-12-26
**Agent model:** [Agent Roster, Ownership and Gate Protocol](agent-roster-and-ownership.md) and [Owner Decision Register](owner-decision-register.md)
**M0 disposition:** **HOLD — OD-17 monitor sub-gate PASS; OD-12 branch governance BLOCKED**
**M3 disposition:** **HOLD — NOT ACCEPTED**
**M6 disposition:** **DESIGN AUDIT ONLY — no live expansion authorized**

> This is the current live snapshot. Historical sections below are preserved for traceability and are not current execution instructions. No documentation merge or green CI result authorizes production traffic, external provider calls, live TMS writes, recurring workers/schedulers or deployment.

### Current live gate state

- **Main / submission-readiness follow-up — PR #211 MERGED:** PR [#210](https://github.com/Praneeth0910/RelayX/pull/210) merged the optional provider-import isolation update at `6c9240c15c6d3befce8e4b02417b86efbff1c2f1`. PR [#211](https://github.com/Praneeth0910/RelayX/pull/211) then merged at `c42724b3ca7e084ff8ef6024a5ec9bd18c90d2cf`, with source/test head `423e62dc69b036ddb79963b8b9d8d022904770e6`. PR [#213](https://github.com/Praneeth0910/RelayX/pull/213) merged the PostgreSQL migration function-grant correction, and PR [#214](https://github.com/Praneeth0910/RelayX/pull/214) merged this evidence-register refresh. The head passed Frontend Validation [#52154049107](https://github.com/Praneeth0910/RelayX/actions/runs/52154049107), Phase 0 offline validation [#52154049151](https://github.com/Praneeth0910/RelayX/actions/runs/52154049151) on Ubuntu and Windows, and RelayX required gate [#52154049182](https://github.com/Praneeth0910/RelayX/actions/runs/52154049182). Frontend results include lint, TypeScript, unit/component tests, production build and desktop/tablet/mobile browser journeys. PR #211 also refreshed README, ARCHITECTURE.md, the AI-use log and seven-check/endpoint crosswalk documents. These results certify the tested head and the listed workflows only; they do not pass M0 branch-governance, credential rotation, Cloudflare deployment, M3, M5 or M6 runtime gates.
- **M0 / OD-17 monitor acceptance — PASS:** Two owner/operator-triggered workflow_dispatch runs were verified on post-PR-#140 main SHA 63e54fc8bb0dd1dac8f0a22c9f71ae55bd01261f. Dispatch 1 [#51996360315](https://github.com/Praneeth0910/RelayX/actions/runs/51996360315) succeeded and created exactly one blocker marker on temporary PR #163 ([comment #8101268479](https://github.com/Praneeth0910/RelayX/pull/163#issuecomment-8101268479)). Dispatch 2 [#51996866846](https://github.com/Praneeth0910/RelayX/actions/runs/51996866846) succeeded on the same SHA; its job log explicitly reported the blocker fingerprint was already escalated and created no duplicate marker. The PR #163 conversation had eight comments total and exactly one ORCHER-5M marker. PR #163 was closed unmerged after the test; no replacement fixture or dispatch is needed. This satisfies the monitor sub-gate; it does not satisfy branch governance.

- **Credential exposure evidence addendum — 2026-12-27:** Personal inbox contains Neon security alert emails dated 2026-12-26 for earlier `docker-compose.neon.yml` commit locations and a GitGuardian alert dated 2026-12-27 09:43 UTC pointing to commit `25bf8d455af20a2ee50d65188344dd58766071e9`. The referenced commit changes those Compose values to environment-variable placeholders; the current file on main is placeholder-based. Current code search found no known `npg_` token prefix or raw `postgresql://` URI pattern on main. This is a source-tree cleanup signal only: no Neon password reset/revocation receipt, tenant JWT signing-key rotation receipt, old-value rejection test or independent full-history scan has been supplied. M0/security disposition remains blocked; do not report “no secrets in history.”

- **M0 / OD-12 branch governance — BLOCKED:** A fresh GitHub API read after the PR #171 merge reports current `main.protected=false`; the repository rulesets endpoint returns an empty list. The detailed `/branches/main/protection` endpoint returns 403 to this integration, so the exact traditional protection settings cannot be inspected. This conflicts with an earlier owner-reported `protected=true` checkpoint; the current branch/ruleset evidence must be resolved before acceptance. Owner action: configure a main rule requiring PRs, one owner-approved review with stale-approval dismissal, the successful `RelayX / required-pr-gate` check, restricted direct pushes, and blocked force-push/deletion; then supply saved-rule evidence for independent verification. **M0 remains HOLD; ORCHER has not issued GATE PASS.**

- **M0 reconciliation corrections — 2026-12-27:**
  1. **PR base clarification** — Only PRs #190, #197, #200, #201 use base `2ac17fc`; PR #193 uses a temporary base `151f4185` (head of `integration/m3-acceptance-base-20261227`), which is not in main's history. This was already captured in the packet but is now explicitly stated.
  2. **CI failure descriptions corrected** —
     - #193: Ruff formatting in `backend/tests/integration/test_customer_chat_persistence.py` ~line 497; behavioral validation has not yet run on that head.
     - #200: Ruff formatting in `backend/tests/platform/test_worker_supervisor.py` ~line 1477; behavioral validation has not yet run.
     - Both are preflight formatting failures, not independent behavioral test failures.
  3. **Documentation PR matrix corrected** — `docs/execution/` changes require P0, P1, and P2. Frontend and platform jobs may be path-filtered. P1 PostgreSQL 16 is required and not N/A.
  4. **SENTINEL commit `9e32bc41caf2a6e8950f6c3df1bfbd157bba18be`** — to be inspected; one-file test diff reviewed; only required changes transplanted into a clean candidate. Its divergent branch will not be used as a base.
  5. **M3 accurate reconciliation** —
     - #176's evaluation HTTP-to-dispatch test was converted to read-only simulation by #192.
     - Current customer-chat dispatch E2E intentionally excludes post-ACK authoritative read-back.
     - #192's AWB identity binding is implemented; durable read freshness/correlation remains open.
     - #197's unverified fake-executor result must remain `HUMAN_REVIEW`; never weakened to fake TMS success.
     - STOP-01..10 and append-only acceptance remain partial.
  6. **PR #182 and #194** — Frontend API-consumer implementation and crosswalk respectively; M6 remains not accepted until actual backend browser journeys pass.
  7. **Independent review requirement** — Not present on five open PRs. #200's owner-authored review comments are requests, not independent findings. Real independently attributable exact-SHA reviews required before any candidate merge.
  8. **Worktree command corrected** — `git worktree add -b orcher/m0-reconciliation-20261227` from `refs/remotes/origin/main` @ `443b3509`, after fetch verification of the remote-tracking SHA.

- **PR #164 / M3 positive path — PASS-CI, not milestone acceptance:** PR #164 source head 0569a35fd17424f38d01c8eab25fb171078aa32d merged as c925793... Its exact-head P0 #52004020527, P1/PostgreSQL16 + Windows #52004020516, P2 #52004020528, Frontend #52004020498 and aggregate #52004020509 all passed. PostgreSQL16 recorded **786 passed, 3 warnings**; the Windows supervisor job passed. The E2E proves one synthetic route-to-worker-to-render-ACK-to-explicit-confirmation-to-Action/Outbox-to-fake-executor positive-ACK journey. Accepted ACK means recovery secured only; Conversation remains ACTION_PENDING, Shipment remains NDR. The test explicitly excludes post-ACK shipment readback.
- **M3 STOP coverage — PERSISTENCE/CLAIM REGRESSIONS PASS; CANONICAL MIP MATRIX PARTIAL:** REDTEAM's coverage reconciliation #8103089316 confirms ten local STOP-named persistence/claim tests in `backend/tests/integration/test_human_ownership.py` all passed on PR #164's exact tested head `0569a35...` (P1 #52004020516, PostgreSQL 16: 786 passed / 3 warnings). Together they prove same-CustomerReference cross-shipment suppression, queued-message/outbox cancellation, exactly one OPT_OUT Action plus one PENDING dispatch Outbox, same-key replay, changed-hash 409, duplicate STOP, both STOP/send-claim orderings, post-STOP inbound rejection, suppression immutability and redacted STOP timeline metadata. These local names are not the canonical MIP STOP-01…STOP-10 scenario IDs. REDTEAM follow-up #8103101817 also confirms a STOP-specific public HTTP route unit test PASS (`test_stop_uses_same_message_idempotency_namespace_and_has_no_outbound_reply`), but it uses fake persistence; the multilingual PG16 service test calls `CustomerChatService.submit_message()` directly. **Still NOT RUN:** one combined public HTTP → real CustomerChatService → PostgreSQL STOP scenario; same trusted identity material colliding across tenants through customer-chat paths; customer-STOP OPT_OUT Action/Outbox through committed Attempt/Permit → fake executor ACK → authoritative timeline; provider receipt after claim; and full lifecycle PII canaries. Canonical MIP STOP coverage remains PARTIAL / NOT ACCEPTED.
- **M3 authoritative readback / projection freshness — DESIGN ONLY; NOT IMPLEMENTED/TESTED-PG16:** SENTINEL's closed-result, generation/watermark, transaction-boundary and PG16 regression proposal is recorded in [#142 comment #8110738345](https://github.com/Praneeth0910/RelayX/issues/142#issuecomment-8110738345); ORCHER accepted it only as a design proposal subject to further conditions in [#8110763897](https://github.com/Praneeth0910/RelayX/issues/142#issuecomment-8110763897). PR #164 intentionally does not perform a post-ACK GET. The current Shipment model has no last_tms_read_started_at watermark. Required implementation/tests still include synthetic read-only GET match/lag, typed transport/404/auth/schema failures, tenant/AWB-HMAC and returned-AWB binding, duplicate observation fingerprint, stale/out-of-order read rejection, and UNKNOWN_OUTCOME remaining HUMAN_REVIEW absent exact provider correlation. Never infer success from date/slot-only fields.
- **M3 append-only PII-minimal timeline — DB TRIGGERS IMPLEMENTED; FULL JOURNEY NOT TESTED:** migration `0001_phase1_foundation.py` installs PostgreSQL UPDATE/DELETE triggers for `shipment_timeline_events` and `action_attempt_events`. REDTEAM confirms local STOP-10 PG16 coverage rejects a `ShipmentTimelineEvent` UPDATE and checks allowlisted/redacted STOP metadata. Still NOT RUN: `ShipmentTimelineEvent` DELETE and `ActionAttemptEvent` UPDATE + DELETE negative tests (including relevant cascade behavior). PR #164 verifies a narrow REATTEMPT_ACCEPTED event and absence of delivery/resolved events, but no single ordered inbound-to-authoritative-GET lifecycle or full phone/email/address PII canary sweep across ActionAttempt, Outbox, timeline, logs and rendered projections.
- **Independent QA-REDTEAM / REDTEAM — ASSIGNED; REVIEW FAIL:** REDTEAM's independent review remains FAIL / M3 HOLD (initial audit #8102913078; follow-up reconciliations #8103089316 and #8103101817). The latest evidence confirms ten local PG16 persistence/claim STOP regression tests PASS and a separate STOP-specific HTTP route unit test PASS with fake persistence. These do not combine the actual HTTP route, real CustomerChatService and PG16 persistence in one STOP journey. Critical remaining gaps: same-identity cross-tenant collision through customer-chat paths; STOP-created OPT_OUT fake-executor ACK/authoritative terminal timeline; authoritative fake GET/readback with durable freshness generation and causal correlation; full lifecycle PII canaries and remaining table-specific append-only mutation tests. REDTEAM will re-review only after a new authorized source candidate and same-SHA evidence packet.
- **M6 / PIXEL consumer audit — DESIGN AUDIT COMPLETE; IMPLEMENTATION HELD:** customer and ops route crosswalk is recorded in [PIXEL's audit in #142](https://github.com/Praneeth0910/RelayX/issues/142#issuecomment-8102773823). Before any later M6 activation, resolve: (1) queue search copy claims masked-AWB search that the backend does not support; (2) takeover/release retries create fresh idempotency keys after ambiguous failure rather than reconciling/replaying the same logical mutation; (3) operator UI labels any non-empty pasted token as connected before server verification; (4) relative API paths require an explicit same-origin reverse-proxy or approved API-origin/CORS deployment contract; (5) `frontend/README.md` remains stale and should distinguish preview, opt-in non-production routes and production-disabled status; (6) router-only OpenAPI tests do not prove `create_app` feature-flag mounting. PR #171 reconciled `docs/contracts/backend-api-v1-proposal.md`; that API proposal is no longer listed as stale. Existing live takeover/release controls call real operator mutation endpoints; keep live expansion frozen and preview mode clearly separated.
- **Credential incident — QUARANTINED / OWNER ROTATION OPEN:** SENTINEL's historical inspection #8110697422 confirms **three non-empty exposed credential categories** in the Compose commit: Neon migration/admin DB credential, Neon application/runtime DB credential and tenant JWT signing fallback. The `OPERATOR_IDEMPOTENCY_HMAC_SECRET` entry was a self-reference with an empty fallback, not a non-empty static HMAC value; no HMAC exposure is confirmed by that commit and rotation is not justified on this evidence alone. ATLAS's expanded API ancestry review #8110751333 enumerated **150 current branch refs**: exactly two refs descend (`forge/m3-api-contracts-20261226` and `forge/m3-vertical-slice-20261226`); both tips have sanitized Compose content, but the exposing commit remains in each history. Current main c23a54b is not a descendant. ATLAS also enumerated **153 PR records**: #157–#159 predate the exposure; among post-exposure PRs #160–#172, only PR #160 descends from the exposing commit; PRs #161–#172 do not. This is a GitHub API/compare inventory, not a local full-clone proof of every hidden/unreachable ref or external clone; SENTINEL's independent full-clone/remote-ref cross-check remains requested. SENTINEL's seven relevant workflow-job log checks found zero exact matches for the three confirmed historical values; associated run set had no artifacts. Global Actions metadata listed 48 unrelated Playwright/package-lock artifacts; their archive contents were not inspected. Current-main Compose is environment-driven with no static credential defaults; exact-value current-main code search returned zero matches for the three confirmed values. PR #172's exact patch was separately checked with no matches for those values or the reported credential-like patterns. GitHub Secret Scanning/push-protection state remains UNKNOWN to this integration. Treat the three confirmed values as compromised pending issuer-side rotation/revocation and old-value rejection tests. Do not claim an HMAC leak from the empty fallback. No values, reversible encodings or secret hashes are recorded; branch cleanup/history rewrite remains owner-controlled.
- **Windows supervisor incident — WATCH ONLY:** the prior failure on e11584c... did not reproduce on subsequent exact-head Windows runs (24 passed / 1 expected POSIX-only skip on the PR #164 head). No supervisor source fix was shown in the comparison; do not create a speculative patch or weaken Job Object/process-tree containment.
- **M1.1:** accepted only for bounded local/dev composition; broader M1 remains partial/not accepted (cloud KMS, workload identity, production key custody and operator issuer/token handoff remain open).
- **M2:** not accepted as operational runtime. The one-shot supervisor primitive exists, but no accepted business worker binding, heartbeat service, scheduler or recurring cadence is active.
- **ADDR-01 / M5:** ADDR-01 remains open/blocking for external LLM use; regex redaction is insufficient and the deterministic address-bearing classifier/capture/bypass plus PostgreSQL zero-interpreter/zero-complete_json proof are not accepted. External provider/300-case benchmark remains not started pending privacy/DLP/retention/region approval and owner decision.
- **M4:** Experiment A remains designed but NOT RUN. It remains gated on full M3, accepted sandbox credential handling, supported authoritative GET fields, reviewed fault injection and a pre-recorded bounded retry budget. No broad retry is authorized.
- **M6–M10:** M6 live customer/operator integration remains gated on M3/M4/M5; M7–M10 are not accepted/not started. No staging, pilot or production approval is implied.
- **Current coordination:** bounded reports and evidence are recorded in [Control Tower #142](https://github.com/Praneeth0910/RelayX/issues/142). All reports must anchor exact SHAs and separate PASS/FAIL/SKIPPED/NOT RUN. No agent self-merges or approves PRs.

**Owner actions still required:** (1) resolve OD-12: current API says branch protection is disabled despite the earlier protected=true report; configure/re-check the main ruleset and supply saved-rule evidence; (2) rotate/revoke the two affected Neon DB credentials and the tenant JWT signing secret from the historical Compose exposure. Coordinate JWT issuer/verifier cutover and reissue/revoke tokens; update only the approved secret store; prove each old DB credential and old JWT is rejected. The reviewed commit does not confirm a non-empty operator HMAC value, so do not rotate HMAC solely on this evidence; first verify whether that setting was populated elsewhere. If a separate HMAC rotation is later approved, preserve replay for outstanding 24-hour idempotency rows or use an owner-accepted expiry plan. Never post values; (3) review GitHub Security → Secret Scanning / push-protection state and approve any branch retirement/history rewrite only after issuer-side rotation and a separate impact review; (4) after FORGE/SENTINEL deliver a complete M3 candidate, request REDTEAM's fresh read-only re-review at that exact SHA.

No production customer traffic, production AWB, external provider call, live TMS write, recurring scheduler, deployment or other external side effect is authorized or reported as performed by this status refresh.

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
