# PIXEL — Frontend Foundation Workstream (M1)

- **Status:** IN PROGRESS / NOT READY FOR REVIEW
- **Last checked:** 2026-12-24 (UTC)
- **Primary issue:** [#28 — PIXEL Frontend & Product Experience](https://github.com/Praneeth0910/RelayX/issues/28)
- **Coordination:** [#32 — RelayX control tower](https://github.com/Praneeth0910/RelayX/issues/32)
- **Active branch:** `agent/pixel-28-frontend-foundation`
- **Accepted main base:** `9a83b8d870e9811de9384ff94cb523c7c235d6d3`
- **Branch head at the start of this documentation refresh:** `a081550f76af9423ceca1144cdd7a79f13f2d7df` (10 commits ahead / 0 behind main; exact merge base). This documentation refresh adds this record and updates frontend-owned documentation/UI wording; the GitHub branch ref is authoritative for the resulting head.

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
- Last branch comparison before this documentation refresh: 10 ahead / 0 behind, exact merge base at main SHA `9a83b8d870e9811de9384ff94cb523c7c235d6d3`.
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

## 6. Cross-agent dependencies checked on 2026-12-24

### SENTINEL — issue #30

- Active branch observed: `agent/sentinel-30-platform-security-ci`.
- At the latest check, branch head was `371f185c86b529785a28fd4a9211e216280b190d`, 53 commits ahead / 0 behind main.
- `.github/workflows/frontend-validation.yml` exists on that feature branch but remains absent from default main.
- SENTINEL supplied an evidence-based answer to FORGE's eight persistence questions in [#30 comment #8041273773](https://github.com/Praneeth0910/RelayX/issues/30#issuecomment-8041273773). It documents which current schema capabilities exist and which idempotency, provider-delivery, consent-suppression, ownership-CAS, customer-grant and timeline guarantees do not exist.
- The PyJWT 2.14.0 redirect/key-refresh preflight now passes on the repaired test harness. However, the latest exact-head Phase 1 [run #51636520671](https://github.com/Praneeth0910/RelayX/actions/runs/51636520671) and Phase 2 [run #51636520562](https://github.com/Praneeth0910/RelayX/actions/runs/51636520562) both fail at Ruff I001 in backend/tests/platform/test_operator_auth.py due to duplicate/misordered imports; the formatter and later test steps are skipped.
- No consolidated SENTINEL PR is open. Do not dispatch the lockfile job until the workflow is merged to main by the owner.

### FORGE — issue #27

- Active branch observed: `agent/forge-27-conversation-engine`, head `d4caeb5da7f95d51c1d78bc420298f94278441fc`, 46 commits ahead / 0 behind main.
- The orchestrator's latest review confirms the pincode-context mismatch was fixed, with requested-vs-validated PIN matching added.
- The latest review still identifies a missing `ValidationError` import in backend/tests/unit/test_llm_boundary.py.
- The Phase 4 report says repository tests and exact-head CI are NOT RUN. Customer routes, operator routes, migrations and external calls remain gated.
- These are FORGE-owned tasks; PIXEL does not edit backend files.

## 7. Required lockfile and validation handoff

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

## 8. Decision and completion ledger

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
