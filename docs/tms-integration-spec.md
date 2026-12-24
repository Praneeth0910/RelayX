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
    DISPATCHING --> RETRY_SCHEDULED: endpoint contract proves request was not applied
    DISPATCHING --> UNKNOWN_OUTCOME: timeout / reset / malformed response / ambiguous 429 or 5xx
    RETRY_SCHEDULED --> DISPATCHING: backoff elapsed (same Idempotency-Key)
    RETRY_SCHEDULED --> HUMAN_REVIEW: retry budget exhausted
    UNKNOWN_OUTCOME --> RECONCILING: reconciliation job queries TMS state
    RECONCILING --> ACCEPTED: endpoint-specific positive evidence
    RECONCILING --> RETRY_SCHEDULED: authoritative evidence proves no effect and retry is contractually safe
    RECONCILING --> HUMAN_REVIEW: evidence incomplete, conflicting, stale, or uncorrelated
    REJECTED --> HUMAN_REVIEW: requires ops intervention
    ACCEPTED --> [*]
    HUMAN_REVIEW --> [*]
```

### Retry & idempotency rules

| Condition | Behavior |
|---|---|
| `GET` network error / `5xx` | Retry with bounded exponential backoff + full jitter. |
| `429 Too Many Requests` | Respect `Retry-After` for rate limiting, but retry a write only if its endpoint contract proves the request was not applied. Otherwise set `UNKNOWN_OUTCOME`. |
| Write `5xx` / timeout / connection reset / malformed response | Treat as `UNKNOWN_OUTCOME`; inspect authoritative, fresh shipment state and correlated timeline evidence. An unchanged projection is not proof of non-commit. Retry only when endpoint-specific evidence proves no effect and provider retry semantics are established; reuse the exact same key and payload. |
| Write `4xx` (except `429`) | Non-retryable validation/business error → `REJECTED` → `HUMAN_REVIEW`. |
| Conflicting action while pending | Enforce the action-specific single-flight matrix in [ADR-002](execution/adr-002-durable-action-execution.md); an unknown conflict remains held through human review until a known disposition is recorded. |

### Endpoint evidence and serialization

The five write operations do not share one generic reconciliation rule. [ADR-002's endpoint-specific evidence table](execution/adr-002-durable-action-execution.md#endpoint-specific-positive-reconciliation-evidence) defines the positive evidence, known coverage gaps, and human-review conditions for reattempt, address correction, prepaid conversion, RTO, and opt-out. The currently observed shipment GET/timeline contract does not establish correlation and freshness for every write, so an unavailable correlation field is an evidence gap, not permission to infer success or retry.

Independent actions may coexist as durable intents according to ADR-002's conflict matrix. Same-shipment concurrent TMS writes remain disabled until provider concurrency behavior is established. STOP is a communication-consent change plus a separate TMS opt-out action; it does not cancel a separately authorized operational action.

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


## 8. Phase 2A read-only implementation status — 2026-12-24

The first adapter increment is implemented on `phase/2-tms-read-client` and CI-verified using synthetic HTTPX MockTransport fixtures only.

- NDR feed: GET `/v1/ndr?status=open|closed&page=N&per_page=N`; follows `next_page` with cycle/backwards-cursor and max-page protection.
- Shipment snapshot: GET `/v1/shipments/{awb}`; AWB is path-escaped and the client response DTO deliberately omits address/timeline details.
- Pincode result: GET `/v1/pincodes/{pincode}`; six-digit pincode validation.
- Request contract: HTTPS origin only, explicit tenant Bearer token in the Authorization header, no embedded credentials/query/path/fragment, redirects disabled.
- Retry contract: safe GET transport/5xx retries are bounded with jitter; 429 uses Retry-After delta/date and refuses an early retry when the server delay exceeds the local wait budget.
- Rate limiting: 24 requests per rolling 60 seconds per API-key fingerprint by default. State is process-local and must not be treated as tenant-wide across multiple processes or replicas.
- Resource limits: response bodies capped at 2 MiB by default, checked against Content-Length and the streamed byte count.
- Privacy: allow-listed DTOs drop unknown customer/address/courier-remark/item/timeline fields; provider bodies and validation inputs are not included in exceptions; HTTPX INFO request-target logs are suppressed to avoid AWB leakage.

**Verification:** [Phase 2A CI run 51571877302](https://github.com/Praneeth0910/RelayX/actions/runs/51571877302), tested head `5a7b0571079ac27492baf9caaa2a900a1a375bc5`: compile, Ruff, 59 tests, base fetch and diff check passed; 1 Starlette TestClient deprecation warning. No live TMS request, API key, synthetic shipment or provider-side operation was used.

### Explicitly not implemented / not verified

- No webhook receiver, webhook auth/signature verification, registration or replay protection.
- No polling worker/checkpoint, persistent NDR ingestion, database projection upsert or durable deduplication.
- No trusted resolver for `Tenant.tms_secret_ref`.
- No stable provider event identity or fallback fingerprint contract.
- No shared/distributed rate limiter.
- Phase 3A now adds a separate guarded write HTTP adapter on a feature branch; there is still no database dispatcher/worker and no live TMS write. Synthetic shipment/provisioning remains out of scope.

Do not treat this offline adapter verification as provider contract verification. Open questions in Section 7 remain open until separately verified and documented.


## 9. Public-provider-contract reconciliation — 2026-12-24

The local spec above describes the RelayX integration interface used by the Phase 2A client. Its CloudFront host, Bearer authorization and page-number NDR read feed are not independently proven to be Delhivery's native public B2C API contract.

Public official Delhivery references reviewed:
- [Webhook Functionality](https://one.delhivery.com/developer-portal/document/b2c/detail/webhook_functionality): shipment-status scan push and document push are separate webhook configurations; the client supplies endpoint URL and authorization details; Delhivery performs technical testing before release. The public material reviewed does not specify a cryptographic signature scheme, stable event ID, replay policy, delivery retry schedule or acknowledgement contract.
- [NDR API](https://one.delhivery.com/developer-portal/document/b2c/detail/ndr-api): an asynchronous NDR action API for RE-ATTEMPT and PICKUP_RESCHEDULE that returns a UPL/request ID, with a GET status API for that UPL ID. This is not a documented page-number NDR event feed.
- [Client Developer Portal](https://help.delhivery.com/home/docs/client-developer-portal-1): full API contracts and test execution are accessed through authenticated Delhivery One.
- [API Token Generation](https://help.delhivery.com/docs/api-token-generation) and [B2C FAQ](https://one.delhivery.com/developer-portal/document/b2c/detail/faq): API tokens are specific to a client/account and environment; the public NDR example uses `Authorization: Token`.

These public pages are not sufficient to change RelayX's adapter. Obtain account-specific provider materials and confirm whether the CloudFront host is a RelayX wrapper, test gateway or direct integration host. Keep webhook/polling adapters disabled until the exact event schema, authorization, stable identity, replay/acknowledgement, cursor/completeness and rate-limit contracts are verified.

See [Phase 2B provider-contract evidence report](execution/phase-2b-provider-contract-evidence.md).

## 10. Phase 3A guarded write-adapter implementation — 2026-12-24

PR #24 merged a separate `TmsWriteClient`; the existing read-only `TmsClient` remains GET-only.

Implemented adapter surface, based on the supplied local contract:
- `schedule_reattempt`: requires the returned `REATTEMPT_SCHEDULED` status and exact requested date/slot.
- `correct_address`: requires the returned address object to match every requested address field; the acknowledgement retains only a boolean and response digest, not the returned address.
- `convert_to_prepaid`: requires `PREPAID_PENDING`; the payment link is held as `SecretStr`. This is not proof of payment.
- `confirm_rto`: requires `RTO_CONFIRMED`.
- `record_opt_out`: requires `opted_out=true`; shipment status remains a separate dimension.

Safety and transport:
- Every method requires an idempotency key and a trusted write-control snapshot. Runtime writes default off and dry-run defaults on; tenant enablement and action-type allowlisting are independently required.
- The writer makes one POST attempt and never retries. 3xx, 408/409/425/429 without proven no-effect, 5xx, transport errors, malformed/oversized responses and unverified success payloads become unknown outcomes for reconciliation.
- Definitive rejection is limited to the adapter's explicit status classification; response bodies are not included in exceptions.
- Read and write clients share the same process-local 24 requests / 60 seconds per API-key fingerprint budget.
- Offline MockTransport tests exercise request paths, payloads, idempotency headers, response validation, PII handling, no-retry behavior and fail-closed defaults.

This is an HTTP adapter only. It does not claim database-backed dispatch, one-shot permit enforcement, worker fencing, same-shipment serialization or live provider behavior. Those belong to the next durable-dispatch slice.
**Merge and CI note:** PR #24 merged at `7918814a03f1ceded9660d3c2532b9e2d7167904`. The initial exact-head CI run passed both offline proxy jobs (Ubuntu and Windows) but the backend/PostgreSQL and TMS contract workflows stopped at Ruff import lint before running tests. PR #25 carries import-only cleanup; full test validation remains pending.
## Phase 3B dispatch integration — 2026-12-24

The Phase 3B branch adds the database-backed Action dispatcher and worker around the existing separate `TmsWriteClient`. The worker claims one action, commits its permit/attempt/lease, invokes the executor once, then records the result in a separate transaction. It never loops or automatically retries an external write. Runtime, tenant and action allowlist controls remain required; default writes remain disabled.

Provider-specific reconciliation remains conservative. The local shipment projection does not provide established fresh correlation for every write operation, so ambiguous outcomes are not cleared by a simple GET comparison. They remain `UNKNOWN_OUTCOME` and move to human review until sufficient evidence exists.

## Phase 3B pre-send guard — 2026-12-24

The worker now performs a short tenant-scoped preflight transaction after claim commit and immediately before invoking the existing guarded writer. It checks that the exact one-shot permit, Action version, attempt, outbox identity, worker owner, fence and lease expiry still match. A stale or expired lease returns STALE_PERMIT without entering the executor.

This check is not an external fence. The TMS does not accept RelayX fence tokens, so a process paused after the preflight may still resume between the check and the HTTP request. The design does not claim exactly-once effects; it continues to route ambiguous outcomes to human review unless fresh endpoint-specific proof supports a same-key retry.

The one-in-flight-per-shipment network rule is enforced independently of the action conflict matrix. An unresolved RTO or delivery outcome does not block the independent opt-out operation, but an action already in DISPATCHING prevents any second write until its request path ends.

### Phase 3B database-backed write policy

In addition to the global environment setting and runtime snapshot, Phase 3B reads the current tenant and shipment-brand policy from PostgreSQL. `Tenant.config.tms_writes_enabled` must be the literal boolean `true`; the shipment's `Brand.allowed_actions` must include the requested ActionType. These are checked at Action creation and again at dispatch/pre-send validation. Missing configuration fails closed.
