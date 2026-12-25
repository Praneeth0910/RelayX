# ADR-009 — Phase 5 customer chat suppression, idempotency and delivery safety

- **Status:** ACCEPTED
- **Decision date:** 2026-12-25
- **Decision owner:** Project owner
- **Scope:** Phase 5 end-to-end customer web-chat vertical slice
- **Implementation branch:** `phase/5-e2e-vertical-slice`
- **Related issue:** [#96 — Phase 5 vertical slice](https://github.com/Praneeth0910/RelayX/issues/96)

## 1. Context

Phase 5 introduces a RelayX-owned WhatsApp-style web chat, customer one-time access links, durable customer messages, customer-wide STOP suppression, and the first end-to-end reattempt flow. The current customer-chat route is an in-memory test fixture; it is not a production persistence or consent boundary.

The accepted system architecture already provides tenant-scoped PostgreSQL RLS, `CustomerReference`, `Message`, `OutboxEvent`, `Action`, `ConsentRecord`, `CustomerAccessGrant`, `CustomerSession` and `ShipmentTimelineEvent`. Phase 5 must reuse these models and the accepted Action/Outbox/dispatcher. It must not introduce a parallel dispatcher, duplicate timeline store, or claim exactly-once external execution.

The owner has approved this ADR and the implementation plan. It refines the owner constraints in issue #96; it does not authorize external WhatsApp/Telegram integrations, real customer onboarding, production TMS writes, or TMS retry activation.

## 2. Decision

### 2.1 Customer-wide permanent suppression is the source of truth

Add a dedicated durable, append-only customer communication suppression record. Its identity is unique on:

```text
(tenant_id, customer_reference_id)
```

The record is tenant-scoped and belongs to the verified `CustomerReference`, not to an individual shipment or conversation. One STOP therefore suppresses all current and future customer web-chat outbound messages for that customer in that tenant.

The suppression record is irreversible for the Phase 5 pilot:
- No delete, clear, release, or re-opt-in operation is permitted.
- Human takeover does not grant consent and cannot release suppression.
- Do not create `OPTED_IN` records from `pilot_client_instruction`; that field remains an operational assumption, not evidence of consent.
- Existing `ConsentRecord` may retain its broader historical schema, but it is not the sole enforcement mechanism for this irreversible pilot invariant.

**Idempotency for STOP:** STOP is an inbound customer message and uses the same dedicated 24-hour customer-message `Idempotency-Key` store defined in §2.4. Do not add a third, separate STOP request-idempotency store or namespace. Store a keyed digest of the key, the customer-message operation scope, a canonical request hash, and the immutable original acceptance projection. Same key + same payload replays the original result; same key + different payload returns `409 Conflict`. Distinct request keys may represent distinct inbound STOP messages, but they still converge on the unique suppression row and one logical TMS opt-out Action.

The suppression row—not the request key—is the durable authority that prevents future communication.

### 2.2 One logical TMS opt-out Action

A STOP creates one logical opt-out `Action` through the existing Action/Outbox/dispatcher path. Its idempotency identity must be stable across duplicate STOP submissions and derived from the tenant/customer suppression identity using an opaque keyed digest (include the Action kind in the derivation). Persist the key and immutable canonical payload/hash before dispatch. Never place raw phone numbers, addresses, customer identifiers, or secrets in the key.

The suppression record, cancellation/suppression of queued unclaimed customer messages, and creation of the opt-out Action + Action OutboxEvent are committed atomically in one PostgreSQL transaction. The inbound STOP Message and request-idempotency result are included in that transaction where the request originated from the customer chat.

If the TMS opt-out outcome is ambiguous:
- Keep local suppression active.
- Do not send any further customer communication.
- Do not blindly create another Action or mint another idempotency key.
- Reconcile using the approved endpoint-specific evidence; if the result remains unclear, move the Action to human review.
- Do not enable TMS retries until the separately authorized sandbox deduplication and lost-response experiment passes and its evidence is accepted by the owner.

### 2.3 STOP and outbound send claims share one lock order

All STOP/suppression and outbound send-claim code paths use the same PostgreSQL lock order. The customer identity row is always locked first:

```text
CustomerReference → Conversation (only when mutation is required)
                 → OutboxEvent → Message
```

For multiple rows at a level, acquire locks in stable primary-key order. A worker may discover candidate work without locking it, but it must not lock an OutboxEvent or Message before locking the corresponding `CustomerReference`. It then locks and rechecks the candidate and suppression state in the transaction before claiming.

The committed send claim is the linearization/point-of-no-return for that one delivery:
- If STOP commits first, every queued, unclaimed customer message/reminder is suppressed or cancelled and cannot be claimed.
- If the send claim commits first, that delivery is considered in-flight. RelayX must not promise that an already-claimed/in-flight delivery can be recalled.
- Once STOP commits, no later customer-message claim may succeed.
- An ambiguous outbound result is not blindly retried.

This is a database serialization rule, not an application-level timing check. PostgreSQL concurrency tests must demonstrate both orderings with independent transactions/workers.

### 2.4 Customer message acceptance is transactionally durable and separately idempotent

Customer message submission (including a STOP message) requires `Idempotency-Key` and `X-CSRF-Token`. Customer-message request idempotency has its own namespace and 24-hour retention; it is distinct from operator request idempotency and TMS Action idempotency. STOP does not create a second inbound-request idempotency store: its distinct-effect deduplication is provided by the unique permanent suppression row and the stable TMS opt-out Action key.

The idempotency record stores at minimum:
- tenant/customer/operation scope;
- keyed key digest and key version;
- canonical request payload hash;
- immutable original acceptance response projection and status code;
- creation and expiry timestamps.

The key is not stored in plaintext. The payload hash prevents a key from being reused with different content. After the 24-hour retention window and cleanup, the key may be treated as a new request.

A successful inbound customer message acceptance atomically commits all three records:

```text
Inbound Message + customer-message idempotency record + OutboxEvent(message_id)
```

There must be no success response if any member of this transaction fails. The initial response is an immutable acceptance projection, for example:

```json
{
  "message_id": "…",
  "status": "QUEUED",
  "request_id": "…"
}
```

A replay returns the original projection; it does not fabricate current delivery state. Same key + changed canonical payload returns `409 Conflict`.

### 2.5 Queue acceptance, chat display, TMS acceptance and rescue are distinct

For customer chat:
- `QUEUED` means the message was durably accepted.
- A committed delivery claim means the web-chat delivery is in-flight and has crossed the STOP linearization point.
- `DISPLAYED` is recorded only after the authenticated frontend acknowledges that the outbound message has actually rendered in the chat view. The acknowledgement is idempotent.
- The UI must not infer display/read state from queue acceptance or from the existence of an OutboxEvent.

Metric semantics remain those from issue #96:
- **Contacted** requires evidence that the first outbound message was actually delivered/displayed in RelayX web chat.
- **Recovery secured** requires authoritative TMS acceptance of the applicable recovery operation.
- **Resolved** requires a final outcome confirmed in TMS.
- **Rescued** requires delivery confirmation from TMS; absent evidence is **Not yet known**.

No external WhatsApp Business API, Telegram, provider callbacks, or provider receipt ledger is introduced in this slice.

### 2.6 Customer one-time grants and sessions

Preserve the accepted access model:
- One-time link: 24-hour default, hard maximum 72 hours. Plain GET does not consume it; explicit exchange does.
- Grant exchange is atomic and single-use: consume the grant and create the session in one transaction.
- Token-digest bootstrap must be a narrowly scoped trusted database boundary compatible with forced RLS. Do not accept tenant identity from browser headers, query parameters, or request bodies. Do not disable RLS or expose a general-purpose cross-tenant lookup.
- Session idle limit: 30 minutes.
- Absolute session limit: 8 hours from exchange.
- Activity may extend `idle_expires_at` only. It must never extend `absolute_expires_at`; effective expiry is the earlier deadline.
- Session cookies are HttpOnly, Secure and SameSite=Lax. The session secret is not stored in browser localStorage/sessionStorage.
- CSRF is session-bound, obtained from `GET /api/v1/customer/session`, held in browser memory, and validated on state-changing requests. Rotation/revocation semantics are implemented and tested by SENTINEL and exposed by FORGE to PIXEL.

### 2.7 Timeline and audit

Reuse the existing `ShipmentTimelineEvent` model, tenant RLS and append-only database controls. Do not create a duplicate customer timeline table.

Persist stable, ordered, PII-minimal event evidence for:
- inbound/outbound chat message acceptance and display;
- customer confirmation;
- STOP and queued-message suppression;
- Action creation and each attempt;
- ambiguous outcomes, replay/reconciliation and authoritative shipment verification;
- final TMS-confirmed Action result.

The operational timeline remains available under `conversation:read`; `audit:read` gates audit entries only. No phone number, full address, raw AWB, credential, raw access token, or raw customer secret may appear in timeline details, prompts, ordinary logs, or evaluation output.

## 3. Implementation ownership

| Workstream | Owner | Exclusive implementation scope |
|---|---|---|
| Persistence/platform | SENTINEL (#30) | Models, migrations, trusted grant bootstrap, session/CSRF persistence, suppression/idempotency storage, lock primitives, PostgreSQL RLS and concurrency tests. |
| Backend workflow | FORGE (#27) | Customer APIs, domain/services/workers, deterministic STOP, atomic Message+Outbox acceptance, TMS opt-out Action through existing dispatcher, render acknowledgement API, timeline producers and API contracts. |
| Frontend | PIXEL (#28) | `frontend/**`: session exchange, in-memory CSRF handling, stable Idempotency-Key per logical submission, retry/conflict UX, render acknowledgement and truthful delivery/timeline states. |

All three workstreams implement on the one shared branch `phase/5-e2e-vertical-slice`. Cross-boundary interfaces are published in issues #27, #28 and #30 before integration. No per-agent/intermediate PRs and no agent self-merges. Open one consolidated Phase 5 PR only after integration, independent review, and exact-head acceptance.

## 4. Required acceptance evidence

The implementation is not accepted by model/source inspection alone. It requires:
1. Fresh and repeated Alembic upgrade on PostgreSQL.
2. Tenant A/B isolation and fail-closed missing-tenant-context tests for every new tenant-owned relation.
3. Concurrent one-time grant exchange, grant expiry/revocation, 30-minute idle expiry, 8-hour absolute expiry, CSRF validation and rotation.
4. Customer-message and STOP idempotency: same-key/same-payload replay, same-key/different-payload conflict, expiry behaviour and concurrent duplicate request tests.
5. Atomicity test proving no Message without its idempotency row and OutboxEvent, and no partial STOP/suppression/Action write.
6. STOP-01 through STOP-10 on actual customer-chat services and PostgreSQL persistence, not only mocks.
7. Cross-shipment customer-wide suppression, tenant isolation, duplicate STOP and exactly one logical TMS opt-out Action.
8. Two-worker PostgreSQL race tests proving STOP-first blocks claims and claim-first is recorded as in-flight; no later claim passes a committed STOP.
9. Render acknowledgement is authenticated, idempotent, emitted only after render, and drives Contacted without conflating it with TMS state.
10. Timeline append-only/RLS coverage and PII-minimal event assertions.
11. Exact shared-branch-head Phase 0, PostgreSQL/backend, TMS contract, frontend and required aggregate gate runs. Every skipped test is identified; no skipped/mock-only test is counted as proof of a PostgreSQL invariant.

## 5. Consequences

**Positive**
- Customer STOP becomes an enforceable tenant-scoped invariant rather than a mutable conversation flag.
- Duplicate requests and duplicate Actions converge safely without claiming exactly-once external execution.
- The database defines a single serialization point for STOP versus outbound delivery.
- Queue, display, operational TMS acceptance and delivery-rescue metrics remain distinct.
- Session expiry and CSRF are explicit server-enforced properties.

**Trade-offs**
- STOP and send claims serialize per customer, which intentionally limits parallel outbound work for one customer.
- PostgreSQL-backed integration tests are mandatory; SQLite or mock tests cannot prove the locking/RLS invariants.
- A claimed delivery can complete after STOP because it is already in-flight; the product must communicate this limitation honestly.
- Ambiguous TMS outcomes may require human review while customer communication remains suppressed.

**Not authorized by this ADR**
- External messaging providers or provider receipt callbacks.
- Real customer data/messages or production onboarding.
- Production TMS writes or retry-loop activation.
- Selecting an LLM provider or secret manager/KMS; those remain separately gated decisions.
- Any re-opt-in, suppression release, or customer STOP acknowledgement message after STOP.
