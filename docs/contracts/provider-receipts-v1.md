# RelayX Provider Receipts & Delivery-State Contract (v1)

- **Status:** PROPOSED — offline-only contract specification; no live provider credentials, webhook registrations, or production callback endpoints are authorized by this document.
- **Version:** `v1` (2026-12-25)
- **Author:** RECEIPTS (Provider Receipt & Delivery-State Engineer)
- **Independent Reviewers:** FORGE (application/API), SENTINEL (database/platform/security)
- **Coordination:** [Agent Tower #32](https://github.com/Praneeth0910/RelayX/issues/32), [FORGE #27](https://github.com/Praneeth0910/RelayX/issues/27), [SENTINEL #30](https://github.com/Praneeth0910/RelayX/issues/30)
- **Related Contracts:** [backend-api-v1-proposal.md](backend-api-v1-proposal.md), [ADR-002](../execution/adr-002-idempotent-outbox-and-action-dispatcher.md), [ADR-004](../execution/adr-004-canonical-conversation-states.md)

---

## 1. Purpose & Scope

This contract defines how RelayX receives, authenticates, normalizes, correlates, orders, and reconciles external messaging provider delivery events (receipts/callbacks) across channels (e.g., WhatsApp, SMS, Email).

It strictly separates four distinct lifecycle concepts that must never be conflated:
1. **Message created:** A `Message` row exists in RelayX (`MESSAGE_CREATED`).
2. **Outbound submission attempted:** An `OutboxEvent` was leased/attempted toward a provider (`SUBMISSION_ATTEMPTED`).
3. **Provider accepted:** The provider synchronously or asynchronously acknowledged receipt of the send request (`PROVIDER_ACCEPTED`).
4. **Customer delivered:** Authoritative provider evidence confirms delivery to the customer's device/endpoint (`DELIVERED`).

---

## 2. Current Repository State vs. Missing Capabilities

Based on inspection of `backend/app/db/models.py` and `docs/contracts/backend-api-v1-proposal.md`:

| Capability | Current Repository State | Missing / Required for `provider-receipts-v1` |
|---|---|---|
| `Message` identity & provider ID | `messages` table has `id`, `tenant_id`, `channel`, `provider_message_id` (`String(200)`), and unique partial index `uq_messages_provider_dedupe` on `(tenant_id, channel, provider_message_id)`. | No `delivery_status`, `delivery_status_updated_at`, `delivery_evidence_source`, or `failure_code` columns. |
| Outbound publish intent | `outbox_events` table tracks `PENDING`, `LEASED`, `PUBLISHED`, `DEAD_LETTER`, `CANCELLED` for `action_id` or `message_id`. | `OutboxEvent.status = 'PUBLISHED'` only means RelayX's outbox worker finished its publish step; it does **not** prove provider acceptance or customer delivery. |
| Receipt / callback ingestion | None. | No authenticated provider callback endpoint, signature/replay verifier, `message_delivery_events` audit/dedupe table, or reconciliation worker. |

---

## 3. Provider Receipt Lifecycle Diagram

```mermaid
stateDiagram-v2
    [*] --> MESSAGE_CREATED: Message row persisted
    MESSAGE_CREATED --> SUBMISSION_ATTEMPTED: Outbox dispatch attempted
    SUBMISSION_ATTEMPTED --> PROVIDER_ACCEPTED: Sync 2xx / async accepted
    SUBMISSION_ATTEMPTED --> FAILED: Hard rejection (4xx/invalid)
    SUBMISSION_ATTEMPTED --> UNKNOWN: Timeout / 5xx / ambiguous
    PROVIDER_ACCEPTED --> SENT: Provider explicitly reports sent
    PROVIDER_ACCEPTED --> DELIVERED: Authoritative delivery receipt
    PROVIDER_ACCEPTED --> FAILED: Async bounce / undelivered
    SENT --> DELIVERED: Authoritative delivery receipt
    SENT --> FAILED: Async bounce / undelivered
    UNKNOWN --> RECONCILIATION_REQUIRED: Needs safe provider/status check
    RECONCILIATION_REQUIRED --> PROVIDER_ACCEPTED: Reconciled accepted
    RECONCILIATION_REQUIRED --> DELIVERED: Reconciled delivered
    RECONCILIATION_REQUIRED --> FAILED: Reconciled failed
    DELIVERED --> [*]
    FAILED --> [*]
```

---

## 4. Normalized Delivery Model

All provider-specific statuses MUST be normalized into the following closed enum. Provider capabilities must never be invented (e.g., if a channel/provider does not support `SENT` separately from `PROVIDER_ACCEPTED`, do not fabricate `SENT`).

> **MESSAGING Contract Alignment (`docs/contracts/message-delivery-consent-v1.md`):**
> - `UNKNOWN` in this contract maps 1:1 to `UNKNOWN_OUTCOME` in `MESSAGING`.
> - `FAILED` in this contract maps 1:1 to `FAILED_TERMINAL` in `MESSAGING`.
> - `PROVIDER_ACCEPTED`, `DELIVERED`, and `RECONCILIATION_REQUIRED` share identical semantics across both contracts.
> - `DELIVERED` and `FAILED` (`FAILED_TERMINAL`) are terminal; conflicting terminal events preserve the existing terminal state and route to `RECONCILIATION_REQUIRED` + audit log.

| Normalized Status | Precedence Rank | Terminal? | Meaning & Authoritative Evidence |
|---|---|---|---|
| `MESSAGE_CREATED` | 10 | No | `Message` row created in RelayX DB; no provider interaction yet. |
| `SUBMISSION_ATTEMPTED` | 20 | No | Outbox worker attempted to submit to provider; outcome not yet confirmed. |
| `UNKNOWN` | 25 | No | Submission or callback yielded ambiguous/unrecognized outcome (e.g., HTTP timeout, 5xx, unknown event type). |
| `RECONCILIATION_REQUIRED` | 30 | No | Ambiguous or conflicting state flagged for bounded, read-only reconciliation. |
| `PROVIDER_ACCEPTED` | 40 | No | Provider returned synchronous acceptance (with `provider_message_id`) or async `accepted`/`queued` receipt. |
| `SENT` | 50 | No | Provider explicitly reported carrier/network handoff (`sent`), distinct from `PROVIDER_ACCEPTED`. |
| `FAILED` | 90 | Yes | Authoritative permanent failure (`failed`, `undelivered`, `bounced`, `rejected`). |
| `DELIVERED` | 100 | Yes | Authoritative delivery confirmation (`delivered`, `read` where delivery is implied). |

### 4.1 Normalization Mapping (Provider-Neutral Examples)

| Provider / Channel Example | Raw Provider Event / Status | Normalized Status | Notes |
|---|---|---|---|
| WhatsApp-style | `accepted` / `queued` | `PROVIDER_ACCEPTED` | Provider accepted API request. |
| WhatsApp-style | `sent` | `SENT` | Dispatched to WhatsApp network. |
| WhatsApp-style | `delivered` | `DELIVERED` | Delivered to recipient device. |
| WhatsApp-style | `read` | `DELIVERED` | Implies delivery; do not downgrade `DELIVERED`. |
| WhatsApp-style | `failed` | `FAILED` | Requires sanitized `failure_code` / `failure_reason`. |
| SMS-style | `queued` / `accepted` | `PROVIDER_ACCEPTED` | Aggregator accepted message. |
| SMS-style | `sent` / `submitted` | `SENT` | Handed off to carrier. |
| SMS-style | `delivered` | `DELIVERED` | Carrier DLR confirms delivery. |
| SMS-style | `undelivered` / `failed` | `FAILED` | Carrier DLR confirms failure. |
| Any provider | Unrecognized / unmapped status | `RECONCILIATION_REQUIRED` | Never silently drop or map to `DELIVERED`. |

---

## 5. A. Provider Callback Security

External provider callbacks MUST be treated as **untrusted inputs** and **fail closed**:

1. **Callback Authentication & Signature Validation (`PROPOSED` / `UNVERIFIED`):**
   - **PROPOSED / UNVERIFIED** generic mechanism (pending provider-specific webhook verification): every callback carries a cryptographic signature (e.g., `X-RelayX-Provider-Signature` using HMAC-SHA256 or Ed25519 over `<timestamp>.<raw_body>`).
   - Signatures must be verified using constant-time comparison (`hmac.compare_digest`).
   - Requests missing a signature or failing verification MUST be rejected with `401 Unauthorized` (or `403 Forbidden`) before parsing business fields.
2. **Timestamp Validation & Replay Protection (`PROPOSED` / `UNVERIFIED`):**
   - **PROPOSED / UNVERIFIED** generic window (pending provider-specific webhook verification): callbacks include a signed timestamp (e.g., `X-RelayX-Provider-Timestamp`, RFC 3339 or Unix epoch seconds).
   - Reject timestamps older than **300 seconds** (5 minutes) or more than **60 seconds** in the future (`401`/`400`).
   - Enforce replay protection by recording `(provider, provider_account_id, provider_event_id)` (or signature/nonce hash) in a bounded deduplication store.
3. **Secret Rotation:**
   - Support key-ID (`kid`) header or dual-active-secret verification window (current + previous secret) so secrets can be rotated without dropping in-flight callbacks.
4. **Request Validation & Payload Size Constraints:**
   - Enforce `Content-Type: application/json` (UTF-8) and a strict maximum body size (e.g., **64 KiB**; return `413 Payload Too Large` if exceeded).
   - Reject malformed JSON (`400 Bad Request`).
5. **Safe Error Handling:**
   - Never return raw provider payloads, internal stack traces, secret material, tenant existence, or unmasked PII in HTTP error responses or logs.

### Callback Security Checklist

- [ ] Constant-time signature verification over raw request bytes + timestamp.
- [ ] Timestamp skew bounded (`[-300s, +60s]`).
- [ ] Dual-key / `kid` secret rotation supported.
- [ ] Strict payload size cap (`<= 64 KiB`) and `Content-Type` check.
- [ ] Replay / duplicate `provider_event_id` deduplicated idempotently.
- [ ] Generic, sanitized error responses (`400`/`401`/`413`/`503`) with `X-Request-ID`.

---

## 6. B. Receipt Identity & Correlation

1. **Provider Event Identity (`provider_event_id`):**
   - Unique identifier for the callback event from the provider. Used for idempotent deduplication.
2. **Provider Message Identity (`provider_message_id`):**
   - Unique identifier assigned by the provider to the outbound message.
3. **RelayX Message & Tenant Correlation:**
   - Never trust a `tenant_id` claimed inside an unverified callback body.
   - Resolve `tenant_id` from the authenticated callback credential/webhook route, then correlate `(tenant_id, channel, provider_message_id)` against `messages.uq_messages_provider_dedupe`.
4. **Missing Correlation Behavior:**
   - If signature is valid but `(tenant_id, channel, provider_message_id)` matches no `Message` row, **do not create a synthetic message** and **do not return 500**.
   - Record the event in an uncorrelated quarantine/audit log (`UNCORRELATED_RECEIPT`) and return `202 Accepted` (or `200 OK`) so the provider does not infinitely retry, while flagging for investigation.
5. **Invalid or Forged Callbacks:**
   - Reject immediately (`401`/`403`), emit a security audit metric/log (without raw secrets/PII), and do not touch any `Message` state.

---

## 7. C. Event Ordering & Duplicate/Out-of-Order Matrix

Delivery state transitions MUST be **monotonically non-regressive** based on precedence rank, except when `RECONCILIATION_REQUIRED` is resolved by authoritative evidence:

- **`DELIVERED` and `FAILED` are terminal states.** Never overwrite a terminal state (`DELIVERED` or `FAILED`) with an earlier/weaker state (`PROVIDER_ACCEPTED`, `SENT`, `SUBMISSION_ATTEMPTED`, `MESSAGE_CREATED`); record such late/out-of-order events in the audit log as `IGNORED_OUT_OF_ORDER`.
- **Duplicate callbacks** (same `provider_event_id`): return `200 OK` idempotently without re-applying state changes.
- **Conflicting terminal events** (e.g., `FAILED` arriving after `DELIVERED`, or `DELIVERED` arriving after `FAILED`): preserve the existing terminal state on `Message`, route the conflicting event to `RECONCILIATION_REQUIRED` + audit log, and alert operators/reconciliation.
- **Temporarily unavailable services** (DB/store down): return `503 Service Unavailable` so the provider retries safely.

| Scenario | Current State | Incoming Event | Expected Normalized Result | Audit / Side Effect |
|---|---|---|---|---|
| Normal acceptance | `SUBMISSION_ATTEMPTED` | `accepted` (`PROVIDER_ACCEPTED`) | `PROVIDER_ACCEPTED` | Record event, update status |
| Normal delivery | `PROVIDER_ACCEPTED` | `delivered` (`DELIVERED`) | `DELIVERED` | Record event, update status (terminal) |
| Duplicate callback | `DELIVERED` | `delivered` (same `provider_event_id`) | `DELIVERED` (unchanged) | Idempotent `200 OK`, no state mutation |
| Out-of-order (weaker after stronger) | `DELIVERED` | `accepted` (new `provider_event_id`) | `DELIVERED` (unchanged) | Record audit event as `IGNORED_OUT_OF_ORDER` |
| Late delivery receipt | `UNKNOWN` | `delivered` (`DELIVERED`) | `DELIVERED` | Record event, clear ambiguity |
| Conflicting terminal | `DELIVERED` | `failed` (`FAILED`) | `DELIVERED` (preserved) + `RECONCILIATION_REQUIRED` flag | Record conflict for reconciliation |
| Unknown event type | `PROVIDER_ACCEPTED` | `weird_status_xyz` | `RECONCILIATION_REQUIRED` | Record raw sanitized event, flag reconciliation |
| Missing correlation | *(none)* | `delivered` (unknown `provider_message_id`) | *(no message mutated)* | Quarantine as `UNCORRELATED_RECEIPT`, return `202` |
| Forged signature | `PROVIDER_ACCEPTED` | `delivered` (bad HMAC) | `PROVIDER_ACCEPTED` (unchanged) | Reject `401`, log security event |
| Stale timestamp replay | `PROVIDER_ACCEPTED` | `delivered` (age > 300s) | `PROVIDER_ACCEPTED` (unchanged) | Reject `401`, log replay attempt |

---

## 8. E. Reconciliation

When a message enters `UNKNOWN` or `RECONCILIATION_REQUIRED`:
1. **Bounded, Read-Only Investigation:** Reconciliation workers may query the provider's read-only message status API using `(tenant_id, channel, provider_message_id)` with exponential backoff and a bounded retry budget. Never re-send the message during reconciliation.
2. **Evidence & Audit:** Every reconciliation attempt must record the timestamp, provider status queried, normalized outcome, and whether the state was resolved (`PROVIDER_ACCEPTED`, `DELIVERED`, `FAILED`) or escalated to human/ops review.
3. **Event Deduplication:** Reconciliation-fetched statuses use the same precedence rules and `provider_event_id` / synthetic reconciliation ID deduplication as webhook callbacks.

---

## 9. Unresolved Owner Decisions

1. **Persistence Schema:** Whether to add `delivery_status` / `delivery_status_updated_at` / `failure_code` directly to `messages` plus a new `message_delivery_events` table (requires a new Alembic migration owned by SENTINEL).
2. **Webhook Secret Custody:** Exact KMS/Vault/env mechanism for per-tenant vs. platform-level provider webhook secrets and `kid` rotation.
3. **Reconciliation Cadence & Escalation:** Maximum reconciliation window (e.g., 24h) before an unresolved `RECONCILIATION_REQUIRED` message is surfaced in operator queues.
