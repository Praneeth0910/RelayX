# RelayX — Evidence and Assumptions Register

## Directly supported by pilot pack
- 40-person NDR desk in Gurugram calls from spreadsheet and reaches about 35%.
- 18% of COD shipments fail first attempt.
- RTO freight cost INR 150–200.
- Four-week target: RTO 31% to below 24%; reattempt success >70%; median resolution <2 hours.
- Contact within 30 minutes; one reminder then desk; human takeover.
- Webhooks can drop events; poll as well.
- TMS limit 30 requests/minute/key; intermittent 500s.
- Idempotency-Key is required to deduplicate writes.
- Reattempt date today through +3 days, no Sundays; morning/afternoon/evening.
- No discounts/refunds/free-delivery promises.
- STOP means no further messages.
- Do not send customer numbers/addresses to third-party AI logs.

## Data-derived facts
- 2,000 NDR events; 5 reason codes; 10 brands.
- Reason counts: CUSTOMER_NOT_REACHABLE 757; ADDRESS_ISSUE 462; FUTURE_DELIVERY_REQUESTED 270; CUSTOMER_REFUSED 266; COD_NOT_READY 245.
- Preferred language: hi 675; en 452; ta 260; null 613.
- 300 labelled conversations: en 94; hinglish 88; hi 69; ta 49.
- Gold actions: reattempt 97; address_update 55; prepaid 31; rto 26; no_reply 21; close_politely 20; redirect 18; no_promise 17; opt_out 15.

## Observed by user in sandbox
- Tenant creation succeeded and returned tenant ID, API key and `ndr_events=2000` (credential redacted).
- NDR list envelope included `data`, `next_page`, `page`, `per_page`, `total`; page 2 recovered after an initial 500.
- NDR and shipment record fields documented in TMS spec.
- Timeline event fields: `at`, `event`, `detail`.
- Pincode response: `pincode`, `valid`, `serviceable`.
- Reattempt write returned `REATTEMPT_SCHEDULED`, date and slot; repeated same-key/same-payload request resulted in one visible reattempt timeline event.
- Address write returned updated address and retained scheduled next attempt in tested case.
- Payment-mode write returned `PREPAID_PENDING` and payment link.
- RTO write returned `RTO_CONFIRMED`, cleared `next_attempt`, and timeline later showed RTO event.
- Opt-out returned `opted_out=true` while status remained `NDR`; timeline showed `CUSTOMER_OPTED_OUT`.
- Several GETs returned transient 500 and succeeded on retry.

## Not yet proven
- Lost-response-after-commit fault injection.
- Idempotency behaviour for every write endpoint, concurrent requests, same key with different payload, key TTL/scope.
- Webhook payload/signature/retry semantics.
- Full response schemas and all optional/null cases.
- Payment completion verification.
- Cross-shipment/customer-level STOP scope.
- Production WhatsApp provider integration.
- Real throughput/latency at 2,000 events and multiple tenants.

## Cautions
- A successful payment-link response is not payment completion.
- A successful HTTP write response alone is not proof of exactly-once semantics.
- Pincode serviceability is not full address validation.
- TMS status and communication consent are separate.
- Treat any API key visible in screenshots as exposed; rotate/recreate before continued use.
