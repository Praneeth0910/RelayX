# PIXEL — 24-Hour RelayX Completion Playbook

**Role:** Customer web-chat and operations-console frontend, UX truthfulness, accessibility, API consumer contracts and browser acceptance.  
**Canonical coordination:** RelayX Control Tower issue **TBD-24H** (the new issue created for this sprint; all progress, questions, blockers and cross-agent coordination go there).  
**Sprint window:** 2026-12-26 14:12 IST → 2026-12-27 14:12 IST.  
**Execution baseline:** `main` at `e57e9c5fc3501bef3dbed6b07056176d18f69815` (PR #140 is merged). Refresh main before creating a branch.

> **Non-negotiable:** M6 live integration is downstream of M3, M4 and M5 in the accepted Master Implementation Plan. Work in parallel on contracts, audits, UX/test preparation and explicit mock-only preview, but do not wire live customer/operator flows to guessed or unaccepted APIs. No false success, fabricated KPI, silent mock fallback, browser-side PII redaction or bypass of consent/session/STOP rules.

---

## 1. Mission and path ownership

Own all frontend implementation in `frontend/**): customer web-chat, operations console, API client, UI state projection, accessibility, responsive layout, frontend unit/component tests and Playwright.

Your job is to make the current mock/fixture UI ready for a truthful real-API integration, then complete M6 only when the MIP's prerequisite gates are accepted.

Do not edit backend, DB, migration, CI workflow, Docker, secret, worker or API schema paths. Do not create guessed endpoints or modify fixture data to make a live screen look successful.

---

## 2. Shared milestone protocol

All three agents work concurrently within the same milestone. No next milestone begins until FORGE, SENTINEL and PIXEL have posted evidence and ORCHER has recorded **GATE PASS** in the new central Control Tower issue.

Use:

`[PIXEL][M#][IN PROGRESS|BLOCKED|READY FOR GATE|ACCEPTED]`

Each milestone report states: exact base/head SHA, changed paths or “no code changed”, API schema/source references, test run links/counts, accessibility/browser evidence, unsupported API behavior, cross-agent dependencies, external effects and remaining blockers.

Do not use old issue comments as current truth; all coordination now goes to the new central issue. PR comments remain reserved for code-specific review.

---

## 3. Current baseline and known frontend/API gaps

The last source-backed consumer review identified these issues; re-check against current main and FORGE's latest response before coding:

1. Existing operations queue consumer uses `GET /api/v1/ops/conversations` and supports only status/owner/query filters. Required queue filters (brand, reason, language, age, attempt, confidence, opt-out/STOP and Action status) were not all present in the reviewed contract. Do not display a filter that the server does not implement.
2. Existing metrics DTO includes total/contacted/resolved/rescued and median/cost fields, but the reviewed contract did not include a complete Recovery Secured metric nor per-metric time window, numerator/denominator, source, `as_of` and unavailable state/reason.
3. Existing workspace generated a new idempotency key per click, used free-form reasons and allowed takeover/release without a confirmation step. The API uses closed reason enums and a canonical 32-byte idempotency key represented as 43-character unpadded base64url. Preserve the same key across a retry of the same logical mutation.
4. The reviewed ownership DTO did not expose `expires_at`. Do not invent expiry behavior or imply ownership duration unless FORGE confirms a versioned contract.
5. Timeline source/category shape needs a canonical agreement between backend and frontend. Preserve semantic event source distinction; do not map unknown categories to a fake TMS result.
6. A “Live API session” label must not appear before a successful protected API/session exchange. When no token/session exists, show an explicitly labelled synthetic preview or an unauthenticated/disabled state, never an implied live session.
7. The exact address marker `[REDACTED_ADDRESS]` has a detailed localized presentation/accessibility specification, but there is no source proof that backend is producing a fully safe projection. UI rendering cannot substitute for upstream DLP.

---

## 4. Milestones and timeboxes

### M0 — Main baseline and consumer inventory (T+0 to T+30m)

1. Confirm current main SHA and review the accepted MIP and current status.
2. Re-fetch FORGE's exact API/OpenAPI/DTO contract and SENTINEL's session/auth/runtime facts.
3. Audit all frontend data sources: fixture/mock, live API, preview state, mutation flows, timeline and KPI calculations.
4. Create a capability matrix with each feature classified:
   - IMPLEMENTED + CONTRACT VERIFIED
   - IMPLEMENTED BUT INCOMPLETE
   - NOT IMPLEMENTED
   - BLOCKED BY BACKEND/SECURITY CONTRACT
5. Record exact frontend file and backend source reference for every row.

**Exit:** common main/contract baseline shared by all three agents; ORCHER records GATE PASS.

### M1/M2 — Contract freeze, UX and acceptance preparation (T+30m to T+3h)

Prepare the canonical frontend consumer contract without guessing:
- Customer one-time link exchange and session read; cookie, CSRF, idle/absolute expiry and error behavior.
- Conversation read, customer message submit, render ACK, proposal display and explicit confirmation/replay.
- QUEUED → AVAILABLE → DISPLAYED lifecycle; only persisted authenticated DISPLAYED ACK may drive Contacted.
- STOP behavior is permanent, customer-wide; no re-opt-in or “undo” action. UI must not imply an outbound acknowledgement after STOP if backend suppresses it.
- Queue route, cursor and safe row fields; list only implemented server filters.
- Four metrics: Contacted, Recovery Secured, Resolved and Rescued, including definitions, window, numerator/denominator, authoritative source, timezone, `as_of`, and unavailable/reason state.
- Timeline source types, categories, order/cursor and PII-safe rendering.
- Takeover/release closed reason enum, explicit confirmation, canonical idempotency key and replay/conflict behavior, permissions and any ownership expiry actually returned by API.
- HTTP/network semantics (401, 403, 404, 409, 422, 503, timeout/unknown outcome).

Produce a mapping table from each screen/control to exact contract operation, permission, success response and failure state. Ask FORGE for missing facts in the central issue; do not implement guessed APIs.

Prepare the M6 browser test suite and wiremock/test-service strategy. It must prove actual network calls and persisted results after the gate opens; tests against fixtures remain explicitly preview-only.

**Exit:** FORGE freezes backend contract; SENTINEL confirms session/security facts; PIXEL reports every consumer matched/unmatched. ORCHER records GATE PASS.

### M3 — Backend vertical-slice consumer acceptance (T+2h to T+10h)

While FORGE and SENTINEL implement/test M3, remain in design and contract-conformance mode:
1. Review the exact M3 endpoint schemas and route behavior as they land.
2. Run a consumer compatibility review against generated OpenAPI/types; report field, enum, auth and replay mismatches.
3. Ensure customer proposal preview is driven only by server-issued opaque proposal ID, status, expiry and typed safe display fields. Never derive a proposal ID from text.
4. Ensure confirmation is explicit, session-bound and CSRF-protected. Duplicate submit uses the same idempotency identity; payload conflict is visible and cannot create a second Action.
5. Distinguish message queue/availability/render states. Do not mark Contacted on queue acceptance.
6. Ensure operator ownership and STOP states are truthful and permissions are enforced.
7. Validate the customer/operator timeline does not expose raw PII and distinguishes TMS evidence, customer communication, Action state, human intervention and RelayX audit.
8. Retain preview shell only with a visible “Synthetic preview” label; no silent live-to-mock fallback.
9. Do not claim M6 is accepted from component tests or from backend CI.

**Exit:** all consumer contract findings closed or explicitly deferred by owner, M3 backend acceptance evidence exists, and ORCHER records GATE PASS.

### M4 — Controlled TMS Experiment A (T+10h to T+15h; only after M3 PASS)

No frontend TMS write path is permitted. Support only presentation requirements for the experiment report and truthful status:
- request accepted vs shipment resolved vs rescued are separate;
- ambiguous outcome is UNKNOWN_OUTCOME/HUMAN_REVIEW, never “success”;
- the timeline shows authoritative GET evidence with source/time and no secret/PII.
No direct browser/provider/TMS API request. Experiment A is FORGE-led and only the already-authorized single synthetic reattempt.

### M5 — Privacy/DLP and benchmark support (T+10h to T+16h; preparation may run in parallel)

Complete the frontend component/test specification for localized address marker rendering:
- Replace only exact `[REDACTED_ADDRESS]` in an already-redacted server projection.
- Use server-projected locale: English, Hindi, Hinglish or Tamil; null/unknown fallback to English.
- Preserve all text, punctuation, spaces, tabs and newlines around tokens; support repeated/embedded occurrences.
- Do not replace generic `[REDACTED]` or near matches.
- Render as ordinary accessible, non-interactive inline text; no link, tooltip, disclosure, hover/focus reveal, live-region alert, animation or truncation.
- Preserve React text escaping; never parse HTML/Markdown or use `dangerouslySetInnerHTML`.
- Test literal script-looking strings as inert text, responsive wrapping and screen-reader wording.

**Hard privacy boundary:** do not attempt to redact raw customer addresses in the browser. Backend must guarantee only safe text reaches the client. If upstream zero-interpreter/zero-`complete_json` evidence does not exist, mark ADDR-01 BLOCKED and do not connect a live customer transcript.

No external LLM/provider call or raw dataset content may be introduced to frontend code or browser bundles.

### M6 — Live frontend/backend integration (T+16h to T+20h; only after M3 + M4 + M5 GATE PASS)

When ORCHER explicitly opens M6, use one current-main feature branch with only `frontend/**` changes.

**Customer chat**
1. Explicit one-time link exchange, session read/expiry, CSRF and secure cookie handling.
2. No bearer/customer secret in localStorage or sessionStorage; CSRF token stays in memory.
3. Conversation fetch and message submit use stable request/idempotency semantics.
4. Server response drives Pending Proposal preview; explicit confirmation uses the server-issued proposal and same logical idempotency key on retry.
5. QUEUED, AVAILABLE and DISPLAYED are visibly different. Render ACK only after actual rendering and server confirmation.
6. STOP is permanent and customer-wide; no re-opt-in UI, no undo, no misleading success notification.
7. Network errors, 401/403/409/503, timeout, stale session, duplicate click, replay and conflict have honest states.

**Operations console**
1. Queue consumes only the canonical tenant-scoped API; supported filters only; identifiers masked.
2. Metrics are returned by server and accompanied by source/window/denominator/as_of/unavailable metadata. Do not compute rescue rate from fixtures or conversation status.
3. Detail view has truthful session/permission state, safe message and proposal data, and distinct timeline source categories.
4. Takeover/release uses server reason enums, explicit confirm, stable idempotency key, permission checks, replay/conflict states and authoritative expiry only if provided.
5. Distinguish Recovery secured, Resolved, Rescued and Not yet known.
6. API failure remains visible; never fall back to fixtures in live mode.

**Testing:** unit/component, accessibility and Playwright desktop/tablet/mobile against real backend test services. Assert requests, cookies/CSRF behavior, state persistence and no fake fixture fallback.

**Exit:** no operational screen relies on fixture data in live mode; actual browser journey proves API calls and persisted outcomes. ORCHER records M6 GATE PASS.

### M7 — Security, reliability and accessibility validation (T+20h to T+23h)

Add/execute:
- session expiry and link replay, CSRF/origin/cookie tests;
- permission/tenant boundary, IDOR and forbidden-action states;
- idempotency retry and payload conflict;
- XSS/rich-text injection and untrusted timeline metadata;
- PII display/logging canaries;
- keyboard, screen-reader, responsive, contrast and focus tests;
- slow network, reconnect, stale session, double click and backend outage.
Fix only frontend-owned defects. Independent QA-REDTEAM review is required; if absent, report HOLD.

### M8/M9 — Staging smoke and benchmark-ready signoff (T+23h to T+24h)

For the owner-selected environment only, prove:
- frontend build artifact is pinned to exact backend/API commit;
- origin, HTTPS, cookies, CSRF/CORS and CSP align;
- no secret appears in bundle/source map/console/storage;
- loading/error/permission/stale/empty states work;
- telemetry contains no customer text/phone/AWB/address;
- rollback restores prior UI version without incompatible API behavior.

Do not label local mock or preview as staging. M9 requires all M0–M8 gates and owner signoff.

### M10 — Pilot boundary

Prepare the operator/customer workflow guide and truthful pilot states only. No real customer onboarding, messaging or production traffic without a separate explicit owner authorization.

---

## 5. 24-hour checkpoints

- **T+0–30m:** main + frontend/API inventory.
- **T+30m–3h:** exact API/session consumer contract and M6 test matrix.
- **T+2–10h:** M3 consumer review in parallel; no live UI integration until ORCHER gate.
- **T+10–16h:** M4/M5 evidence presentation and privacy-safe component prep.
- **T+16–20h:** M6 implementation only after all prerequisites pass.
- **T+20–23h:** M7 browser/security/accessibility validation.
- **T+23–24h:** exact-head frontend/aggregate reruns and release evidence.

Post updates at T+2h, T+8h, T+16h and T+24h, plus every blocker. Do not wait silently for FORGE; state exactly which contract is missing.

## 6. Final report

Provide:
- exact current main/branch/head and changed frontend paths;
- screen-to-endpoint contract crosswalk;
- which mock surfaces remain and whether explicitly labelled;
- queue filters actually implemented vs deferred;
- all four metric semantics and source fields;
- session/CSRF/cookie/idempotency behavior;
- address marker locale/accessibility/XSS test matrix and upstream DLP dependency status;
- unit/component/accessibility/Playwright counts with desktop/tablet/mobile;
- actual API network/persistence evidence, not only mocks;
- unresolved backend/security/owner decisions;
- explicit confirmation that no raw customer data or external provider call was sent through the frontend.

Never claim live integration while a route is mocked, guessed or not tested against a real backend acceptance service.
