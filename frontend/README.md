# RelayX frontend

The RelayX web application is a single Next.js App Router application for the customer conversation surface and the internal NDR operations workspace.

## Runtime

- Node.js 22.13 or newer within the Node 22 line
- npm 10.8 or newer
- The frontend package is isolated in this directory.

## Local development

From this directory:

~~~bash
npm ci
npm run dev
~~~

The operations shell is available at /dashboard; the customer-facing foundation is at /chat.

This milestone is intentionally a **non-connected preview**. It does not authenticate operators or customers, fetch operational records, or call backend APIs. The preview notice is deliberate and must remain until the SENTINEL authentication/session contract and FORGE API contracts are implemented.

Use the committed npm lockfile as the install source of truth. Run `npm ci` for local and CI installs; do not validate a checkout with an unconstrained install.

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

## Architecture notes

- app/ owns route composition and layouts.
- components/ contains reusable, product-owned presentation components.
- lib/ contains small frontend-only utilities. Backend domain types are not duplicated here.
- tests/unit/ contains component/unit tests.
- tests/e2e/ contains browser-level smoke tests.

Use Server Components by default. Add a client boundary only when browser interaction requires it. Keep API transport separate from presentation, validate external responses at the boundary, and never fall back to synthetic data after a real API error.

## Design principles

The operations shell is a quiet workbench: compact navigation, readable data surfaces, restrained semantic color, visible focus, and clear state communication. Customer and operations surfaces share tokens but not the same interaction density.

Tamil, Devanagari, and Latin text use platform/system font fallback stacks. Do not assume all Hinglish messages are written in Devanagari; preserve the supplied script.

## Not yet connected

Customer conversation APIs, operations dashboard/queue/detail/timeline APIs, brand settings APIs, authentication/session handling, SSE/polling, and consequential operations are pending their owning backend/platform contracts. No button or visual state in this foundation implies that those capabilities exist.
