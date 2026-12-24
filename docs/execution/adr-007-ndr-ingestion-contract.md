# ADR-007 — Webhook Trust, NDR Event Identity, and Durable Ingestion

- **Status:** PROPOSED — Phase 2B design preflight only; not accepted for runtime implementation
- **Date:** 2026-12-24
- **Related:** ADR-002, ADR-004, ADR-005, ADR-006, `docs/tms-integration-spec.md`, `docs/database-schema.md`

## Context

PR #6 merged the read-only TMS transport and offline contract suite. It provides GET-only NDR page, shipment snapshot, and pincode methods with bounded retries, pagination guards, a process-local per-key limiter, PII-minimal DTOs, and a bounded response body. It does not implement webhooks, persistent polling, secret resolution, or event ingestion.

The Phase 1 schema already contains `ndr_events`, including nullable `external_ndr_id`, a non-null `dedupe_fingerprint`, source, payload hash, and a tenant/shipment/fingerprint uniqueness constraint. It also contains `outbox_events`, but that table intentionally requires exactly one of `action_id` or `message_id`. It is therefore not a valid ingestion queue for an NDR event.

The provider documentation currently establishes a page-number feed and describes a webhook endpoint, but it does not establish signature/authentication details, a stable webhook event ID, stable ordering/snapshot semantics for pagination, or replay/acknowledgement behavior. Those must not be invented.

## Proposed decisions

### 1. One normalized ingestion boundary

Webhook and polling adapters must converge on one service boundary:

1. Authenticate the source and resolve the tenant using a trusted integration binding.
2. Validate a bounded provider payload and map only explicitly approved fields into a typed provider DTO.
3. Normalize to a canonical, PII-minimized NDR envelope.
4. Resolve the shipment using a tenant-scoped keyed AWB lookup; never use a caller-supplied tenant ID as authority.
5. Derive a stable event identity and source receipt identity.
6. In one tenant-scoped database transaction, persist the NDR event, an ingestion receipt, and a durable ingestion-work item.
7. Acknowledge a webhook only after the transaction commits, subject to the provider's verified acknowledgement contract.

The webhook and poll adapters must not contain separate deduplication or persistence logic. A webhook receipt and a poll observation of the same NDR must converge on the same canonical event identity.

### 2. Webhook trust is provider-specific and fail-closed

Do not enable a webhook route until the provider contract establishes all of the following:

- Signature or equivalent authentication mechanism, including the exact signed bytes, algorithm, key format, and canonicalization rules.
- Timestamp/nonce behavior and the permitted clock-skew window, if present.
- A stable delivery/event identifier or documented replay identity.
- Tenant binding and endpoint-registration semantics.
- Retry schedule, timeout behavior, and which HTTP acknowledgements cause redelivery.
- Whether event ordering is guaranteed and whether provider retries preserve the original body and delivery ID.

A tenant ID in an unverified header or JSON body is untrusted. Resolve an opaque endpoint binding through a trusted control-plane resolver before opening a tenant-scoped RLS transaction. Do not add a public tenant selector or expose a cross-tenant lookup endpoint to the application role.

The route must remain disabled or return a non-success response until the authenticator and tenant resolver are configured. Do not accept unsigned webhooks as a temporary fallback.

### 3. Separate TMS API credentials from webhook signing secrets

`Tenant.tms_secret_ref` is an opaque reference for the outbound TMS API credential. It is not implicitly the webhook signing secret.

Introduce a `TenantSecretResolver` abstraction backed by an approved secret manager/KMS integration. The resolver must return a `SecretStr`-style value plus non-secret version metadata. It must support explicit rotation/version handling, fail closed on missing or disabled references, and never log or persist secret bytes. Do not add a plaintext environment/global credential fallback.

Webhook endpoint binding and webhook signing-key resolution are separate from the tenant's outbound TMS API credential. The selected secret manager and ownership/rotation process are still a decision gate.

### 4. Stable event identity is not the same as payload equality

Identity priority:

