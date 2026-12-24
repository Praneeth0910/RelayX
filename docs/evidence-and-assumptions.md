# RelayX — Evidence and Assumptions Register

This document separates **what is directly verified or observed** from **what remains unproven**, so design and implementation decisions never overstate confidence.

## 1. Evidence confidence tiers

```mermaid
flowchart LR
    T1["Tier 1: Pilot Pack v1.1 (Directly stated brief & transcript)"] --> T2["Tier 2: Data-Derived (2,000 NDRs / 300 labelled convs)"]
    T2 --> T3["Tier 3: Sandbox-Observed (Interactive API checks)"]
    T3 --> T4["Tier 4: Unproven (Requires fault injection / client confirmation)"]
```

## 2. Directly supported by pilot pack v1.1

- 40-person NDR desk in Gurugram calls from a spreadsheet and reaches ~35% of customers.
- ~18% of COD shipments fail on the first attempt.
- Two-way RTO freight cost is **INR 150–200** per shipment.
- Four-week target: pilot-brand RTO **31% → below 24%**, reattempt success **> 70%**, median resolution **< 2 hours**.
- Contact within **30 minutes**; maximum **one reminder**, then desk queue; human takeover required.
- Webhooks can drop events; polling reconciliation is required.
- TMS limit is **30 requests/minute/key**; intermittent `500` errors occur.
- `Idempotency-Key` is required to deduplicate writes.
- Reattempt date is **today through +3 days (IST)**, **no Sundays**; slots are `morning`, `afternoon`, `evening`.
- No discounts, refunds, or free-delivery promises.
- `STOP` means no further outbound messages.
- Customer phone numbers and addresses must never enter third-party AI logs.

## 3. Data-derived facts

- **2,000 NDR events** across **5 reason codes** and **10 brands**:
  - `CUSTOMER_NOT_REACHABLE`: 757 (37.85%)
  - `ADDRESS_ISSUE`: 462 (23.10%)
  - `FUTURE_DELIVERY_REQUESTED`: 270 (13.50%)
  - `CUSTOMER_REFUSED`: 266 (13.30%)
  - `COD_NOT_READY`: 245 (12.25%)
- **Preferred language in NDR records**: `hi` 675 (33.75%), `en` 452 (22.60%), `ta` 260 (13.00%), `null` 613 (30.65%).
- **300 labelled conversations**: `en` 94, `hinglish` 88, `hi` 69, `ta` 49.
- **Gold actions**: `reattempt` 97, `address_update` 55, `prepaid` 31, `rto` 26, `no_reply` 21, `close_politely` 20, `redirect` 18, `no_promise` 17, `opt_out` 15.

## 4. Observed interactively in sandbox

- Tenant creation succeeded and returned tenant ID, API key, and `ndr_events = 2000` (credential redacted).
- NDR list envelope included `data`, `next_page`, `page`, `per_page`, `total`; page 2 recovered after an initial HTTP `500`.
- NDR, shipment, timeline (`at`, `event`, `detail`), and pincode (`pincode`, `valid`, `serviceable`) fields matched [tms-integration-spec.md](tms-integration-spec.md).
- Reattempt write returned `REATTEMPT_SCHEDULED` with date and slot; repeating the same key/payload resulted in a single visible reattempt timeline event.
- Address write returned the updated address and retained the scheduled next attempt in the tested case.
- Payment-mode write returned `PREPAID_PENDING` and a payment link.
- RTO write returned `RTO_CONFIRMED`, cleared `next_attempt`, and timeline later showed `RTO_CONFIRMED`.
- Opt-out returned `opted_out = true` while shipment `status` remained `NDR`; timeline showed `CUSTOMER_OPTED_OUT`.
- Several `GET` requests returned transient `500` errors and succeeded on retry.

## 5. Not yet proven

- Lost-response-after-commit fault injection on write endpoints.
- Idempotency behavior across **all** five write endpoints, concurrent requests, same key with different payload, and key TTL/scope.
- Webhook payload schema, signature/authentication, and retry semantics.
- Full response schemas and all nullable/optional field edge cases.
- Authoritative payment completion verification.
- Cross-shipment / customer-level `STOP` scope in the TMS.
- Production WhatsApp Business provider integration.
- Real throughput/latency at 2,000 events across multiple tenants.

## 6. Key cautions

- A successful payment-link response (`PREPAID_PENDING`) is **not** payment completion.
- A successful HTTP write response alone is **not** proof of exactly-once semantics.
- Pincode serviceability is **not** full address verification.
- TMS shipment status and communication consent are independent dimensions.
- Treat any API key visible in earlier screenshots as **exposed**; rotate/recreate before continued use.

## Related documents

- [discovery.md](discovery.md) — open client questions
- [tms-integration-spec.md](tms-integration-spec.md) — observed contracts and open API questions
- [evaluation.md](evaluation.md) — dataset breakdown and acceptance tests


## 7. Public Delhivery webhook/token documentation reviewed — 2026-12-24

- The official Delhivery One Webhook Functionality page describes shipment status push at AWB level and separates status push from document/POD push. Its setup process asks the client to provide account details, endpoint URL and authorization details for provider testing.
- The official Delhivery FAQ describes Scan Push as a shipment tracking scan feed, distinct from the Tracking API pull operation. It says a failed scan push is retried immediately; if the retry also fails, the scan cannot be manually re-pushed and Track API must be used to recover current status.
- The FAQ's 50-AWB request size and 750 requests per 5-minute window are documented for Tracking API. Do not apply this limit to the custom NDR list endpoint without its own contract.
- Delhivery API Token Generation guidance says tokens are account-scoped; test/production credentials differ; a newly generated token invalidates the previous one; token display is time-limited.

Sources:
- https://one.delhivery.com/developer-portal/document/b2c/detail/webhook_functionality
- https://one.delhivery.com/developer-portal/document/b2c/detail/faq
- https://help.delhivery.com/docs/api-token-generation

## 8. Still unproven and required before Phase 2B runtime

- Cryptographic signature scheme, signed body format, timestamp header and replay window for the configured Scan Push callback.
- Stable Scan Push event identifier, ordering, duplicate semantics and exact acknowledgement/retry behavior for this account.
- Exact account-specific webhook payload fields, PII presence and versioning.
- Stable ndr_id uniqueness/stability across attempts and NDR state updates.
- attempted_at timezone/meaning and whether NDR feed supports a stable modified-since cursor/snapshot.
- AWB HMAC-key secret provider and exact tenant-scoped lookup implementation.
- Atomic NdrEvent + downstream-intent schema: the Phase 1 OutboxEvent currently has Action/Message aggregate ownership only.
- Shared per-key rate limiting and single-flight policy for multiple workers/replicas.

The public provider docs reviewed do not resolve these questions. Phase 2B must not infer them from the offline read-client tests.
