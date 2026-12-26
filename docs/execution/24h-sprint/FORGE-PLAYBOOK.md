# FORGE — 24-Hour RelayX Completion Playbook

**Role:** Backend application, deterministic conversation runtime, worker callables, AI/evaluation harness, TMS adapter and reconciliation.  
**Canonical coordination:** RelayX Control Tower issue **TBD-24H** (the new issue created for this sprint; all progress, questions, blockers and cross-agent coordination go there).  
**Sprint window:** 2026-12-26 14:12 IST → 2026-12-27 14:12 IST.  
**Execution baseline:** `main` at `e57e9c5fc3501bef3dbed6b07056176d18f69815` (includes PR #140 monitor-permission merge). Refresh main before branching; if it moved, rebase/recreate only with ORCHER's approval.

> **Non-negotiable:** the 24-hour deadline is a timebox, not a waiver. Do not claim the whole product complete unless every accepted MIP exit criterion has evidence. No shortcuts through STOP, consent, tenant isolation, idempotency, PII minimization, authoritative TMS evidence or owner approval. At the deadline, report ACCEPTED / BLOCKED / NOT RUN accurately.

---

## 1. Mission and deliverable

Own the FORGE portion of RelayX's **first complete, deterministic reattempt vertical slice** and provide the backend/API contracts needed by PIXEL. The target flow is:

NDR → one-time customer link/session → inbound message → deterministic intent/policy → Pending Proposal → explicit customer confirmation → durable Action + Outbox → accepted Phase 3B dispatcher with fake executor → authoritative fake shipment state → append-only PII-minimal timeline → operator read/ownership path.

The first slice supports **reattempt only**. No additional action types, no provider integration expansion and no production activation.

### Your path ownership

Use the MIP ownership table. FORGE owns application behavior in:
- `backend/app/api/**` and API route composition in `backend/app/main.py`
- `backend/app/domain/**`, `backend/app/services/**`, `backend/app/workers/**`, `backend/app/integrations/**`
- FORGE-owned application schemas and backend unit/contract/safety tests, where not explicitly SENTINEL-owned.

Do **not** modify SENTINEL-owned `backend/app/db/**`, `backend/app/core/**`, migrations, RLS/role/security tests, Docker/Compose, `.github/workflows/**`, or platform files. Ask in the Control Tower issue for a path-owner change; never edit around ownership.

---

## 2. Shared milestone protocol

All three agents work in parallel inside the same milestone. The next milestone starts only after all three agents have posted their evidence and ORCHER has issued a written **GATE PASS** in the central issue. A green CI job alone is not a milestone pass.

Every update in the central issue must use:

`[FORGE][M#][IN PROGRESS|BLOCKED|READY FOR GATE|ACCEPTED]`

Each milestone closeout must contain: branch, base SHA, exact head SHA, changed paths, source evidence, exact run URLs, passed/failed/skipped counts, PostgreSQL 16 status, cross-agent dependencies, external effects (normally none), unresolved risks and rollback notes.

### Gate semantics

- **PASS:** all mandatory exit criteria are evidenced on one exact SHA and independent checks are complete.
- **HOLD:** a dependency, owner decision, external prerequisite or acceptance test is missing. Keep the milestone open.
- **FAIL:** a verified defect exists. Repair only within ownership and rerun the affected and aggregate gates.
- No “substantially done”, mock pass or documentation-only result may be called product acceptance.

---

## 3. Milestones and timeboxes

Timeboxes are planning targets measured from sprint start, not permission to skip tests.

### M0 — Common baseline and exact gap inventory (T+0 to T+30m)

1. Confirm `main` SHA and inspect the MIP, current status ledger, ADR-002/004/009, the merged Phase 3B dispatcher, PR #132/#134 changes and current open PRs.
2. Inventory every M3 requirement as IMPLEMENTED + source/test evidence, INCOMPLETE, or MISSING. Do not trust stale `current-status.md` snapshots.
3. Identify the existing test fixture and route that can produce the PostgreSQL 16 fake-executor end-to-end journey.
4. Post a concise gap table in the Control Tower issue; include the exact path and test for each claim.
5. Do not start a second backend branch if an active authorized M3 branch already contains unmerged valid work. Reconcile with ORCHER first.

**Exit:** FORGE, SENTINEL and PIXEL all confirm the same base SHA and dependency map; ORCHER records GATE PASS.

### M1/M2 — Contract freeze and worker/API readiness (T+30m to T+2h)

Publish a versioned, frontend-consumable API contract from actual OpenAPI/DTO/source. Answer PIXEL's outstanding questions; do not invent fields.

The contract must specify:
- Customer link exchange, session read, conversation read, inbound message submission, render acknowledgement and explicit proposal confirmation: route, method, request/response, authentication, cookie/CSRF, idempotency, replay, conflict, pagination, status and error semantics.
- Operator queue: canonical route, supported filters, cursor/order, safe masked row fields and required permission scope. State unsupported filters explicitly.
- Four metrics: Contacted, Recovery Secured, Resolved and Rescued. For each define exact evidence source, reporting window, numerator, denominator, `as_of`, unavailable state/reason and timezone. Never infer Resolved/Rescued without authoritative TMS evidence.
- Timeline: source/category vocabulary, ordering/cursor, event immutability and PII policy.
- Takeover/release: closed reason enums, explicit confirmation, ownership expiry/lease behavior, permissions and audit event.
- Idempotency: canonical 32-byte value encoded as 43-character unpadded base64url, same-key/same-payload replay, changed-payload conflict, persistence scope and how the UI retains the same key through retries.
- Errors: distinguish 401 unauthenticated, 403 forbidden, 404 absent/cross-tenant concealment where applicable, 409 conflict/replay, 422 invalid input, 503 dependency not configured/unavailable, and network timeout/unknown outcome.

For M2, document exactly which worker functions are currently callable and their side effects. Do not claim a process wrapper, scheduler, heartbeat or worker isolation exists unless SENTINEL implements and tests it. Keep `reconcile_customer_actions_once()` caveat visible: it may project persisted response evidence to ACCEPTED/REJECTED; do not call it metadata-only recovery.

**Exit:** PIXEL confirms every planned consumer field is source-backed or explicitly marked unavailable; SENTINEL confirms session/security/DB provider facts; ORCHER freezes the contract version.

### M3 — Deterministic PostgreSQL 16 backend vertical slice (T+2h to T+10h)

Finish the MIP M3 customer path through real application services and PostgreSQL 16, with fake interpreter/executor only:

1. One-time link grant exchange; plain GET does not consume a grant; session idle/absolute expiry and cross-tenant isolation.
2. CSRF-protected inbound customer message with atomic message + idempotency reservation + Outbox.
3. Durable turn claim, lease/fencing and exactly-once projection.
4. Deterministic STOP and policy before interpreter; deterministic no-LLM reattempt/clarification path.
5. Valid IST date/slot and non-Sunday business rule. No inferred delivery promise.
6. Persist Pending Proposal; no Action before authenticated explicit confirmation.
7. Proposal delivery states QUEUED → AVAILABLE → DISPLAYED; Contacted only after persisted render ACK.
8. Session-bound CSRF-protected confirmation with policy/STOP/ownership revalidation and immutable Action + payload hash + stable idempotency identity + Attempt/Outbox.
9. Only the accepted Phase 3B dispatcher; fake executor records the request and returns a controlled accepted/rejected/unknown response.
10. Authoritative fake shipment snapshot drives final state; append-only timeline records inbound, proposal, confirmation, Action, dispatch, authoritative result and customer-visible state without PII.
11. Operator read/takeover/release path follows the actual permission contract. Human ownership pauses automation; release is explicit/audited; it never clears STOP.

**Mandatory STOP-01..STOP-10** must use actual customer-chat services and PostgreSQL-backed persistence. Include language variants (English/Hindi/Hinglish/Tamil), cross-shipment customer-wide suppression, STOP/send race, already-in-flight send outcome, durable opt-out Action, duplicate STOP, queued reminders/outbound cancellation, STOP plus takeover, post-STOP inbound behavior, and cross-tenant identity collision.

Coordinate SENTINEL-owned DB tests and locks; do not replace them with service mocks. Add FORGE-owned route/service/contract tests for the externally visible path.

**Exact acceptance evidence:** P1 with PostgreSQL 16 and required DB tests enabled, zero required DB skips; explicit case-by-case STOP matrix; one end-to-end trace/correlation ID from inbound turn through authoritative fake shipment event; timeline assertion; no live TMS requests.

**Exit:** FORGE posts code/test evidence, SENTINEL posts DB/RLS/race evidence, PIXEL posts contract-consumer conformance review, and ORCHER issues M3 GATE PASS.

### M4 — Narrow TMS sandbox Experiment A (T+10h to T+15h; only after M3 PASS)

Use only the existing owner authorization:
- one fresh synthetic non-production NDR/shipment;
- one immutable reattempt Action and stable idempotency key/payload;
- post-commit response-drop fault injection;
- only the pre-recorded tiny same-key/same-payload replay budget;
- authoritative read-only shipment GET to establish whether the effect committed.

Prerequisites: M1 secret handling accepted, M3 fake-executor journey accepted, current experiment harness audited, sandbox credential already available in the authorized local secret store, exact provider request/GET semantics and replay budget pre-recorded. Never ask for or paste credentials in GitHub/chat.

No production AWBs, real customers, RTO, address/prepaid/opt-out mutation, experiments B/C, new idempotency key, blind retry or general retry enablement. If any prerequisite is absent, report **BLOCKED** with the exact missing item. Do not simulate a pass.

**Exit:** reproducible redacted evidence proves request identity, post-commit response loss, replay behavior and authoritative GET. SENTINEL independently reviews evidence; ORCHER/owner accept before retry policy changes.

### M5 — Privacy gate and 300-case benchmark (T+10h to T+16h; can prepare in parallel, provider calls remain gated)

1. Validate dataset provenance and manifest hash; never relabel non-certified data synthetic. Keep raw conversations, phone/AWB/address and credentials out of Git.
2. Freeze split methodology to prevent conversation leakage; preserve gold labels and document adjudications.
3. Work with SENTINEL on upstream address classifier/capture/bypass. Regex redaction alone is insufficient. Address-bearing text must be parsed locally and must not reach an interpreter/provider.
4. Build deterministic/local evaluator first. External provider evaluation only after independent privacy/DLP and owner approval of data handling, retention, region, training/logging and deletion.
5. Use constrained structured outputs; model never receives TMS credentials/tools or direct action capability.
6. Report per-language/reason/action accuracy, clarification, hallucination, unsafe-action, PII leak canary and cost/latency metrics. Freeze prompt, model and dataset versions.

**Exit:** independently reviewed benchmark report or honest BLOCKED decision. Never report scores from an unapproved external call or on a leaked/tuned test set.

### M6 — Live frontend/backend integration support (only after M3, M4 and M5 gates)

Provide stable backend/API contracts and fix backend-owned gaps PIXEL discovers. Preserve:
- no false mock fallback in live mode;
- session/CSRF/idempotency/replay semantics;
- QUEUED/AVAILABLE/DISPLAYED truth;
- proposal != Action;
- explicit confirmation;
- STOP permanent suppression;
- tenant-scoped operator read/takeover/release;
- authoritative TMS state and PII-minimal timeline.

Do not edit `frontend/**`; PIXEL owns it.

### M7–M9 — Integrated hardening, staging and benchmark-ready signoff

Support independent QA-REDTEAM with reproducible backend fault/race/security evidence. Resolve only FORGE-owned defects. Supply runbooks for backend failure classification, unknown TMS outcome, idempotency replay, stuck conversation turn and authoritative reconciliation. Staging requires SENTINEL's platform work and owner-selected deployment/identity/secret decisions.

M9 cannot pass without M3–M8 acceptance, full exact-SHA P0/P1/P2/frontend/platform/aggregate gates, M4 evidence, approved benchmark (or owner-approved deterministic/no-LLM release classification), independent reviews, no unaccepted critical/high risks and owner signoff.

### M10 — Pilot is a separate owner decision

Prepare the capped-cohort plan only. Do not onboard real customers, send real messages or enable production TMS writes without a separate signed owner authorization.

---

## 4. 24-hour execution rules

- **T+0–30m:** baseline + concrete M3 gap inventory.
- **T+30m–2h:** freeze API/worker contracts and dependency map.
- **T+2–10h:** M3 backend end-to-end + STOP matrix.
- **T+10–15h:** M4 only if preconditions; otherwise log BLOCKED and use time for safe M3/M7 fixes.
- **T+10–16h:** M5 privacy/evaluation preparation in parallel; external provider only after approval.
- **T+16–20h:** M6 backend support only after M3/M4/M5 gates.
- **T+20–23h:** M7 hardening and M8 local/staging evidence only if owner choices exist.
- **T+23–24h:** exact-head reruns, evidence packet and honest M9 GO/HOLD.

At every milestone pause for the three-agent gate. Do not let one workstream sprint into a dependent milestone while another has a red gate.

## 5. Definition of your completion report

Post one final comment in the central issue with:
- exact main and PR branch/head SHAs;
- M0–M10 state individually (ACCEPTED / BLOCKED / NOT STARTED / NOT APPLICABLE);
- each M3 STOP case and E2E test result;
- P0/P1/P2/frontend/platform/aggregate run links and exact counts/skips;
- M4 experiment evidence or precise missing prerequisite;
- M5 dataset hash, privacy approval and measured scorecard or BLOCKED;
- open M6 API deltas and PIXEL handoff;
- M7 security/fault/performance evidence;
- M8 deployment/restore/rollback evidence;
- unresolved owner decisions and external dependencies;
- explicit external-side-effect statement (customer messages, TMS writes, provider calls, deployment: NONE unless authorized and evidenced).

**Do not say “complete” if M3, M4, M5, M6, M7, M8 or M9 criteria are not accepted.**
