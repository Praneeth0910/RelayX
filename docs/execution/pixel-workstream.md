# PIXEL — Frontend & Product Experience Workstream

- **Current status:** M1 frontend foundation and M2 synthetic operations preview are merged. The current frontend is not wholly disconnected: conditional operator API paths and an opt-in customer live-mode path exist in source. Their integration and activation remain **M6 HOLD / NOT AUTHORIZED** pending M0–M5 prerequisites and explicit ORCHER/owner approval.
- **Last checked:** 2026-12-27 (post-PR #176/#175 merges, integrated-tree source revalidation).
- **Current accepted main:** `7f17e58d2a0c84cfff80a989e880317315e1c467`.
- **PIXEL-owned paths:** `frontend/**` and this workstream record only. ORCHER retains canonical project status, engineering log, master plan, and control-tower ownership.
- **Primary issue:** [#28 — PIXEL Frontend & Product Experience](https://github.com/Praneeth0910/RelayX/issues/28).
- **Control Tower:** [#142 — RelayX coordination](https://github.com/Praneeth0910/RelayX/issues/142).
- **Latest PIXEL evidence:** this post-merge integrated-tree revalidation follows SENTINEL #8112849064, REDTEAM #8112857649, SENTINEL #8112875341, ATLAS #8112877844 and baseline correction #8112887119. PR #177's simulation is merged; the combined PR #176 test conflict and legacy address persistence remain open.
- **Recent owner merges:** ORCHER PR #172 (`897d9c22f3ac4d500cc908e1cefd855cb56fba23`), PIXEL PR #173 (`06372e9547594aaa91d547fc3edb457768ea5103`), FORGE PR #174 (`0d2c727a8bfe9595aab3aa97a88f1e68e5b2c4aa`), FORGE PR #177 (`b1b63dd8d9307b713b104f49cd0cfc5f645fb69d`), FORGE PR #176 (`a0215d6b7551ad5422ca5ea8702e2b28c7ca7686`) and PIXEL PR #175 (current main `7f17e58d2a0c84cfff80a989e880317315e1c467`) are merged. PR #177 adds read-only REATTEMPT simulation and blocks new evaluation-route ADDRESS_CORRECTION capture; PR #176 adds an evaluation test that conflicts with that new simulation guard and has not been validated on the combined main tree.
- **This PIXEL refresh:** `docs/pixel-post-177-integrated-readiness-20261227`, based directly on current main `7f17e58...`; documentation-only changes to the frontend README and this PIXEL-owned record.

This file is PIXEL's implementation and consumer-readiness record. It does not supersede ORCHER's canonical status ledger or grant permission to activate live customer/operator behavior.

## 1. Current readiness checkpoint — 2026-12-27

### Accepted frontend baseline

- PIXEL's frontend foundation PR #53 is merged.
- The synthetic operator conversation workspace and its follow-up selector fix (PRs #89 and #91) are merged.
- Phase 5 final acceptance PR #106 is merged. The existing frontend implementation remains the last accepted UI baseline; the current task does not change React components, routing logic, API clients, CSS, or tests.
- Current main is `7f17e58...` after owner merges #170–#177. PR #174 initially added evaluation ADDRESS_CORRECTION proposal persistence; PR #177 then changed the evaluation route to block new address proposal capture and added read-only REATTEMPT simulation. PR #176 subsequently merged an evaluation HTTP-to-PostgreSQL test that expects the pre-PR-#177 fake-dispatch behavior. PR #175 is the previous PIXEL documentation merge; this follow-up refreshes it against the combined tree. PR #171 reconciled `docs/contracts/backend-api-v1-proposal.md`; the API proposal is no longer part of the stale-documentation finding.
- Main currently reports `protected=false`, required-status enforcement off, and no repository rulesets. OD-12/M0 remains HOLD. M3 remains FAIL/HOLD: the merged PR #176 evaluation integration test conflicts with the PR #177 fake-executor prohibition, and no PG16/backend run was observed on combined main. M4 Experiment A is NOT RUN; M5 remains privacy HOLD. PR #177 blocks new route-side address capture but does not remediate previously created clear-address rows.

### Actual frontend mode and route behavior

The source must be described as **default preview plus gated conditional API paths**, not as a wholly non-connected application.

- **Dashboard:** without an operator token it uses synthetic preview behavior. When `OperatorSessionProvider.isConnected` is true, the dashboard calls the operator brand and metrics API clients.
- **Queue:** without an operator token it renders local queue fixtures. When `isConnected` is true, it calls `GET /api/v1/ops/conversations` and renders API results; live lookup by conversation UUID is also exposed. Queue-list functionality is therefore not always fixture-only.
- **Conversation detail and timeline:** the route selects `LiveConversationWorkspace` when `isConnected` is true. That workspace requests conversation detail and timeline from the operator API.
- **Ownership controls:** the live workspace sends takeover/release POST requests. These are consequential backend mutations, not preview-only controls, when the live workspace is mounted.
- **Customer chat:** the page defaults to the mock component. `NEXT_PUBLIC_CUSTOMER_CHAT_MODE=live` selects `LiveCustomerChatPage`; this opt-in does not by itself make the backend customer router available or prove that customer session/provider prerequisites are met.
- No source change in this documentation refresh changes any of those mode-selection rules or activates a live path.

### Source-backed M6 findings

The following were rechecked against the exact current-main file blobs:

| Area | Current source evidence | Finding / required resolution |
|---|---|---|
| Operator client state | `frontend/components/ops/operator-session-provider.tsx`, blob `8c566393b9d1b4c2b7d4bd30d410d96ab4e476f6` | `setAccessToken` sets `isConnected` from `Boolean(trimmed)`. It does not wait for a successful backend verification request. |
| UI labels | `frontend/app/(ops)/queue/page.tsx`, blob `45b24a2e199895e05e90fdc431e054ef7f379e91`; `frontend/components/ops/live-conversation-workspace.tsx`, blob `04377a5d426df2268c03fef5b033109765962164` | “Live session” / “Live API session” can be shown from token presence alone. Change to truthful token-present / verification-pending / verified / rejected / unavailable states before acceptance. |
| Queue search | `backend/app/api/routes/operations.py`, blob `f865b36e7d58550d4cd8c0def11a59558b898473` | List query searches conversation UUID, NDR reason code, synced TMS status, and payment mode. It does not search AWB, customer name, or phone. UI placeholder “Case ID, masked AWB or NDR reason” is inaccurate. |
| Ownership idempotency | `frontend/components/ops/live-conversation-workspace.tsx`, blob `04377a5d426df2268c03fef5b033109765962164` | `runOwnership` creates a new random idempotency key on each invocation. Reinvoking after an ambiguous response sends a different key, not a replay of the same logical mutation. |
| API routing/auth | `frontend/lib/ops/api-client.ts`, blob `a34000c5f39ad118e5958a8319366538a3462e1f` | API calls use relative `/api/v1/...` URLs, a Bearer header, and `credentials: "omit"`. A same-origin proxy/route contract or an explicit API-origin/CORS design is required. Each backend request still validates bearer auth and permissions; this UI-state flaw is not evidence of an auth bypass. |
| Customer route selection | `frontend/app/(customer)/chat/page.tsx`, blob `b1b9c71ced493f0f4d5e7c821178479bb51849b4`; `frontend/lib/customer-chat/live-mode.ts`, blob `6a208e857c4c64b9206f332557bcc6bfbbc0c5be` | Mock is the default. Live mode is selected only when `NEXT_PUBLIC_CUSTOMER_CHAT_MODE=live`; backend customer route composition is independently feature-flagged. |
| Backend app composition | `backend/app/main.py`, blob `b8499c7fa793d3d0a55ca4378771f04d8170a4c3` | Persistent customer router is included only when `customer_chat_acceptance_enabled` is true; otherwise only the test environment mounts the in-memory customer router. Lifespan requires trusted non-production key-provider composition. Test actual `create_app` mount behavior in both flag states before activation. |
| Evaluation address correction vs customer chat | `backend/app/api/routes/evaluation.py`, current blob `fc9528ad6ae55d7a87dfe4acaaca4174e9da4da0`; `backend/app/db/evaluation_persistence.py`, unchanged blob `c24f11dc604676b4740ac5d7cf2816040feb08e2`; customer contract `91a1e16796ad6723e69703be8fdea2322337118b`; card `4c0e0919aa3d27232fc3d4e38221c0fbc09d15d4` | PR #177 blocks new ADDRESS_CORRECTION proposal capture in the evaluation route and returns a support handoff. It does not encrypt or erase any clear address payloads created under PR #174; generic persistence/model and app-role immutability remain. Customer proposal remains opaque `proposal_id/status/expires_at` and its card is reattempt-specific. No customer-web address flow is implemented or approved. |
| Evaluation simulation / test contract | `backend/app/api/routes/evaluation.py` blob `fc9528ad6ae55d7a87dfe4acaaca4174e9da4da0`; `backend/app/services/actions/evaluation_dispatcher.py` blob `56f78aa72debf4394574cd86031d0db2da91c640`; `backend/tests/integration/test_m3_evaluation_customer_security.py` blob `4811d5f77c75ce90fe7a6598a12f1223e8c31b89` | PR #177's route calls READ ONLY REATTEMPT simulation and rejects a configured test fake executor. Merged PR #176's evaluation E2E test injects that fake executor and expects dispatch/ACCEPTED, so the affirmative turn hits HTTP 503 by design. PR #176/177 green CI ran on separate pre-combined heads; no PG16/backend run was observed on combined main. FORGE must reconcile and validate one combined exact SHA. |
| Documentation | `frontend/README.md`, prior blob `b1a00d74332aa8045dd76beda8db6131699ee373` | It claimed the whole app did not authenticate/fetch/call backend APIs and that operator dashboard/queue/detail/timeline were not connected. That description is materially stale; this PIXEL docs branch corrects it. |

### Evaluation ADDRESS_CORRECTION is blocked; existing stored-data finding remains

PR #174 initially introduced durable ADDRESS_CORRECTION proposal capture in the separate `/api/eval` surface. PR #177 subsequently changed the active evaluation route to return a localized support handoff instead of creating or simulating a new address proposal. This reduces further capture through the evaluation flow, but it does **not** remediate records already stored by the earlier implementation or make address correction customer-ready.

**Current route behavior after PR #177**

- Current route blob: `backend/app/api/routes/evaluation.py`, `fc9528ad6ae55d7a87dfe4acaaca4174e9da4da0`. For an address-update intent, the route now returns an address-correction-unavailable/support response and does not call `record_proposal` or a simulator for ADDRESS_CORRECTION. An existing in-memory pending ADDRESS_CORRECTION session also receives the unavailable response, not a simulated confirmation.
- The address extraction helper still exists and can parse imperfectly, but the current route no longer persists its result. Keep that helper fail-closed until missing fields, instruction text, exact-value confirmation and serviceability behavior are redesigned.
- The current implementation does not expose any customer-web address-correction proposal or button.

**P1 — HIGH: previously stored clear residential-address payloads are not remediated**

- `backend/app/db/evaluation_persistence.py`, unchanged blob `c24f11dc604676b4740ac5d7cf2816040feb08e2`, canonicalizes address fields to a plain dictionary (L85–102) and the PR #174 path inserted that object into `CustomerProposal.payload_redacted` JSONB (L417–429).
- `backend/app/db/models.py`, blob `ee9dcc8e5b0dbd39b151dc3704bb40d38ab74c6c`, still maps `payload_redacted` to ordinary JSONB (L832); no ciphertext/key-reference/key-version envelope was added by PR #177.
- The earlier PG16 test asserted persisted JSONB equality with the supplied address object (`backend/tests/integration/test_m3_evaluation_customer_security.py`, prior PR #174 lines 1215–1262). That test proved clear persistence, not privacy protection.
- STOP changes pending proposals to `CANCELLED` but does not scrub the payload. Expiry checking is not erasure. SENTINEL confirmed the app role has no DELETE privilege and a delete-rejecting trigger exists; no separate privileged retention/cryptographic-erasure lane has been approved.
- **PR #177 did not delete, encrypt or scrub any pre-existing address proposal rows.** The old rows remain an M5 privacy/data-retention blocker until the data owner approves and verifies a privileged, audited remediation path. Do not weaken the app-role DELETE/immutability guard as a shortcut and do not enter new real residential addresses through the evaluation route.

Required evidence before M5 can pass: tenant-bound, purpose-separated encryption before any future durable insert (or no durable address persistence until available); key reference/version and AAD binding; minimal non-PII audit projection; an approved privileged/audited retention and cryptographic-erasure process for PENDING, CONFIRMED, CANCELLED and expired rows; and PG16 canaries proving clear address values are absent from database JSON, logs, timeline, outbox and rendered projections, including for old rows after remediation.

**P1 — address extraction and informed confirmation must be fixed before re-enable**

- The prior route helper in `backend/app/api/routes/evaluation.py` (old PR #174 blob `040278c13361cdcef07a14092e87f79869813557`, L676–712) could retain instruction wording in line1 and synthesize `"Near main road"` / `"Unknown"` when landmark/city were absent.
- Prior confirmation templates (`backend/app/services/conversations/templates.py`, blob `ef3488be397f834af701996971a22772d86aa1a6`, L22, 44, 66, 88) did not echo the exact normalized fields. PR #177 now blocks the route instead of using this payload.
- Before re-enable, preserve missing fields as missing, strip instruction framing without guessing, request targeted clarification and show the exact final allowlisted values for informed confirmation.

**P1 — complete-address and pincode serviceability policy**

- `backend/app/services/conversations/policy.py`, blob `7ac878ca5a111eb877411cba11231a2057493b3b`, requires address_line1, landmark, city and pincode (L69–92), then a positive exact-pincode validity and serviceability result (L96–117).
- PR #174's original evaluation path checked six-digit format only. PR #177 now blocks address proposal creation, but any future implementation must reuse an approved trusted serviceability result; six digits alone are not evidence of a serviceable destination.

**P2 — provider write-back and carrier STOP are not implemented**

- The customer-proposal Action factory (`backend/app/services/actions/customer_proposal.py`, blob `6785f277daea8609f0ec9a450f850f4076acfdb5`) remains REATTEMPT-only.
- The global evaluation/customer-chat startup invariant remains writes-disabled/dry-run. No ADDRESS_CORRECTION Action, TMS acknowledgement or authoritative timeline is established.
- Evaluation STOP writes local suppression/audit state only; it is not carrier-side OPT_OUT synchronization.

**Merged no-network REATTEMPT simulation — PR #177**

Current dispatcher blob: `backend/app/services/actions/evaluation_dispatcher.py`, `56f78aa72debf4394574cd86031d0db2da91c640`. Current route blob: `backend/app/api/routes/evaluation.py`, `fc9528ad6ae55d7a87dfe4acaaca4174e9da4da0`.

- PR #177 adds `simulate_pending_confirmation` for **REATTEMPT only**. It opens a PostgreSQL READ ONLY transaction and validates tenant/customer/shipment/conversation/proposal identity, PENDING status, expiry, canonical reattempt payload, persisted brand allowlist, no human owner and customer-wide STOP/suppression.
- It returns a closed `SIMULATED_ONLY` receipt with `provider_request_sent=false` and no ActionStatus, Action ID or provider ACK semantics. The route verifies the receipt and returns localized copy stating no carrier request was sent and the shipment did not change. Because evaluation start has already performed a read-only NDR GET, SENTINEL/ATLAS flagged that blanket phrase as ambiguous; the intended statement is **no carrier action/write request was sent and no shipment change was made**. This backend copy correction is FORGE-owned and is not implemented by this frontend documentation update.
- The durable proposal remains PENDING. There is no Action, Outbox, Attempt, Permit, provider event or timeline row. No executor, writer, write-control resolver, proposal-confirmation mutation or `dispatch_next_action` call is reachable from simulation.
- The completion marker is ephemeral evaluation-session state; repeated messages are answered as already simulated. The simulation receipt is not a customer-web-chat proposal projection and is not shown in the frontend.
- ADDRESS_CORRECTION is rejected by the simulation service; the evaluation route gives a support handoff and creates no new proposal.
- The existing APP_ENV=test fake-executor mechanics tests remain a separate path. Their provider-shaped ACCEPTED/TMS timeline is not simulation evidence and not proof of a real provider operation.

**Frontend boundary**

- The customer web-chat API remains `/api/v1/customer/...`. `CustomerPendingProposal` exposes only opaque `proposal_id`, `PENDING` and `expires_at`; it has no action discriminator or address fields.
- `CustomerProposalCard` remains hard-coded “Confirm delivery reattempt”. Do not feed it ADDRESS_CORRECTION or `SIMULATED_ONLY` evaluation results.
- No frontend simulation or address-correction UI is implemented or authorized. The backend evaluation simulation must not be relabelled as a customer confirmation, carrier acceptance, scheduled delivery, rescue or shipment resolution.



**Combined-main P1 — PR #176 test conflicts with PR #177 simulation boundary**

- Merged test: `backend/tests/integration/test_m3_evaluation_customer_security.py::test_http_to_postgres_confirmed_reattempt_uses_only_test_fake_executor`, blob `4811d5f77c75ce90fe7a6598a12f1223e8c31b89`, lines 1479–1644.
- It configures `APP_ENV=test` with `evaluation_executor_factory` and expects the affirmative evaluation HTTP request to return 200, call the fake executor, set `action_completed=True`, confirm the proposal and persist Action/Outbox/Attempt/Permit plus a provider-shaped acceptance timeline.
- Current merged dispatcher `simulate_pending_confirmation()` explicitly rejects whenever the test fake executor is configured (blob `56f78aa72debf4394574cd86031d0db2da91c640`, L233–235). The evaluation route catches that and responds HTTP 503 (blob `fc9528ad6ae55d7a87dfe4acaaca4174e9da4da0`, L1274–1285).
- Therefore the merged test is incompatible with the current route by design. Its green exact-head checks were run against the pre-PR-#177 base and do not validate the combined tree.
- Push runs observed on #176 merge `a0215d6b...` and current main `7f17e58...` contained only Frontend validation; no PostgreSQL/Phase 1 backend run was returned for the combined tree.
- Required: FORGE must either rewrite the evaluation route test to assert the read-only `SIMULATED_ONLY` result (no fake executor and no provider artifacts) or move dispatch-mechanics coverage to the separate customer-chat vertical-slice harness. Do not weaken the simulation guard or represent fake ACCEPTED/TMS-source rows as provider acceptance.

**Disposition:** new ADDRESS_CORRECTION capture through the evaluation route is blocked by PR #177; historical clear-address proposal rows remain a HIGH M5 privacy/retention blocker. REATTEMPT simulation is implemented and merged, but is an evaluation-only no-network result, not product/provider acceptance.

### M6 acceptance checklist

**P0 — must close before any live operator mutation path is accepted**

1. Replace token-presence connection state with a truthful server-verified operator identity lifecycle; no “Live session” label before verification.
2. Decide and document the deployment routing contract for relative API URLs (same-origin reverse proxy, or explicit API origin + CORS), including permitted origins.
3. Preserve one idempotency key and identical payload across ambiguous retries of the same takeover/release intent; do not mint a new key on each retry.

**P1 — runtime composition and query semantics**

4. Test the actual `create_app` factory/router mount with the customer flag disabled and enabled using approved non-production providers/settings. A router-only OpenAPI/schema test is not sufficient.
5. Correct the queue search placeholder and consumer contract to match the supported fields: conversation ID, NDR reason, synced TMS status, and payment mode. Do not promise AWB/name/phone lookup.

**P2 — documentation and exact-head acceptance**

6. Keep `frontend/README.md` and this workstream record aligned with the implementation. The API proposal drift is resolved by PR #171; ORCHER's canonical current-status/engineering-log refresh was merged in PR #172.
7. Do not wire evaluation ADDRESS_CORRECTION into customer web chat until the HIGH plaintext-storage/retention finding, extraction/informed-confirmation defect, and missing pincode-serviceability validation are fixed and independently accepted; then require a separate customer-facing API contract and action-specific display/confirmation tests.
8. After prerequisites are accepted and ORCHER/owner authorizes the bounded frontend slice, run exact-head frontend lint, typecheck, unit/component/accessibility tests, production build, and desktop/tablet/mobile Playwright. Path-skipped jobs are not passes.

### Backend and platform gates

**Customer runtime — BLOCKED / FAIL-CLOSED**

- Backend customer route handlers are present, but the persistent router is mounted only with `customer_chat_acceptance_enabled`.
- The application lifespan requires a complete injected/loaded `CustomerChatKeyProviders` graph and safe non-production settings. Setting the flag alone is not sufficient proof of a valid runtime.
- Customer grant/session, CSRF, origin, message idempotency, delivery, proposal-read and explicit confirmation semantics must be independently accepted before browser reliance.
- Keep `NEXT_PUBLIC_CUSTOMER_CHAT_MODE` at its default mock value until the backend and owner gates are satisfied. No production/customer traffic is authorized.

**Operator runtime — PARTIAL / NOT ACCEPTED FOR M6**

- Backend operator routes exist and validate permissions, but frontend browser identity acquisition, token lifecycle, UI verification state, routing, and same-key retry behavior are not complete.
- The live operations paths are conditional and currently selectable from a non-empty in-memory token. Do not confuse this source capability with a production-supported login flow or an owner-approved activation.
- No BFF/IdP handoff or token renewal contract is accepted in the current frontend.

**Release prerequisites**

- M0/OD-12: branch governance and required-pr-gate enforcement must be configured and independently verified.
- M3: the merged PR #176 evaluation test conflicts with PR #177's simulation guard; FORGE must reconcile it and run the combined PG16 suite. STOP-01..10 and authoritative readback/freshness/correlation evidence remain incomplete.
- M4: Experiment A remains NOT RUN and independently gated.
- M5: provider/privacy/DLP/retention and ADDR-01 approval remain outstanding; PR #177 blocks new evaluation address capture but does not remediate historical clear-address JSONB rows or establish retention/erasure.
- M6 live customer/operator expansion remains blocked behind those prerequisites and explicit ORCHER/owner authorization.

## 2. PIXEL coordination record

- [Original PIXEL route/endpoint/auth/CSRF/idempotency crosswalk](https://github.com/Praneeth0910/RelayX/issues/142#issuecomment-8102773823).
- [Six-point M6 acceptance checklist](https://github.com/Praneeth0910/RelayX/issues/142#issuecomment-8102940846).
- [Post-merge source revalidation](https://github.com/Praneeth0910/RelayX/issues/142#issuecomment-8103159005).
- [Current-main revalidation after PR #170/#171](https://github.com/Praneeth0910/RelayX/issues/142#issuecomment-8110690908).
- [Post-merge PIXEL consumer report and PR #173](https://github.com/Praneeth0910/RelayX/issues/142#issuecomment-8111714575); PR #173 is merged.
- [ORCHER post-merge verification of PR #174](https://github.com/Praneeth0910/RelayX/issues/142#issuecomment-8112377849).
- [FORGE PR #177 exact-head acceptance and scope](https://github.com/Praneeth0910/RelayX/issues/142#issuecomment-8112737917): REATTEMPT-only read-only simulation merged at `b1b63dd...`.
- [SENTINEL simulation review / F1-F2 follow-ups](https://github.com/Praneeth0910/RelayX/issues/142#issuecomment-8112849064).
- [REDTEAM integrated-tree regression + privacy HOLD](https://github.com/Praneeth0910/RelayX/issues/142#issuecomment-8112857649).
- [SENTINEL combined-tree/test-contract review](https://github.com/Praneeth0910/RelayX/issues/142#issuecomment-8112875341).
- [ATLAS integrated-tree QA](https://github.com/Praneeth0910/RelayX/issues/142#issuecomment-8112877844).
- [SENTINEL correction that PR #175 merged](https://github.com/Praneeth0910/RelayX/issues/142#issuecomment-8112887119).
- [ORCHER corrected customer-chat/STOP evidence crosswalk](https://github.com/Praneeth0910/RelayX/issues/142#issuecomment-8112634692).
- The API proposal portion is resolved by PR #171. PR #177 blocks new evaluation ADDRESS_CORRECTION capture but does not remediate historical address rows or add a customer-web feature. Canonical status/log updates remain ORCHER-owned.

## 3. PIXEL execution boundary

PIXEL owns `frontend/**` and this workstream record. No backend routes, migrations, workflow definitions, shared runtime secrets, canonical ORCHER status/engineering-log files, or provider/TMS runtime behavior are changed by PIXEL.

1. Keep customer live mode disabled and do not expand operator API mode until M0–M5 dependencies pass and ORCHER/owner gives explicit activation authorization.
2. Make only bounded frontend-owned corrections that are explicitly assigned and do not bypass those gates.
3. Do not call real customer, provider, sandbox or TMS endpoints; do not use production AWBs or customer data.
4. Do not enable workers, schedulers, workflow dispatches, deployment or external LLM activity.
5. Open one consolidated PR for the current documentation-only consumer-map correction; owner reviews and merges. PIXEL does not self-approve or self-merge.

**Current disposition:** the source-backed M6 consumer audit is current at main `7f17e58...`. PR #177 provides the REATTEMPT-only read-only evaluation simulation and blocks new evaluation-route ADDRESS_CORRECTION capture; PR #176's evaluation integration test conflicts with that simulation guard and requires FORGE correction plus combined-tree PG16 validation. This documentation branch records the current UI boundaries and preserves the unresolved historical address PII retention finding. It does not implement frontend behavior, remediate existing stored rows, close M0–M5, or authorize live activation.

---

## Historical M1/M2 foundation record



> The following sections preserve the original M1/M2 proposal, foundation implementation history and earlier contract notes. They are historical context; the current status, exact baseline and dependency boundary are defined above.

## 1. M1 objective and strict scope

M1 establishes the product-facing frontend foundation only:

- Design tokens, typography, responsive page shells and navigation.
- Separate customer and operations surfaces.
- Accessible reusable UI primitives and truthful disconnected/loading/error states.
- Frontend tooling, unit/component tests and browser smoke tests.
- Frontend setup and architecture documentation.

M1 explicitly excludes API calls, authentication, browser sessions/BFF, customer grants, synthetic business records, fake metrics, simulated conversations, live shipment/customer data and operational action controls. Both surfaces remain previews until the owning backend/platform capabilities are implemented and accepted.

## 2. Decisions and current contract status

### Accepted M1 decisions

1. **One frontend application:** Next.js App Router with React and strict TypeScript.
2. **Styling and UI:** Tailwind CSS v4 with product-owned semantic CSS tokens and reusable primitives.
3. **Separate surfaces:** customer chat and operations console use separate layouts/navigation. Customer navigation must not expose operator routes; operations navigation must not link into customer routes.
4. **Truthful preview states:** no sample cases, fabricated metrics or fake connected/session states. Empty states must say what is not connected.
5. **Accessibility baseline:** skip links, keyboard-visible focus, semantic labels/status roles, responsive layouts and reduced-motion treatment.
6. **Frontend validation:** use Node 22.16.0 / npm 11.21.3, a committed package lock and `npm ci`. `packageManager` pins npm 11.21.3 and the npm engine range is `>=11.21.3 <12`. The lockfile belongs to PIXEL; CI workflow files belong to SENTINEL.
7. **PR discipline:** one consolidated M1 PR only after exact-head lockfile install, lint, typecheck, unit tests, production build and Playwright all pass. The project owner performs the merge.

### Approved API proposal is not API implementation

The API v1 shape proposal was owner-approved and merged through PR #38. This is an approved starting point for future client integration, not evidence that endpoints, persistence guarantees or auth transports are implemented.

- Customer bootstrap/read/message routes remain blocked pending a separately accepted scoped customer grant and browser transport.
- Operator routes need the merged operator principal plus implemented FORGE route/service behavior. The SENTINEL verifier merge does not itself implement the operator UI's APIs.
- Message delivery, consent suppression, idempotency, timeline projection and authoritative metrics must not be inferred from outbox processing state or mock values.

See [the API v1 proposal](../contracts/backend-api-v1-proposal.md), [PIXEL's consumer review in #28](https://github.com/Praneeth0910/RelayX/issues/28#issuecomment-8041512696), and [SENTINEL's persistence response in #30](https://github.com/Praneeth0910/RelayX/issues/30#issuecomment-8041273773).

## 3. Completed implementation on the PIXEL branch

The branch contains:

- Next.js App Router application with route groups for operations and customer surfaces.
- Operations routes: `/dashboard`, `/queue`, `/conversations/[id]`, `/settings/brands`.
- Customer route: `/chat`.
- Distinct customer and operations layout shells with separate navigation.
- Preview/disconnected notices; no API transport or auth/session code.
- Shared semantic design tokens, layout primitives, typography, responsive behavior and reduced-motion styling.
- Reusable Button, Badge, Panel, PageHeading, EmptyState, TextField, LoadingState, ErrorState and StaleState components.
- Skip links and visible keyboard focus treatment.
- Vitest + React Testing Library setup and Playwright desktop/tablet/mobile Chromium projects.
- Frontend setup, scripts and architecture notes.

### Toolchain

- Node engine range: >=22.13.0 and <23; `.nvmrc` selects Node 22.
- CI Node version: 22.16.0.
- npm package manager: 11.21.3 (aligned with SENTINEL workflow PR #43); npm engine range `>=11.21.3 <12`.
- Next.js 16, React 19, TypeScript, Tailwind CSS v4, ESLint flat config, Vitest and Playwright are declared in `frontend/package.json`.

### Test inventory (authored, not yet executed)

- Unit/component files contain 9 test cases across Button, class-name utility, status states and TextField.
- Playwright now contains 6 browser test cases across desktop Chromium, tablet profile and mobile Chromium projects, including explicit customer/operations link isolation and document-level overflow checks on both shells.
- The sixth browser case asserts customer/operations navigation isolation and checks document-level horizontal overflow on both surfaces at each configured Playwright project viewport.
- These counts describe authored tests only. They are **not passing-test counts**.

### Static M1 audit (source review only; not runtime validation)

- Customer and operations route groups have separate layouts and shells; operations navigation has no customer link and customer surface has no operations links.
- Both shells include keyboard skip links targeting their respective main content.
- Global visible focus treatment exists for links, buttons and form controls; reduced-motion preferences are respected.
- Responsive breakpoints are present at 1100px, 860px and 640px. On mobile, operations navigation becomes a horizontally scrollable nav row inside the shell; the document itself is expected to remain within the viewport.
- Preview and disconnected-state messaging remains explicit. No API/auth/mock record/action behavior was added.

This is source review and test authoring only. Browser behavior, screen-reader behavior and responsive layouts still require hosted exact-head validation.

## 4. Branch history and synchronization

- Original branch base: `9a83b8d870e9811de9384ff94cb523c7c235d6d3`.
- SENTINEL PR #40 was merged at `02029fcead47221b5d50f7afd474b23d3f25ae79`; it added the tested operator principal/platform baseline and frontend validation workflow.
- Orchestrator PR #41 merged at `5c58cab8f5b549e2cc1c1f4f69652d7e79c752c1`; PR #42 merged at `57dec4261e16d93d4922babd9704501c7f160de1`. Both changed only orchestrator-owned status/log/plan documentation.
- SENTINEL PR #43 merged at `6ee2562066352b187c0961e67444d9bc4499b250`; it updated both frontend workflow jobs to npm 11.21.3 while retaining Node 22.16.0.
- FORGE PR #44, `Phase 4 pure core: deterministic conversation engine`, merged at `2597c08c7a4d0214d15802b0c2379740dbb1931b`. Its 15 paths were backend conversation core/integration/tests and backend API/Phase 4 docs; no frontend overlap.
- Orchestrator PR #45, `docs(orchestrator): record Phase 4 pure-core acceptance`, merged at `c5f11c4278f9c1da6c54ad75ef4d1eb613195e34`. It changes only `docs/execution/current-status.md`, `engineering-log.md` and `phase-wise-execution-plan.md`; no PIXEL-owned path overlap.
- PIXEL synchronized PR #44 with normal merge `3fcf1e1f4736dccec630ed97cc84f984165b4d64` and PR #45 with normal merge `876e381c04a3930fc9d101a0c28309636737a068`. In both cases main was first parent and the previous PIXEL head second parent.
- After PR #45 sync, commit `fdf26ce86c191502d7c4e297631c0b9b3ffe9af1` restored `docs/execution/current-status.md`, `engineering-log.md` and `phase-wise-execution-plan.md` to the exact current-main blob SHAs. All three are now byte-for-byte identical to main.
- Current compare after PR #45 sync and canonical-doc restoration: **30 ahead / 0 behind**, exact merge base equals main `c5f11c4278f9c1da6c54ad75ef4d1eb613195e34`. The three canonical orchestrator files are byte-for-byte identical to their main blobs.
- The frontend validation workflow is on main at `.github/workflows/frontend-validation.yml`; both jobs pin Node 22.16.0/npm 11.21.3.
- Main's Phase 3B dispatcher PR #37, API shape proposal PR #38, SENTINEL platform PRs #40/#43, orchestrator docs PRs #41/#42/#45 and FORGE pure-core PR #44 are accepted/merged. PIXEL does not call the dispatcher from M1.

## 5. Verification state & audit results

**All six M1 frontend validation gates and the dependency security audit are GREEN.**

| Gate | Current evidence |
|---|---|
| package.json and scripts | Present; `jsdom@^29.1.1` updated in `fa499c806dd30b672505ef94225e8e1666139fd4` |
| Node/npm declarations | Node `22.16.0`, npm `11.21.3` (`>=11.21.3 <12`) |
| Hosted lockfile candidate (post-remediation) | SUCCESS — run [#51647644375](https://github.com/Praneeth0910/RelayX/actions/runs/51647644375), `jsdom@29.1.1`, `parse5@8.1.1` |
| `frontend/package-lock.json` committed | YES — `f1e7f52f5f63a6ebd8769bd58beeaafdbcb1a4bb` |
| `npm audit` (GHSA-wp8c-jm64-5g84 / CVE-2026-133245) | **0 vulnerabilities** (`{"info":0,"low":0,"moderate":0,"high":0,"critical":0,"total":0}`) in run [#51648217262](https://github.com/Praneeth0910/RelayX/actions/runs/51648217262) |
| Previous functional validation (pre-sync) | PASSED (all 6 gates, 18 Playwright tests) — run [#51646658680](https://github.com/Praneeth0910/RelayX/actions/runs/51646658680) on `f28ac54f0fda7b03620da0e0edcb0a594cde0102` |
| Post-remediation validation | PASSED (all 6 gates: `npm ci`, ESLint, `tsc --noEmit`, Vitest 4 files / 9 tests, `next build`, Playwright 18 tests) — run [#51648217262](https://github.com/Praneeth0910/RelayX/actions/runs/51648217262) on `f1e7f52f5f63a6ebd8769bd58beeaafdbcb1a4bb` |
| Non-blocking warnings | `npm warn deprecated tsconfck@3.1.6: unmaintained` during `npm ci`; standard Actions Node.js `DEP0040`/`DEP0169` notices in post-job cache steps |
| Remaining M1 limitations / blockers | M1 is intentionally disconnected UI foundation; live customer grants/BFF, operator APIs, and backend persistence remain separately gated |
| PIXEL PR | Ready for consolidated M1 PR review (not opened or merged automatically) |

### Candidate artifact evidence

- Workflow run [#51641516247](https://github.com/Praneeth0910/RelayX/actions/runs/51641516247), manual `workflow_dispatch` on main workflow SHA `6ee2562066352b187c0961e67444d9bc4499b250`.
- Candidate job: `Generate package lock candidate` — SUCCESS. Validation job was skipped as intended because `generate_lockfile=true`.
- The job log confirms it checked out `agent/pixel-28-frontend-foundation` at exact source `4ead2ee123bea76d816dc37f96584ab6675b78b3`.
- Node `v22.16.0`; npm `11.21.3`.
- Artifact `relayx-frontend-package-lock-candidate`, ID `17790417006`, 69,663 bytes, expires **2026-12-27 18:13:35 UTC**.
- ZIP SHA-256 `10865338ba8dea1f225a3bbb390d18f4245d90d38015eb00178f24c27061499f`, matching GitHub's artifact digest.
- The ZIP has exactly one member, `package-lock.json` (324,861 bytes). The lockfile is version 3 with 613 package entries; root project name/version and direct/dev dependency declarations match `frontend/package.json`; root Node/npm engines match the manifest. No missing integrity hashes were found for resolved registry packages.

The initial owner-triggered candidate attempt [#51639906683](https://github.com/Praneeth0910/RelayX/actions/runs/51639906683) failed under npm 10.9.2 with an Arborist `edgesOut` error; PR #43 fixed the workflow pin and the new candidate run succeeded. Do not use `--legacy-peer-deps`, hand-create the lockfile or hand-edit resolved versions/integrity data.

The verified ZIP has been downloaded to the working session. The GitHub connector's repository write actions accept text contents only and cannot accept a local binary/file reference; no authorized Git CLI credential is available in this runtime. I therefore did not fabricate or re-resolve the lockfile. The repository owner or an authorized local Git client must extract and commit the exact candidate using the commands in the README. This is a transfer/authorization limitation, not a dependency-resolution blocker.

## 6. Cross-agent dependencies checked on 2026-12-24 (latest snapshot)

### SENTINEL — issue #30

- SENTINEL PR #40, `[SENTINEL] Operator auth core, security tests, and frontend CI`, merged at `02029fcead47221b5d50f7afd474b23d3f25ae79`.
- SENTINEL PR #43, `ci(frontend): use npm 11.21.3 for lockfile generation`, merged at `6ee2562066352b187c0961e67444d9bc4499b250`. It changes only the frontend workflow's npm pins.
- PR #40 exact PR-head checks: Phase 1 [run #51638013973](https://github.com/Praneeth0910/RelayX/actions/runs/51638013973), **275 passed, 1 warning**; Phase 2 [run #51638013949](https://github.com/Praneeth0910/RelayX/actions/runs/51638013949), **237 passed, 1 warning**; Phase 0 [run #51638014026](https://github.com/Praneeth0910/RelayX/actions/runs/51638014026), Ubuntu and Windows passed.
- Both Phase 1/2 include pinned PyJWT 2.14.0 redirect and key-refresh regressions: 2/2 passed in each workflow.
- The merged frontend workflow pins Node 22.16.0/npm 11.21.3 and offers a candidate job plus a separate validation job requiring a committed lockfile.
- SENTINEL's evidence-based response confirms strict message idempotency, provider delivery state, consent resolver/suppression worker, human ownership service, customer grants and unified timeline implementation remain unimplemented or separately owner/migration-gated. The operator principal is merged/tested; this does not create login, browser BFF/cookies or customer grants.

### FORGE — issue #27

- PR #44, `Phase 4 pure core: deterministic conversation engine`, merged at `2597c08c7a4d0214d15802b0c2379740dbb1931b`; exact PR head `85d5bb07a3613d37302a5bddd2fa86d83c7b0314`.
- PR-event Phase 0 [run #51641744441](https://github.com/Praneeth0910/RelayX/actions/runs/51641744441): SUCCESS; Phase 1 [run #51641744498](https://github.com/Praneeth0910/RelayX/actions/runs/51641744498): **358 passed, 1 warning**; Phase 2 [run #51641744433](https://github.com/Praneeth0910/RelayX/actions/runs/51641744433): **315 passed, 1 warning**. Warnings were the Starlette/httpx TestClient deprecation notice.
- The accepted PR contains only the bounded pure-core conversation engine, redaction/safety policy, deterministic templates/turn processing, tests, API contract and Phase 4 report. No routes, migrations, live provider, customer message or TMS write path was added.
- A new bounded follow-on branch, `agent/forge-27-operator-brand-read`, is implementing only GET `/api/v1/ops/brands` and GET `/api/v1/ops/brands/{brand_id}`, protected by OperatorPrincipal + `brand:read`, transaction-local session, explicit tenant filtering and an allowlisted response (no Brand.config or mutation). Latest head is `d54abcfdca611d6f5a513c94dcb99584c273c3a7`, 4 ahead / 0 behind main.
- On that exact head, Phase 1 [run #51643223937](https://github.com/Praneeth0910/RelayX/actions/runs/51643223937) and Phase 2 [run #51643223960](https://github.com/Praneeth0910/RelayX/actions/runs/51643223960) both fail at Ruff format (Ruff lint passes). Two formatting issues remain: extra blank line in `backend/app/schemas.py:27` and a conditional expression line wrap in `backend/tests/unit/test_operations_brands.py:72`. PostgreSQL migration/backend tests and TMS/unit tests are skipped. Exact findings are in [#27 comment #8042513003](https://github.com/Praneeth0910/RelayX/issues/27#issuecomment-8042513003). No PR is open for this follow-on slice.
- The broader Phase 4 program remains IN PROGRESS: customer grants/BFF, durable message idempotency/provider delivery state, effective-consent service, human ownership CAS and real provider integration remain blocked or separately owner-gated. Phases 5–8 remain ahead.

### PIXEL — issue #28

- Active branch: `agent/pixel-28-frontend-foundation`, current head before this record refresh `91f4a37cea518fbf123a89df11740ba4f93c84eb`, **30 commits ahead / 0 behind** main `c5f11c4278f9c1da6c54ad75ef4d1eb613195e34`.
- Six Playwright cases and nine unit/component cases are authored but NOT RUN.
- Backend Phase 1 [run #51642886844](https://github.com/Praneeth0910/RelayX/actions/runs/51642886844) and Phase 2 [run #51642886848](https://github.com/Praneeth0910/RelayX/actions/runs/51642886848) completed successfully on prior documentation head `8ddaa622c38f50a6ea3571672377899023eda53e`. These backend workflow results are not frontend acceptance checks.
- No package-lock is committed; no normal frontend validation run or PIXEL PR exists. The candidate artifact is verified and awaiting transfer into the branch.

## 7. PIXEL consumer review of the API v1 shape

The owner-approved route-shape baseline was reviewed for future client/view-model needs. The review is recorded in [PIXEL #28 comment #8041512696](https://github.com/Praneeth0910/RelayX/issues/28#issuecomment-8041512696).

### Fields and UI behavior that are clear

- Message direction uses distinct INBOUND/OUTBOUND values; message timestamps are explicit RFC 3339 values.
- Conversation status and Action status are separate domains and must render independently.
- Queue/detail expose masked AWBs rather than unmasked identifiers.
- Queue pagination is cursor-based with stable ordering; cursors are bound to tenant/filter/sort.
- Timeline is a typed union with source labels; the UI must preserve TMS authority versus RelayX observations.
- Metrics support null for unavailable values, numerator/denominator for rates, explicit timezone and a half-open time window.
- HTTP 202 is ACCEPTED_FOR_PROCESSING only. It is not proof that a response was generated, accepted by a provider or delivered.

### Contract issues that must be resolved before integration

1. **Idempotency and delivery:** current Message schema has no client idempotency key/request hash or provider delivery state. Strict replay/changed-payload conflict and provider delivery receipt states remain future requirements. The first implemented message path may only expose ACCEPTED_FOR_PROCESSING after Message + Outbox commit; do not claim exactly-once delivery or equate Outbox PUBLISHED with provider acceptance.
2. **Conversation concurrency:** FORGE's latest proposal treats updated_at as informational, not a stale-version token. It proposes tenant-scoped row locking and current owner/status checks for takeover/release; SENTINEL confirmed lock order, but the application service is not implemented. Do not build client If-Match/expected_updated_at behavior without an approved version/CAS mechanism.
3. **Timeline ordering:** FORGE's latest proposal fixes equal-time ordering to occurred_at, source rank (TMS, CUSTOMER_COMMUNICATION, ACTION, HUMAN_INTERVENTION, RELAYX_AUDIT), source entity UUID, event UUID. This is proposal-level guidance; no unified timeline service is implemented.
4. **Metrics availability:** contacted cannot be measured until provider-acceptance receipts exist; rescued needs an owner-approved business definition. FORGE's latest proposal returns explicit UNAVAILABLE/null until authoritative events and definitions exist. Do not substitute message creation, Outbox PUBLISHED, payment-link creation or local Action state.
5. **Auth and route gates:** customer grant/session remains blocked. The operator principal is now merged and tested, but route implementation is not thereby complete. Operator message send remains blocked pending idempotency/consent/delivery state; takeover/release await the row-lock service; brand mutation awaits safe version/CAS.

This is a planning review only. It does not authorize API transport, customer grants/session, operational controls or new backend behavior in M1.

## 8. Required lockfile and validation handoff

The candidate artifact is already generated and verified. It expires **2026-12-27 18:13:35 UTC**.

1. Download artifact [`relayx-frontend-package-lock-candidate` #17790417006](https://github.com/Praneeth0910/RelayX/actions/runs/51641516247/artifacts/17790417006).
2. At the repository root, extract it and copy `package-lock.json` to `frontend/package-lock.json`. The artifact ZIP contains exactly that one file.
   ```bash
   gh run download 51641516247 --repo Praneeth0910/RelayX --name relayx-frontend-package-lock-candidate --dir .artifacts/relayx-lock-candidate
   cp .artifacts/relayx-lock-candidate/package-lock.json frontend/package-lock.json
   git add frontend/package-lock.json
   git commit -m "build(pixel): add npm 11 frontend lockfile"
   git push origin agent/pixel-28-frontend-foundation
   ```
3. Post the new exact PIXEL head. Do not alter resolved versions or integrity hashes.
4. Dispatch `Frontend validation` from `main` with:
   - `source_ref=agent/pixel-28-frontend-foundation`
   - `generate_lockfile=false`
5. Confirm exact-head success for `npm ci`, lint, strict typecheck, unit tests, production build and Chromium Playwright across desktop/tablet/mobile projects.
6. Fix frontend-owned failures only in `frontend/**`, rerun all required gates on one exact final SHA, self-review the full diff and open one consolidated M1 PR.
7. The owner reviews and merges; PIXEL does not self-merge.

**Dispatch limitation:** the GitHub connection supports workflow/run/artifact reads and artifact download but does not expose a `workflow_dispatch` write action. The owner must trigger the normal validation run from the Actions UI (or an authorized local client). No validation run or green frontend gate is claimed yet.

## 9. Decision and completion ledger

| Item | Status |
|---|---|
| M1 scope and exclusions | DOCUMENTED / ACTIVE |
| Next.js/React/TypeScript/Tailwind foundation | IMPLEMENTED |
| Separate customer and operations shells | IMPLEMENTED |
| Responsive styles and accessible primitives | IMPLEMENTED; runtime validation pending |
| Neutral disconnected placeholders | IMPLEMENTED |
| Unit and browser test suites authored | IMPLEMENTED; NOT RUN (9 unit cases, 6 browser cases) |
| API v1 shape proposal | OWNER-APPROVED / MERGED; implementation not implied |
| SENTINEL operator principal and frontend workflow | MERGED through PR #40; npm 11.21.3 fix merged through PR #43 |
| Hosted lockfile candidate | SUCCESS — run #51641516247, artifact #17790417006, verified |
| npm toolchain metadata | UPDATED to npm@11.21.3; engines.npm >=11.21.3 <12 |
| package-lock.json | VERIFIED CANDIDATE READY; NOT YET COMMITTED |
| npm ci and frontend checks | NOT RUN — awaiting lockfile commit and normal validation dispatch |
| Consolidated PIXEL M1 PR | NOT OPENED |
