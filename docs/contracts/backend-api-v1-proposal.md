# RelayX Backend API v1 — Contract and Implementation Crosswalk

- **Contract version:** v1; owner-approved route-family and semantic baseline dated 2026-12-24.
- **Document owner:** FORGE (application/API semantics).
- **Consumer review:** PIXEL.
- **Platform/security review:** SENTINEL.
- **Source snapshot reviewed:** `main` at `3564d99cc8d6d648be873bb4a48b9643a1739693` (PR #169 merge; PR #167 is its parent).
- **Contract approval:** [FORGE #27 comment #8040975618](https://github.com/Praneeth0910/RelayX/issues/27#issuecomment-8040975618).
- **Related decisions:** [ADR-004 canonical conversation states](../execution/adr-004-canonical-conversation-states.md), [FORGE #27](https://github.com/Praneeth0910/RelayX/issues/27), [PIXEL #28](https://github.com/Praneeth0910/RelayX/issues/28), [SENTINEL #30](https://github.com/Praneeth0910/RelayX/issues/30), [Control Tower #142](https://github.com/Praneeth0910/RelayX/issues/142).

> **Purpose.** This document keeps the owner-approved v1 product-contract baseline while distinguishing it from the API that exists in the reviewed source tree. It is not a deployment manifest or a claim that every route is mounted in every environment. Route code, application-factory mounting, configured authentication, product acceptance and production enablement are separate facts.

## Status vocabulary

| Status | Meaning |
|---|---|
| **IMPLEMENTED** | A handler, DTO and required application/service behavior exist in the reviewed source. Runtime authentication, configuration and deployment still apply. |
| **IMPLEMENTED (OPT-IN NON-PRODUCTION)** | The persistent customer web-chat route and persistence stack exist, but the application mounts them only under an explicit non-production acceptance flag and safety settings. |
| **PARTIAL** | A route exists, but it implements only a subset of the originally proposed projection, filters, evidence or semantics. |
| **BLOCKED** | No public route or complete implementation is exposed because required persistence, policy, provider, concurrency or owner decisions remain incomplete. |
| **PROPOSED** | An owner-approved or previously proposed future shape that is not a current route. Treat it as a design contract, not an endpoint to call. |

A source route does not imply production availability, external provider readiness, live TMS write authorization, or M3 acceptance.

## 1. Security and common HTTP rules

### 1.1 Tenant and request boundaries

- Tenant identity must come from a verified server-side principal or the customer session/grant binding. A browser-supplied tenant ID, role, operator subject or permission is never authority.
- Operator routes use the verified immutable `OperatorPrincipal`; its tenant scope is applied through the operator database-session dependency and tenant RLS. Operator permissions are a closed enum.
- Customer web-chat routes resolve the opaque session cookie to one server-side conversation and tenant. The browser does not choose a conversation ID for the customer conversation read or message submit routes.
- The application request middleware accepts an inbound `X-Request-ID` only when it matches `[A-Za-z0-9._-]{1,64}`; otherwise it generates a UUID. It returns `X-Request-ID` on the response.
- JSON is used for the request/response contracts. Public Pydantic DTOs reject unknown fields where configured. Do not echo submitted PII, raw tokens, idempotency keys, provider bodies or secrets in errors or logs.

### 1.2 Operator authentication

**Status: IMPLEMENTED PLATFORM PRIMITIVE; route availability depends on trusted issuer configuration.**

The operator verifier accepts a Bearer token, resolves its signing key from the configured JWKS endpoint, validates the configured issuer/audience and the allowed asymmetric algorithm, then constructs an immutable `OperatorPrincipal` from verified claims. The closed permission vocabulary currently includes:

`dashboard:read`, `queue:read`, `conversation:read`, `message:send`, `conversation:takeover`, `conversation:release`, `brand:read`, `brand:write`, and `audit:read`.

The source requires the JWKS URL, issuer and audience configuration before `operator_auth_enabled` is true. This primitive does not provide an operator identity-provider tenant, browser login, BFF/session, UI token-verification workflow or production issuer deployment. A non-empty token in a frontend field is not evidence that the server has verified it.

**Important permission distinction:** the current conversations list and metrics handlers use `conversation:read`, not the vocabulary entries `queue:read` or `dashboard:read`. Timeline access also uses `conversation:read`; AuditEvent rows are added only when the principal additionally has `audit:read`. Brand GET uses `brand:read`; takeover and release use their dedicated permissions.

### 1.3 Retryable mutations and idempotency

The v1 principle remains: a retried mutation must be scoped to its authenticated actor/tenant and operation; a same-key, same-canonical-payload replay returns the original persisted result; a same-key, changed-payload attempt conflicts. Do not mint a new key merely because a response was lost or timed out.

There are two distinct implemented idempotency systems:

- **Customer web-chat:** customer-message keys are HMAC-digested and scoped to tenant, customer reference and operation namespace. The message acceptance record stores a canonical request hash and the original response projection for up to 24 hours. Same payload replays the original acceptance; changed payload returns a conflict. STOP and ordinary inbound text intentionally share the `customer-message` namespace. Render acknowledgements have their own operation namespace/store; proposal confirmation uses proposal-scoped confirmation idempotency.
- **Operator ownership:** takeover/release keys are HMAC-digested and scoped to tenant, verified operator subject and operation. The request hash covers the canonical operation and payload. Same-payload replay returns the stored response; changed-payload reuse returns `409 IDEMPOTENCY_KEY_REUSED`. The implementation caps retention at 24 hours. This store is not the customer-message idempotency store.

The current settings model exposes one configured operator idempotency HMAC secret. Do not rotate that key without an owner-reviewed compatibility/expiry plan for still-live idempotency rows.

### 1.4 Queue acceptance is not delivery

- HTTP `202` with customer message status `QUEUED` means RelayX accepted the inbound message and its durable processing intent. It does not mean an outbound response was generated, delivered to a channel provider, rendered, or that a shipment was recovered.
- `DISPLAYED` is an authenticated customer-session render acknowledgement recorded after the client says the matching outbound bubble actually rendered. It is not a WhatsApp/SMS carrier receipt.
- `CONFIRMED` records an explicit customer confirmation of a pending proposal. It does not mean the carrier accepted or completed the proposed action.
- An Action `ACCEPTED`, Outbox publication, or local shipment snapshot must not be described as delivered/rescued without the separate authoritative evidence required by the product contract.

## 2. Customer web-chat API

**Overall status: IMPLEMENTED (OPT-IN NON-PRODUCTION).** The persistent customer router, grant/session provider, customer-chat service, PostgreSQL persistence and public DTOs exist. They are not always mounted and are not production-enabled by this setting.

### 2.1 Mounting and enablement

- `CUSTOMER_CHAT_ACCEPTANCE_ENABLED` defaults to `false`.
- `create_app` mounts `customer_web_chat.router` only when that flag is true. The in-memory customer-chat fixture router is mounted only in test mode when the persistent router is not enabled.
- When enabled, configuration restricts the acceptance path to `local`, `test` or `staging`, requires `TMS_WRITES_ENABLED=false` and `TMS_DRY_RUN=true`, and requires a valid, unique exact-origin allowlist in `CUSTOMER_CHAT_ALLOWED_ORIGINS`.
- This is a non-production acceptance capability; it is not a public production customer-chat deployment.

The persistent session provider consumes a one-time grant in a transaction and creates a cookie-backed session. Session policy is a 30-minute sliding idle lifetime with an 8-hour absolute maximum. The cookie is set Secure, HttpOnly and SameSite=Lax. The server stores token digests, not raw cookie bearer values.

**Initial grant issuance/delivery:** the reviewed router exposes grant exchange but no public endpoint that creates and sends the initial customer grant. The upstream process that issues/delivers that one-time link remains a separate integration/owner decision. Do not invent an issuance endpoint.

### 2.2 Implemented customer routes

All paths below are under `/api/v1/customer`.

| Method and path | Status | Authentication / headers | Actual behavior and response |
|---|---|---|---|
| `POST /session/exchange` | **IMPLEMENTED (OPT-IN NON-PRODUCTION)** | One-time grant in JSON body; allowlisted Origin | Consumes the active grant and sets the session cookie. JSON response contains `conversation_id`, effective `expires_at`, `idle_expires_at`, `absolute_expires_at` and `request_id`; the cookie value is not returned in JSON. |
| `GET /session` | **IMPLEMENTED (OPT-IN NON-PRODUCTION)** | Session cookie | Resolves/touches the session idle expiry and returns `conversation_id`, expiry fields, stable `csrf_token`, `csrf_expires_at` and `request_id`. GET does not rotate the CSRF token. |
| `POST /session/csrf/rotate` | **IMPLEMENTED (OPT-IN NON-PRODUCTION)** | Session cookie, `X-CSRF-Token`, allowlisted Origin | Explicitly rotates CSRF material; the previous token has no grace window. This route does not require an `Idempotency-Key`. |
| `GET /conversation` | **IMPLEMENTED (OPT-IN NON-PRODUCTION)** | Session cookie | Reads only the conversation bound to the session. Response is `conversation`, `messages`, `request_id`. |
| `POST /conversation/messages` | **IMPLEMENTED (OPT-IN NON-PRODUCTION)** | Session cookie, `X-CSRF-Token`, `Idempotency-Key`, allowlisted Origin | Accepts inbound text or deterministic STOP. HTTP 202 response is `message_id`, `status: "QUEUED"`, `request_id`. |
| `POST /conversation/messages/{message_id}/render-ack` | **IMPLEMENTED (OPT-IN NON-PRODUCTION)** | Session cookie, `X-CSRF-Token`, `Idempotency-Key`, allowlisted Origin | Records `DISPLAYED` only for the matching outbound message after the client reports an actual render. Response is `message_id`, `status: "DISPLAYED"`, `displayed_at`, `request_id`. |
| `POST /conversation/proposals/{proposal_id}/confirm` | **IMPLEMENTED (OPT-IN NON-PRODUCTION)** | Session cookie, `X-CSRF-Token`, `Idempotency-Key`, allowlisted Origin | Persists explicit confirmation of a pending proposal. Response is `proposal_id`, `status: "CONFIRMED"`, `confirmed_at`, `replayed`, `request_id`. This is not a provider/TMS receipt. |
| `GET /pincodes/{pin}` | **IMPLEMENTED (OPT-IN NON-PRODUCTION ROUTER)** | No customer session is read by this handler | Accepts exactly six decimal digits and calls the existing local policy validator. Response is `serviceable` and `message`. It is not a live Delhivery/TMS serviceability lookup or a provider API receipt. |

The pincode handler is part of the same persistent customer router, so it is subject to the same router-mount flag even though the handler itself does not resolve a customer session.

### 2.3 Customer DTOs and state semantics

**Session exchange request:** `{"token":"…"}`; the token must be 32–256 characters. The response contains expiry metadata and request ID. The secure session cookie is set via the response headers.

**Customer message request:** `{"text":"…","language_hint":"en|hi|hinglish|ta"}`; `text` is non-blank and 1–2,000 characters. There is no `client_message_id` field. The actual 202 response is not the originally proposed nested `message` + `conversation` object.

**Conversation read response:**
- `conversation`: `id`, canonical `status`, `language`, `script`, `started_at`, `last_message_at`, `opted_out`, `pending_prompt`, `pending_proposal`.
- Each message: `id`, `direction`, `text`, `language`, `created_at`, `display_state`, `displayed_at`.
- Customer message display states are `NOT_APPLICABLE`, `QUEUED`, `AVAILABLE`, `DISPLAYED`, `SUPPRESSED`, `UNKNOWN_OUTCOME` and `FAILED`, or null where not applicable. These are not channel-provider delivery states.

### 2.4 Customer idempotency and STOP behavior

- A customer `Idempotency-Key` is required for message submit, render acknowledgement and proposal confirmation. The service rejects missing/too-short keys; the raw key is converted to a versioned HMAC digest before persistence.
- Customer message idempotency is stored for up to 24 hours. The same key and canonical request returns the original message ID/acceptance projection; a different request hash conflicts. The service reports the changed-payload case as `IDEMPOTENCY_CONFLICT` (HTTP 409). An expired stored key is reported as `IDEMPOTENCY_KEY_EXPIRED` (HTTP 409).
- STOP is recognized deterministically and goes through the same `customer-message` idempotency namespace as ordinary inbound messages. Customer-chat persistence maintains customer-reference-wide suppression, cancels applicable queued customer outbound work, and enqueues an OPT_OUT Action intent through the dispatcher boundary.
- That STOP implementation does not make the HTTP 202 response a carrier-side opt-out receipt. An integrated STOP HTTP→real-service→PostgreSQL→dispatcher ACK/readback proof remains a separate M3 acceptance item.

### 2.5 Customer mutations: required boundary

For unsafe customer routes, the handler requires one allowlisted Origin. Customer message, render-ACK and proposal confirmation mutations use the session cookie plus `X-CSRF-Token`; the session exchange uses the one-time grant plus Origin and creates the cookie. The CSRF-rotate route uses the cookie, CSRF token and Origin. Do not put customer credentials in URLs.

Do not add a route that accepts a caller-selected `tenant_id` or arbitrary customer `conversation_id` as an authority selector.

## 3. Operator API

The operator router is under `/api/v1/ops`. Endpoints use a verified `OperatorPrincipal` and tenant-scoped operator database session. The current concrete handlers are listed below; a route existing in source does not prove a production identity provider or a live deployment is configured.

### 3.1 Current route inventory

| Method and path | Status | Permission | Actual response / important behavior |
|---|---|---|---|
| `GET /brands` | **IMPLEMENTED** | `brand:read` | `brands` + `request_id`; each brand exposes only `id`, `name`, `tone`, `supported_languages`, `allowed_actions`, `updated_at`. Ordered by name then ID; not paginated. |
| `GET /brands/{brand_id}` | **IMPLEMENTED** | `brand:read` | `brand` + `request_id`; tenant-scoped lookup, same 404 for absent/cross-tenant ID. |
| `GET /conversations` | **PARTIAL** (current queue/list) | `conversation:read` | `items`, `limit`, `next_cursor`, `has_more`, `request_id`; see §3.2. |
| `GET /metrics` | **PARTIAL** (current metrics) | `conversation:read` | `total_conversations`, `contacted`, `resolved`, `rescued`, `median_time_to_resolve_seconds`, `cost_per_rescued_inr`, `request_id`; see §3.3. |
| `GET /conversations/{conversation_id}` | **PARTIAL** (bounded detail projection) | `conversation:read` | Conversation, shipment, NDR, paginated redacted messages, latest outcome and bounded Action summaries; see §3.4. |
| `GET /conversations/{conversation_id}/timeline` | **PARTIAL** (TMS/RelayX/audit projection) | `conversation:read`; AuditEvent rows additionally require `audit:read` | Timeline events and a conservative progress label; see §3.5. |
| `POST /conversations/{conversation_id}/takeover` | **IMPLEMENTED** | `conversation:takeover` | Requires `Idempotency-Key` and a closed `reason` enum; durable row-locked ownership transition and replay. |
| `POST /conversations/{conversation_id}/release` | **IMPLEMENTED** | `conversation:release` | Requires `Idempotency-Key` and a closed `reason` enum; explicit release to automation, blocked while unresolved/conflicting Action state requires human review. |

The current router does **not** expose `GET /api/v1/ops/dashboard`, `GET /api/v1/ops/queue`, `POST /api/v1/ops/conversations/{conversation_id}/messages` or `PATCH /api/v1/ops/brands/{brand_id}`. The implemented list/metrics paths are `/conversations` and `/metrics`, not the older proposal paths `/queue` and `/dashboard`.

### 3.2 Current conversation list / queue

**Route:** `GET /api/v1/ops/conversations`  
**Status:** PARTIAL.  
**Permission:** `conversation:read`.

Supported query parameters:
- `status`: one optional canonical ConversationStatus value (not a repeated multi-value filter).
- `owner`: `ALL` (default), `ASSIGNED` or `UNASSIGNED`.
- `query`: optional string, maximum 120 characters.
- `limit`: 1–100, default 50.
- `cursor`: opaque keyset cursor, maximum 512 characters.
- `offset`: 0–10,000. Cursor and positive offset cannot be supplied together.

Search matches the conversation UUID, NDR reason code, last-recorded TMS status when a TMS sync timestamp exists, and payment mode. It does **not** search AWB, customer name, phone number or address. Do not display “search by AWB/customer” as a supported capability.

The response item fields are exactly: `id`, `status`, `language`, `script`, `ndr_reason_code`, `tms_status`, `payment_mode`, `human_owner`, `started_at`, `last_message_at`, `updated_at`. There is no Action status, brand, masked AWB, NDR nested object, age, confidence or `opted_out` field in this list response.

**Cursor limitation:** the cursor payload binds version, tenant, fixed sort key, activity timestamp and conversation UUID. It does not bind `status`, `owner` or `query`. The server does not reject a cursor reused with changed filters. Clients should preserve the filter set while paging; filter-bound cursors are a future correctness improvement, not current behavior. The list sort is activity timestamp descending, then conversation ID descending. Offset pagination does not return a next cursor.

### 3.3 Current metrics

**Route:** `GET /api/v1/ops/metrics`  
**Status:** PARTIAL.  
**Permission:** `conversation:read`.  
**Window:** no `from`, `to` or `timezone` query parameters exist; this is not a date-windowed dashboard.

The response DTO is `total_conversations`, `contacted`, `resolved`, `rescued`, `median_time_to_resolve_seconds`, `cost_per_rescued_inr`, `request_id`.

Current calculations:
- `total_conversations`: all tenant conversations counted by the handler.
- `contacted`: distinct tenant conversations with an outbound Message in `DISPLAYED` state or a matching RelayX timeline event (`CUSTOMER_MESSAGE_DELIVERED` / `OUTBOUND_MESSAGE_DELIVERED`). This is not an external channel-provider acceptance receipt.
- `resolved`: conversations whose status is `RESOLVED` or which have a TMS `FINAL_OUTCOME_CONFIRMED` timeline event.
- `rescued`: conversations with a TMS `SHIPMENT_DELIVERED` or `DELIVERY_CONFIRMED` timeline event.
- `median_time_to_resolve_seconds`: median of `closed_at - started_at` for conversations currently in `RESOLVED` with a non-null, valid close timestamp. It is null when no such duration exists.
- `cost_per_rescued_inr`: currently always null.

There is no p90 duration, numerator/denominator, cohort window, `as_of` metadata, unavailable-reason field or estimated-savings output in this DTO. Do not relabel these all-time counts as the proposed windowed dashboard metrics. A future dashboard should use an owner-approved metric definition, explicit cohort/window, authoritative event source, freshness and null/unavailable semantics.

### 3.4 Conversation detail

**Route:** `GET /api/v1/ops/conversations/{conversation_id}`  
**Status:** PARTIAL.  
**Permission:** `conversation:read`.  
**Pagination parameters:** `message_limit` (1–100, default 50) and `message_cursor`.

Response fields: `conversation`, `shipment`, `ndr`, `messages`, `latest_outcome`, `actions`, `actions_truncated`, `request_id`.

- Conversation includes ID, canonical status, language/script, start/last-message/closed timestamps, reminder count, informational `updated_at`, opaque human-owner reference and latest intervention status. `updated_at` is not a version/CAS token.
- Shipment includes TMS status only as a last-recorded snapshot plus `tms_status_as_of`, and allowlisted payment mode. `masked_awb` is currently null and `awb_display_state` is `UNAVAILABLE`; no AWB display/decryption resolver is exposed by this route.
- NDR contains reason code, attempt number, attempted/occurred timestamps and a redacted remark field (currently null in this projection).
- Message page is bounded and paginated. Text is returned only when the stored PII-scrub flag is true; otherwise text is null with an explicit redaction state. Message `processing_state` is always `UNAVAILABLE` in this operator detail DTO.
- Action summaries expose ID, type, Action status, accepted timestamp (only when accepted) and a safe reason code. Action lifecycle status is separate from Conversation status.

A TMS snapshot shown here is not a live GET/readback and does not establish provider delivery, reattempt completion or shipment rescue.

### 3.5 Conversation timeline

**Route:** `GET /api/v1/ops/conversations/{conversation_id}/timeline`  
**Status:** PARTIAL.  
**Permission:** `conversation:read`; AuditEvent rows are included only when the verified principal also has `audit:read`.  
**Pagination:** `limit` 1–100, default 50; `cursor` maximum 512 characters.

Current event-source discriminator is exactly `TMS`, `RELAYX` or `AUDIT`. Each event exposes `id`, `source`, `event_type`, `title`, `action_id`, `occurred_at`, `observed_at`, and allowlisted `details`. The response additionally contains `conversation_id`, `progress_status`, `progress_label`, `items`, pagination fields and `request_id`.

The handler reads tenant/conversation-scoped ShipmentTimelineEvent rows and conditionally joins AuditEvent rows. It does not expose separate `CUSTOMER_COMMUNICATION`, `ACTION`, `HUMAN_INTERVENTION` and `RELAYX_AUDIT` source families, actor data, arbitrary summary/attributes, or a full five-source chronological lifecycle. Do not present the proposed five-source timeline as implemented.

The current sort is `occurred_at DESC, id DESC`. Its cursor binds version, tenant, conversation, sort, timestamp and event ID. Timeline progress is one of `CONTACTED`, `RECOVERY_SECURED`, `RESOLVED`, `RESCUED`, `NOT_YET_KNOWN`; it is derived from the current allowlisted timeline event set and is not a substitute for the canonical Conversation or Action status.

### 3.6 Brand read and ownership mutations

**Brand GET:** `GET /api/v1/ops/brands` and `GET /api/v1/ops/brands/{brand_id}` are IMPLEMENTED with `brand:read`. The response is allowlisted (`id`, `name`, `tone`, `supported_languages`, `allowed_actions`, `updated_at`) and excludes arbitrary Brand config JSON. The list is not currently paginated.

**Brand PATCH:** `PATCH /api/v1/ops/brands/{brand_id}` is BLOCKED. The current model has no accepted optimistic version/CAS token. Do not expose writes until a reviewed lost-update prevention mechanism and audit contract are accepted.

**Takeover / release:** both POST routes are IMPLEMENTED. They require the corresponding closed permission and an `Idempotency-Key`, accept a strict body with a closed `reason` value, and use the caller-owned transaction with the tenant-scoped ownership service and operation-scoped idempotency reservation/replay. Same-key/same-payload retries return the stored result; same-key/different-payload use returns a conflict. `updated_at` remains informational, not a stale-write token. Release is explicit; navigation or session expiry does not release ownership. Release must not resume automation when an Action is `UNKNOWN_OUTCOME`, `RECONCILING` or `HUMAN_REVIEW`, or otherwise blocked by the ownership service.

The current ownership response contains a safe conversation projection (`id`, status, opaque human-owner reference, `updated_at`), an intervention projection (`id`, `ACTIVE|RELEASED`, reason code, `released_at`) and request ID.

## 4. Blocked and proposed capabilities

These capabilities remain part of the approved future product direction where applicable, but must not be called or described as current routes/behavior.

| Capability | Status | Current boundary / missing acceptance |
|---|---|---|
| Operator outbound message send (`POST /ops/conversations/{id}/messages`) | **BLOCKED** | No current route. Requires accepted strict idempotency, effective consent/suppression at execution time, channel configuration and provider delivery-state behavior. |
| Brand mutation (`PATCH /ops/brands/{id}`) | **BLOCKED** | No current route; no accepted version/CAS contract. |
| Customer grant issuance/delivery endpoint | **BLOCKED / NOT EXPOSED** | The one-time exchange route exists; no public route creates or delivers the initial grant. |
| Full effective consent resolver across customer/shipment scopes for all outbound channels | **PARTIAL / BLOCKED FOR GENERAL OUTBOUND SEND** | Customer STOP suppression exists; a complete generic outbound consent resolution and pending-message suppression path is not proven for all channels/flows. |
| Provider message accepted/delivered/failed receipts | **BLOCKED** | Outbox publication and browser `DISPLAYED` are not provider acceptance/delivery receipts. |
| Full five-source conversation timeline | **PROPOSED** | Current timeline only exposes `TMS|RELAYX|AUDIT` from the existing projection. |
| Date-windowed dashboard metrics with denominators, provenance, freshness and unavailable reasons | **PROPOSED** | Current `/metrics` has all-time counts and a limited median duration; no window parameters or p90. |
| Filter-bound queue cursors | **PROPOSED** | Current queue cursor does not bind `status`, `owner` or `query`. |
| Conversation/brand optimistic concurrency version token | **BLOCKED / PROPOSED** | `updated_at` is informational only; no accepted CAS/version field exists. |
| SSE/WebSocket/reconnect delivery protocol | **PROPOSED** | No live event transport is exposed by these routes. |
| Operator message send / general provider receipt API | **BLOCKED** | No such route is implemented. |
| Direct TMS action-submit route | **BLOCKED / OUT OF SCOPE** | Operational actions continue through the durable Action/Outbox/dispatcher authorization boundary; no customer or operator route may write directly to the TMS adapter. |

The previously proposed paths `GET /api/v1/ops/dashboard`, `GET /api/v1/ops/queue` and `POST /api/v1/customer/messages` are not current route aliases. The implemented equivalents, where available, are `GET /api/v1/ops/metrics`, `GET /api/v1/ops/conversations` and `POST /api/v1/customer/conversation/messages`.

## 5. Route-specific error and response handling

There is no universal error envelope across every current route.

### 5.1 Customer web-chat

The customer service's structured errors generally use:

`{"error":{"code":"…","message":"…","retryable":false,"request_id":"…","field_errors":[]}}`

Examples include:
- `CUSTOMER_GRANT_INVALID` and `CUSTOMER_SESSION_EXPIRED` (401).
- `CUSTOMER_ORIGIN_NOT_ALLOWED`, `CSRF_TOKEN_REQUIRED` and `CSRF_TOKEN_INVALID` (403).
- `IDEMPOTENCY_KEY_REQUIRED` (400), `IDEMPOTENCY_CONFLICT` and `IDEMPOTENCY_KEY_EXPIRED` (409).
- `CUSTOMER_OPTED_OUT` (409) and `PERSISTENCE_UNAVAILABLE` (503).
- Request-validation failures under customer routes are normalized to `VALIDATION_ERROR` (422), or `IDEMPOTENCY_KEY_REQUIRED` (400) when the required header is missing.

The pincode format handler raises an HTTPException containing a customer error object in its detail; it is not an example of a single envelope shared by all routes.

### 5.2 Operator and general API routes

Takeover/release use the structured `{"error":{...}}` ownership error DTO. The application sanitizes ownership permission and validation failures on those mutation paths. Other operator read routes and general HTTPException handlers commonly retain FastAPI's `{"detail":...}` response shape. Operator auth failures also use their current route/dependency HTTP status and safe detail text (401 invalid/missing token, 403 missing permission, 503 verifier not configured/unavailable).

Do not make client code assume that all errors from every operator route use the ownership mutation schema. Preserve the request ID and handle each endpoint's documented status/body.

## 6. Canonical domain state

Conversation and Action are distinct state machines. Do not coerce an Action state into a Conversation state.

### 6.1 Conversation status

The twelve canonical conversation values are:

`NDR_RECEIVED`, `CONTACT_PENDING`, `ACTIVE`, `REMINDER_SENT`, `NEEDS_CLARIFICATION`, `AWAITING_CONFIRMATION`, `ACTION_PENDING`, `HUMAN_QUEUE`, `HUMAN_ACTIVE`, `RESOLVED`, `CLOSED_REFUSED`, `OPTED_OUT`.

### 6.2 Action status

The Action lifecycle values are:

`PENDING`, `DISPATCHING`, `RETRY_SCHEDULED`, `UNKNOWN_OUTCOME`, `RECONCILING`, `ACCEPTED`, `REJECTED`, `HUMAN_REVIEW`, `CANCELLED`.

A positive fake-executor ACK or Action acceptance does not, by itself, mark shipment delivered or Conversation resolved/rescued. An ambiguous write is not reconciled by matching only a snapshot date/slot.

## 7. Application, persistence and operational guarantees

The accepted architecture remains:

1. Resolve a verified principal/customer session and tenant RLS context.
2. Validate the domain transition, current owner/consent/STOP status and idempotency identity within the server-side transaction.
3. Persist related local facts atomically (for example Message + idempotency + processing Outbox; or Conversation + HumanIntervention + AuditEvent; or Action + dispatch Outbox).
4. Commit before external network I/O. Do not hold a database transaction or row lock across LLM, channel-provider or TMS calls.
5. Use the proper worker/adapter and fenced dispatcher boundary for external action execution.
6. Persist sanitized evidence in a new tenant-scoped transaction. Provider receipts and local projections must retain their actual source and authority.

Current code has some of these primitives and routes, but the blocked capabilities in §4 must not be inferred from their existence. In particular, full consent enforcement for every outbound channel, channel-provider delivery receipts, authoritative post-ACK TMS readback freshness/correlation and complete PII-minimal lifecycle acceptance remain separate gates.

## 8. Source and test references

All source references below are pinned to reviewed main snapshot `3564d99cc8d6d648be873bb4a48b9643a1739693`. This reference is deliberately explicit so a future reviewer can re-run the crosswalk against a different main SHA.

### 8.1 Application mount, configuration and auth

- [`backend/app/main.py`](https://github.com/Praneeth0910/RelayX/blob/3564d99cc8d6d648be873bb4a48b9643a1739693/backend/app/main.py#L316-L327) — persistent customer router mount and test-only fixture mount.
- [`backend/app/core/config.py`](https://github.com/Praneeth0910/RelayX/blob/3564d99cc8d6d648be873bb4a48b9643a1739693/backend/app/core/config.py#L28-L52) — opt-in flag and dry-run/write defaults.
- [`backend/app/core/config.py`](https://github.com/Praneeth0910/RelayX/blob/3564d99cc8d6d648be873bb4a48b9643a1739693/backend/app/core/config.py#L140-L181) — non-production customer acceptance and operator-auth configuration checks.
- [`backend/app/core/operator_auth.py`](https://github.com/Praneeth0910/RelayX/blob/3564d99cc8d6d648be873bb4a48b9643a1739693/backend/app/core/operator_auth.py#L17-L65) — closed permission enum and immutable principal.
- [`backend/app/core/operator_auth.py`](https://github.com/Praneeth0910/RelayX/blob/3564d99cc8d6d648be873bb4a48b9643a1739693/backend/app/core/operator_auth.py#L215-L266) — bearer verification dependency and permission guard.

### 8.2 Customer routes, schemas and persistence

- [`backend/app/api/routes/customer_web_chat.py`](https://github.com/Praneeth0910/RelayX/blob/3564d99cc8d6d648be873bb4a48b9643a1739693/backend/app/api/routes/customer_web_chat.py#L245-L420) — grant exchange, cookie, session read, CSRF rotation and conversation GET.
- [`backend/app/api/routes/customer_web_chat.py`](https://github.com/Praneeth0910/RelayX/blob/3564d99cc8d6d648be873bb4a48b9643a1739693/backend/app/api/routes/customer_web_chat.py#L477-L720) — customer message, render-ACK, proposal-confirm and pincode handlers.
- [`backend/app/schemas/customer_chat.py`](https://github.com/Praneeth0910/RelayX/blob/3564d99cc8d6d648be873bb4a48b9643a1739693/backend/app/schemas/customer_chat.py#L10-L187) — strict session, conversation, message, render and confirmation DTOs.
- [`backend/app/db/customer_sessions.py`](https://github.com/Praneeth0910/RelayX/blob/3564d99cc8d6d648be873bb4a48b9643a1739693/backend/app/db/customer_sessions.py#L124-L242) — one-time grant exchange and session creation; 30-minute idle / 8-hour absolute policy.
- [`backend/app/services/customer_chat.py`](https://github.com/Praneeth0910/RelayX/blob/3564d99cc8d6d648be873bb4a48b9643a1739693/backend/app/services/customer_chat.py#L380-L576) — message submit, STOP dispatch selection, render acknowledgement and explicit proposal confirmation.
- [`backend/app/db/customer_chat_persistence.py`](https://github.com/Praneeth0910/RelayX/blob/3564d99cc8d6d648be873bb4a48b9643a1739693/backend/app/db/customer_chat_persistence.py#L349-L516) — 24-hour message idempotency replay/conflict and atomic message/Outbox persistence.
- [`backend/app/db/models.py`](https://github.com/Praneeth0910/RelayX/blob/3564d99cc8d6d648be873bb4a48b9643a1739693/backend/app/db/models.py#L1118-L1235) — grant/session models and constraints.
- [`backend/app/db/models.py`](https://github.com/Praneeth0910/RelayX/blob/3564d99cc8d6d648be873bb4a48b9643a1739693/backend/app/db/models.py#L1276-L1387) — customer-message and render-ACK idempotency models.

### 8.3 Operator routes and DTOs

- [`backend/app/api/routes/operations.py`](https://github.com/Praneeth0910/RelayX/blob/3564d99cc8d6d648be873bb4a48b9643a1739693/backend/app/api/routes/operations.py#L358-L392) — brand GET.
- [`backend/app/api/routes/operations.py`](https://github.com/Praneeth0910/RelayX/blob/3564d99cc8d6d648be873bb4a48b9643a1739693/backend/app/api/routes/operations.py#L643-L802) — conversation list filters, projection and cursor.
- [`backend/app/api/routes/operations.py`](https://github.com/Praneeth0910/RelayX/blob/3564d99cc8d6d648be873bb4a48b9643a1739693/backend/app/api/routes/operations.py#L804-L910) — current metrics calculation.
- [`backend/app/api/routes/operations.py`](https://github.com/Praneeth0910/RelayX/blob/3564d99cc8d6d648be873bb4a48b9643a1739693/backend/app/api/routes/operations.py#L912-L1196) — conversation detail, safe projection and message cursor.
- [`backend/app/api/routes/operations.py`](https://github.com/Praneeth0910/RelayX/blob/3564d99cc8d6d648be873bb4a48b9643a1739693/backend/app/api/routes/operations.py#L1197-L1390) — takeover/release endpoints.
- [`backend/app/api/routes/operations.py`](https://github.com/Praneeth0910/RelayX/blob/3564d99cc8d6d648be873bb4a48b9643a1739693/backend/app/api/routes/operations.py#L1420-L1779) — timeline cursor, event source, projection and progress calculation.
- [`backend/app/schemas/__init__.py`](https://github.com/Praneeth0910/RelayX/blob/3564d99cc8d6d648be873bb4a48b9643a1739693/backend/app/schemas/__init__.py#L25-L125) and [L150-L327](https://github.com/Praneeth0910/RelayX/blob/3564d99cc8d6d648be873bb4a48b9643a1739693/backend/app/schemas/__init__.py#L150-L327) — brand, ownership, detail, timeline, list and metrics response DTOs.
- [`backend/app/core/operator_idempotency.py`](https://github.com/Praneeth0910/RelayX/blob/3564d99cc8d6d648be873bb4a48b9643a1739693/backend/app/core/operator_idempotency.py#L244-L420) — operation-scoped idempotency reservation, replay and payload-conflict handling.

### 8.4 Contract and regression tests

- [`backend/tests/unit/test_api_contracts.py`](https://github.com/Praneeth0910/RelayX/blob/3564d99cc8d6d648be873bb4a48b9643a1739693/backend/tests/unit/test_api_contracts.py#L33-L93) — frozen customer/operator router path set and customer mutation headers.
- [`backend/tests/unit/test_api_contracts.py`](https://github.com/Praneeth0910/RelayX/blob/3564d99cc8d6d648be873bb4a48b9643a1739693/backend/tests/unit/test_api_contracts.py#L139-L270) — public DTO field allowlists.
- [`backend/tests/unit/test_customer_web_chat_routes.py`](https://github.com/Praneeth0910/RelayX/blob/3564d99cc8d6d648be873bb4a48b9643a1739693/backend/tests/unit/test_customer_web_chat_routes.py#L246-L410) — session cookie/CSRF behavior and STOP route-unit contract.
- [`backend/tests/integration/test_customer_chat_persistence.py`](https://github.com/Praneeth0910/RelayX/blob/3564d99cc8d6d648be873bb4a48b9643a1739693/backend/tests/integration/test_customer_chat_persistence.py#L1230-L1345) — PostgreSQL customer-message idempotency replay, changed-payload conflict and HMAC key rotation.
- [`backend/tests/integration/test_human_ownership.py`](https://github.com/Praneeth0910/RelayX/blob/3564d99cc8d6d648be873bb4a48b9643a1739693/backend/tests/integration/test_human_ownership.py#L2549-L2769) — selected PostgreSQL STOP suppression, OPT_OUT Action/Outbox, replay/conflict and STOP-first outbound-claim evidence. These are persistence/claim tests, not a single public HTTP→real-service→PG16 integration scenario.

**Test limitation:** `test_api_contracts.py::_openapi()` manually includes the customer and operations routers in a fresh FastAPI object. It verifies the router route set and DTO/header schema, but it does not call `create_app` and does not prove application-factory feature-flag mounting or production availability. The route-level STOP unit test uses a fake persistence adapter; it is not the integrated customer HTTP→real CustomerChatService→PostgreSQL STOP journey.

## 9. Acceptance and deployment caveats

- The customer web-chat API is implemented as an opt-in non-production acceptance surface only. The default flag is off; its application-factory safety guard requires dry-run and TMS writes disabled.
- The operator router has concrete handlers, but operator auth depends on configured JWKS/issuer/audience and runtime deployment. The existence of the verifier does not create an operator identity provider or browser login.
- Current operator metrics, list and timeline are intentionally partial against the fuller product contract. Their missing filters, windows, event sources and freshness must remain visible to consumers.
- No route in this document authorizes live customer traffic, external LLM invocation, provider calls, TMS writes, recurring workers/schedulers or deployment.
- The PR #164 fake-executor customer journey and current route/test inventory do not mean the full M3 acceptance has passed. At this reviewed project checkpoint M3 remained NOT ACCEPTED; independent REDTEAM findings and the authoritative readback/freshness/correlation, integrated STOP and PII lifecycle criteria remain separate acceptance gates.
- A documentation change or green documentation PR gate does not change any of those runtime/product gates.

The owner-approved v1 API shape remains the product baseline. The implemented route inventory and gaps above are the truthful source contract at the pinned SHA; update this crosswalk whenever handlers, schemas, runtime mounting or accepted gates change.
