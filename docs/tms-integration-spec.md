# RelayX — TMS Integration Specification
**Base URL:** `https://d2fx6o52qv8n2b.cloudfront.net`  
**Authentication:** `Authorization: Bearer <key>`  
**Limit:** 30 requests/minute per key; 429 includes `Retry-After`; service may return transient 5xx.

## Verified endpoint inventory
| Method | Path | Purpose |
|---|---|---|
| POST | `/v1/sandbox/tenants` | Create tenant with `{"name"}` |
| GET | `/v1/ndr?status=open&page=1&per_page=50` | Paginated NDR feed |
| GET | `/v1/ndr?status=closed&page=1&per_page=50` | Closed NDR feed |
| GET | `/v1/ndr?awb={awb}` | NDR lookup for one AWB |
| GET | `/v1/shipments/{awb}` | Shipment state and timeline |
| POST | `/v1/shipments/{awb}/reattempt` | Schedule reattempt |
| POST | `/v1/shipments/{awb}/address` | Update address |
| POST | `/v1/shipments/{awb}/payment-mode` | Switch to prepaid |
| POST | `/v1/shipments/{awb}/rto` | Confirm RTO |
| POST | `/v1/shipments/{awb}/opt-out` | Opt out |
| GET | `/v1/pincodes/{pincode}` | Serviceability lookup |
| POST | `/v1/webhooks` | Register webhook URL |
| POST | `/v1/sandbox/ndr` | Create synthetic NDR |

## Request contracts
- Reattempt: `{"date":"YYYY-MM-DD","slot":"morning|afternoon|evening","note":"..."}`
- Address: `{"line1":"...","landmark":"...","city":"...","pincode":"..."}`
- Payment mode: `{"mode":"prepaid"}`
- RTO: `{"reason":"..."}`
- Opt-out: `{}`
- Synthetic NDR: `{"reason_code":"...","language":"...","customer_name":"..."}`

All write operations accept `Idempotency-Key`.

## Observed response facts
- NDR list envelope observed: `data`, `next_page`, `page`, `per_page`, `total`. Page 1 and page 2 were retrieved; `next_page` advanced from 2 to 3. A page-2 request initially returned 500 and succeeded on retry.
- NDR record fields observed: `ndr_id`, `awb`, `brand`, `reason_code`, `courier_remark`, `attempt_no`, `attempted_at`, `payment_mode`, `cod_amount`, `customer`, `address`, `items`.
- Shipment fields observed: `awb`, `brand`, `address`, `cod_amount`, `next_attempt`, `opted_out`, `payment_mode`, `status`, `timeline`.
- Timeline event shape observed: `at`, `event`, `detail`.
- Pincode response observed: `pincode`, `valid`, `serviceable`.
- Reattempt response observed status `REATTEMPT_SCHEDULED` and `next_attempt.date/slot`.
- Address write response returned updated `address` and preserved existing `next_attempt`.
- Payment conversion returned `payment_mode=PREPAID_PENDING` and a `payment_link`; this is not proof of payment completion.
- RTO write returned `status=RTO_CONFIRMED`, `next_attempt=null`; subsequent shipment timeline contained `RTO_CONFIRMED`.
- Opt-out returned `opted_out=true` while shipment `status` remained `NDR`; timeline contained `CUSTOMER_OPTED_OUT`.
- Reattempt duplicate submitted with same key/payload returned scheduled status; final timeline showed one `REATTEMPT_SCHEDULED` event. This is evidence of duplicate suppression in that test, not proof of all lost-response cases.

## Pagination
Use `page`, `per_page` and `next_page`; stop only when `next_page` is null. Persist checkpoint and deduplicate across overlapping polls/webhooks. Do not assume page size always remains 50; configure it.

## Retry and idempotency policy
- GET: retry network errors and 5xx with bounded exponential backoff + jitter.
- Writes: persist action and key before request. Retry with the same key and exact same payload. Never generate a new key for an uncertain retry.
- 429: wait at least `Retry-After`, coordinated by a shared limiter.
- 5xx/timeout on write: outcome is unknown, not failed. Reconcile via GET shipment and timeline. If still uncertain, human review.
- 4xx validation: surface actionable error; do not retry automatically.
- Idempotency key scope/TTL/response replay semantics are not documented; verify if possible.

## Reattempt validation
Date must be today through three days ahead in IST; Sunday is disallowed. Slots are `morning`, `afternoon`, `evening`. Validate in application policy before write. Use server-side IST date, not browser timezone.

## Open questions
- Exact full NDR and shipment response schemas for nullable/optional fields.
- Webhook payload, signature/authentication, retry policy and event identifier.
- Idempotency key scope, retention period, payload mismatch behaviour and concurrent duplicate semantics.
- Whether GET `/v1/ndr?awb=` returns a list or object.
- Pincode endpoint behaviour for malformed/unknown codes and exact status codes.
- Payment-link lifecycle and authoritative payment confirmation.
- RTO eligibility constraints and allowed reason values.
- Address update validation and whether a scheduled reattempt is retained in all cases.
- Opt-out scope: shipment, phone/customer, brand or tenant.
- Whether shipment GET exposes enough evidence to reconcile every write type.
