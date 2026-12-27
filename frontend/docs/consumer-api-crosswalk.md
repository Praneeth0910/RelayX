# PIXEL — Frontend API Consumer Crosswalk

**Status:** M1/M2 consumer inventory; contract-conformance preparation only. **Not M6 authorization.**
**Source baseline:** `main` at `3534fe183f9d4c34d53f95ad9ee7b431bd04d585` (owner-merged PR #207), with the PIXEL visual/access-state candidate tracked separately in its PR.
**Scope:** frontend screen → current backend route/DTO → permission → UI truth/failure state.
**Owners:** PIXEL (consumer mapping); FORGE (API/application semantics); SENTINEL (auth, persistence and platform constraints); ORCHER (gate disposition).
**Last refreshed:** 2026-12-27.

> This document describes source-backed contracts on the stated `main` SHA. Open PR branches are candidates, not merged contracts. A handler in source does not prove it is mounted, configured, accepted, or safe for a live environment.

## 1. Global runtime boundaries

| Surface | Current behavior | Evidence / boundary |
|---|---|---|
| Customer `/chat` | Defaults to synthetic mock preview. `NEXT_PUBLIC_CUSTOMER_CHAT_MODE=live` selects the live client at build/runtime. | `frontend/lib/customer-chat/live-mode.ts`, `frontend/app/(customer)/chat/page-content.tsx`. Do not enable live mode as part of this work. |
| Persistent customer API | `customer_web_chat.router` mounts only when `customer_chat_acceptance_enabled` is true; otherwise the legacy in-memory route is mounted only in `APP_ENV=test`. | `backend/app/main.py`. The persistent path requires its trusted key/persistence/origin composition and non-production safety settings. Default is disabled. |
| Customer grant issuance | The browser can consume a one-time grant from the URL fragment and immediately scrub the fragment before exchange. The reviewed public router has no grant-issuance/delivery endpoint. | `frontend/lib/customer-chat/grant-fragment.ts`; `backend/app/api/routes/customer_web_chat.py`. Do not invent a grant-issuance API. |
| Operator workspace | No credential: synthetic preview. Supplying a token selects `isLiveMode` but does not verify it. `verificationStatus` is `PENDING` until a validated protected response, `VERIFIED` after one, `REJECTED` on 401, `PERMISSION_DENIED` on 403, and `UNAVAILABLE` on network/server failure. A 401 clears the token but leaves live mode selected until the user explicitly returns to preview, preventing silent fixture fallback. | `frontend/components/ops/operator-session-provider.tsx`, `frontend/components/navigation/ops-shell.tsx`, `frontend/lib/ops/api-client.ts`. Verification is endpoint evidence, not a blanket grant; every endpoint still enforces its own scope. |
| API origin | Customer and operator clients currently issue relative `/api/v1/...` requests. Operator requests send Bearer with `credentials: omit`; customer requests use cookie credentials. | A same-origin reverse-proxy/routing contract or an explicitly approved API-origin/CORS design is still required. No integrated IdP login/BFF/token-refresh is supplied. |

Live-mode errors must remain visible. Once a live request is attempted, never substitute preview fixtures or a synthetic success for an API error. The preview must remain visibly labelled synthetic; a valid-looking screen is not proof of a live session.

## 2. Screen-to-endpoint crosswalk

| Screen / control | Actual operation on current `main` | Permission / authority | Response and truthful UI interpretation | Current constraint / failure handling |
|---|---|---|---|---|
| Customer chat — open session | `POST /api/v1/customer/session/exchange` with `{token}`; then `GET /api/v1/customer/session`; then `GET /api/v1/customer/conversation`. | One-time grant + cookie-backed customer session. Origin allowlist applies to exchange. The browser cannot choose the conversation ID. | Exchange returns `conversation_id`, effective/idle/absolute expiry and `request_id`; session read returns the same expiry fields plus CSRF token/expiry; conversation read returns `conversation`, `messages`, `request_id`. | Persistent router is opt-in non-production, not normally mounted. Session/grant failure requires a newly issued link; no local mock fallback after attempting live mode. CSRF GET is repeatable and does not rotate. |
| Customer chat — rotate CSRF | `POST /api/v1/customer/session/csrf/rotate` with cookie and `X-CSRF-Token`. | Active customer session + current CSRF + allowlisted Origin. | New CSRF token and expiry in `CustomerSessionResponse`. | Explicit security rotation only; old token has no grace window. Do not assume GET `/session` rotates it. |
| Customer chat — submit message / STOP | `POST /api/v1/customer/conversation/messages` with `{text, language_hint}`, cookie, `X-CSRF-Token`, `Idempotency-Key`, allowlisted Origin. | Cookie-bound customer and tenant; service derives identity server-side. | HTTP 202 `{message_id, status: QUEUED, request_id}` means accepted for durable processing only. | Not reply delivery, not DISPLAYED, not carrier acceptance, not shipment change. STOP suppression remains subject to M3 end-to-end acceptance; never show an outbound STOP acknowledgement that the server suppressed. |
| Customer chat — render ACK | `POST /api/v1/customer/conversation/messages/{message_id}/render-ack`. | Same cookie + CSRF + idempotency + Origin requirements. | `{message_id, status: DISPLAYED, displayed_at, request_id}` only after the matching outbound bubble actually rendered. | DISPLAYED is a web-client render acknowledgement, not WhatsApp/SMS delivery. A failed ACK is not a delivery success. |
| Customer chat — proposal confirm | `POST /api/v1/customer/conversation/proposals/{proposal_id}/confirm` with `{}` plus cookie, CSRF, idempotency and Origin. | Server-issued opaque pending `proposal_id`, bound to current customer session. | `{proposal_id, status: CONFIRMED, confirmed_at, replayed, request_id}`. | CONFIRMED is explicit customer consent only; not TMS acceptance or action completion. UI must never derive proposal ID from text or treat arbitrary evaluation proposals as customer-chat proposals. |
| Operations dashboard | `GET /api/v1/ops/brands`; `GET /api/v1/ops/metrics`. | `brand:read` for brands; `conversation:read` for metrics. Backend verifies Bearer/JWKS on each request. | Current metrics DTO: `total_conversations`, `contacted`, `resolved`, `rescued`, `median_time_to_resolve_seconds`, `cost_per_rescued_inr`, `request_id`. | No Recovery Secured metric, per-metric time window, numerator/denominator, source, `as_of`, availability or unavailable reason. `cost_per_rescued_inr` is returned null. Do not compute missing metrics from preview fixtures. |
| Operations queue | `GET /api/v1/ops/conversations` with `status`, `owner`, `query`, `limit`, `cursor` or `offset`. | `conversation:read`; tenant scope is derived from verified operator principal. | List items: id, status, language, script, NDR reason, TMS snapshot status, payment mode, opaque human-owner reference, start/last-message/update timestamps; plus pagination and request ID. | Only filters are status, owner (`ALL/ASSIGNED/UNASSIGNED`) and query. Query searches conversation ID, NDR reason code, last-synced TMS status and payment mode—not AWB. Cursor and nonzero offset cannot be combined. No brand/language/age/attempt/confidence/STOP/Action-status facets. |
| Conversation detail | `GET /api/v1/ops/conversations/{conversation_id}` with `message_limit` and `message_cursor`. | `conversation:read`; tenant-scoped UUID lookup. | Safe projection: conversation, shipment, NDR, redacted messages, latest outcome and bounded Action summaries. Message text may be null. | `shipment.awb_display_state` is `UNAVAILABLE`; `masked_awb` is nullable. Do not promise AWB visibility/search. TMS status is only a last-recorded snapshot with `tms_status_as_of`, not fresh authoritative readback. `processing_state` is `UNAVAILABLE`. |
| Conversation timeline | `GET /api/v1/ops/conversations/{conversation_id}/timeline` with `limit` + opaque `cursor`. | `conversation:read`; AUDIT rows included only when principal also has `audit:read`. | Events use source exactly `TMS`, `RELAYX` or `AUDIT`, with event type/title/action id, occurred/observed timestamps, safe details and conservative progress status. | `CONTACTED`, `RECOVERY_SECURED`, `RESOLVED`, `RESCUED`, `NOT_YET_KNOWN` are evidence-driven. The separate `docs/contracts/timeline-metrics-v1.md` is marked PROPOSED and its five-source model is not the implemented route DTO. |
| Takeover / release | `POST /api/v1/ops/conversations/{id}/takeover` or `/release` with `{reason}` and `Idempotency-Key`. | `conversation:takeover` or `conversation:release`; verified immutable operator principal. | Returns saved conversation ownership and intervention `{id,status,reason_code,released_at}` plus request ID. | Closed enums only; release reason currently `OPERATOR_RELEASED`. No `expires_at` is returned. Same logical operation must retain the same key after an ambiguous result; readback is required before claiming confirmation. Current UI invokes controls directly without a separate pre-submit confirmation step. |
| Brand settings | `GET /api/v1/ops/brands` and `GET /api/v1/ops/brands/{brand_id}`. | `brand:read`. | Allowlisted brand fields + request ID. | Current crosswalk covers read operations only; no browser authority to create/change tenant config. |

## 3. Canonical DTO and state semantics

### Customer

- `CustomerSessionExchangeResponse`: `conversation_id`, `expires_at`, `idle_expires_at`, `absolute_expires_at`, `request_id`.
- `CustomerSessionResponse`: the same expiry fields plus in-memory `csrf_token`, `csrf_expires_at`, `request_id`. The browser keeps grant/CSRF/session material out of local/session storage; the session cookie is HttpOnly.
- `CustomerMessageSubmitRequest`: nonblank `text` (1–2,000 characters), optional `language_hint` in `en | hi | hinglish | ta`.
- `CustomerMessageView`: `direction` (`INBOUND | OUTBOUND | SYSTEM`), nullable text/language, timestamp, display state and displayed timestamp. `displayed_at` is non-null iff display state is `DISPLAYED`.
- Display state vocabulary: `NOT_APPLICABLE | QUEUED | AVAILABLE | DISPLAYED | SUPPRESSED | UNKNOWN_OUTCOME | FAILED`. These are RelayX/web-chat processing states, not carrier receipts.
- `CustomerPendingProposal` is only `{proposal_id, status: PENDING, expires_at}`. There is no action-type discriminator or address payload in this customer DTO.
- Main customer-chat language remains English, Hindi, Hinglish and Tamil. The latest FORGE ADDR-01 candidate adds Telugu-script detection and a fixed Telugu `te` address-blocked handoff in `address_safety.py`, but it does **not** add `te` to `SupportedLanguage`, customer request/message DTOs or the frontend `CustomerLanguage` union. Treat this as a narrow privacy handoff only—not Telugu conversational API support. Before customer turns are supported in Telugu, FORGE must version the full language/DTO contract and supply natural Telugu-script and Telugu-English responses plus independently labelled acceptance coverage.

### Operator

- Queue row is a safe summary, not a full shipment or customer profile. `human_owner.operator_ref` is opaque (`current_operator` / `assigned_operator`), not an operator subject.
- Conversation detail messages expose only a nullable text projection and a redaction state (`PII_SCRUBBED | SCRUB_NOT_CONFIRMED | BODY_UNAVAILABLE`). The UI must not infer that all content has been scrubbed solely because a detail response exists.
- Ownership request keys are required 256-bit base64url values. Takeover/release body reasons are backend closed enums. The API does not return an ownership expiry time.
- Timeline source discriminator is the implemented three-value enum `TMS | RELAYX | AUDIT`. TMS provider evidence, RelayX internal state and audit records must remain visually distinct.

## 4. UI contract gaps to resolve before any M6 activation

| Gap | Source-backed observation | Required resolution / owner |
|---|---|---|
| Operator verification badge | Token presence, live-mode selection and backend verification are separate. A validated protected 2xx is required for VERIFIED. A 401 clears the token but holds the live-mode route to prevent fixture fallback; a 403 remains permission-denied. | Implemented by PIXEL's operator-session verification increment; this is UI truthfulness work only and does not authorize M6 live expansion. |
| Queue search and filters | API supports only status/owner/query; no AWB search or richer facets. | FORGE: add versioned API capability only if product/owner approves; PIXEL: show only implemented filters and exact query semantics. |
| Recovery Secured metric | Timeline has per-conversation progress, but `/metrics` has no Recovery Secured count. | FORGE/INSIGHTS: define an authoritative server metric including cohort/window/numerator/denominator/source/as-of/unavailable state. PIXEL must not calculate it from fixture data. |
| Other dashboard metric metadata | Current DTO has aggregate counts without time range, timezone, source, denominator, or as-of metadata; cost remains null. | FORGE/owner: approve versioned metric semantics and availability. Until then present only existing values with caveats or Not yet known. |
| Timeline shape | PROPOSED five-source timeline contract conflicts with current three-source route DTO/order/cursor. | FORGE + SENTINEL: freeze the canonical API DTO and authorization rules. PIXEL consumes only the accepted implemented shape. |
| Ownership confirmation and replay | Current detail UI calls takeover/release directly; client coordinator uses the same key during in-memory retry and performs authoritative detail readback. After reload, key persistence/reconciliation is not a durable cross-tab guarantee. | PIXEL: add explicit confirmation UX after contract freeze. FORGE/SENTINEL: define the durable retry/replay contract and permissions; never mint a replacement key after an ambiguous outcome without authoritative reconciliation. |
| Customer grant lifecycle | Exchange exists, issuance/delivery does not. | FORGE/owner: define the upstream one-time link issuance and expiry/revocation lifecycle. No guessed route. |
| API origin and IdP handoff | Relative API paths and externally supplied Bearer token exist; no approved browser login/BFF or deployment proxy contract is implemented. | SENTINEL/owner: approve the browser identity, origin, CORS/proxy, issuer/audience and token lifetime design before M6. |
| Telugu | Customer API DTOs and current FORGE ADDR-01 candidate still enumerate four languages only; candidate's deterministic address handoff is not yet Telugu-localized. | FORGE + evaluation/language owner: version the supported language/locale contract and supply independently authored Telugu-script and Telugu-English responses/tests. PIXEL: do not add front-end-only Telugu values. |
| Address redaction | No evidence in current main proves that all customer-visible message projections contain only an upstream safe placeholder. | FORGE/SENTINEL/PRIVACY-REVIEW: prove pre-interpreter screening, persisted sinks, handoff and redaction/retention. PIXEL will not redact raw customer input or create a client-side DLP substitute. |

## 5. M5 address marker presentation requirements (preparation only)

Current PR #190 uses `[ADDRESS_CONTENT_WITHHELD]` as an internal persisted inbound placeholder. That is not yet an approved UI display token, and no accepted public customer DTO projection is proven to carry the playbook's `[REDACTED_ADDRESS]` marker. PIXEL must not translate, expose or invent either token in the browser. The accepted server projection and privacy owner must define the exact safe display representation first.

Only after the backend independently proves that a client-facing projection is already safe may the UI render the exact `[REDACTED_ADDRESS]` token as ordinary accessible inline text. It must not parse HTML/Markdown, reveal the address on hover/focus, add a tooltip/link/live-region alert, truncate, animate, or use `dangerouslySetInnerHTML`. Preserve surrounding whitespace, punctuation and newlines, support repeated token occurrences, and leave `[REDACTED]` or near matches unchanged. Use server-projected locale only; unknown/null falls back to English. These rules are presentation-only and do not make raw browser-side content safe.

**Current disposition:** BLOCKED. M5 remains HIGH PRIVACY HOLD. PR #190 currently contains a standalone Telugu address-blocked static response and screening helper, but customer-chat DTOs and the frontend language union remain en/hi/hinglish/ta. SENTINEL's authenticated PG16 canary work is in Draft PR #193 and its exact-head checks are still pending. No live customer transcript may be connected based on this helper or UI handling alone.

## 6. M6 consumer acceptance plan (not authorized to execute)

When ORCHER records M3 + M4 + M5 GATE PASS and explicitly opens M6, PIXEL should:

1. Regenerate/check frontend types against the accepted OpenAPI/DTO source SHA; add contract tests for required and forbidden fields/enums, auth and route mounting.
2. Prove customer grant fragment removal before POST; cookie/CSRF behavior; session expiry; same-key message/ACK/proposal retry; and explicit 401/403/409/422/503/timeout behavior.
3. Prove QUEUED → AVAILABLE → DISPLAYED only from real persisted service responses; never treat 202 as Contacted or a render ACK as carrier delivery.
4. Prove permanent STOP/OPT_OUT behavior through the customer UI; no re-opt-in, undo, false acknowledgement or synthetic fallback.
5. Prove queue filters map only to accepted server capabilities; validate cursor pagination, tenant errors, and absence of AWB search unless the server contract adds it.
6. Prove the four dashboard metric definitions and metadata exactly match server projections; render unavailable values as unavailable, never as zero or a derived fixture statistic.
7. Prove distinct timeline source rendering, audit permission behavior, immutable event order and no PII/ciphertext exposure.
8. Prove takeover/release explicit confirmation, closed reason enums, stable idempotency replay, readback and honest unresolved/unknown states.
9. Run unit/component, accessibility and Playwright desktop/tablet/mobile against the accepted backend test service; assert actual network requests and persisted readbacks, not fixture-only behavior.

## 7. Current gates and side-effect declaration

| Gate | Current disposition | PIXEL action |
|---|---|---|
| M0 | HOLD (ORCHER ledger) | No gate claim from this crosswalk. |
| M3 | HOLD | Continue read-only contract review; do not imply the STOP/API vertical slice is accepted. |
| M4 | NOT STARTED / BLOCKED | No TMS write path or experiment action. |
| M5 | HIGH PRIVACY HOLD | Prepare only the safe-marker presentation specification; no raw address redaction in browser. |
| M6 | BLOCKED | No live customer/operator expansion, endpoint wiring or activation. |

No customer data, customer/provider message, carrier/TMS request or write, model provider, scheduler, deployment or production traffic was used for this crosswalk.