1. Use `external_ndr_id` only after the provider confirms that it is stable, unique within the tenant's integration scope, and reused consistently across webhook and polling representations.
2. Where that ID is absent, use a versioned, tenant-scoped HMAC fingerprint over a canonical tuple of provider-stable event fields. Candidate fields are the tenant's keyed AWB lookup token, reason code, attempt number, and provider event/attempt timestamp. The tuple is only valid after the provider confirms normalization and stability semantics.
3. If the fields needed for a trustworthy fallback identity are missing or unstable, do not guess or silently merge events. Quarantine using a separately approved encrypted/TTL design or reject according to verified provider retry semantics.

The existing `dedupe_fingerprint` column is the right storage shape, but the implementation needs a key-version strategy. Rotation must not cause an old event to be reinserted under a new fingerprint. Either retain versioned HMAC keys and compare all active versions during the migration window, or add an explicit fingerprint-key-version field and a reviewed migration.

A content/payload hash is evidence of the normalized representation; it is not the event identity. If an existing external ID arrives with conflicting normalized fields, preserve the original event, append a conflict receipt, and route for review. Do not overwrite the accepted event or dedupe distinct attempts solely because their payloads look similar.

### 5. PII minimization and retention

- Do not persist the raw TMS response or raw webhook body in ordinary application tables, logs, traces, exception messages, or the ingestion outbox.
- AWB is used in memory to compute the tenant-scoped lookup HMAC. Persist it only in the existing encrypted shipment representation if an approved shipment creation/update flow exists; never add plaintext AWB to `ndr_events`.
- Customer name, phone, and address are excluded from the Phase 2 ingestion projection.
- `courier_remark_redacted` remains null/dropped in the first ingestion release until a deterministic redactor has explicit regression coverage for phone numbers, addresses, URLs, secrets, and multilingual text. A generic regex or an LLM-only redactor is not sufficient.
- Store only the allow-listed normalized NDR fields, a hash of that normalized representation, source metadata, and opaque references.
- Any quarantine of unresolved AWB/identity cases requires field-level envelope encryption, narrow access, retention TTL, and a deletion/replay runbook. Without those controls, do not retain the raw event to make retry convenient.

### 6. Use a dedicated ingestion outbox

Do not repurpose Phase 1's `outbox_events` in its current form: its XOR constraint requires an Action or Message aggregate, and an NDR event is neither.

Add a dedicated tenant-scoped `ndr_ingestion_outbox` (or an equivalently explicit generic domain-event outbox) in a new forward migration. It should contain an NDR-event reference, event type, stable dedupe key, minimal versioned payload reference, status, availability time, attempts, lease owner/expiry, fencing/version metadata, and timestamps. Apply RLS ENABLE + FORCE, the tenant policy, least-privilege grants, indexes, and recovery constraints in the same reviewed migration.

The transaction must insert/update no raw provider payload: it atomically inserts the canonical `ndr_events` row, an append-only `ndr_ingestion_receipts` record, and one ingestion-outbox work item. Duplicate event receipts link to the existing NDR event and do not create a second work item. Conversation creation is a downstream consumer and remains gated by the later conversation phase; Phase 2B must not send customer messages.

### 7. Polling completeness and rate limiting are hard prerequisites

The current observed list contract provides `page`, `per_page`, `next_page`, and `total`. It does not establish a snapshot token, stable ordering, `updated_since` watermark, or immutable cursor. A changing page-number feed can shift while a scan is in progress; following `next_page` correctly does not by itself prove that a poll retrieved every event.

Before claiming reliable recovery from dropped webhooks, obtain a provider-backed contract for a stable snapshot/cursor/watermark or document a bounded reconciliation strategy with measurable completeness limits and an explicit accepted residual risk. Until then, do not enable a production polling worker or claim lossless ingestion.

The Phase 2A limiter is process-local. Multiple workers or replicas sharing a TMS key require a shared per-key rate-limit coordinator and a single-active-poller lease. Select Redis, PostgreSQL coordination, or another shared backend only after deployment/operational requirements are reviewed; do not silently assume the existing in-memory limiter is distributed.

