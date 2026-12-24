# RelayX — TMS Integration Specification

**Base URL:** `https://d2fx6o52qv8n2b.cloudfront.net`  
**Authentication:** `Authorization: Bearer <key>`  
**Rate Limit:** 30 requests/minute per key (`429` includes `Retry-After`); transient `5xx` errors observed in sandbox.

> **Module boundary:** Only `backend/app/integrations/tms` is permitted to make HTTP calls to Delhivery TMS. No API route, conversation service, or LLM call may bypass the adapter.

## 1. NDR ingestion and resilience workflow

Webhooks and scheduled polling converge through a **single normalization and deduplication path** before any conversation job is created.

```mermaid
flowchart TD
    A["TMS NDR event occurs"] --> B{"Webhook received?"}
    B -->|"Yes"| C["Authenticate + validate webhook"]
    B -->|"No / dropped"| D["Scheduled polling worker"]
    D --> E["Fetch open NDR pages"]
    E --> M["Pagination + shared rate limiter (<=24 rpm)"]
    M --> N["Retry 429 using Retry-After; transient 5xx with backoff"]
    N --> E
    C --> F["Normalize event to canonical NdrEvent"]
    E --> F
    F --> G{"Already processed? (tenant_id, external_event_id)"}
    G -->|"Yes"| H["Ignore duplicate; increment dedup metric"]
    G -->|"No"| I["Persist event + outbox record (single tx)"]
    I --> J["Enqueue conversation job"]
    J --> K["Load shipment + brand config"]
    K --> L["Start or resume conversation"]
```

## 2. Verified endpoint inventory

| Method | Path | Purpose | Idempotent / Write |
|---|---|---|---|
| `POST` | `/v1/sandbox/tenants` | Create sandbox tenant with `{"name"}` | Provisioning |
| `GET` | `/v1/ndr?status=open&page=1&per_page=50` | Paginated open NDR feed | Read |
| `GET` | `/v1/ndr?status=closed&page=1&per_page=50` | Paginated closed NDR feed | Read |
| `GET` | `/v1/ndr?awb={awb}` | NDR lookup for one AWB | Read |
| `GET` | `/v1/shipments/{awb}` | Shipment state and timeline | Read |
| `GET` | `/v1/pincodes/{pincode}` | Pincode validity & serviceability | Read |
| `POST` | `/v1/shipments/{awb}/reattempt` | Schedule delivery reattempt | Write (`Idempotency-Key`) |
| `POST` | `/v1/shipments/{awb}/address` | Update delivery address | Write (`Idempotency-Key`) |
| `POST` | `/v1/shipments/{awb}/payment-mode` | Switch COD → prepaid (returns link) | Write (`Idempotency-Key`) |
| `POST` | `/v1/shipments/{awb}/rto` | Confirm return-to-origin (RTO) | Write (`Idempotency-Key`) |
| `POST` | `/v1/shipments/{awb}/opt-out` | Record customer opt-out | Write (`Idempotency-Key`) |
| `POST` | `/v1/webhooks` | Register webhook callback URL | Admin |
| `POST` | `/v1/sandbox/ndr` | Create synthetic NDR for testing | Sandbox |

## 3. Request contracts

All five shipment write endpoints accept the `Idempotency-Key` HTTP header.

| Action | Payload |
|---|---|
| Reattempt | `{"date": "YYYY-MM-DD", "slot": "morning\|afternoon\|evening", "note": "..."}` |
| Address update | `{"line1": "...", "landmark": "...", "city": "...", "pincode": "..."}` |
| Payment mode | `{"mode": "prepaid"}` |
| RTO | `{"reason": "..."}` |
| Opt-out | `{}` |
| Synthetic NDR | `{"reason_code": "...", "language": "...", "customer_name": "..."}` |

## 4. Observed response facts (sandbox)

