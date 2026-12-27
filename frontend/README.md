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

The shared visual system uses a deep-forest operations rail, a light warm-paper workspace, an original mint/emerald RelayX R/X vector mark, restrained metric cards, a conversation-first Clients directory and distinct customer/operator message bubbles. Responsive layouts retain the existing synthetic-preview disclosure and server-backed lifecycle labels.


- Without an in-memory operator token, the dashboard, queue and conversation detail use the synthetic preview.
- Supplying a non-empty externally issued Bearer token selects `isLiveMode`; it selects the protected API path but is not itself authentication. The credential remains in memory only. The dashboard requests metrics, the client directory requests `GET /api/v1/ops/conversations`, and the detail workspace requests conversation detail/timeline and exposes takeover/release POST operations.
- `verificationStatus` begins as `PENDING` and changes to `VERIFIED` only after a validated protected API response. HTTP 401 clears the token and marks `REJECTED`, but leaves live mode selected so the UI cannot silently fall back to synthetic fixtures. HTTP 403 is `PERMISSION_DENIED`; network/server failures are `UNAVAILABLE`. An explicit “Return to preview” action is required to leave live mode. Backend permissions remain enforced per endpoint.
- The API client uses relative `/api/v1/...` URLs, sends a Bearer header and sets `credentials: "omit"`. A deployment therefore needs an explicitly approved same-origin reverse-proxy/routing contract, or a deliberately implemented API-origin/CORS strategy. No integrated IdP login, BFF handoff, token refresh flow or approved browser token acquisition is provided by this frontend.
- Takeover/release currently mint a fresh idempotency key each time the handler is invoked. After an ambiguous transport failure, invoking the action again creates a different key; the frontend does not yet preserve and replay the same logical mutation key.

### Customer experience

- `/chat` defaults to the mock preview. `NEXT_PUBLIC_CUSTOMER_CHAT_MODE=live` selects `LiveCustomerChatPage`; this is an opt-in build/runtime mode, not proof of an approved customer deployment.
- The backend persistent customer router is mounted only when `customer_chat_acceptance_enabled` is enabled. Application startup also requires the complete trusted customer key-provider composition and safe non-production settings. Enabling only the frontend mode does not satisfy these backend prerequisites.
- Keep customer live mode disabled until the accepted customer grant/session, CSRF, origin, idempotency, persistence and delivery contracts are independently verified. A live API error must not fall back to a synthetic success.

### Evaluation API and customer web-chat boundary

PR #174 added durable `ADDRESS_CORRECTION` proposal capture to the separate evaluation API. This is **not** yet a customer-web-chat capability or a privacy-approved workflow:

- The backend evaluation router uses the `/api/eval` prefix and is included only when `enable_eval_endpoints` is enabled. The evaluation runtime also requires trusted adapters and the existing non-production, writes-disabled/dry-run controls.
- **HIGH privacy blocker:** post-merge reviews confirmed that the structured address is written in clear application-level form to `CustomerProposal.payload_redacted` (ordinary JSONB). The field name does not mean the address has been redacted or encrypted. STOP currently marks a pending proposal `CANCELLED`; the reviewed paths do not scrub the payload, and expiry is checked before confirmation without an observed TTL-erasure path. Do not enter real residential addresses into this evaluation path or treat it as M5/privacy approved.
- **Address correctness blocker:** the evaluation extractor can retain instruction wording in `line1` and substitutes fallback values for missing landmark/city. Its confirmation copy asks the customer to confirm their details but does not echo the exact normalized proposal. The existing conversation policy requires all address fields and a positive exact-pincode serviceability result; the evaluation route currently performs only six-digit format validation, not that serviceability check.
- Current main (PR #174) accepts and durably persists both `REATTEMPT` and `ADDRESS_CORRECTION` evaluation proposals. Independent post-merge reviews found the address path is not privacy/data-integrity ready; do not invoke it with real residential addresses. It provides no address Action/provider acceptance, and the customer-proposal Action factory remains REATTEMPT-only. The global writes-disabled/dry-run invariant must not be relaxed.
- FORGE has narrowed the follow-up no-network simulation task to **REATTEMPT only**: read an existing tenant-scoped pending proposal, return a closed `SIMULATED_ONLY` result, leave the proposal PENDING, and create no Action, Outbox, Attempt, Permit, provider event or timeline row. The planned path must not reach an executor, writer, dispatcher or confirmation mutation. It is not implemented yet.
- ADDRESS_CORRECTION remains blocked: FORGE's narrowed task will create no new address proposal and return a support handoff until protected storage/retention, complete extraction, exact-payload confirmation and pincode serviceability are approved and implemented. The current main route remains present until that remediation is merged; do not use it with real addresses.
- Any later UI may label only an explicit simulation: no carrier request was sent and the shipment is unchanged. Never render `ACCEPTED`, `REATTEMPT_ACCEPTED`, TMS-source evidence, scheduled/delivered/rescued wording or an authoritative provider timeline event for simulation.
- Evaluation STOP is local suppression/audit only; it is not evidence that an OPT_OUT was synchronized to the carrier.
- The customer browser uses the separate `/api/v1/customer/...` API. Its `CustomerPendingProposal` contract currently contains only `proposal_id`, `status` and `expires_at`; it has no action-type discriminator or address fields.
- The shared customer `CustomerProposalCard` is explicitly worded “Confirm delivery reattempt”. Do not pass an evaluation ADDRESS_CORRECTION proposal into this component or present it as a customer-confirmable address change.

Before any future customer-facing address-correction work, require: tenant-bound encryption or equivalent approved protected storage before the first durable insert; an explicit retention/cryptographic-erasure lifecycle for pending, confirmed, cancelled and expired proposals; exact-field extraction without synthetic defaults; a complete-address and trusted serviceability decision; a display that echoes the exact allowlisted proposed values before confirmation; and dedicated PostgreSQL/browser/accessibility tests proving no clear address canaries leak to database fields, logs, timeline, outbox or rendered projections.

Keep the evaluation and customer-web-chat surfaces separate. No frontend address-correction UI or live activation is included in this documentation update. M5/privacy remains HOLD.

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


## Page metadata and share previews

Each route defines server-side page metadata. The main, operations, and customer areas use separate branded Open Graph preview images.

Set `NEXT_PUBLIC_SITE_URL` to the deployed public origin (for example, `https://your-domain.example`) when deploying outside Vercel. On Vercel, `VERCEL_URL` is used automatically; local development falls back to `http://localhost:3000`.
