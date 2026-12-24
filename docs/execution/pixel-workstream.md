# PIXEL — Frontend Foundation Workstream (M1)

- **Status:** IN PROGRESS / NOT READY FOR REVIEW
- **Last checked:** 2026-12-24 (UTC)
- **Primary issue:** [#28 — PIXEL Frontend & Product Experience](https://github.com/Praneeth0910/RelayX/issues/28)
- **Coordination:** [#32 — RelayX control tower](https://github.com/Praneeth0910/RelayX/issues/32)
- **Active branch:** `agent/pixel-28-frontend-foundation`
- **Accepted main base:** `9a83b8d870e9811de9384ff94cb523c7c235d6d3`
- **Branch head at the start of the documentation refresh:** `a081550f76af9423ceca1144cdd7a79f13f2d7df` (10 commits ahead / 0 behind main; exact merge base).
- **Documentation/UI refresh commit:** `adf05495b1ba943b169577c1940c0be242f88d89` (11 ahead / 0 behind).
- **API consumer review and cross-agent evidence update:** `dc5dbceebe61fb933d2676137b1fc13f2ac08807` (12 ahead / 0 behind). This is the current PIXEL head before the present status refresh; verify the GitHub branch ref for the resulting commit.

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

- Active branch observed: `agent/sentinel-30-platform-security-ci`, head `46b6f81bfaf0949b864f00701e926197f14305b0`, **62 commits ahead / 0 behind** main.
- `.github/workflows/frontend-validation.yml` exists on that feature branch but remains absent from default `main`. No consolidated SENTINEL PR is open.
- SENTINEL supplied an evidence-based response to FORGE's eight persistence questions in [#30 comment #8041273773](https://github.com/Praneeth0910/RelayX/issues/30#issuecomment-8041273773). Strict message idempotency, provider delivery state, consent resolution/suppression worker, human ownership CAS, customer grants and a unified timeline service remain unimplemented or migration/service-contract gated.
- SENTINEL fixed the local HTTP server helper, duplicate import block and Ruff formatting. On the latest head, PyJWT 2.14.0 redirect/key-rotation tests, compile, Ruff lint and Ruff format pass. Phase 1 [run #51637500176](https://github.com/Praneeth0910/RelayX/actions/runs/51637500176) passed the PostgreSQL migrations, migration idempotence/head checks and full backend/PostgreSQL suite (**275 passed, 1 warning**) but is marked failure only because `git diff --check` finds trailing spaces on `docs/execution/sentinel-workstream.md:366`. Phase 2 [run #51637500133](https://github.com/Praneeth0910/RelayX/actions/runs/51637500133) passed the full TMS/unit suite (**237 passed, 1 warning**) and all other checks, but the same final diff check fails on that one trailing-space line. Exact findings are in [SENTINEL #30 comment #8041583888](https://github.com/Praneeth0910/RelayX/issues/30#issuecomment-8041583888). Neither workflow is green yet; SENTINEL must remove the trailing whitespace and rerun both checks on one final head.
- `.github/workflows/frontend-validation.yml` remains absent from `main`; do not dispatch the lockfile job until the workflow is merged to `main` by the owner.

### FORGE — issue #27

- Active branch observed: `agent/forge-27-conversation-engine`, head `00cc91423dd30a9bc8d25b8c8523fe5c8949ed67`, **62 commits ahead / 0 behind** main at the last branch comparison.
- The high-priority address PII boundary, redaction provenance, model-classified OPT_OUT suppression and exact-pincode binding corrections are reflected in the current implementation/report. The work remains internal/pure and uses injected providers only.
- The previously missing Pydantic `ValidationError` import in `backend/tests/unit/test_llm_boundary.py` is now present on the latest checked source. However, no push workflow runs are recorded for the current FORGE head; the Phase 4 report still marks repository tests/CI NOT RUN. No FORGE PR is open.
- FORGE's latest branch version of `docs/contracts/backend-api-v1-proposal.md` now labels the status **OWNER-APPROVED API SHAPE / CONDITIONAL IMPLEMENTATION** and correctly distinguishes approved route shapes from conditional auth/persistence behavior. That update is not yet on main. Customer grants and operator routes remain blocked; the persistence gaps listed above must not be represented as implemented.

### PIXEL — issue #28

- Active branch: `agent/pixel-28-frontend-foundation`, current head `adf05495b1ba943b169577c1940c0be242f88d89`, **11 commits ahead / 0 behind** main at `9a83b8d870e9811de9384ff94cb523c7c235d6d3).
- Added the PIXEL workstream record, updated frontend README/dashboard/queue wording, and documented the API consumer review. No lockfile, frontend CI run or PR exists.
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

1. **Idempotency and delivery:** current Message schema has no client idempotency key/request hash or provider delivery state. The proposal's strict replay/changed-payload conflict and provider processing states are future requirements, not current capabilities. The first implemented message path may only expose ACCEPTED_FOR_PROCESSING after Message + Outbox commit; do not claim exactly-once delivery or equate Outbox PUBLISHED with provider acceptance.
2. **Conversation optimistic concurrency:** the proposal uses updated_at as a takeover/release stale-version token, but current schema has no Conversation version field and updated_at is not an enforced CAS contract. A row lock plus owner/status checks can serialize claims; client If-Match/stale-token semantics require a separately approved version contract/migration.
3. **Timeline tie ordering:** occurred_at plus event ID is not a complete cross-source ordering rule. SENTINEL's proposed source/type rank + stable entity ID + event ID should be reconciled into the contract.
4. **Metrics:** contacted cannot be proven until provider-acceptance receipts exist; rescued requires an owner-approved business definition. Return null/unavailable rather than substituting message creation, Outbox PUBLISHED, payment-link creation or a local Action state. Define the eligible-NDR cohort/window for rescue rate and resolution metrics.
5. **Auth gates:** customer grant/session and operator principal dependencies remain conditional; customer bootstrap/message and operator console routes are not integrable yet.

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
