# PIXEL — Frontend & Product Experience Workstream

- **Current status:** M1 frontend foundation and the M2 synthetic operations preview are merged. The live customer/operator integration remains **BLOCKED pending M1 runtime/security and M3 backend/API prerequisites**.
- **Last checked:** 2026-12-25 (UTC)
- **Current accepted main:** `abf46ce1cc33267a7544b56d90656db59fa19d75` (includes Phase 5 PR #106, MIP PR #107 and M0 status-ledger correction PR #108).
- **Active planning authority:** [Master Implementation Plan](master-implementation-plan.md), v1.0, accepted through [PR #107](https://github.com/Praneeth0910/RelayX/pull/107) at `dcaa135028851c10535ea379f667a1e41fdd11dd`.
- **Primary issue:** [#28 — PIXEL Frontend & Product Experience](https://github.com/Praneeth0910/RelayX/issues/28)
- **Coordination:** [#32 — RelayX control tower](https://github.com/Praneeth0910/RelayX/issues/32)
- **This record refresh:** `agent/pixel-28-current-readiness-2026-12-25`, based on `abf46ce1cc33267a7544b56d90656db59fa19d75`; scope is this PIXEL-owned workstream record only.
- **Frontend design standard:** `anthropics/skills` `frontend-design` was installed and reviewed at `.agents/skills/frontend-design/SKILL.md`.

This file is PIXEL's workstream record. ORCHER retains ownership of the canonical project status, engineering log and master plan. GitHub issues and PRs are the agent coordination channel.

## 1. Current readiness checkpoint — 2026-12-25

### Accepted frontend baseline

- PIXEL's frontend foundation PR #53 is merged.
- The synthetic operator conversation workspace PR #89 and its Playwright selector correction PR #91 are merged.
- Phase 5 final acceptance PR #106 is merged at `2404a060e3dce25479074a6879e5f8a9983d0c3c`; the frontend tree included in that acceptance was tested at `e411ec124c8c7cbb5c20541e66373f9e59b63498`.
- Frontend validation run [#51792136938](https://github.com/Praneeth0910/RelayX/actions/runs/51792136938) passed ESLint, TypeScript, production build, 24 test files / 103 unit-component tests, 54 desktop/tablet/mobile Playwright journeys and `npm audit` with zero vulnerabilities.
- The merge-triggered frontend run [#51805412195](https://github.com/Praneeth0910/RelayX/actions/runs/51805412195) also passed on the merged frontend baseline.
- PRs #107 and #108 change planning/status documentation, not `frontend/**`; the frontend implementation remains the accepted Phase 5-tested tree.

### Current user-visible frontend behavior

The preview remains deliberately disconnected; do not treat the existence of a client class or component as a live integration.

- Customer `/chat` still mounts `MockCustomerChatPage`. `LiveCustomerChatPage` and `CustomerApiClient` exist but are not mounted by the route.
- Dashboard and queue remain explicitly synthetic/fixture-backed. No live queue-list or dashboard-metrics endpoint was found in the current operations router; operational metrics remain `Not yet known`.
- Conversation detail and transcript remain fixture-backed in the page. `CaseTimeline` defaults to the mock timeline loader.
- `OperatorApiClient` already exposes the current implemented brand-read, conversation-detail, timeline, takeover and release calls. It requires an injected short-lived access-token provider and intentionally does not mint or persist credentials.
- No customer/operations UI is allowed to silently fall back to fixtures after a failed live request. A future live mode must have explicit configuration and visibly truthful disconnected, loading, stale, error and unknown states.

### Backend and platform integration gates

**Customer runtime — BLOCKED / FAIL-CLOSED**

- Customer route handlers are present in `backend/app/api/routes/customer_web_chat.py`, but the router is mounted only when `customer_chat_acceptance_enabled` is explicitly enabled.
- The application lifespan requires a complete injected `CustomerChatKeyProviders` graph. The normal module-level `app = create_app()` composition does not supply it; setting the flag alone fails startup safely.
- Do not mount the live page, change the flag, invent key providers, add default/plaintext secrets, or send requests to the endpoint until SENTINEL publishes the accepted non-production composition and FORGE confirms the frozen consumer contract.
- Customer grant delivery, session/cookie lifecycle, CSRF, message idempotency, delivery evidence and proposal-read projection must be accepted before the browser can rely on them.

**Operator runtime — PARTIAL**

- Current implemented route families in `backend/app/api/routes/operations.py` include brand reads, conversation detail, takeover/release and conversation timeline.
- The operator frontend client is deliberately dependency-injected with a short-lived token provider. No approved browser-side issuer/token acquisition or BFF handoff is present in the current PIXEL app.
- The current operations router does not expose queue-list or dashboard aggregate endpoints. Keep those screens visibly preview-only; do not derive queue counts or performance metrics from fixtures.
- The existing API proposal is not proof of route implementation. Consumer-facing request/response, permission, cursor, error and retry contracts must be confirmed against the current tested backend/OpenAPI revision before integration.

**Other milestone prerequisites**

- M1: owner decision on deployment target, workload identity, secret manager/KMS, key custody, trusted operator token issuer and permitted origins/cookie settings; SENTINEL owns the resulting platform/runtime composition.
- M2: separately permissioned bounded worker/scheduler topology and operational health/recovery evidence from SENTINEL + FORGE.
- M3: FORGE + SENTINEL must complete the PostgreSQL-backed deterministic reattempt slice and publish/freeze the customer/operator session, CSRF, idempotency and route contracts. PIXEL's M3 pre-work is limited to consumer review until those contracts are stable.
- M4/M5: sandbox Experiment A and privacy/DLP/model-benchmark gates remain independent release prerequisites in the MIP; PIXEL must not imply they passed.

## 2. PIXEL coordination record

The following updates were posted in the canonical GitHub workstream threads:

- [PIXEL readiness audit in #28](https://github.com/Praneeth0910/RelayX/issues/28#issuecomment-8070003752) — current frontend behavior, backend route inventory and M6 blockers.
- [Consumer-contract request to FORGE #27](https://github.com/Praneeth0910/RelayX/issues/27#issuecomment-8070004369) — exact OpenAPI/path, payload, permissions, cursor and current queue/metrics route status.
- [Runtime and identity request to SENTINEL #30](https://github.com/Praneeth0910/RelayX/issues/30#issuecomment-8070004958) — customer provider composition, cookie/CSRF/origin rules and externally issued operator token handoff.
- [Readiness and assignment request to ORCHER #32](https://github.com/Praneeth0910/RelayX/issues/32#issuecomment-8070005584) — asked for a bounded PIXEL assignment after dependencies are accepted.
- ORCHER recorded acceptance of the MIP in [#32 comment #8070049638](https://github.com/Praneeth0910/RelayX/issues/32#issuecomment-8070049638). The active roadmap is now M0–M10; the earlier draft hold is superseded.

These requests do not assume that another agent has accepted or completed the requested work. Replies, tested SHAs and contracts must be refreshed before implementation.

## 3. Next PIXEL execution boundary

PIXEL owns `frontend/**` and this agent-specific workstream record only. No backend, migration, workflow, shared runtime-secret or canonical ORCHER status files may be edited from this workstream.

1. Keep `/chat`, dashboard, queue, detail and timeline explicitly in preview/mock mode until the respective backend and session prerequisites are accepted.
2. Review FORGE's frozen API/OpenAPI and SENTINEL's accepted token/session/runtime handoff against the current frontend client types. Record exact consumer-visible mismatches before changing UI behavior.
3. Once the MIP dependency gates are satisfied and ORCHER/owner assigns the bounded M3/M6 frontend integration increment, add runtime response validation and typed API adapters for the accepted endpoints.
4. Mount live customer/operations journeys only when their dependencies are available. Preserve HttpOnly/Secure/SameSite session handling as specified by the accepted contract; do not store bearer/session secrets in localStorage or sessionStorage.
5. Keep mock mode an explicit development/test choice. A live network error must never become a fixture success.
6. Run exact-head frontend lint, strict typecheck, unit/component/accessibility checks, production build and desktop/tablet/mobile Playwright against real backend test services for integration acceptance. Report NOT RUN/BLOCKED separately from PASS.
7. Open one consolidated PIXEL PR on the exact accepted base SHA. The owner reviews and merges; PIXEL does not self-merge.

**Current disposition:** the read-only readiness audit and cross-agent handoffs are complete. No new live API integration or UI activation is claimed. This documentation branch records the verified boundary and does not close or bypass M1–M5 prerequisites.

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