## Proposed persistence/processing sequence

```mermaid
flowchart TD
    W[Webhook delivery] --> A[Provider authenticator]
    P[Poll observation] --> B[Verified poll cursor/snapshot]
    A --> T[Trusted tenant integration binding]
    B --> T
    T --> N[Typed allow-listed DTO]
    N --> C[Canonical normalizer]
    C --> I[Versioned event identity]
    I --> S[Shipment lookup by tenant AWB HMAC]
    S --> X{Identity and mapping trusted?}
    X -->|No| Q[Fail closed / approved encrypted quarantine]
    X -->|Yes| D[One tenant-scoped DB transaction]
    D --> E[NDR event + source receipt + ingestion outbox]
    E --> K[Commit]
    K --> R[Webhook acknowledgement or poll checkpoint]
    E --> O[Downstream ingestion worker]
```

The diagram is a proposed design. It does not claim that a provider authenticator, cursor, tenant resolver, quarantine vault, or worker exists.

## Required provider/owner answers before runtime implementation

| Gate | Evidence required | Current state |
|---|---|---|
| Webhook authentication | Provider spec or redacted signed fixture proving signature inputs and verification | UNVERIFIED |
| Tenant binding | Trusted endpoint registration/lookup semantics | UNVERIFIED |
| Webhook replay/ack | Stable delivery ID, timestamp/replay rules, retry and acknowledgement matrix | UNVERIFIED |
| External NDR identity | Stability and uniqueness of `ndr_id` across polling and webhook paths | UNVERIFIED |
| Fallback identity | Provider-confirmed stable fields and HMAC key-version/rotation policy | UNVERIFIED |
| Tenant secrets | Selected secret manager, reference semantics, rotation and resolver permissions | NOT IMPLEMENTED |
| PII retention | Approved allow-list, AWB lookup/encryption path, courier-remark handling, quarantine TTL | PROPOSED |
| Poll completeness | Snapshot/cursor/watermark or owner-accepted bounded overlap/reconciliation contract | UNVERIFIED |
| Shared throttling | Multi-process coordinator and single-poller lease design | NOT IMPLEMENTED |
| Atomic queueing | New ingestion outbox schema, tenant RLS, grants, transaction/replay tests | NOT IMPLEMENTED |

## Acceptance tests required

- Valid and invalid webhook signatures, tampered raw body, unknown/disabled endpoint, tenant spoofing, stale timestamp, replay, secret rotation, and provider acknowledgement behavior.
- Webhook/poll same-event overlap, duplicate delivery, duplicate provider NDR ID with conflicting payload, fallback fingerprint stability, fingerprint-key rotation, and missing identity-critical fields.
- Concurrent duplicate ingestion under PostgreSQL unique constraints; exactly one canonical NDR event and one work item, with all source receipts retained.
- Database failure before commit produces no success acknowledgement or advanced poll checkpoint; crash after commit safely redelivers without duplicate work.
- Tenant RLS tests prove cross-tenant event and outbox isolation using the restricted runtime role.
- PII canary tests prove raw AWB, name, phone, address, courier remark, API key, signing secret, and raw payload are absent from logs, errors, normal event tables, and outbox payloads.
- Pagination mutation/snapshot tests demonstrate the stated completeness bound. If the provider offers no stable cursor, the residual loss risk is quantified and explicitly accepted before enabling polling.
- Multi-process shared rate-limit tests demonstrate that total requests across workers stay below the per-key provider ceiling.

## Consequences and gate

- Phase 2B implementation is **BLOCKED** until provider-dependent gates are evidenced or the owner explicitly accepts a bounded residual risk in writing.
- This ADR authorizes design and offline contract preparation only. It does not authorize live TMS calls, webhook registration, synthetic shipment creation, production credentials, customer messages, or TMS writes.
- Phase 3 remains the first write-capable phase and must satisfy ADR-002.
- Review this proposal with the owner and update the decisions/unknowns before writing the Phase 2B migration or enabling either ingestion source.
