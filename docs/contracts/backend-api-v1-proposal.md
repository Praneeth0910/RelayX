# RelayX Backend API v1 — Contract Proposal

- **Status:** OWNER-APPROVED API SHAPE / PARTIALLY IMPLEMENTED — route families and common semantics were approved by the project owner on 2026-12-24; route implementation/acceptance is recorded per endpoint below. This document remains a contract, not runtime code.
- **Version:** `v1` proposal, 2026-12-24.
- **Owner:** FORGE (application/API semantics).
- **Consumer review:** PIXEL.
- **Platform/security review:** SENTINEL.
- **Current main head at this reconciliation:** `9323e712cbe960bd631155e2c3c9d1bec51741d4` (PR #69 tenant read-isolation test merge; includes the §5.3 conversation detail route from PR #68 and the earlier PRs #63–#67).
- **Related:** [FORGE #27](https://github.com/Praneeth0910/RelayX/issues/27), [PIXEL #28](https://github.com/Praneeth0910/RelayX/issues/28), [SENTINEL #30](https://github.com/Praneeth0910/RelayX/issues/30), [control tower #32](https://github.com/Praneeth0910/RelayX/issues/32), [ADR-004](../execution/adr-004-canonical-conversation-states.md).

> **Decision record:** The project owner approved the v1 route shapes and common API semantics in the Phase 4 authorization recorded at [FORGE #27 comment #8040975618](https://github.com/Praneeth0910/RelayX/issues/27#issuecomment-8040975618). This approves the contract baseline, not blanket implementation or deployment. On current `main`, the operator-token verifier, immutable `OperatorPrincipal`, closed permission enum and tenant-scoped session primitive are accepted via [SENTINEL PR #40](https://github.com/Praneeth0910/RelayX/pull/40); read-only `brand:read` GET routes via [FORGE PR #48](https://github.com/Praneeth0910/RelayX/pull/48); row-locked human-ownership service primitives/Action guards via [FORGE PR #49](https://github.com/Praneeth0910/RelayX/pull/49); the operation-scoped operator-request idempotency store via [SENTINEL PR #61](https://github.com/Praneeth0910/RelayX/pull/61); operator takeover/release POST routes via [FORGE PR #65](https://github.com/Praneeth0910/RelayX/pull/65); and the operator conversation detail GET via [FORGE PR #68](https://github.com/Praneeth0910/RelayX/pull/68), merged at `e62ee5da05f0d99d1306447449fe4a185736ef2f`. SENTINEL's tenant read-isolation regression matrix is accepted via [PR #69](https://github.com/Praneeth0910/RelayX/pull/69), test-only; it changes no RLS policies or runtime behavior. The customer conversation API, customer grant issuance/lifetime/revocation and browser transport/session remain unimplemented and require separate owner decisions. Message idempotency/delivery, effective consent/suppression and provider receipt behavior remain limited to the repository-backed state below and must not be inferred from the operator routes. Persistence assessments are recorded in [SENTINEL #30 comment #8041273773](https://github.com/Praneeth0910/RelayX/issues/30#issuecomment-8041273773) and the human-ownership lock-order clarification in [FORGE #27 comment #8041652232](https://github.com/Praneeth0910/RelayX/issues/27#issuecomment-8041652232).

## 1. Goals and boundaries

Define a stable backend interface for the customer conversation surface and the operator console without coupling PIXEL to ORM models or allowing the UI/LLM to become an authorization boundary.

The contract preserves these separate domains:

1. **Conversation lifecycle:** the twelve statuses in ADR-004.
2. **Action lifecycle:** `PENDING`, `DISPATCHING`, `RETRY_SCHEDULED`, `UNKNOWN_OUTCOME`, `RECONCILING`, `ACCEPTED`, `REJECTED`, `HUMAN_REVIEW`, `CANCELLED`.
3. **Communication consent:** customer- or shipment-scoped opt-in/out.
4. **TMS shipment state:** TMS remains authoritative; a local projection is not a provider acknowledgement.

Phase 3B PR #37 is accepted and merged. Any future operational action must use the accepted durable dispatcher contract and its authorization requirements. No route, worker, UI control or LLM may call the TMS writer directly.

### Out of scope for this proposal

- Customer grant issuance, OTP/link verification, grant revocation channel and browser session/cookie transport. SENTINEL's workstream leaves these as owner decisions.
- Operator IdP selection, token issuance, browser BFF/session and CORS deployment details. PR #40 implements token verification/principal validation only; it does not provide these user-facing flows.
- Direct TMS action-submission routes, action policy implementation and Phase 5 orchestration. These require a separately authorized implementation slice.
- WebSocket/SSE/live event transport. Initial reads may use explicit refresh/polling; no reconnect protocol is invented here.
- Evaluation APIs as a production integration path. Evaluation hooks remain feature-flagged and separately authenticated.

## 2. Common HTTP conventions

- Base path: `/api/v1`.
- Request/response content type: `application/json`, UTF-8.
- IDs: UUID strings. Timestamps: RFC 3339 UTC with an explicit offset (normally `Z`).
- Every response carries `X-Request-ID`; a caller-supplied `X-Request-ID` is accepted only if it matches the backend's bounded safe-character/length rule, otherwise the backend generates one.
- Tenant identity is derived only from a verified server-side principal/grant and the transaction-local RLS context. Never accept a tenant ID in a public request as authority.
- Unknown request fields are rejected for mutation payloads. The backend returns generic/sanitized errors; raw provider bodies, credentials, encrypted payloads and unmasked PII never appear in errors or logs.
- All read lists use stable ordering and opaque cursors. A cursor is bound to tenant, filter set and sort order; a cursor from another scope/filter is rejected.
- Mutations that may be retried require `Idempotency-Key`. The key is scoped to the authenticated tenant/principal and operation. Same key + same canonical payload returns the original result; same key + different payload returns `409 IDEMPOTENCY_KEY_REUSED`. Retention/expiry must be documented by the implementation before clients rely on it.
- Server-side state is authoritative. The frontend must not show a message as sent, a TMS action as accepted, a payment as completed, or a shipment as delivered merely because a request was queued.

### 2.1 Proposed principal boundaries

**Operator principal — ACCEPTED PLATFORM PRIMITIVE; ROUTE INTEGRATION DEFERRED**

The application route dependency should consume a verified immutable operator principal with:
- `principal_type = "operator"`;
- `tenant_id: UUID`, derived only from a trusted signed claim;
- `subject: str`, derived from verified `sub`;
- `permissions: frozenset[OperatorPermission]`, mapped from a closed allowlist;
- `expires_at: datetime`, derived from verified `exp`.

Candidate permissions (from SENTINEL's #30 coordination thread):
`dashboard:read`, `queue:read`, `conversation:read`, `message:send`, `conversation:takeover`, `conversation:release`, `brand:read`, `brand:write`, `audit:read`.

Unknown permission claims fail closed. A client-supplied operator ID, role, permission or tenant ID is never trusted. The matching verifier and immutable principal are implemented and merged on `main` via PR #40. This does not mean an API route, browser login, BFF session, or production identity provider has been implemented.

**Customer conversation grant — PROPOSED, owner decision required**

Customer access must be distinct from operator access and scoped to exactly one conversation. A verified grant should identify its tenant and conversation server-side and permit only customer operations such as `conversation:read` and `message:send`. It must not permit tenant-wide search, operator APIs or action authorization.

The issuance channel, grant format/lifetime/revocation and browser delivery mechanism remain unresolved in SENTINEL #30. For the route shape below, the proposal assumes a short-lived bearer grant in the Authorization header and deliberately avoids putting credentials in URLs. Do not implement this assumption until SENTINEL and the owner accept the transport/lifecycle contract.

## 3. Canonical enums and common response shapes

### 3.1 Conversation status

Only these twelve values are conversation statuses:

```text
NDR_RECEIVED
CONTACT_PENDING
ACTIVE
REMINDER_SENT
NEEDS_CLARIFICATION
AWAITING_CONFIRMATION
ACTION_PENDING
HUMAN_QUEUE
HUMAN_ACTIVE
RESOLVED
CLOSED_REFUSED
OPTED_OUT
```

### 3.2 Action status

Action status is a separate field and may be one of:

```text
PENDING
DISPATCHING
RETRY_SCHEDULED
UNKNOWN_OUTCOME
RECONCILING
ACCEPTED
REJECTED
HUMAN_REVIEW
CANCELLED
```

Do not coerce `UNKNOWN_OUTCOME`, `RECONCILING`, `RETRY_SCHEDULED` or `HUMAN_REVIEW` into a conversation status.

### 3.3 Error envelope

Proposed shared error envelope:

```json
{
  "error": {
    "code": "CONVERSATION_NOT_ACTIVE",
    "message": "This conversation cannot accept the requested operation.",
    "retryable": false,
    "request_id": "7f58cc8a-4d32-4af5-9a52-...",
    "field_errors": []
  }
}
```

`message` is safe for display and must not contain provider response bodies, credentials, AWBs, phone numbers or addresses. `field_errors` is optional and contains only safe field names/codes, never rejected raw values.

## 4. Customer API — proposed

All customer endpoints require the single-conversation grant described in §2.1. The grant resolves the conversation server-side. The caller does not submit `tenant_id` or `conversation_id` as an authority selector.

### 4.1 Read the scoped conversation (bootstrap/read)

`GET /api/v1/customer/conversation`

- Auth: scoped customer grant; no operator permission.
- Scope: exactly one bound conversation. This avoids an enumerable customer conversation-ID lookup.
- Response `200`:

```json
{
  "conversation": {
    "id": "uuid",
    "status": "ACTIVE",
    "language": "ta",
    "script": "Tamil",
    "started_at": "2026-12-24T10:00:00Z",
    "last_message_at": "2026-12-24T10:03:00Z",
    "opted_out": false,
    "pending_prompt": {
      "kind": "REATTEMPT_SLOT",
      "text": "Please choose a valid delivery slot.",
      "allowed_values": ["morning", "afternoon", "evening"]
    }
  },
  "messages": [
    {
      "id": "uuid",
      "direction": "OUTBOUND",
      "text": "We could not complete your delivery. Would you like to reschedule?",
      "language": "en",
      "created_at": "2026-12-24T10:01:00Z",
      "processing_state": "PROVIDER_ACCEPTED"
    }
  ],
  "request_id": "..."
}
```

The text above is a synthetic shape example only. Customer response content must be sourced from persisted messages; do not expose internal prompts, policy rules, hidden model reasoning or raw shipment/customer data.

Proposed `processing_state` values are `ACCEPTED_FOR_PROCESSING`, `PROVIDER_ACCEPTED`, `PROVIDER_REJECTED`, `UNKNOWN`, `SUPPRESSED`. These describe communication delivery only, not conversation or Action state. The exact persisted delivery-state model needs SENTINEL review; until then the field is provisional.

### 4.2 Submit a customer message

`POST /api/v1/customer/messages`

- Auth: same scoped customer grant.
- Required header: `Idempotency-Key`.
- Body:

```json
{
  "text": "நாளை மாலை முயற்சி செய்யுங்கள்",
  "client_message_id": "client-generated-uuid"
}
```

- Accepted response `202`:

```json
{
  "message": {
    "id": "uuid",
    "direction": "INBOUND",
    "processing_state": "ACCEPTED_FOR_PROCESSING",
    "created_at": "2026-12-24T10:05:00Z"
  },
  "conversation": {
    "id": "uuid",
    "status": "ACTIVE"
  },
  "request_id": "..."
}
```

`202` means RelayX durably accepted the inbound message for processing; it does not mean an agent reply was generated or delivered. The backend must check grant scope, conversation terminal state, opt-out semantics, message size/rate limits and duplicate identity before acceptance. **Implementation gate:** the current Message schema does not persist a client idempotency key or canonical request hash. Same-key replay and changed-payload conflict behavior are therefore **NOT IMPLEMENTED** and this endpoint must remain blocked until SENTINEL publishes an accepted persistence/service contract (and any owner-approved migration). The proposed semantics, once implemented, are: same key + same payload returns the original accepted result; same key + changed payload returns `409 IDEMPOTENCY_KEY_REUSED`.

A conversation already in `OPTED_OUT`, `RESOLVED` or `CLOSED_REFUSED` must not silently resume. Reopening policy is not part of this endpoint.

## 5. Operations API — proposed

All operations endpoints require an authenticated operator principal and explicit permission. Tenant scope comes from the verified principal.

### 5.1 Dashboard metrics

`GET /api/v1/ops/dashboard?from=2026-12-01T00:00:00Z&to=2026-12-25T00:00:00Z&timezone=Asia%2FKolkata`

- Permission: `dashboard:read`.
- `from` and `to` are required, timezone-aware, and define a half-open interval `[from, to)`.
- Response `200`:

```json
{
  "window": {
    "from": "2026-12-01T00:00:00Z",
    "to": "2026-12-25T00:00:00Z",
    "timezone": "Asia/Kolkata"
  },
  "metrics": {
    "open_ndrs": {"value": null, "numerator": null, "denominator": null, "unit": "count", "availability": "UNAVAILABLE", "unavailable_reason": "METRIC_QUERY_NOT_IMPLEMENTED", "definition": "Non-terminal NDR conversations in the selected window."},
    "contacted": {"value": null, "numerator": null, "denominator": null, "unit": "count", "availability": "UNAVAILABLE", "unavailable_reason": "PROVIDER_ACCEPTANCE_RECEIPT_NOT_IMPLEMENTED", "definition": "First outbound message accepted by the channel provider; queued is not contacted."},
    "resolved": {"value": null, "numerator": null, "denominator": null, "unit": "count", "availability": "UNAVAILABLE", "unavailable_reason": "AUTHORITATIVE_RESOLUTION_PROJECTION_NOT_IMPLEMENTED", "definition": "Terminal conversation with required operational action accepted/recorded."},
    "rescued": {"value": null, "numerator": null, "denominator": null, "unit": "count", "availability": "UNAVAILABLE", "unavailable_reason": "OWNER_RESCUE_DEFINITION_AND_PROVIDER_EVIDENCE_PENDING", "definition": "Confirmed recovery action under the owner-approved rescue definition; payment-link creation is not payment completion."},
    "rescue_rate": {"value": null, "numerator": null, "denominator": null, "unit": "ratio", "availability": "UNAVAILABLE", "unavailable_reason": "ELIGIBLE_NDR_COHORT_AND_RESCUE_DEFINITION_PENDING", "definition": "Rescued / eligible NDRs in the same owner-approved cohort and time window."},
    "median_time_to_resolve_seconds": {"value": null, "numerator": null, "denominator": null, "unit": "seconds", "availability": "UNAVAILABLE", "unavailable_reason": "AUTHORITATIVE_RESOLUTION_TIMESTAMPS_NOT_IMPLEMENTED", "definition": "Median confirmed resolution minus NDR ingestion time."},
    "p90_time_to_resolve_seconds": {"value": null, "numerator": null, "denominator": null, "unit": "seconds", "availability": "UNAVAILABLE", "unavailable_reason": "AUTHORITATIVE_RESOLUTION_TIMESTAMPS_NOT_IMPLEMENTED", "definition": "90th percentile confirmed resolution duration."},
    "rto_confirmed": {"value": null, "numerator": null, "denominator": null, "unit": "count", "availability": "UNAVAILABLE", "unavailable_reason": "AUTHORITATIVE_PROVIDER_RTO_RECEIPT_NOT_IMPLEMENTED", "definition": "Actions with authoritative RTO confirmation."},
    "opt_outs": {"value": null, "numerator": null, "denominator": null, "unit": "count", "availability": "UNAVAILABLE", "unavailable_reason": "EFFECTIVE_CONSENT_RESOLVER_NOT_IMPLEMENTED", "definition": "Effective customer- or shipment-scoped communication opt-outs."},
    "estimated_rto_cost_avoided_inr": {"value": null, "numerator": null, "denominator": null, "unit": "INR", "availability": "UNAVAILABLE", "unavailable_reason": "RESCUE_DEFINITION_AND_COST_ASSUMPTIONS_PENDING", "is_estimate": true, "assumptions": []}
  },
  "request_id": "..."
}
```

Definitions must be implemented from an owner-approved metric specification. For this API baseline, every metric is explicitly **UNAVAILABLE** and returns `null` until its authoritative source and calculation are implemented. In particular, `contacted` requires provider acceptance evidence (not Message creation or Outbox `PUBLISHED`); `rescued` and `rescue_rate` require an owner-approved rescue definition and eligible-NDR cohort/window; `resolved` and duration metrics require an authoritative resolution event/timestamp; `rto_confirmed` requires provider evidence; `opt_outs` requires an effective consent resolver. Do not substitute counts or infer success from local Action or Outbox state. Estimated savings must be visibly labelled as estimates, include approved assumptions and never be presented as realized savings. Every available rate displays numerator and denominator.

### 5.2 NDR queue

`GET /api/v1/ops/queue`

- Permission: `queue:read`.
- Proposed query parameters:
  - `status`: repeated canonical conversation status filter.
  - `action_status`: repeated Action status filter, separate from `status`.
  - `brand_id`, `reason_code`, `language`, `owner`.
  - `min_age_seconds`, `max_age_seconds`, `min_attempt_no`, `max_attempt_no`.
  - `min_confidence`, `max_confidence`, `opted_out`.
  - `q`: optional search term. If it can contain an AWB or customer identifier, rate-limit it, never log/echo the raw term, and return masked identifiers only.
  - `sort`: `oldest_first` (default) or `newest_first`.
  - `limit`: 1–100 (default 50); `cursor`: opaque server cursor.
- Stable ordering must include a unique tie-breaker (for example, timestamp + conversation UUID).
- Response `200`:

```json
{
  "items": [
    {
      "conversation_id": "uuid",
      "status": "HUMAN_QUEUE",
      "action_status": "UNKNOWN_OUTCOME",
      "brand": {"id": "uuid", "name": "Brand A"},
      "shipment": {"masked_awb": "********1234", "tms_status": "NDR"},
      "ndr": {"reason_code": "ADDRESS_ISSUE", "attempt_no": 1, "occurred_at": "2026-12-24T09:00:00Z"},
      "language": "ta",
      "script": "Tamil",
      "age_seconds": 1800,
      "confidence": 0.72,
      "opted_out": false,
      "owner": {"operator_ref": "opaque-operator-ref", "is_current_operator": false},
      "last_message_at": "2026-12-24T09:10:00Z"
    }
  ],
  "page": {"next_cursor": null, "limit": 50, "has_more": false},
  "request_id": "..."
}
```

The example record is synthetic. AWBs are masked by default. Full identifiers, phone numbers and addresses are not returned in the queue payload. An unknown/ambiguous Action state remains visible as a distinct Action field and must never appear as the conversation status.

### 5.3 Conversation detail

`GET /api/v1/ops/conversations/{conversation_id}`

- Permission: `conversation:read`.
- **IMPLEMENTED / ACCEPTED ON MAIN via FORGE PR #68**, merge commit `e62ee5da05f0d99d1306447449fe4a185736ef2f`. Exact tested PR head: `2e6d8925ea81cdb71e2c56d8c956ebde93a9f095`.
- Requires a verified `OperatorPrincipal` and `get_operator_session`. The root conversation query and every tenant-owned child query include `tenant_id == principal.tenant_id` in addition to transaction-local RLS. Missing and cross-tenant conversation IDs return the same 404 payload.
- Response `200` is a bounded allowlisted projection:
  - `conversation`: UUID, canonical status, supported language/script, started/last-message/closed timestamps, reminder count, informational `updated_at`, pseudonymous `human_owner.operator_ref` and latest intervention status. `updated_at` is **not** a version, ETag or optimistic-concurrency token.
  - `shipment`: `masked_awb` is currently `null` with `awb_display_state: "UNAVAILABLE"`; no approved AWB decrypt/display resolver or last-four field exists, and ciphertext/HMAC is not selected. TMS status is a **last-recorded local snapshot** with its sync timestamp, not proof of current provider state. Payment mode is limited to supported enum values.
  - `ndr`: allowlisted reason code, attempt number and attempted/occurred timestamps. Courier remark is `null`/unavailable until a reviewed redaction source is approved.
  - `messages`: bounded `items` page with direction, allowlisted channel/language, redaction state, timestamp and `processing_state: "UNAVAILABLE"` because no authoritative provider delivery/processing state exists. Message text is selected and returned only when `pii_scrubbed=true`; otherwise text is `null`. Returned text is clipped at 4,000 characters with `text_truncated` set accordingly.
  - `latest_outcome`: action type, validation status and confidence. Only REATTEMPT `date` and `slot` are projected from their individual JSON paths; arbitrary outcome JSON, nested fields and raw model output are not selected.
  - `actions`: separate action ID/type/status, safe allowlisted reason code, and `accepted_at` only when the Action status is `ACCEPTED` and `confirmed_at` exists. Conversation state must not be substituted for Action state.
  - `human_owner`: pseudonymous `current_operator` / `assigned_operator` reference only; never the operator subject or raw owner ID.
  - `request_id`.
- Transcript pagination is bounded to `message_limit=1..100` (default 50), ordered by `(created_at DESC, id DESC)` for the keyset and oldest-to-newest within each returned page. The opaque canonical cursor is length-bounded and binds version, tenant, conversation and sort; malformed or cross-scope cursors return a generic 400. Every page query still includes explicit tenant/conversation predicates, so the cursor is not an authorization capability.
- The implementation does not select message/AWB/action ciphertext, provider message IDs, Action payload/idempotency fields, payment-link data, arbitrary outcome JSON or raw operator subject. It is read-only and does not invoke provider/TMS or action-dispatch behavior.
- Exact PR-event validation: Phase 1/PostgreSQL [#51730709540](https://github.com/Praneeth0910/RelayX/actions/runs/51730709540) succeeded (417 passed, 1 warning); Phase 2 [#51730709553](https://github.com/Praneeth0910/RelayX/actions/runs/51730709553) succeeded (336 passed, 10 PostgreSQL-only skips, 1 warning); stable `RelayX / required-pr-gate` [#51730709616](https://github.com/Praneeth0910/RelayX/actions/runs/51730709616) succeeded. Six new detail API PostgreSQL tests and two audit-redaction regression tests passed.
- PR #69 separately adds test-only tenant read isolation for the graph; it does not alter production RLS policies.

Proposed detail response shape (informative; optional fields may be unavailable where the data contract has not been approved):

```json
{
  "conversation": {
    "id": "uuid",
    "status": "HUMAN_ACTIVE",
    "language": "en",
    "script": "LATIN",
    "started_at": "2026-12-24T09:00:00Z",
    "last_message_at": "2026-12-24T10:10:00Z",
    "closed_at": null,
    "reminder_count": 1,
    "updated_at": "2026-12-24T10:10:00Z",
    "human_owner": {"operator_ref": "current_operator"},
    "intervention_status": "ACTIVE"
  },
  "shipment": {
    "masked_awb": null,
    "awb_display_state": "UNAVAILABLE",
    "tms_status": "NDR",
    "tms_status_state": "LAST_RECORDED_SNAPSHOT",
    "tms_status_as_of": "2026-12-24T08:30:00Z",
    "payment_mode": "COD"
  },
  "ndr": {
    "reason_code": "CUSTOMER_UNAVAILABLE",
    "attempt_no": 1,
    "attempted_at": "2026-12-24T08:30:00Z",
    "occurred_at": "2026-12-24T08:30:00Z",
    "courier_remark_redacted": null
  },
  "messages": {
    "items": [
      {
        "id": "uuid",
        "direction": "INBOUND",
        "channel": "WHATSAPP",
        "text": "Redacted text shown only when pii_scrubbed is true",
        "redaction_state": "PII_SCRUBBED",
        "text_truncated": false,
        "language": "en",
        "processing_state": "UNAVAILABLE",
        "created_at": "2026-12-24T10:10:00Z"
      }
    ],
    "limit": 50,
    "next_cursor": null,
    "has_more": false
  },
  "latest_outcome": {
    "action_type": "REATTEMPT",
    "validation_status": "VALIDATED",
    "confidence": 0.91,
    "fields": {"date": "2026-12-26", "slot": "afternoon"}
  },
  "actions": [
    {"id": "uuid", "type": "REATTEMPT", "status": "UNKNOWN_OUTCOME", "accepted_at": null, "reason_code": "PROVIDER_CORRELATION_UNAVAILABLE"}
  ],
  "actions_truncated": false,
  "request_id": "..."
}
```

The `updated_at` value is informational only; it is **not** an optimistic-concurrency token. No Conversation version/CAS contract exists. Takeover/release must lock the tenant-scoped row and validate current status/owner inside the same transaction. Do not rely on `expected_updated_at`, `If-Match` or a stale-version token until an owner-approved version field/CAS mechanism exists.

### 5.4 Conversation timeline

`GET /api/v1/ops/conversations/{conversation_id}/timeline?limit=50&cursor=...`

- Permissions: `conversation:read` + `audit:read`.
- Response entries use a typed `source` discriminator:
  - `TMS` — authoritative provider event.
  - `CUSTOMER_COMMUNICATION` — inbound/outbound channel event.
  - `ACTION` — RelayX action lifecycle event.
  - `HUMAN_INTERVENTION` — operator claim/release/intervention.
  - `RELAYX_AUDIT` — other security/workflow audit event.
- Each item carries `id`, `source`, `event_type`, `occurred_at`, safe `summary`, optional `actor` and optional redacted `attributes`. Provider data remains sanitized; do not mix RelayX observation time with provider occurrence time without exposing both.
- Stable ordering is ascending `occurred_at`, then a fixed source rank (`TMS=0`, `CUSTOMER_COMMUNICATION=1`, `ACTION=2`, `HUMAN_INTERVENTION=3`, `RELAYX_AUDIT=4`), then the source entity UUID, then the event UUID. The same tuple must be used in cursor encoding and SQL ordering. This makes equal-timestamp entries stable across refreshes; it does not imply global event ordering by the TMS.

Proposed response:

```json
{
  "items": [
    {
      "id": "uuid",
      "source": "ACTION",
      "event_type": "ACTION_OUTCOME_UNKNOWN",
      "occurred_at": "2026-12-24T10:12:00Z",
      "summary": "The provider outcome could not be confirmed; human review is required.",
      "actor": {"type": "SYSTEM", "ref": null},
      "attributes": {"action_type": "REATTEMPT", "action_status": "UNKNOWN_OUTCOME"}
    }
  ],
  "page": {"next_cursor": null, "limit": 50, "has_more": false},
  "request_id": "..."
}
```

The sample event is synthetic. The service may join the provider timeline with Message, Action, HumanIntervention and AuditEvent records, but must preserve each source discriminator and must not synthesize provider facts from RelayX audit events.

### 5.5 Operator message send

`POST /api/v1/ops/conversations/{conversation_id}/messages`

- Permission: `message:send`.
- Requires `Idempotency-Key` in the future implementation.
- **BLOCKED:** strict client-key replay/conflict storage, provider delivery-state tracking and effective-consent suppression are not implemented. Do not expose this endpoint until SENTINEL/owner accepts those persistence/worker contracts.
- Proposed preconditions: conversation is `HUMAN_ACTIVE`; the verified operator is the current human owner; communication consent is effective; message channel is configured. The operator ID is taken from the verified principal, never the request body.
- Body: `{"text":"..."}`. The current implementation contract must not include `expected_updated_at`; the `updated_at` timestamp is not a version token.
- Response `202` would mean durably accepted for channel processing, not delivered. **This endpoint is blocked until strict idempotency, consent suppression and provider delivery-state behavior are implemented.** Provider acceptance/delivery must never be inferred from Outbox `PUBLISHED`.
- If another operator owns the case, return `409 CONVERSATION_OWNED_BY_OTHER`. If consent is opted out or revoked before enqueue, return `409 OUTBOUND_SUPPRESSED`; do not create an outbound message job.

Proposed `202` response:

```json
{
  "message": {"id": "uuid", "direction": "OUTBOUND", "processing_state": "ACCEPTED_FOR_PROCESSING", "created_at": "2026-12-24T10:15:00Z"},
  "conversation": {"id": "uuid", "status": "HUMAN_ACTIVE"},
  "request_id": "..."
}
```

### 5.6 Human takeover

`POST /api/v1/ops/conversations/{conversation_id}/takeover`

- Permission: `conversation:takeover`.
- Requires `Idempotency-Key`.
- Body: `{"reason":"CUSTOMER_REQUEST"}`. No client version token is currently supported.
- Proposed allowed reason codes: `CUSTOMER_REQUEST`, `NO_REPLY`, `LOW_CONFIDENCE`, `REPEATED_TMS_FAILURE`, `COMPLAINT_OR_ABUSE`, `COMPLEX_CASE`, `OTHER`.
- Preconditions: non-terminal conversation; current status is eligible for `HUMAN_QUEUE` → `HUMAN_ACTIVE` (or already in `HUMAN_QUEUE`); no different operator currently owns the case.
- Required transaction: lock the tenant-scoped Conversation row first, then active `HumanIntervention` rows ordered by `created_at, id`; validate status and owner while locked; write the Conversation, intervention and AuditEvent in one caller-owned transaction. Do not use `updated_at` as a version token. SENTINEL's lock-order decision is recorded in [FORGE #27 comment #8041652232](https://github.com/Praneeth0910/RelayX/issues/27#issuecomment-8041652232).
- **Accepted FORGE service (PR #49 merged):** `backend/app/services/conversations/human_ownership.py` implements this row-lock service, requires the verified operator permission and matching transaction-local RLS tenant, writes intervention/audit records atomically, and rejects a takeover while an Action is already `DISPATCHING`. The action dispatcher uses Conversation-before-Action locking and defers/blocks Action creation or claim while the conversation is `HUMAN_QUEUE` or `HUMAN_ACTIVE`. Exact tested source head: `171d4cbb5854b46306c7cf2a09dcb45a221cf4a9`; Phase 0/1/2 passed (Phase 1: 387 tests; Phase 2: 331 tests).
- **Implemented / accepted on main via FORGE PR #65:** `POST /api/v1/ops/conversations/{conversation_id}/takeover` uses the verified operator principal/permission, tenant RLS session, the PR #49 row-lock service and the merged PR #61 P0 idempotency store. Reservation, domain mutation and completion remain in the caller-owned transaction. P0 uniqueness remains operation-scoped; same-key cross-operation use is independently valid, while same-scope changed-payload reuse returns `409 IDEMPOTENCY_KEY_REUSED`. Exact PR-head Phase 0/1/2 and stable-gate evidence is recorded in [PR #65](https://github.com/Praneeth0910/RelayX/pull/65).
- Response `200` returns the authoritative conversation status, owner reference and informational `updated_at`. A same-key replay returns that result.
- Another active owner, stale state, or terminal conversation returns `409` with a safe conflict code. The client must refresh after a conflict; no stale-version token is implied.

Proposed `200` response:

```json
{
  "conversation": {"id": "uuid", "status": "HUMAN_ACTIVE", "human_owner": {"operator_ref": "opaque-operator-ref"}, "updated_at": "2026-12-24T10:20:00Z"},
  "intervention": {"id": "uuid", "status": "ACTIVE", "reason_code": "CUSTOMER_REQUEST"},
  "request_id": "..."
}
```
- Human ownership pauses automated messages/reminders and new bot-originated actions at backend authorization/state transitions, not only in the UI.

### 5.7 Explicit release to automation

`POST /api/v1/ops/conversations/{conversation_id}/release`

- Permission: `conversation:release`.
- Requires `Idempotency-Key`.
- Body: `{"reason":"OPERATOR_RELEASED"}`. No client version token is currently supported.
- Preconditions: conversation is `HUMAN_ACTIVE` and owned by the current operator; no unresolved or conflicting in-flight Action requires human review; the conversation is not terminal/opted out.
- Required transaction: lock Conversation first, then the active HumanIntervention row(s) in stable `created_at, id` order; require `HUMAN_ACTIVE`, the authenticated operator as current owner and exactly one matching active intervention; reject if an Action is `DISPATCHING`, `UNKNOWN_OUTCOME`, `RECONCILING` or `HUMAN_REVIEW`; update the conversation to `ACTIVE`, close the intervention and append AuditEvent in the same transaction.
- **Accepted FORGE service (PR #49 merged):** the row-lock release service does not use `updated_at` as CAS/version evidence and never commits independently. It is transaction-local and requires the caller-owned transaction.
- **Implemented / accepted on main via FORGE PR #65:** `POST /api/v1/ops/conversations/{conversation_id}/release` uses the same verified-principal, tenant-RLS, caller-owned transaction and P0 operation-scoped idempotency boundary as takeover, plus the PR #49 release transition. The persisted `HumanIntervention` record provides the authoritative release timestamp during exact replay. No expiry/navigation-based implicit release is implemented.
- If an Action is `UNKNOWN_OUTCOME`, `RECONCILING` or `HUMAN_REVIEW`, do not resume automation; return `409 ACTION_REQUIRES_HUMAN_REVIEW`.
- Response `200` returns the authoritative new status and informational `updated_at`. A release is never inferred from session expiry or a UI navigation event.

Proposed `200` response:

```json
{
  "conversation": {"id": "uuid", "status": "ACTIVE", "human_owner": null, "updated_at": "2026-12-24T10:25:00Z"},
  "intervention": {"id": "uuid", "status": "RELEASED", "released_at": "2026-12-24T10:25:00Z"},
  "request_id": "..."
}
```

### 5.8 Brand configuration

- `GET /api/v1/ops/brands` and `GET /api/v1/ops/brands/{brand_id}` — permission `brand:read`.
- **Read-only FORGE implementation candidate:** branch `agent/forge-27-operator-brand-read`, tested head `ea209bd8151589ae3fbfb5af48952beaff794880`. These routes are not on `main` until the separate review PR is merged.
- Both GET routes require a verified immutable `OperatorPrincipal`; tenant scope is derived exclusively from its `tenant_id`, enforced by the explicit SQL predicate and the accepted transaction-local RLS session. Cross-tenant or absent `brand_id` returns the same `404 Brand not found` response.
- Response projection is allowlisted: `id`, `name`, `tone`, `supported_languages`, `allowed_actions`, `updated_at`, plus the request ID. The database `config` JSON is intentionally excluded; no secret, arbitrary JSON, or mutation is exposed.
- List ordering is deterministic by `name ASC, id ASC`; pagination is not currently part of the approved brand-read contract. Keep brand-list cardinality operationally bounded before expanding this endpoint to tenants with large catalogs.
- `PATCH /api/v1/ops/brands/{brand_id}` — **BLOCKED / NOT IMPLEMENTABLE YET**. The current Brand model has `updated_at` but no accepted version/CAS contract. Do not expose this mutation until the owner approves a version token or another safe lost-update prevention mechanism.
- Initial editable allowlist proposed only for persisted/enforced fields: `tone`, `supported_languages` and `allowed_actions`. Supported languages are currently `en`, `hi`, `hinglish`, `ta`; action values are canonical Action types.
- Do not expose arbitrary `config` JSON or promise reminder/escalation controls until each field has typed persistence, deterministic enforcement and owner-approved semantics.
- All changes append an audit event. Cross-tenant brand IDs do not disclose existence. The GET-only implementation creates no audit record because it does not mutate state.

Proposed `PATCH` body:

```json
{
  "tone": "clear, calm and concise",
  "supported_languages": ["en", "hi", "hinglish", "ta"],
  "allowed_actions": ["REATTEMPT", "ADDRESS_CORRECTION", "PREPAID"]
}
```

Proposed `200` response:

```json
{
  "brand": {
    "id": "uuid",
    "name": "Brand A",
    "tone": "clear, calm and concise",
    "supported_languages": ["en", "hi", "hinglish", "ta"],
    "allowed_actions": ["REATTEMPT", "ADDRESS_CORRECTION", "PREPAID"],
    "updated_at": "2026-12-24T10:05:00Z"
  },
  "request_id": "..."
}
```

If a future owner-approved version/CAS mechanism is added, stale updates must return `409 BRAND_VERSION_CONFLICT`; until then, this PATCH is not exposed. A field outside the editable allowlist returns `422 FIELD_NOT_EDITABLE` once writes are enabled.

## 6. Common status and error mapping

| HTTP | Error code | Meaning / client behaviour |
|---|---|---|
| 400 | `INVALID_REQUEST` | Malformed JSON or invalid shape; do not retry unchanged. |
| 401 | `UNAUTHENTICATED` | Missing, expired, invalid or wrong-principal credential. Do not disclose which validation failed. |
| 403 | `PERMISSION_DENIED` | Valid operator but missing permission. |
| 404 | `NOT_FOUND` | Resource is absent or deliberately hidden for anti-enumeration. |
| 409 | `CONVERSATION_CONFLICT` | Stale version, competing owner, terminal state, action conflict or idempotency-key mismatch. Use a specific safe `error.code`. |
| 422 | `POLICY_VALIDATION_FAILED` | Structurally valid but semantically disallowed input; safe field codes may be returned. |
| 429 | `RATE_LIMITED` | Honour `Retry-After`; do not retry before it. |
| 503 | `DEPENDENCY_UNAVAILABLE` | Required DB, authorization or messaging dependency unavailable; retry only under endpoint-specific rules and idempotency. |
| 500 | `INTERNAL_ERROR` | Generic request ID only; do not echo exception/provider content. |

Customer auth failures for a grant that does not bind to the requested resource must not reveal whether another tenant's conversation exists. Do not let customer error bodies distinguish cross-tenant IDs.

## 7. Application persistence and service contract requested from SENTINEL

This section is a FORGE application requirement, not a schema-change request. SENTINEL owns models/migrations/RLS. FORGE owns route/service semantics.

### 7.1 Existing mainline entities to reuse

The accepted main after PR #37 already contains tenant-scoped models for:
- `Conversation` and the ADR-004 active-conversation partial unique index.
- `Message` and `ConversationOutcome`.
- `Action`, `ActionAttempt`, attempt events, dispatch permits and `OutboxEvent`.
- `ShipmentTimelineEvent`, `ConsentRecord`, `HumanIntervention` and `AuditEvent`.

FORGE will not create parallel entities or edit SENTINEL-owned files. The existing model inventory is not proof that API/application repositories or delivery workers are implemented.

### 7.2 Required application-facing transactional operations

Please provide or agree stable, tenant-scoped interfaces for:

1. **Conversation read:** find one conversation and its shipment/NDR context under already-verified principal/grant and RLS transaction. Customer grant resolution must bind to one conversation; no caller-selected tenant.
2. **Message accept:** write an inbound/operator message and its outbound-processing intent atomically in one tenant transaction; record a dedupe identity that supports same-key replay and rejects key reuse with changed payload. Return a stable message ID and `ACCEPTED_FOR_PROCESSING` only after commit.
3. **Consent guard:** read effective customer- and shipment-scoped consent on the same server-side transaction immediately before creating any outbound communication intent. A STOP/opt-out must suppress pending communications atomically. Operational Action authorization remains separate.
4. **Human claim/release:** use a row lock or compare-and-set on Conversation; persist owner/status + `HumanIntervention` + `AuditEvent` in one transaction. Return an explicit conflict when another operator owns the case or the expected version is stale.
5. **Action-intent creation:** create action only after explicit confirmation, deterministic policy validation and immutable authorization evidence. Call the accepted `enqueue_action_intent(session, action)` service within the same tenant-scoped transaction; never call TMS writer directly. The accepted dispatcher requires protected canonical payload, payload hash/key reference, policy version, actor and redacted authorization evidence.
6. **Timeline read:** assemble TMS provider events separately from RelayX audit, message, action and human-intervention facts, with deterministic ordering and clear source authority.
7. **Brand config:** tenant-scoped read/update with an explicit field allowlist and audit event; do not expose arbitrary JSON config.

### 7.3 Transaction and tenant guarantees

- Each service must receive a session whose transaction has already set `relayx.tenant_id` from the verified principal/grant through the approved dependency. Never set tenant context from a request field/header.
- Related writes commit atomically: Message + processing Outbox; Conversation + HumanIntervention + AuditEvent; Action + Action dispatch Outbox.
- Do not hold a database transaction open while calling LLM, messaging providers or TMS. Persist intent, commit, perform external I/O through the proper worker/adapter, then persist sanitized result in a new transaction.
- RLS and tenant composite foreign keys remain the authority; app-level tenant filters are additional defence, not a replacement.
- No cross-tenant list, identifier enumeration, unmasked AWB lookup or raw PII in generic logs/traces.
- Consent and human takeover gates are checked server-side immediately before outbound message execution. UI disablement is not a security control.
- Preserve append-only attempt, consent and audit evidence. Never rewrite an old Action to represent a new logical request.

### 7.4 Open persistence questions for SENTINEL

Please answer in #30 before implementation:
- Does the accepted model/outbox shape support an idempotent Message create + processing intent and retrieval of the original Message on replay, or is a schema addition required? Identify the stable unique/dedupe key and changed-payload conflict path.
- What is the authoritative delivery-state projection for Message? The current Message model's core fields do not by themselves establish provider accepted/delivered states. What should the API expose before a channel provider is integrated?
- What is the effective-consent query contract for CUSTOMER and SHIPMENT scopes, including channel and latest-effective ordering?
- Can `HumanIntervention` plus `Conversation.human_owner_id` safely enforce one current operator owner under concurrent claims? What compare-and-set/lock and stale-version token should services use?
- Which persisted timestamp/event is canonical for first-contact, contacted, resolved, rescued and time-to-resolution metrics?
- Does the accepted timeline projection include message/action/human/audit events, or must the application service join the separate tables?
- What customer-grant persistence/lookup abstraction is planned? It must not introduce an unscoped global customer token table or trust a conversation ID submitted by the browser.
- Confirm how the operator principal from the proposed SENTINEL verifier is injected into FORGE route dependencies, including the closed permission enum and tenant-safe DB session boundary.

## 8. PIXEL handoff checklist

PIXEL may build typed client/view models from these proposed schemas, but must keep all routes in explicit "not connected" state until the API and auth contracts are accepted and implemented.

Before API integration, FORGE and PIXEL should jointly confirm:
- Customer grant delivery/session transport and route bootstrap flow.
- Exact message submission accepted/queued semantics and the refresh strategy while there is no SSE contract.
- Queue filter values, stable pagination and masked display fields.
- Detail/timeline fields and how Action status differs from Conversation status.
- Whether dashboard metrics are available or should remain unavailable/empty.
- Takeover/release conflict responses and which permission controls each action.
- Brand fields that are persisted and enforced, not merely configurable in a form.

## 9. Evidence and disposition

| Claim | Status |
|---|---|
| Route families, request/response shapes and common API semantics | **OWNER-APPROVED CONTRACT BASELINE** (approval in FORGE #27 comment #8040975618); runtime implementation is per-route and summarized below, not implied by this contract alone |
| Customer conversation grant, issuer, lifetime and revocation | **BLOCKED / SEPARATE OWNER DECISION REQUIRED**; no customer grant model exists |
| Customer browser transport/session/BFF | **BLOCKED / NOT SELECTED** |
| Operator principal and permission vocabulary | **ACCEPTED ON MAIN via PR #40**; read-only brand GET routes are accepted via PR #48 and row-locked human-ownership service primitives via PR #49; other route integration remains gated as shown below |
| Message + processing Outbox atomic insert | **SUPPORTED BY CURRENT SCHEMA**; strict client idempotency, canonical request hash and changed-payload conflict behavior are **NOT IMPLEMENTED** |
| Provider message accepted/delivered/failed/suppressed states | **NOT IMPLEMENTED**; Outbox `PUBLISHED` is not provider acceptance |
| Effective consent resolver and pending-message suppression worker | **NOT IMPLEMENTED**; do not infer opt-in when no record exists |
| Human takeover/release service | **ACCEPTED ON MAIN via PR #49**; tenant-scoped Conversation-first locking, caller-owned transaction atomicity, AuditEvent/HumanIntervention writes and Action/dispatcher guards are implemented. No optimistic version/CAS token exists; `updated_at` remains informational. |
| Timeline and metric projection | **NOT IMPLEMENTED**; source tie order is proposed in §5.4; metric values remain unavailable until authoritative provider receipts, resolution events and owner-approved cohort/rescue definitions exist |
| Conversation/brand optimistic concurrency token | **NOT IMPLEMENTED**; `updated_at` is informational only; no accepted version/CAS field exists |
| Operator message submission | **BLOCKED** on message idempotency, provider delivery evidence and effective-consent/suppression semantics. |
| Operator takeover/release HTTP handlers | **IMPLEMENTED / ACCEPTED ON MAIN via PR #65**; both POST routes use the PR #49 row-locked service and PR #61 P0 operation-scoped idempotency/replay. |
| Operator conversation detail GET | **IMPLEMENTED / ACCEPTED ON MAIN via PR #68**; requires `conversation:read`, explicit tenant predicates + RLS, bounded redacted keyset pagination and an allowlisted read-only projection. |
| Conversation graph tenant read isolation | **TESTED / ACCEPTED ON MAIN via SENTINEL PR #69**; PostgreSQL independent-session, no-context and transaction-local context reset tests across eight tenant-owned tables. No production policy/schema change. |
| Phase 3B durable action dispatcher | **IMPLEMENTED / MERGED** at PR #37; exact-head Phase 0/1/2 CI passed |
| Customer API implementation | **NOT IMPLEMENTED** on main; customer grant/BFF/session lifecycle remains an owner decision. |
| Operations API implementation | Read-only operator brand GET routes are **IMPLEMENTED / MERGED** via PR #48; takeover/release POST routes via PR #65; read-only conversation detail GET via PR #68. Customer routes and other operator API families remain separately gated. |
| FORGE Phase 4 pure conversation core | **ACCEPTED / MERGED via PR #44**; exact tested head `85d5bb07a3613d37302a5bddd2fa86d83c7b0314`; Phase 0/1/2 passed (Phase 1: 358 tests; Phase 2: 315 tests) |
| Live TMS writes/customer messaging from this proposal | **NOT PERFORMED / NOT AUTHORIZED** |

Message/delivery/consent persistence statuses above reflect SENTINEL's repository-backed assessment in [#30 comment #8041273773](https://github.com/Praneeth0910/RelayX/issues/30#issuecomment-8041273773). The separate operator-request idempotency store for takeover/release handlers is owner-authorized in [#30 comment #8043273555](https://github.com/Praneeth0910/RelayX/issues/30#issuecomment-8043273555) and tracked by the direct implementation request [#8043334614](https://github.com/Praneeth0910/RelayX/issues/30#issuecomment-8043334614). FORGE will not invent the missing message idempotency, delivery, consent, CAS or customer-grant behavior.

## 10. Review and handoff status

1. **Owner/orchestrator:** route families and common semantics are approved as the v1 baseline. Further owner decisions are still required for the customer grant/session lifecycle and any schema changes for message idempotency/delivery events. Runtime endpoints must not be labelled implemented until code and exact-head tests exist.
2. **SENTINEL #30:** P0 operator idempotency is accepted via PR #61 and consumed by the merged FORGE takeover/release routes in PR #65. No P0 schema/core change is needed for these routes. The operator verifier/principal and permission vocabulary are accepted via PR #40; human-ownership lock ordering/service primitives via PR #49. Consent, message idempotency/delivery and provider receipts remain unimplemented and require their own accepted contracts.
3. **PIXEL #28:** M1 remains a disconnected foundation. M2 is owner-authorized as a synthetic-only responsive conversation workspace; keep the entire view prominently labelled DEMO / SYNTHETIC DATA, with no API, auth/session, live records, or takeover/release controls. M2 is not Phase 6/live-console acceptance.

The approved API shape is the baseline for Phase 4 implementation; conditional security and persistence behavior remains explicitly blocked.
