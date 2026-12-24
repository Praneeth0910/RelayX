# RelayX frontend

The RelayX web application is a single Next.js App Router application for the customer conversation surface and the internal NDR operations workspace.

## Runtime

- Node.js 22.13 or newer within the Node 22 line
- npm 11.21.3 or newer within the npm 11 line
- The frontend package is isolated in this directory.
- The repository pins npm 11.21.3 through the package manager field; use Node 22.16.0 and npm 11.21.3 in CI.

## Local development

From this directory:

~~~bash
npm ci
npm run dev
~~~

The operations shell is available at /dashboard; the customer-facing foundation is at /chat.

This milestone is intentionally a **non-connected preview**. It does not authenticate operators or customers, fetch operational records, or call backend APIs. The preview notice is deliberate and must remain until the separately approved runtime contracts are implemented.

Use the committed npm lockfile as the install source of truth. Run `npm ci` for local and CI installs; do not validate a checkout with an unconstrained install. The package requires npm `>=11.21.3 <12`; `packageManager` pins the exact npm release to 11.21.3.

The `Frontend validation` workflow is now available on `main` after SENTINEL PR #40 and its npm bootstrap correction in PR #43 (merged at `6ee2562066352b187c0961e67444d9bc4499b250`). It pins Node 22.16.0 and npm 11.21.3 in both jobs. The initial candidate attempt [#51639906683](https://github.com/Praneeth0910/RelayX/actions/runs/51639906683) failed in npm 10.9.2's Arborist resolver before artifact upload; no artifact was produced. The npm 11.21.3 fix was selected to avoid that resolver failure. Do not use `--legacy-peer-deps`. To generate the M1 candidate, dispatch the corrected workflow from `main` with:
- `source_ref=agent/pixel-28-frontend-foundation`
- `generate_lockfile=true`

The run uploads `relayx-frontend-package-lock-candidate` for three days. Review the artifact ZIP and generated `frontend/package-lock.json`, then commit the file on the PIXEL branch. The candidate workflow does not run the validation job. Do not hand-create or hand-edit the lockfile.

## Quality checks

~~~bash
npm run lint
npm run typecheck
npm test
npm run build
~~~

Browser tests:

~~~bash
npx playwright install chromium
npm run test:e2e
~~~

The Playwright projects cover desktop, tablet and mobile layouts using Chromium. Test files are present, but no frontend command is reported as passing until it has run against the exact final branch head in CI.

## Architecture notes

- app/ owns route composition and layouts.
- components/ contains reusable, product-owned presentation components.
- lib/ contains small frontend-only utilities. Backend domain types are not duplicated here.
- tests/unit/ contains component/unit tests.
- tests/e2e/ contains browser-level smoke tests.

Use Server Components by default. Add a client boundary only when browser interaction requires it. Keep API transport separate from presentation, validate external responses at the boundary, and never fall back to synthetic data after a real API error.

The design principles are a quiet operations workbench: compact navigation, readable data surfaces, restrained semantic color, visible focus, and clear state communication. Customer and operations surfaces share tokens but not the same interaction density.

Tamil, Devanagari, and Latin text use platform/system font fallback stacks. Do not assume all Hinglish messages are written in Devanagari; preserve the supplied script.

## Contract and connection status

The owner-approved API v1 shape proposal is documented in [the backend API v1 proposal](../docs/contracts/backend-api-v1-proposal.md) and was merged through PR #38. That is an approved starting contract, **not evidence that the endpoints, persistence semantics or authentication transports are implemented**.

Customer conversation grants and browser transport remain separately gated. Operator route integration must wait for SENTINEL's principal contract and tests to be reviewed and accepted. As a result, M1 remains disconnected.

The following are not connected in M1: customer conversation APIs, operations dashboard/queue/detail/timeline APIs, brand settings APIs, authentication/session handling, SSE/polling and consequential operations. No button or visual state in this foundation implies that those capabilities exist.

## Workstream record

The implementation decisions, completed foundation work, cross-agent dependencies, verification evidence and M1 exit sequence are tracked in [PIXEL's workstream record](../docs/execution/pixel-workstream.md).
