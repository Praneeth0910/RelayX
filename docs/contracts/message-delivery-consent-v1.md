# RelayX Message Delivery, Idempotency & Consent Contract (v1)

- **Status:** PROPOSED (contract-first; no migrations, routes, workers, or provider edits in this deliverable)
- **Version:** `v1`
- **Owner:** MESSAGING (Message Idempotency & Consent Engineer)
- **Independent Reviewers:** FORGE, SENTINEL
- **Cross-Contract Dependencies:** IDENTITY (principal & authorization boundaries), RECEIPTS (provider webhook & delivery-state semantics)
- **Base `main` SHA:** `1ea887cbc254c6b67ef9d25868e6a16f1c6af244`
- **Related:** [Control Tower #32](https://github.com/Praneeth0910/RelayX/issues/32), [FORGE #27](https://github.com/Praneeth0910/RelayX/issues/27), [PIXEL #28](https://github.com/Praneeth0910/RelayX/issues/28), [SENTINEL #30](https://github.com/Praneeth0910/RelayX/issues/30), [Backend API v1 Proposal](./backend-api-v1-proposal.md)

---

## 1. Repository Baseline & Non-Assumptions

This contract is grounded in the current `main` (`1ea887cbc254c6b67ef9d25868e6a16f1c6af244`) implementation:

1. **`Message` (`backend/app/db/models.py`):** Stores `tenant_id`, `conversation_id`, `direction` (`INBOUND`, `OUTBOUND`, `SYSTEM`), `channel`, `body_redacted`, `body_ciphertext`, `language`, `intent`, `provider_message_id`, `pii_scrubbed`, and `created_at`. It has `uq_messages_provider_dedupe` on `(tenant_id, channel, provider_message_id)` where `provider_message_id IS NOT NULL`. **On `main`, `messages` currently has no delivery-state or idempotency columns, and no message-delivery worker exists yet; all new columns, state transitions, and worker behaviors in this document are `PROPOSED`.**
2. **`OutboxEvent` (`backend/app/db/models.py`):** Exists with `action_id` / `message_id` (`exactly_one_aggregate`), `dedupe_key` (`uq_outbox_tenant_dedupe`), `status` (`PENDING`, `LEASED`, `PUBLISHED`, `DEAD_LETTER`, `CANCELLED`), `attempts`, `available_at`, `published_at`, `lease_owner`, `lease_expires_at`, and `fencing_token`. **However**, the accepted Phase 3B dispatcher (`backend/app/services/actions/dispatcher.py`) only dispatches `Action` (`TMS_ACTION_DISPATCH`) using `ActionDispatchPermit` and `ActionAttempt`. There is **no** message-delivery worker or message-delivery permit today.
3. **`OperatorRequestIdempotency` (`backend/app/core/operator_idempotency.py`):** Implements caller-transaction-scoped reservation, canonical request hashing, versioned HMAC key digestion, `NEW` / `REPLAY` / `PAYLOAD_CONFLICT` (`409 IDEMPOTENCY_KEY_REUSED`), and 24-hour TTL. **It currently only covers** `CONVERSATION_TAKEOVER` and `CONVERSATION_RELEASE`, not `message:send`.
4. **`ConsentRecord` (`backend/app/db/models.py`):** Append-only ledger with `scope` (`CUSTOMER`, `SHIPMENT`), `state` (`OPTED_IN`, `OPTED_OUT`), `channel`, `source_message_id`, and `effective_at`.
5. **Multilingual STOP (`backend/app/services/conversations/policy.py`, `engine.py`):** `detect_opt_out()` performs conservative exact-phrase matching across Latin, Devanagari, Hinglish, and Tamil. `engine.py` suppresses outbound communication (`SUPPRESS_OUTBOUND`) on `consent_already_opted_out`, `direct_stop`, or `model_stop` (`CustomerIntent.OPT_OUT`).

> **Invariant:** A message is **never** considered delivered merely because a `Message` row exists in PostgreSQL or its `OutboxEvent` reached `PUBLISHED`.

---

## 2. Strict Message Idempotency (`A`)

### 2.1 Key Scope & Uniqueness
- Every retriable outbound message mutation (operator `message:send` or system/orchestrator-initiated outbound send) MUST carry an `Idempotency-Key` (for HTTP mutations, via the `Idempotency-Key` header, minimum 32 bytes / 43+ base64url chars, matching `operator_idempotency.py`).
- Raw `Idempotency-Key` values are **never** stored in plaintext; they are digested using versioned HMAC-SHA256 (`key_version`, `key_digest`) with a server-side secret.
- Uniqueness scope: `(tenant_id, principal_type, principal_subject, operation, conversation_id, key_version, key_digest)` where `expires_at > now()`.

### 2.2 Request Canonicalization & Payload Hashing
- Before hashing, the request payload is canonicalized:
  - Strip unknown fields (rejected at schema validation).
  - Normalize `channel` (lowercase/enum), `conversation_id` (UUID lowercase), `reply_template_id` or `body` (exact UTF-8 string; no whitespace trimming that alters meaning), and `client_context` (sorted keys).
- Compute `request_hash = SHA-256(canonical_json_bytes)`.

### 2.3 Replay, Conflict & Concurrency Semantics
1. **New Request (`NEW`):** Insert idempotency reservation row inside the **same** database transaction that inserts `Message` and `OutboxEvent`.
2. **Same Key + Same Payload (`REPLAY`):** Return the stored `response_status_code` and bounded `response_projection` (including `message_id` and current `delivery_status`) without creating a second `Message` or `OutboxEvent`. **Consent-withdrawal race:** If customer/shipment consent has transitioned to `OPTED_OUT` before or during a `REPLAY` (while the original `Message` is still `QUEUED` or `DISPATCHING`), outbound delivery is suppressed (`SUPPRESSED`) at pre-send check and **never** re-sent; the replay reflects the suppressed/current state rather than re-enqueuing.
3. **Same Key + Different Payload (`PAYLOAD_CONFLICT`):** Return `409 Conflict` with error code `IDEMPOTENCY_KEY_REUSED`.
4. **Concurrent Duplicate Requests:** Handled atomically via PostgreSQL `INSERT ... ON CONFLICT DO NOTHING` + `SELECT ... FOR UPDATE` on the idempotency reservation row. The losing concurrent request waits for the winner's transaction to commit (and then receives `REPLAY` or `PAYLOAD_CONFLICT`) or roll back.
5. **Retention & Expiry:** Default and maximum TTL is **24 hours** (`DEFAULT_IDEMPOTENCY_TTL = 24h`). Expired rows may be purged by a background cleanup job; a key reused after expiry is treated as `NEW`.

### 2.4 Idempotency Sequence Diagram

```mermaid
sequenceDiagram
    autonumber
    participant Client as Operator / Orchestrator
    participant API as RelayX API
    participant DB as PostgreSQL (RLS + Tx)
    participant Worker as Message Delivery Worker
    participant Provider as Messaging Provider

    Client->>API: POST /conversations/{id}/messages (Idempotency-Key, Payload)
    API->>API: Validate Principal (IDENTITY) & Canonicalize Payload
    API->>DB: BEGIN TX
    API->>DB: Reserve Idempotency Key (HMAC digest + SHA-256 hash)
    alt Key exists & hash differs
        DB-->>API: PAYLOAD_CONFLICT
        API-->>Client: 409 IDEMPOTENCY_KEY_REUSED
    else Key exists & hash matches
        DB-->>API: REPLAY (stored projection)
        API-->>Client: 202 Accepted (original message_id)
    else New Key
        API->>DB: Check Effective Consent (CUSTOMER + SHIPMENT)
        alt OPTED_OUT or Missing Consent
            API->>DB: Rollback / Record SUPPRESSED audit
            API-->>Client: 403 / 409 CONSENT_SUPPRESSED
        else OPTED_IN
            API->>DB: INSERT Message (status=QUEUED) + OutboxEvent (status=PENDING)
            API->>DB: Complete Idempotency Reservation + COMMIT TX
            API-->>Client: 202 Accepted (message_id, status=QUEUED)
        end
    end

    Worker->>DB: Claim OutboxEvent (LEASED, lease_expires_at, fencing_token++)
    Worker->>DB: Re-check Effective Consent
    alt Consent withdrawn while QUEUED
        Worker->>DB: Mark Message=SUPPRESSED, OutboxEvent=CANCELLED
    else Consent still OPTED_IN
        Worker->>DB: Transition Message=DISPATCHING
        Worker->>Provider: Send Message (provider_idempotency_key = message_id)
        alt Provider 2xx (Accepted)
            Worker->>DB: Message=PROVIDER_ACCEPTED (provider_message_id), OutboxEvent=PUBLISHED
        else Provider Timeout / 5xx Ambiguous
            Worker->>DB: Message=UNKNOWN_OUTCOME (no blind retry)
        else Provider 4xx Deterministic Reject
            Worker->>DB: Message=FAILED_TERMINAL, OutboxEvent=DEAD_LETTER
        end
    end
```

---

## 3. Message & Outbox Lifecycle (`B`)

### 3.1 Distinction from Phase 3B TMS Action Dispatcher
- **Phase 3B Dispatcher (`backend/app/services/actions/dispatcher.py`):** Governs `Action` rows (`REATTEMPT`, `ADDRESS_CORRECTION`, `PREPAID`, `RTO`, `OPT_OUT`) targeting the TMS. Uses `ActionDispatchPermit` and `ActionAttempt`.
- **Message Delivery Outbox (this contract):** Governs `Message` rows (`direction = 'OUTBOUND'`) targeting external messaging providers (WhatsApp, SMS, etc.). Uses `OutboxEvent` (`message_id IS NOT NULL`, `action_id IS NULL`) and a dedicated message-delivery worker. It **never** calls TMS writers and **never** uses `ActionDispatchPermit`.

### 3.2 Message Delivery State Machine

```mermaid
stateDiagram-v2
    [*] --> QUEUED: Atomic TX (Message + OutboxEvent)
    QUEUED --> SUPPRESSED: Consent withdrawn before dispatch
    QUEUED --> DISPATCHING: Worker acquires lease & fencing_token

    DISPATCHING --> SUPPRESSED: Pre-send consent re-check fails
    DISPATCHING --> PROVIDER_ACCEPTED: Provider 2xx + provider_message_id
    DISPATCHING --> FAILED_RETRYABLE: Pre-send/transient error (no ambiguous write)
    DISPATCHING --> UNKNOWN_OUTCOME: Network timeout / 5xx after submit
    DISPATCHING --> FAILED_TERMINAL: Deterministic 4xx / invalid recipient

    FAILED_RETRYABLE --> DISPATCHING: Backoff elapsed, attempts < max
    FAILED_RETRYABLE --> FAILED_TERMINAL: Max attempts exhausted

    UNKNOWN_OUTCOME --> PROVIDER_ACCEPTED: Reconciliation / late webhook (RECEIPTS)
    UNKNOWN_OUTCOME --> DELIVERED: Late delivery receipt (RECEIPTS)
    UNKNOWN_OUTCOME --> FAILED_TERMINAL: Provider confirms not-sent / expired

    PROVIDER_ACCEPTED --> DELIVERED: Provider delivery receipt (RECEIPTS)
    PROVIDER_ACCEPTED --> FAILED_TERMINAL: Provider async bounce/failure receipt

    DELIVERED --> [*]
    FAILED_TERMINAL --> [*]
    SUPPRESSED --> [*]
```

### 3.3 Worker Lease, Fencing & Duplicate-Send Prevention
- Workers claim `OutboxEvent` rows where `status = 'PENDING'` (or `status = 'LEASED'` and `lease_expires_at < now()`) using `FOR UPDATE SKIP LOCKED`.
- Claiming increments `fencing_token` and sets `lease_owner` and `lease_expires_at` (e.g., 30 seconds).
- Every subsequent DB update by the worker MUST include `WHERE fencing_token = :expected_token` so a stalled worker whose lease expired cannot overwrite a newer worker's state.
- Provider calls MUST pass `message_id` (UUID) as the provider-side idempotency/correlation key where supported.
- **Ambiguous Timeout Rule:** If a provider call times out or returns an ambiguous 5xx after the request may have left the network boundary, the worker MUST transition the `Message` to `UNKNOWN_OUTCOME` and **MUST NOT** blindly retry. Resolution occurs only via provider status polling/reconciliation or an inbound webhook receipt (coordinated with **RECEIPTS**).
- **1:1 State Alignment with RECEIPTS:** `MESSAGING` `delivery_status` values map 1:1 to `RECEIPTS` delivery-state vocabulary: `UNKNOWN_OUTCOME` ↔ `RECEIPTS` `UNKNOWN`, and `FAILED_TERMINAL` ↔ `RECEIPTS` `FAILED` (`QUEUED`, `DISPATCHING`, `PROVIDER_ACCEPTED`, `DELIVERED`, and `SUPPRESSED` share identical names).

---

## 4. Consent Architecture (`C`)

### 4.1 Consent State Machine

```mermaid
stateDiagram-v2
    [*] --> NO_RECORD: New customer / shipment
    NO_RECORD --> OPTED_IN: Explicit opt-in recorded (ConsentRecord)
    NO_RECORD --> OPTED_OUT: Explicit STOP / opt-out recorded

    OPTED_IN --> OPTED_OUT: Multilingual STOP / model OPT_OUT / operator opt-out
    OPTED_OUT --> OPTED_IN: Explicit, verified re-opt-in only (never via shipment state)
```

### 4.2 Precedence, Scope & Fail-Closed Rules
- **Precedence:** For a given `(tenant_id, customer_reference_id, shipment_id, channel)`:
  1. Latest `ConsentRecord` with `scope = 'CUSTOMER'` and `state = 'OPTED_OUT'` **wins** over everything.
  2. Latest `ConsentRecord` with `scope = 'SHIPMENT'` and `state = 'OPTED_OUT'` **wins** for that shipment.
  3. Otherwise, `OPTED_IN` applies only if an active `OPTED_IN` record exists.
  4. **Fail-Closed:** If no `ConsentRecord` exists, outbound messaging is **blocked**.
- **Invariance:** Unrelated shipment-state changes (e.g., new NDR event, reattempt scheduled, TMS status update) **never** undo an `OPTED_OUT` state.
- **Human Takeover (`HUMAN_ACTIVE`):** Human takeover transfers conversation ownership to an operator, **not** consent. Operators **cannot** send outbound messages to an `OPTED_OUT` customer/shipment.
- **STOP Handling:** Literal STOP phrases (`detect_opt_out()`) immediately record `ConsentRecord(state='OPTED_OUT')`, transition the conversation to `OPTED_OUT`, suppress all pending `QUEUED` messages, and (if allowed) enqueue a separate `ActionType.OPT_OUT` via the Phase 3B dispatcher. Model-detected `CustomerIntent.OPT_OUT` suppresses outbound messaging immediately without authorizing a TMS write.

---

## 5. Failure & Recovery Matrix (`D`)

| Failure Scenario | Immediate System Behavior | Recovery / Reconciliation Path |
|---|---|---|
| **Duplicate API request (same key + payload)** | Return `202 Accepted` with original `message_id` (`REPLAY`). | No-op; no duplicate `Message` or `OutboxEvent`. |
| **Duplicate API request (same key + different payload)** | Return `409 IDEMPOTENCY_KEY_REUSED`. | Caller must generate a new `Idempotency-Key` for a new payload. |
| **DB transaction failure during `POST`** | Entire TX rolls back (idempotency reservation + `Message` + `OutboxEvent`). | Client safely retries with the same `Idempotency-Key`. |
| **Worker crash after claiming `LEASED` (before provider call)** | `lease_expires_at` expires; `Message` remains `QUEUED`. | Another worker re-claims `OutboxEvent` with incremented `fencing_token`. |
| **Provider timeout / ambiguous 5xx** | `Message` -> `UNKNOWN_OUTCOME`. **No blind retry.** | Reconcile via provider status API or inbound webhook (**RECEIPTS**). |
| **Consent withdrawn while `Message` is `QUEUED`** | Worker re-checks consent pre-send, marks `Message=SUPPRESSED`, `OutboxEvent=CANCELLED`. | Audited as consent suppression; zero provider calls made. |
| **Late provider webhook after `UNKNOWN_OUTCOME`** | **RECEIPTS** correlates `provider_message_id` / `message_id` and advances to `PROVIDER_ACCEPTED` or `DELIVERED`. | Terminal state reached without duplicate send. |

---

## 6. Concurrency & Adversarial Test Matrix (`E`)

| Test Case | Concurrent / Adversarial Condition | Expected Invariant |
|---|---|---|
| `T1: Concurrent identical POST` | 2+ parallel `POST` with same `Idempotency-Key` & payload | Exactly 1 `Message` + 1 `OutboxEvent`; all callers receive same `message_id`. |
| `T2: Concurrent conflicting POST` | 2 parallel `POST` with same `Idempotency-Key`, different bodies | Winner commits; loser receives `409 IDEMPOTENCY_KEY_REUSED`. |
| `T3: Worker lease race` | Worker A stalls past `lease_expires_at`; Worker B claims | Worker B increments `fencing_token`; Worker A's stale update affects 0 rows. |
| `T4: STOP vs. queued outbound` | Customer sends `"STOP"` while outbound `Message` is `QUEUED` | `ConsentRecord(OPTED_OUT)` committed; worker suppresses `Message` pre-send. |
| `T5: Human takeover + OPTED_OUT` | Operator in `HUMAN_ACTIVE` attempts `message:send` to opted-out user | Rejected (`403`/`409 CONSENT_SUPPRESSED`); no `Message` queued. |
| `T6: Cross-tenant idempotency key` | Tenant B reuses Tenant A's `Idempotency-Key` | Isolated by `tenant_id` in key scope; no cross-tenant leak or conflict. |

---

## 7. Database & API Requirements (`F`)

1. **Database (future migration, not in this PR):**
   - Extend `messages` with `delivery_status` (enum/check constraint), `consent_record_id` (nullable FK), `failure_code`, `updated_at`.
   - Add `message_request_idempotency` table (or generalize `operator_request_idempotency` with `operation` + `conversation_id` + `principal_type` scope).
   - Add RLS policies on all new/updated tables enforcing `app.current_tenant_id`.
2. **API (future route, not in this PR):**
   - `POST /api/v1/conversations/{conversation_id}/messages` requires `Idempotency-Key`, `message:send` permission (**IDENTITY**), and returns `202 Accepted` with `delivery_status: "QUEUED"` (never `"DELIVERED"`).

---

## 8. Unresolved Owner Decisions (`H`)

1. **Idempotency table unification:** Should `message:send` extend `operator_request_idempotency` or use a dedicated `message_request_idempotency` table?
2. **Initial opt-in source:** What constitutes valid initial `OPTED_IN` evidence for a brand-new NDR shipment (e.g., brand-level checkout opt-in synced via TMS vs. explicit channel opt-in)?
3. **Unknown-outcome reconciliation SLA:** Maximum time a `Message` may remain in `UNKNOWN_OUTCOME` before surfacing to `HUMAN_REVIEW` / operator alert.
