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

The `Frontend validation` workflow is now on `main` after SENTINEL PR #40 and PR #43 (npm 11.21.3 fix). Candidate generation succeeded in [run #51641516247](https://github.com/Praneeth0910/RelayX/actions/runs/51641516247); artifact `relayx-frontend-package-lock-candidate` #17790417006 expires 2026-12-27 18:13:35 UTC. The run checked out PIXEL source `4ead2ee123bea76d816dc37f96584ab6675b78b3`, used Node 22.16.0/npm 11.21.3 and produced a lockfile v3 whose root manifest metadata matches `frontend/package.json`. The initial npm 10.9.2 attempt [#51639906683](https://github.com/Praneeth0910/RelayX/actions/runs/51639906683) failed before upload. Do not use `--legacy-peer-deps`.

Download and stage the candidate from the repository root:
```bash
gh run download 51641516247 --repo Praneeth0910/RelayX --name relayx-frontend-package-lock-candidate --dir .artifacts/relayx-lock-candidate
cp .artifacts/relayx-lock-candidate/package-lock.json frontend/package-lock.json
```

Commit only the reviewed lockfile on the PIXEL branch. The candidate workflow did not run validation; after committing, dispatch the same workflow with `generate_lockfile=false` to run the full frontend matrix. Do not hand-create or hand-edit the lockfile.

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
