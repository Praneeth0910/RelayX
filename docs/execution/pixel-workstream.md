# PIXEL — Frontend Foundation Workstream (M1)

- **Status:** IN PROGRESS / NOT READY FOR REVIEW
- **Last checked:** 2026-12-24 (UTC)
- **Primary issue:** [#28 — PIXEL Frontend & Product Experience](https://github.com/Praneeth0910/RelayX/issues/28)
- **Coordination:** [#32 — RelayX control tower](https://github.com/Praneeth0910/RelayX/issues/32)
- **Active branch:** `agent/pixel-28-frontend-foundation`
- **Accepted main base:** `9a83b8d870e9811de9384ff94cb523c7c235d6d3`
- **Branch head at the start of the documentation refresh:** `a081550f76af9423ceca1144cdd7a79f13f2d7df` (10 commits ahead / 0 behind main; exact merge base).
- **Documentation/UI refresh commit:** `adf05495b1ba943b169577c1940c0be242f88d89` (11 ahead / 0 behind).
- **API consumer review and cross-agent evidence update:** `dc5dbceebe61fb933d2676137b1fc13f2ac08807` (12 ahead / 0 behind).
- **Latest cross-agent evidence refresh:** `c2815be64ad623a033a03e486bdbc488735df220` (13 ahead / 0 behind); the current GitHub branch ref remains authoritative for any later head.

This file is PIXEL's workstream record. The orchestrator retains ownership of the canonical project-wide current status, engineering log and phase plan.

## 1. M1 objective and strict scope

M1 establishes the product-facing frontend foundation only:

- Design tokens, typography, responsive page shells and navigation.
- Separate customer and operations surfaces.
- Accessible reusable UI primitives and truthful disconnected/loading/error states.
- Frontend tooling, unit/component tests and browser smoke tests.
- Frontend setup and architecture documentation.

M1 explicitly excludes API calls, authentication, browser sessions/BFF, customer grants, synthetic business records, fake metrics, simulated conversations, live shipment/customer data and operational action controls. The surfaces must continue to identify themselves as previews until their owning backend/platform capabilities are implemented and accepted.

## 2. Decisions and current contract status

### Accepted M1 decisions

1. **One frontend application:** Next.js App Router with React and strict TypeScript.
2. **Styling and UI:** Tailwind CSS v4 with product-owned semantic CSS tokens and reusable primitives.
3. **Separate interaction surfaces:** customer chat and operations console use separate layouts/navigation; customer navigation must not expose operator routes.
4. **Truthful preview states:** no sample cases, fabricated metrics or fake connected/session states. Empty states must say what is not connected.
5. **Accessibility baseline:** skip links, keyboard-visible focus, semantic labels/status roles, responsive layouts and reduced-motion treatment.
6. **Frontend validation:** use Node 22 / npm 10.9.2, a committed package lock and npm ci. The lockfile belongs to PIXEL; CI workflow files belong to SENTINEL.
7. **PR discipline:** one consolidated M1 PR only after exact-head lockfile install, lint, typecheck, unit tests, production build and Playwright all pass. The project owner performs the merge.

### Approved API proposal is not API implementation

The API v1 shape proposal was owner-approved and merged through [PR #38](https://github.com/Praneeth0910/RelayX). It is the documented starting point for future client integration. It does not mean that route handlers, persistence guarantees or auth transports are implemented.

- Customer bootstrap/read/message routes remain blocked pending a separately accepted scoped customer grant and browser transport.
- Operator routes remain blocked until SENTINEL's tested operator principal/session contract is reviewed and accepted, and FORGE implements the corresponding routes.
- Metrics and delivery statuses must not be inferred from outbox processing state or mock values.

See [the accepted API v1 proposal](../contracts/backend-api-v1-proposal.md) and the evidence-backed persistence response in [SENTINEL #30 comment #8041273773](https://github.com/Praneeth0910/RelayX/issues/30#issuecomment-8041273773).

## 3. Completed implementation on the PIXEL branch

The branch contains the following foundation:

- Next.js App Router application with route groups for operations and customer surfaces.
- Operations routes: /dashboard, /queue, /conversations/[id], /settings/brands.
- Customer route: /chat.
- Distinct customer and operations layout shells with separate navigation.
- Preview/disconnected notices; no API transport or auth/session code.
- Shared semantic design tokens, layout primitives, typography, responsive behavior and reduced-motion styling.
- Reusable Button, Badge, Panel, PageHeading, EmptyState, TextField, LoadingState, ErrorState and StaleState components.
- Skip links and visible keyboard focus treatment.
- Vitest + React Testing Library setup and Playwright desktop/tablet/mobile Chromium projects.
- Frontend setup, scripts and architecture notes.

### Toolchain recorded in package files

- Node engine range: >=22.13.0 and <23; .nvmrc selects Node 22.
- CI Node version: 22.16.0.
- npm package manager: 10.9.2.
- Next.js 16, React 19, TypeScript, Tailwind CSS v4, ESLint flat config, Vitest and Playwright are declared in frontend/package.json.

### Test inventory (authored, not yet executed)

- Unit/component files contain 9 test cases across Button, class-name utility, status states and TextField.
- Playwright contains 5 browser test cases across desktop Chromium, tablet profile and mobile Chromium projects.
- These counts describe the authored test inventory only. They are **not passing-test counts**.

## 4. Branch history and synchronization

- The branch was synchronized to main using normal merge commits, with main preserved as first parent and the existing PIXEL branch as second parent.
- Main's Phase 3B dispatcher PR #37 is accepted/merged. PIXEL does not modify the dispatcher or call it directly from M1.
- Main's API v1 proposal PR #38 is accepted/merged. PIXEL reviewed it for future consumer compatibility while keeping M1 disconnected.
- Current branch comparison before this status refresh: 12 ahead / 0 behind, exact merge base at main SHA `9a83b8d870e9811de9384ff94cb523c7c235d6d3`. All changed paths remain `frontend/**` plus this PIXEL-owned workstream record.
- PIXEL's implementation changes remain under frontend/. This record is the agent-owned workstream note allowed by the coordination agreement; shared canonical status and engineering-log files remain orchestrator-owned.

## 5. Verification state — explicit blockers

**No M1 verification gate is currently green or claimed.**

| Gate | Current evidence |
|---|---|
| package.json and scripts | Present; inspected |
| Node/npm declarations | Present; inspected |
| package-lock.json | Missing on PIXEL branch |
| npm ci | NOT RUN |
| ESLint | NOT RUN |
| TypeScript typecheck | NOT RUN |
| Vitest unit/component tests | NOT RUN |
| Next.js production build | NOT RUN |
| Playwright desktop/tablet/mobile | NOT RUN |
| Exact final-head frontend CI | Not available; workflow is not on main |
| PIXEL PR | Not opened |

The local environment previously had Node 22.16.0 and npm 10.9.2 but could not resolve npm/GitHub registry hosts. Do not generate a fake lockfile or infer successful installs from the manifest.

## 6. Cross-agent dependencies checked on 2026-12-24 (latest snapshot)

### SENTINEL — issue #30

- Active branch observed: `agent/sentinel-30-platform-security-ci`, latest head `5b8eaf7624f93b70974a1ab1a21cb62d5cc69bd3`, **63 commits ahead / 0 behind** main.
- The exact tested code head is `7ae9b8dcc914d3b5dd39c2ce72619f023618ec25`; one documentation-only commit followed it to record the evidence. The diff after the tested head changes only `docs/execution/sentinel-workstream.md` (8 additions / 1 deletion).
- Exact-head runs on the tested code SHA are both green:
  - Phase 1 [run #51637681870](https://github.com/Praneeth0910/RelayX/actions/runs/51637681870): PyJWT 2.14.0 security regressions, compile, Ruff lint/format, fresh PostgreSQL migration, idempotence/head checks, full backend/PostgreSQL suite and patch check all passed; **275 passed, 1 warning**.
  - Phase 2 [run #51637681880](https://github.com/Praneeth0910/RelayX/actions/runs/51637681880): PyJWT regressions, compile, Ruff lint/format, TMS/unit/platform tests and patch check all passed; **237 passed, 1 warning**.
- The explicit patched-release security slice passed **2/2** redirect/key-refresh regression tests in both workflows. SENTINEL's branch documentation records these exact run IDs and tested SHA.
- SENTINEL supplied an evidence-based response to FORGE's eight persistence questions in [#30 comment #8041273773](https://github.com/Praneeth0910/RelayX/issues/30#issuecomment-8041273773). Strict message idempotency, provider delivery state, consent resolution/suppression worker, human ownership CAS, customer grants and a unified timeline service remain unimplemented or migration/service-contract gated.
- No consolidated SENTINEL PR was open at the latest search. `.github/workflows/frontend-validation.yml` remains absent from default `main`; the lockfile handoff cannot start until the owner merges the workflow-containing PR. PR-triggered checks must still be green on the resulting PR head.

### FORGE — issue #27

- Active branch observed: `agent/forge-27-conversation-engine`, head `3dcba3fe9505e487d3ee5f4f4b55f1b578ca0bce`, **62 commits ahead / 0 behind** main.
- The high-priority address PII boundary, redaction provenance, model-classified OPT_OUT suppression and exact-pincode binding corrections are reflected in the current implementation/report. The work remains internal/pure and uses injected providers only.
- The previously missing Pydantic `ValidationError` import in `backend/tests/unit/test_llm_boundary.py` is now present. The latest Phase 4 report still marks repository tests/CI NOT RUN; no push workflow runs or FORGE PR are recorded.
- FORGE has incorporated PIXEL's consumer review into its branch-only API proposal: `updated_at` is informational, not a concurrency token; row-lock claim/release semantics are proposed pending SENTINEL service confirmation; timeline ties use occurred_at + fixed source rank + source entity UUID + event UUID; metrics return explicit UNAVAILABLE/null until evidence and definitions exist; operator message/takeover/release and brand mutation routes remain blocked until their persistence/auth requirements exist. The API document's owner-approved shape clarification and these updates are not yet on main.

### PIXEL — issue #28

- Active branch: `agent/pixel-28-frontend-foundation`, current head before this record update `c2815be64ad623a033a03e486bdbc488735df220`, **13 commits ahead / 0 behind** main at `9a83b8d870e9811de9384ff94cb523c7c235d6d3`.
- Added the PIXEL workstream record, updated frontend README/dashboard/queue wording, documented the API consumer review, and refreshed cross-agent test evidence. All branch changes remain within frontend-owned paths plus this workstream record. No lockfile, frontend CI run or PR exists.
- The branch still has no package-lock; npm ci, lint, typecheck, Vitest, build and Playwright remain NOT RUN.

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
2. **Conversation concurrency:** the latest FORGE proposal now treats updated_at as informational, not a stale-version token. It proposes a tenant-scoped row lock and current owner/status checks for takeover/release, pending SENTINEL confirmation of the service contract. Do not build client If-Match/expected_updated_at behavior without an approved version/CAS mechanism.
3. **Timeline ordering:** the latest FORGE proposal now fixes equal-time ordering to occurred_at, source rank (TMS, CUSTOMER_COMMUNICATION, ACTION, HUMAN_INTERVENTION, RELAYX_AUDIT), source entity UUID, event UUID. This is proposal-level guidance; no unified timeline service is implemented.
4. **Metrics availability:** contacted cannot be measured until provider-acceptance receipts exist; rescued needs an owner-approved business definition. FORGE's latest proposal returns explicit UNAVAILABLE/null until authoritative events and definitions exist. Do not substitute message creation, Outbox PUBLISHED, payment-link creation or local Action state.
5. **Auth and route gates:** customer grant/session and operator principal dependencies remain conditional. Operator message send is blocked pending idempotency/consent/delivery state; takeover/release await accepted operator principal and row-lock service; brand mutation awaits safe version/CAS. Customer bootstrap/message and operator console routes are not integrable yet.

This is a planning review only. It does not authorize API transport, authentication, operational controls or new backend behavior in M1.

This is a planning review only. It does not authorize API transport, authentication, operational controls or new backend behavior in M1.

## 8. Required lockfile and validation handoff

After SENTINEL completes its platform/CI acceptance matrix and the owner merges its consolidated PR:

1. Verify `.github/workflows/frontend-validation.yml` exists on default main at the merge SHA.
2. Run the workflow-dispatch candidate job with:
   - `source_ref=agent/pixel-28-frontend-foundation`
   - `generate_lockfile=true`
3. Confirm the run successfully creates artifact `relayx-frontend-package-lock-candidate`; record run URL/ID, artifact ID/expiry and exact source SHA.
4. Download and inspect the artifact. It must contain the expected frontend/package-lock.json generated from the exact PIXEL package manifest. Do not hand-edit resolved versions or integrity hashes.
5. Commit the reviewed lockfile only on the PIXEL branch.
6. Run normal frontend validation against the resulting exact PIXEL head: npm ci, lint, strict typecheck, unit tests, production build and Chromium Playwright across all three configured projects.
7. Fix any frontend-owned failures, rerun every gate against one exact final SHA, self-review the complete diff and open one consolidated PR.
8. The owner reviews and merges; PIXEL does not self-merge.

## 9. Decision and completion ledger

| Item | Status |
|---|---|
| M1 scope and exclusions | DOCUMENTED / ACTIVE |
| Next.js/React/TypeScript/Tailwind foundation | IMPLEMENTED |
| Separate customer and operations shells | IMPLEMENTED |
| Responsive styles and accessible primitives | IMPLEMENTED; automated validation pending |
| Neutral disconnected placeholders | IMPLEMENTED |
| Unit and browser test suites authored | IMPLEMENTED; NOT RUN |
| API v1 shape proposal | OWNER-APPROVED / MERGED; implementation not implied |
| package-lock.json | BLOCKED / MISSING |
| npm ci and frontend checks | NOT RUN |
| Frontend CI workflow on main | BLOCKED by SENTINEL merge |
| Consolidated PIXEL M1 PR | NOT OPENED |