- **NDR list envelope:** `data`, `next_page`, `page`, `per_page`, `total`. Page 1 and page 2 were retrieved (`next_page` advanced `2 → 3`). Page 2 initially returned HTTP `500` and succeeded on retry.
- **NDR record fields:** `ndr_id`, `awb`, `brand`, `reason_code`, `courier_remark`, `attempt_no`, `attempted_at`, `payment_mode`, `cod_amount`, `customer`, `address`, `items`.
- **Shipment fields:** `awb`, `brand`, `address`, `cod_amount`, `next_attempt`, `opted_out`, `payment_mode`, `status`, `timeline`.
- **Timeline event shape:** `at`, `event`, `detail`.
- **Pincode response:** `pincode`, `valid`, `serviceable`.
- **Reattempt write:** returned `status=REATTEMPT_SCHEDULED` and `next_attempt.date/slot`. Re-submitting the same key/payload returned scheduled status and produced a single `REATTEMPT_SCHEDULED` timeline event.
- **Address write:** returned updated `address` and preserved existing `next_attempt` in the tested case.
- **Payment-mode write:** returned `payment_mode=PREPAID_PENDING` and a `payment_link`. **This is not proof of payment completion.**
- **RTO write:** returned `status=RTO_CONFIRMED`, `next_attempt=null`; subsequent timeline contained `RTO_CONFIRMED`.
- **Opt-out write:** returned `opted_out=true` while shipment `status` remained `NDR`; timeline contained `CUSTOMER_OPTED_OUT`.

## 5. Action lifecycle: retries, unknown outcomes & reconciliation

A timeout or connection reset on a write request does **not** mean the write failed—the TMS may have committed it before the response was lost. Every write follows this deterministic state machine:

```mermaid
stateDiagram-v2
    [*] --> PENDING: action + outbox persisted (single tx)
    PENDING --> DISPATCHING: worker claims outbox job
    DISPATCHING --> ACCEPTED: TMS 2xx accepted
    DISPATCHING --> REJECTED: TMS 4xx validation / business error
    DISPATCHING --> RETRY_SCHEDULED: TMS 429 / transient 5xx
    DISPATCHING --> UNKNOWN_OUTCOME: network timeout / connection reset
    RETRY_SCHEDULED --> DISPATCHING: backoff elapsed (same Idempotency-Key)
    RETRY_SCHEDULED --> HUMAN_REVIEW: retry budget exhausted
    UNKNOWN_OUTCOME --> RECONCILING: reconciliation job queries TMS state
    RECONCILING --> ACCEPTED: TMS state reflects write
    RECONCILING --> RETRY_SCHEDULED: TMS state unchanged; safe to retry
    RECONCILING --> HUMAN_REVIEW: state mismatch or max reconcile attempts
    REJECTED --> HUMAN_REVIEW: requires ops intervention
    ACCEPTED --> [*]
    HUMAN_REVIEW --> [*]
```

### Retry & idempotency rules

| Condition | Behavior |
|---|---|
| `GET` network error / `5xx` | Retry with bounded exponential backoff + full jitter. |
| `429 Too Many Requests` | Wait at least `Retry-After`, coordinated via Redis shared limiter across all processes. |
| Write `5xx` / timeout | Treat outcome as `UNKNOWN_OUTCOME`. Inspect `GET /v1/shipments/{awb}` and `timeline` before retrying. Always reuse the **exact same `Idempotency-Key` and payload**. |
| Write `4xx` (except `429`) | Non-retryable validation/business error → `REJECTED` → `HUMAN_REVIEW`. |
| Conflicting action while pending | Blocked by invariant until the pending/unknown action resolves or is reconciled. |

## 6. Pagination & reattempt policy

- **Pagination:** Follow `page`, `per_page`, and `next_page`. Stop only when `next_page` is `null`. Keep page size configurable (do not hardcode `50`). Persist checkpoint and deduplicate across overlapping polls and webhooks.
- **Reattempt date/slot validation (IST):**
  - Date must be **today through +3 days** in `Asia/Kolkata` (server-side clock, never browser timezone).
  - **Sundays are disallowed.**
  - Slots must be one of `morning`, `afternoon`, `evening`.

## 7. Open questions to verify

- Exact full NDR and shipment response schemas for nullable/optional fields.
- Webhook payload schema, signature/authentication mechanism, retry policy, and event ID.
- Idempotency key scope, TTL/retention, payload-mismatch behavior, and concurrent duplicate semantics.
- Whether `GET /v1/ndr?awb=` returns a list or a single object.
- Pincode endpoint behavior and status codes for malformed/unknown codes.
- Payment-link lifecycle and authoritative payment confirmation mechanism.
- RTO eligibility constraints and allowed `reason` values.
- Whether address update always retains a scheduled reattempt in every case.
- Opt-out scope: shipment, customer/phone, brand, or tenant.
- Whether `GET /v1/shipments/{awb}` exposes sufficient evidence to reconcile every write type.

## Related documents

- [architecture.md](architecture.md) — system context and write-back sequence
- [domain-model.md](domain-model.md) — `ACTION`, `ACTION_ATTEMPT`, and `OUTBOX_EVENT` tables
- [evidence-and-assumptions.md](evidence-and-assumptions.md) — what is verified vs. unproven
