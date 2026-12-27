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

The default experience is a **synthetic preview**, but the current source also contains opt-in API paths. Do not describe the whole application as disconnected: operator dashboard/queue and conversation detail can call backend APIs when the in-memory operator session is marked connected, and the customer page can mount its live client when `NEXT_PUBLIC_CUSTOMER_CHAT_MODE=live`. These conditional paths are not evidence of production-ready authentication or permission to enable live traffic; see [Contract and connection status](#contract-and-connection-status) below.

Use the committed npm lockfile as the install source of truth. Run `npm ci` for local and CI installs; do not validate a checkout with an unconstrained install. The package requires npm `>=11.21.3 <12`; `packageManager` pins the exact npm release to 11.21.3.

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

The current API proposal is documented in [the backend API v1 proposal](../docs/contracts/backend-api-v1-proposal.md), reconciled with the implemented backend through PR #171. Treat the proposal as a consumer contract reference; confirm implementation and deployment prerequisites against the current source and acceptance evidence.

### Operator experience

- Without an in-memory operator token, the dashboard, queue and conversation detail use the synthetic preview.
- When a non-empty externally issued Bearer token is held by `OperatorSessionProvider`, `isConnected` becomes true immediately. The dashboard then requests brand/metrics data, the queue requests `GET /api/v1/ops/conversations`, and the detail workspace requests conversation detail/timeline and exposes takeover/release POST operations.
- The current `isConnected` flag proves only that a token string is present in browser memory; it is **not** evidence that the backend has verified the token. The backend independently validates each Bearer-authenticated request and permissions. The UI's “Live session” / “Live API session” labels currently overstate that client-side state and must be corrected before M6 acceptance.
- The API client uses relative `/api/v1/...` URLs, sends a Bearer header and sets `credentials: "omit"`. A deployment therefore needs an explicitly approved same-origin reverse-proxy/routing contract, or a deliberately implemented API-origin/CORS strategy. No integrated IdP login, BFF handoff, token refresh flow or approved browser token acquisition is provided by this frontend.
- Takeover/release currently mint a fresh idempotency key each time the handler is invoked. After an ambiguous transport failure, invoking the action again creates a different key; the frontend does not yet preserve and replay the same logical mutation key.

### Customer experience

- `/chat` defaults to the mock preview. `NEXT_PUBLIC_CUSTOMER_CHAT_MODE=live` selects `LiveCustomerChatPage`; this is an opt-in build/runtime mode, not proof of an approved customer deployment.
- The backend persistent customer router is mounted only when `customer_chat_acceptance_enabled` is enabled. Application startup also requires the complete trusted customer key-provider composition and safe non-production settings. Enabling only the frontend mode does not satisfy these backend prerequisites.
- Keep customer live mode disabled until the accepted customer grant/session, CSRF, origin, idempotency, persistence and delivery contracts are independently verified. A live API error must not fall back to a synthetic success.

### Evaluation API and customer web-chat boundary

The evaluation API and customer web chat are separate surfaces. PR #177 now adds a read-only simulation for a pending REATTEMPT proposal; it does not create a customer-web simulation UI.

- The backend evaluation router uses the `/api/eval` prefix and is mounted only when `enable_eval_endpoints` is enabled. The runtime still requires trusted adapters and the existing non-production, writes-disabled/dry-run controls.
- **REATTEMPT simulation is implemented and merged in PR #177.** It reads an existing tenant-scoped pending proposal in a PostgreSQL READ ONLY transaction, validates its binding, expiry, persisted brand allowlist, ownership and STOP/suppression state, and returns a closed `SIMULATED_ONLY` result. The proposal remains `PENDING`; no Action, Outbox, Attempt, Permit, provider event or timeline row is created. No executor, writer, dispatcher or confirmation mutation is called. The user-facing guarantee must be phrased precisely as **no carrier action/write request was sent and no shipment change was made**: evaluation start already performs a separate read-only NDR GET, so the current blanket “no carrier request was sent” wording is ambiguous and has been flagged for backend copy correction.
- The evaluation simulation is backend-only. The customer browser's `/api/v1/customer/...` API does not expose this receipt, and no customer web-chat simulation button/status has been added. Do not show this evaluation result as provider acceptance, a scheduled delivery, rescue or shipment resolution.
- **Combined-main QA blocker:** PR #176 merged an evaluation HTTP-to-PostgreSQL test that injects the APP_ENV=test fake executor and expects the old dispatched/ACCEPTED outcome. PR #177 deliberately rejects a fake executor on the read-only simulation path; the merged test therefore conflicts with the current route contract. The PR #176 green checks were on its pre-PR-#177 base, and no PostgreSQL backend workflow was observed on the combined main merge. Do not represent that test as current-main M3 acceptance until FORGE reconciles the test with the SIMULATED_ONLY contract and the combined PG16 suite passes.
- **ADDRESS_CORRECTION is blocked in the current evaluation route.** PR #174 originally added durable address proposal capture, but post-merge reviews found a HIGH privacy issue and data-integrity gaps. PR #177 changed the route to return a localized support handoff instead of persisting or simulating a new address proposal. Do not use real residential addresses in this path.
- **The historical privacy issue is not erased by PR #177.** The generic evaluation persistence layer still supports canonical ADDRESS_CORRECTION payloads, and the existing `CustomerProposal.payload_redacted` column remains ordinary JSONB. PR #177 does not add encryption, a retention/cryptographic-erasure lane, or a migration that scrubs any proposal rows created before it merged. The app-role no-DELETE/immutability guard remains. Treat prior clear-address rows as an unresolved M5 privacy incident until the data owner establishes an approved, privileged remediation and verifies the outcome.
- The original address path also had extraction/consent and serviceability defects: missing landmark/city could be filled with synthetic defaults, instruction text could be retained in line1, the confirmation did not echo the exact payload, and six-digit pincode format was not a positive serviceability check. PR #177 now blocks this route, but these defects must be corrected and tested before any future re-enable.
- The customer web-chat `CustomerPendingProposal` contract still carries only opaque `proposal_id`, `status` and `expires_at`; it has no action-type discriminator or address fields. The shared `CustomerProposalCard` remains explicitly “Confirm delivery reattempt”. Do not pass an evaluation ADDRESS_CORRECTION or SIMULATED_ONLY result to that card.

Before any future customer-facing address-correction work, require: tenant-bound encryption or equivalent approved protected storage before the first durable insert; an explicit privileged, audited retention/cryptographic-erasure lifecycle for pending, confirmed, cancelled and expired records; exact-field extraction without synthetic defaults; a complete-address and trusted serviceability decision; a display that echoes the exact allowlisted proposed values before confirmation; and dedicated PostgreSQL/browser/accessibility tests proving no clear address canaries leak to database fields, logs, timeline, outbox or rendered projections.

Keep the evaluation and customer-web-chat surfaces separate. No frontend simulation UI or address-correction UI is implemented or authorized. M5/privacy remains HOLD.

### Queue search and preview boundaries

- The live queue endpoint's `query` filter searches conversation UUID, NDR reason code, synced TMS status and payment mode. It does not search AWB, customer name or phone. The current placeholder “Case ID, masked AWB or NDR reason” is inaccurate and must be narrowed before M6 activation.
- Dashboard/queue preview data must remain visibly synthetic when no accepted live session is available. Do not mix fixture rows into a failed live response.
- No UI status may equate Action acceptance with delivery, shipment resolution or rescue.

### M6 blockers

Before live expansion, close and independently verify:
1. Truthful operator identity state: distinguish token-present, verification-pending, verified, rejected and unavailable; do not label token presence “Live session”.
2. Same-origin/API-origin routing and CORS contract for the deployment.
3. Stable same-key/same-payload retry for ambiguous takeover/release outcomes.
4. Accurate queue search copy and filter semantics.
5. Tests against the actual `create_app` composition showing customer routes absent with the feature disabled and safely mounted only with approved non-production providers/configuration when enabled.
6. A corrected frontend README/workstream consumer map and exact-head frontend/browser acceptance.

M0/OD-12 branch governance remains HOLD and M3 remains FAIL/HOLD; M4 is NOT RUN and M5 privacy approval remains outstanding. No live feature activation or production use is authorized by this documentation.

## Workstream record

The implementation decisions, completed foundation work, cross-agent dependencies, verification evidence and M1 exit sequence are tracked in [PIXEL's workstream record](../docs/execution/pixel-workstream.md).
