# PIXEL — Frontend Foundation Workstream (M1)

- **Status:** IN PROGRESS / NOT READY FOR REVIEW
- **Last checked:** 2026-12-24 (UTC)
- **Primary issue:** [#28 — PIXEL Frontend & Product Experience](https://github.com/Praneeth0910/RelayX/issues/28)
- **Coordination:** [#32 — RelayX control tower](https://github.com/Praneeth0910/RelayX/issues/32)
- **Active branch:** `agent/pixel-28-frontend-foundation`
- **Accepted main base after SENTINEL PR #43:** `6ee2562066352b187c0961e67444d9bc4499b250`
- **Branch head before the PR #41 synchronization:** `9d7a294708c8db4c24a9d62662f33805d544341b`.
- **PR #40 synchronization commit:** `c0f94c59b1dca9de9ed9883d4949660325c9beb8`; main `02029fce...` was first parent, previous PIXEL head `c7d9fb4...` second parent.
- **PR #41 synchronization commit:** `73ba4857cfb302286b90bd88a767baee154e612f`; main `5c58cab8f5b549e2cc1c1f4f69652d7e79c752c1` is first parent, previous PIXEL head `9d7a294708c8db4c24a9d62662f33805d544341b` second parent.
- **PR #42 synchronization commit:** `84c241110a4264036ac47287a03ee593c9362084`; main `57dec4261e16d93d4922babd9704501c7f160de1` is first parent, previous PIXEL head `ae8bcc604d78c56bce490e9412b15b52a4fcfc54` second parent.
- **PR #43 synchronization commit:** `36add9edbd2becec0f468cf53cfaa9e8e82dc64d`; main `6ee2562066352b187c0961e67444d9bc4499b250` was first parent and previous PIXEL head `8f75faafbc0fc4381eaac95532e03605004b0e6d` was second parent.
- **Current branch head before this documentation cleanup:** `23d82d54ece81bbdf11d87d19e5b4916c3b5f3de` (23 commits ahead / 0 behind main; exact merge base).

This is PIXEL's workstream record. The orchestrator owns the canonical project-wide status, engineering log and phase plan.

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
- SENTINEL PR #40 was merged by the owner at `02029fcead47221b5d50f7afd474b23d3f25ae79`; it added the tested operator principal/platform baseline and frontend validation workflow.
- Orchestrator PR #41 was merged by the owner at `5c58cab8f5b549e2cc1c1f4f69652d7e79c752c1`; it changed only `docs/execution/current-status.md`, `docs/execution/engineering-log.md` and `docs/execution/phase-wise-execution-plan.md`.
- Orchestrator PR #42 was merged at `57dec4261e16d93d4922babd9704501c7f160de1`; it again changed only those three orchestrator-owned docs. No PIXEL-owned paths overlapped.
- PIXEL synchronized PR #40 with normal merge `c0f94c59b1dca9de9ed9883d4949660325c9beb8`, and PR #41 with normal merge `73ba4857cfb302286b90bd88a767baee154e612f`.
- PIXEL synchronized PR #42 with normal merge `84c241110a4264036ac47287a03ee593c9362084`, with main `57dec4261e16d93d4922babd9704501c7f160de1` as first parent and prior PIXEL head `ae8bcc604d78c56bce490e9412b15b52a4fcfc54` as second parent.
- Compare after PR #42 sync: **19 ahead / 0 behind**, exact merge base at main `57dec4261e16d93d4922babd9704501c7f160de1`.
- The frontend validation workflow is on main at `.github/workflows/frontend-validation.yml` (blob `3889be0caf6bfdf3dab2fa98756e0e2e4a2d3926`). SENTINEL PR #43 updated both workflow jobs to npm 11.21.3; merged main is `6ee2562066352b187c0961e67444d9bc4499b250`.
- PIXEL synchronized PR #43 using normal merge commit `36add9edbd2becec0f468cf53cfaa9e8e82dc64d`, with main as first parent and the prior PIXEL head as second parent.
- Main's Phase 3B dispatcher PR #37, API shape proposal PR #38, SENTINEL platform PR #40 and orchestrator status/log PRs #41/#42 are accepted/merged. PIXEL does not call the dispatcher from M1.

## 5. Verification state — explicit blockers

**No M1 frontend verification gate is currently green or claimed.**

| Gate | Current evidence |
|---|---|
| package.json and scripts | Present; inspected |
| Node/npm declarations | Present; inspected |
| package-lock.json | Missing on PIXEL branch |
| Hosted lockfile candidate | First attempt #51639906683 FAILED before upload on npm 10.9.2; retry pending with npm 11.21.3 workflow |
| npm ci | NOT RUN |
| ESLint | NOT RUN |
| TypeScript typecheck | NOT RUN |
| Vitest unit/component tests | NOT RUN |
| Next.js production build | NOT RUN |
| Playwright desktop/tablet/mobile | 6 cases authored; NOT RUN |
| Exact final-head frontend CI | NOT RUN; awaits committed lockfile |
| PIXEL PR | Not opened |

The local environment previously had Node 22.16.0/npm 10.9.2 but could not resolve registry hosts. The first owner-triggered candidate run [#51639906683](https://github.com/Praneeth0910/RelayX/actions/runs/51639906683) checked out PIXEL at `b9f295444e844ddf9dfd9a9dcc573655aba8e650`, initialized Node 22.16.0/npm 10.9.2, then failed during `npm install --package-lock-only` with `Cannot read properties of null (reading 'edgesOut')`. Artifact upload was skipped; no lockfile exists.

SENTINEL PR #43 moved both workflow jobs to npm 11.21.3 while retaining Node 22.16.0. PIXEL has now aligned `packageManager` and the npm engine range in its own manifest. No `--legacy-peer-deps` workaround is allowed. The next dependency is an owner-triggered dispatch using the corrected workflow; no second run or artifact is yet verified. Backend Phase 1/2 runs triggered by PIXEL documentation changes are not frontend validation and do not count toward M1 acceptance.

## 6. Cross-agent dependencies checked on 2026-12-24 (latest snapshot)

### SENTINEL — issue #30

- SENTINEL PR #40, `[SENTINEL] Operator auth core, security tests, and frontend CI`, was merged by the owner at `02029fcead47221b5d50f7afd474b23d3f25ae79`. SENTINEL PR #43, `ci(frontend): use npm 11.21.3 for lockfile generation`, was merged at `6ee2562066352b187c0961e67444d9bc4499b250`; it changes only the frontend workflow's npm pins. PIXEL synchronized PR #43 via merge commit `36add9edbd2becec0f468cf53cfaa9e8e82dc64d`, main first parent.
- Final PR head: `5b8eaf7624f93b70974a1ab1a21cb62d5cc69bd3`. Exact PR-head checks passed:
  - Phase 1/PostgreSQL [run #51638013973](https://github.com/Praneeth0910/RelayX/actions/runs/51638013973): **275 passed, 1 warning**; migrations, idempotence, Alembic head, backend/PostgreSQL/RLS tests, Ruff, compile and patch checks green.
  - Phase 2/TMS [run #51638013949](https://github.com/Praneeth0910/RelayX/actions/runs/51638013949): **237 passed, 1 warning**; TMS/unit/platform tests and patch checks green.
  - Phase 0 [run #51638014026](https://github.com/Praneeth0910/RelayX/actions/runs/51638014026): Ubuntu and Windows pass.
- Both Phase 1/2 include pinned PyJWT 2.14.0 redirect and key-refresh regressions: **2/2 passed** in each workflow.
- `.github/workflows/frontend-validation.yml` is now on main. It exposes a manual lockfile-candidate job and a separate validation job requiring a committed lockfile.
- SENTINEL's evidence-based persistence response confirms strict message idempotency, provider delivery state, consent resolver/suppression worker, human ownership service, customer grants and unified timeline implementation remain unimplemented or separately owner/migration-gated. The operator principal is merged/tested; this does not create login, browser BFF/cookies or customer grants.

### FORGE — issue #27

- Active branch observed: `agent/forge-27-conversation-engine`, latest checked branch head `12f5819a938d810aebd10dfbe48922edcdc33836`, **74 ahead / 0 behind** main `6ee2562066352b187c0961e67444d9bc4499b250`. The exact tested code head is `ed573af5bb957a480d4799b83c7a149c1ba94a4c`; a later documentation/report refresh follows.
- Address PII boundary, redaction provenance, model-classified OPT_OUT suppression, enum alias normalization and exact-pincode binding corrections are reflected in the latest tested code. The redaction provenance gate remains enforced.
- Exact-head Phase 1 [run #51640725060](https://github.com/Praneeth0910/RelayX/actions/runs/51640725060): **358 passed, 1 warning**; PyJWT regressions 2/2, compile, Ruff lint/format, fresh PostgreSQL migration/idempotence/head, full backend unit/safety/platform suite and patch check passed.
- Exact-head Phase 2 [run #51640725078](https://github.com/Praneeth0910/RelayX/actions/runs/51640725078): **315 passed, 1 warning**; security preflight, compile, Ruff lint/format, unit/contract/platform/TMS suite and patch check passed.
- FORGE's Phase 4 pure-core milestone has green backend gates on the same tested SHA; no PR was open at the latest check. Customer/operator routes, migrations, live providers, customer messages and TMS writes remain gated. The API proposal records `updated_at` as informational, row-lock claim/release semantics, stable timeline ordering and unavailable metrics until authoritative evidence exists.

### PIXEL — issue #28

- Active branch: `agent/pixel-28-frontend-foundation`, current head before this documentation cleanup `23d82d54ece81bbdf11d87d19e5b4916c3b5f3de`, **23 commits ahead / 0 behind** main `6ee2562066352b187c0961e67444d9bc4499b250`.
- Backend Phase 1 [run #51639616403](https://github.com/Praneeth0910/RelayX/actions/runs/51639616403) and Phase 2 [run #51639616371](https://github.com/Praneeth0910/RelayX/actions/runs/51639616371) completed successfully on this exact PIXEL SHA. These were backend workflows triggered by changes under docs/execution; they are not frontend acceptance checks.
- Six Playwright cases and nine unit/component cases are authored, including customer/operations navigation isolation and document-level overflow checks. They remain NOT RUN.
- The README contains the workflow-dispatch inputs and artifact review sequence. No package-lock, hosted candidate artifact, frontend validation run or PIXEL PR exists.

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

The frontend validation workflow is on default main after SENTINEL PR #40 merged at `02029fcead47221b5d50f7afd474b23d3f25ae79`. Current main includes orchestrator PR #41 at `5c58cab8f5b549e2cc1c1f4f69652d7e79c752c1` and PR #42 at `57dec4261e16d93d4922babd9704501c7f160de1`.

1. Dispatch `Frontend validation` from `main` with:
   - `source_ref=agent/pixel-28-frontend-foundation`
   - `generate_lockfile=true`
2. Confirm the candidate job succeeds and uploads `relayx-frontend-package-lock-candidate` (three-day retention). Record workflow run URL/ID, artifact ID/expiry and exact source SHA.
3. Download and inspect the ZIP. It must contain `frontend/package-lock.json` generated from the exact PIXEL package manifest. Do not hand-edit resolved versions or integrity hashes.
4. Commit the reviewed lockfile only on the PIXEL branch.
5. Run normal frontend validation against the exact resulting PIXEL head: `npm ci`, lint, strict typecheck, unit tests, production build and Chromium Playwright across all three configured projects.
6. Fix frontend-owned failures only in `frontend/**`, rerun every gate on one exact final SHA, self-review the complete diff and open one consolidated M1 PR.
7. The owner reviews and merges; PIXEL does not self-merge.

**Dispatch limitation:** the current GitHub connection supports workflow/run/artifact reads and artifact downloads but does not expose the workflow_dispatch write operation. The owner/orchestrator must start the candidate run from the Actions UI (or another authorized dispatch client) with the inputs above. No run ID or artifact ID is claimed until GitHub confirms the run and artifact exist.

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
| SENTINEL operator principal and frontend workflow | MERGED through PR #40; integration remains gated |
| Hosted lockfile candidate | First attempt FAILED (npm 10.9.2 Arborist crash); retry pending with npm 11.21.3 |
| npm toolchain metadata | UPDATED to npm@11.21.3; engines.npm >=11.21.3 <12 |
| package-lock.json | MISSING |
| npm ci and frontend checks | NOT RUN |
| Consolidated PIXEL M1 PR | NOT OPENED |
