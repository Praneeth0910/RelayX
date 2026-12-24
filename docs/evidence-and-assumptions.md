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


## 7. Public provider documentation vs. account-specific RelayX integration contract — 2026-12-24

### Publicly documented
- Delhivery B2C Webhook Functionality describes AWB-level shipment-status scan push and separate document push. It says clients submit endpoint URL and authorization details through a webhook requirement document and the provider tests before production release. See [official webhook page](https://one.delhivery.com/developer-portal/document/b2c/detail/webhook_functionality).
- Delhivery B2C NDR API describes asynchronous RE-ATTEMPT/PICKUP_RESCHEDULE action requests, returning a UPL/request ID, with a GET status lookup by UPL. This is not a paginated NDR read feed. See [official NDR API page](https://one.delhivery.com/developer-portal/document/b2c/detail/ndr-api).
- The [Client Developer Portal](https://help.delhivery.com/home/docs/client-developer-portal-1) directs account users to authenticated Delhivery One for detailed request/response contracts and API testing.
- Public [API Token Generation](https://help.delhivery.com/docs/api-token-generation) and [B2C FAQ](https://one.delhivery.com/developer-portal/document/b2c/detail/faq) describe client/account/environment-specific tokens. The public NDR example uses `Authorization: Token`.

### RelayX local integration spec — observed, provider mapping unverified
- Local adapter spec records CloudFront origin `https://d2fx6o52qv8n2b.cloudfront.net`, Bearer authorization and GET NDR page feed with `page`, `per_page` and `next_page`.
- These details are grounded in the local repository contract, but the public sources reviewed do not identify the CloudFront service or prove it is the same interface as the direct Delhivery B2C public API.
- It could be a custom proxy/sandbox wrapper. This remains a hypothesis until confirmed by the owner/account POC.

### Not established by public pages reviewed
- Webhook signature algorithm, canonical signed bytes, timestamp/nonce validation or key rotation.
- Stable delivery/event identifier, redelivery policy, replay semantics, order guarantee, response timeout and acknowledgement behavior.
- A stable snapshot/cursor/watermark for the page-number NDR feed.
- Account-specific reason/status mappings, identity-critical field semantics, or trusted tenant/account secret binding.

**Action:** keep source adapters disabled. Obtain the CloudFront OpenAPI and account-specific Scan Push Webhook Requirement Document, plus a provider-confirmed NDR read-feed and event-identity contract. Do not infer these from a public NDR write/action endpoint or from the local proxy spec alone.


## 8. Minimal implementation threat model — 2026-12-24

The principal product risks are unauthorized or incorrect shipment-changing actions caused by misinterpreted customer input, missing consent/authorization checks, duplicate dispatch, or ambiguous TMS outcomes. Customer PII and credentials must also be protected against leakage through LLM prompts, logs, traces, persisted payloads and frontend assets.

Current code response: canonical transition guards, conservative recovery classification, dry-run-first write controls and disabled-by-default global TMS writes. Remaining P0 work includes end-to-end PII redaction tests, authorization/consent integration, durable dispatch gating and endpoint-specific reconciliation evidence.

## 9. Phase 3A guarded write-adapter evidence — 2026-12-24

**Implementation status:** The separate write adapter was merged through PR #24 at `7918814a03f1ceded9660d3c2532b9e2d7167904`, based on the locally documented five-endpoint contract. It has not been used against a live TMS. The existing read-only client remains GET-only.

**Offline design properties:**
- Required `Idempotency-Key`; one network attempt per adapter call; no automatic write retries.
- HTTPS-only origin, explicit tenant credential, disabled redirects, bounded response size and sanitized exception messages.
- Read and write clients share the same process-local per-key sliding-window budget.
- Global writes default off, dry-run defaults on, and tenant/action allowlisting are additional required gates.
- Action-specific 2xx validation; address fields are compared with the requested values but are not retained in the acknowledgement; payment links are represented as `SecretStr`.
- Ambiguous statuses and transport/protocol failures become unknown outcomes requiring reconciliation.

**Still unproven:** Provider idempotency scope/TTL, same-key changed-payload behavior, concurrency semantics, lost-response-after-commit behavior, endpoint-specific reconciliation correlation/freshness, complete address response schema and production account-specific integration contract. The adapter does not close these evidence gaps and does not justify live writes.
## 10. PR #24 CI evidence and current limitation — 2026-12-24

- Ubuntu and Windows offline proxy checks passed on PR #24 head `91b6732cfb911fb4d1335b7813bc3c99d233f16f`.
- Backend/PostgreSQL and TMS contract workflows stopped at Ruff import lint (`I001`, `UP035`) before running tests.
- PR #25 contains import-only cleanup. No behavior has been changed by that cleanup.
- Until the corrected full CI passes, the new TMS write adapter is code-reviewed and merged but not yet fully CI-validated. No live write has been performed.
## 12. PR #25 CI evidence — final Ruff findings

- Ubuntu and Windows offline proxy jobs passed on PR #25 head `9a3cc2d268b714531965e6fe42f512c0fe5f030a`.
- Backend/PostgreSQL and TMS contract workflows still stopped at Ruff `I001`, now isolated to two import blocks: `write_client.py` and `test_tms_write_client.py`.
- PR #26 moves `pydantic` to the third-party import group in both files; no runtime logic changes.
- The full backend/contract test suites remain unverified until a CI run passes lint and reaches the tests.
## 13. Phase 3B durable dispatch evidence — 2026-12-24

**Implementation branch:** `phase/3b-durable-action-dispatcher`, based on `f7a7bca355b0a6d0f783d6a831e7892cf575d654`.

**Code prepared:** migration 0003 action version and permit/outbox/action binding; action intent/outbox transaction; tenant-checked action claim; shipment-level lock and conflict check; STARTED attempt and one-shot permit; post-commit executor; append-only result evidence; optimistic/fencing result check; expired permit recovery; manual same-key retry gate; one-shot worker; injected TMS executor.

**Evidence boundaries:**
- The dispatcher is designed to make at most one outbound attempt per committed permit. It does not guarantee exactly-once effects at the external TMS.
- Lease expiry never authorizes a new permit for the same outbox or logical action.
- A stale worker result cannot update the current Action/Outbox projection; its evidence is retained for reconciliation.
- Unknown outcomes remain unresolved without positive correlated provider evidence. The current local read adapter does not establish that evidence for every write type, so no automated safe retry is inferred.
- A manual retry is permitted only after a human disposition records proof of provider non-application, endpoint-specific retry safety, same key/payload, fresh/exact evidence and operator approval.
- No live TMS calls are performed by this phase; write controls default off/dry-run.

**Validation state:** tests are authored but exact-branch CI has not run. No pass claim is made until the consolidated phase PR's checks complete.
### Phase 3B additional evidence to verify in CI

- Transaction-scoped advisory lock for concurrent tenant/idempotency-key intent creation.
- Same-shipment unresolved-action gate and opt-out logical-action deduplication.
- Consistent row-lock ordering for outcome recording and expired-lease reaping.
- Audit events for recovery paths that change an Action state.
- Executor payload-hash validation before provider call and protected prepaid-link persistence behavior.

### Phase 3B additional fail-closed policy evidence

- The shipment brand's persisted allowed_actions list is checked when creating a new Action intent and rechecked at dispatch.
- The tenant JSONB key tms_writes_enabled must be the literal boolean true; missing, null, string values, and false all disable network dispatch.
- A caller-provided permissive snapshot cannot override tenant or brand database controls.
- The existing global environment toggle and dry-run default remain additional required gates.