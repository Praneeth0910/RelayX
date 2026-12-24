# ADR-007 — Webhook Trust, NDR Event Identity, and Durable Ingestion

- **Status:** ACCEPTED FOR INTERNAL PHASE 2B CORE — provider-facing webhook/poll adapters remain gated
- **Date:** 2026-12-24
- **Related:** ADR-002, ADR-004, ADR-005, ADR-006, `docs/tms-integration-spec.md`, `docs/database-schema.md`

## Context

PR #6 merged the read-only TMS transport and offline contract suite. PR #7 merged the reviewed Phase 2B design preflight into main at 12f176949e3420c8e4b6f3b78cfbd3e129a3c0b7. On 2026-12-24, the owner explicitly approved this contract and authorized implementation of the internal durable-ingestion core. It provides GET-only NDR page, shipment snapshot, and pincode methods with bounded retries, pagination guards, a process-local per-key limiter, PII-minimal DTOs, and a bounded response body. It does not implement webhooks, persistent polling, secret resolution, or event ingestion.

The Phase 1 schema already contains `ndr_events`, including nullable `external_ndr_id`, a non-null `dedupe_fingerprint`, source, payload hash, and a tenant/shipment/fingerprint uniqueness constraint. It also contains `outbox_events`, but that table intentionally requires exactly one of `action_id` or `message_id`. It is therefore not a valid ingestion queue for an NDR event.

The provider documentation currently establishes a page-number feed and describes a webhook endpoint, but it does not establish signature/authentication details, a stable webhook event ID, stable ordering/snapshot semantics for pagination, or replay/acknowledgement behavior. Those must not be invented.

## Accepted core decisions and provider-specific gates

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

The diagram shows the target flow. PR #8 implements only the tenant-scoped persistence transaction and its event/receipt/outbox writes. It does not implement the provider authenticator, cursor, tenant resolver, quarantine vault, source acknowledgement, webhook route, or downstream worker.

## Required provider/owner answers before enabling webhook or polling adapters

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
| Atomic queueing | New ingestion outbox schema, tenant RLS, grants, transaction/replay tests | MERGED IN PR #8; validation follow-ups #9/#10 pending |

## Acceptance tests required

- Valid and invalid webhook signatures, tampered raw body, unknown/disabled endpoint, tenant spoofing, stale timestamp, replay, secret rotation, and provider acknowledgement behavior.
- Webhook/poll same-event overlap, duplicate delivery, duplicate provider NDR ID with conflicting payload, fallback fingerprint stability, fingerprint-key rotation, and missing identity-critical fields.
- Concurrent duplicate ingestion under PostgreSQL unique constraints; exactly one canonical NDR event and one work item, with all source receipts retained.
- Database failure before commit produces no success acknowledgement or advanced poll checkpoint; crash after commit safely redelivers without duplicate work.
- Tenant RLS tests prove cross-tenant event and outbox isolation using the restricted runtime role.
- PII canary tests prove raw AWB, name, phone, address, courier remark, API key, signing secret, and raw payload are absent from logs, errors, normal event tables, and outbox payloads.
- Pagination mutation/snapshot tests demonstrate the stated completeness bound. If the provider offers no stable cursor, the residual loss risk is quantified and explicitly accepted before enabling polling.
- Multi-process shared rate-limit tests demonstrate that total requests across workers stay below the per-key provider ceiling.

## Owner authorization and implementation scope — 2026-12-24

The owner reviewed ADR-007 and explicitly authorized Phase 2B implementation. The authorization covers the internal durable-ingestion core: version-aware tenant-scoped identity helpers, an append-only observation receipt ledger, a dedicated NDR ingestion outbox, tenant RLS and least-privilege grants, and a transaction-owned persistence service. This implementation is isolated on phase/2b-durable-ingestion-core and submitted as PR #8.

The authorization does not establish any provider-specific fact in the unanswered-gates table. Provider adapters must remain disabled until their external contract and security evidence are supplied and tested. The persistence service may only be called after a trusted adapter authenticates the source, resolves tenant binding, normalizes allow-listed fields, and matches the shipment. The caller owns transaction commit; source acknowledgement or poll checkpoint advancement must happen only after commit.

## Consequences and gate

- **Internal core:** authorized, merged via PR #10, and validated on its exact tested head `bfe56029e5e6fbb376f434784ea4a2bf9a4f9038` (78 PostgreSQL/backend tests, 69 Phase 2 tests, Phase 0 Ubuntu/Windows all passed).
- **Webhook adapter:** BLOCKED pending provider authentication/signature, replay/acknowledgement and trusted endpoint-to-tenant evidence. No public route is exposed.
- **Polling adapter:** BLOCKED pending a provider-backed stable cursor/snapshot or a measured, owner-accepted completeness bound; shared per-key rate limiting and a single-poller lease are also required.
- **Secret resolution and PII retention:** remain open provider/security gates. No plaintext secrets or raw payload storage are introduced by the core.
- This ADR does not authorize live TMS calls, webhook registration, synthetic shipment creation, production credentials, customer messages, or TMS writes.
- Phase 3 remains the first write-capable phase and must satisfy ADR-002.


## Merge and validation exception — 2026-12-24

- PR #8 merged the internal core at `5e559456e6ec00a554a82a7d8517841ad55bc949`. Its backend workflows compiled but failed Ruff import ordering before formatter, unit tests, or migrations ran. Phase 0 offline checks passed.
- PR #9 merged head `2a575daaacaf8be7468302d7d121f8ffc12d1a79`; Ruff lint passed, but Ruff format failed in seven files, so migration and test steps still did not execute.
- PR #10 is open against main to apply the exact formatter corrections. Its tested head is `b7a3c536ec7de3febae10c37b498023dc7bfafc4`; Phase 1/PostgreSQL and Phase 2 workflows have been queued. This ADR does not mark the core accepted until those exact-head checks pass.
- The repository does not currently enforce branch protection, which allowed PR #8 and PR #9 to merge with failing checks. Before the next merge, require green checks or enable required status checks through an owner-approved repository setting change.
- The persistence candidate currently accepts `POLL` only. The receipt schema allows `WEBHOOK` for the future adapter, but no webhook event can currently be passed through the service.


## PR #10 merge confirmation — 2026-12-24

PR #10 was merged by the owner at 12:10:25 UTC. Main merge commit: `f3ee0d4db03171a6b8e996939e0ae45e50a465e1`. Tested PR head: `bfe56029e5e6fbb376f434784ea4a2bf9a4f9038`.

Verified checks:
- PostgreSQL/backend run [51581797798](https://github.com/Praneeth0910/RelayX/actions/runs/51581797798): fresh migration, repeat-upgrade, Alembic head, RLS, compile, Ruff and 78 tests passed; one existing deprecation warning.
- Phase 2 run [51581797844](https://github.com/Praneeth0910/RelayX/actions/runs/51581797844): 69 tests passed, one warning.
- Phase 0 run [51581797799](https://github.com/Praneeth0910/RelayX/actions/runs/51581797799): Ubuntu and Windows passed.

## Outbox lifecycle implementation direction

The existing NDR outbox status, owner, expiry, attempts and fencing token fields support an internal lease lifecycle without another migration. The next increment uses database-clock lease comparisons, row-level `FOR UPDATE SKIP LOCKED`, monotonic fencing, owner/token/expiry-checked completion, capped exponential retry, and dead-letter handling. Each operation requires an active caller transaction and exact tenant RLS context; it never commits. This is internal queue state only, not a worker consumer or an authorization to send messages or perform TMS operations.


## Outbox lease lifecycle — current validation state

PR #11 added lease/fencing/retry/dead-letter helpers and PostgreSQL tests, but its merged head `21709a663c31ea80c5f259eceb9875ae3adb3991` did not pass Ruff format. Both backend workflows stopped before new tests or migrations; PR #11 is therefore not evidence that the lifecycle works correctly. PR #12 carries the exact formatter patch on head `47b330753e50b8ad49e2542bd2851a45a89a5877`; its fresh PostgreSQL and Phase 2 checks were queued. Keep this increment unaccepted until those checks pass.


## Outbox lease lifecycle — validation exception and current gate

The internal lease/recovery functions were merged in PR #11 (`11ae270bb7af1fe2e546041cb2571289684b260e`) and formatting corrections in PR #12 (`a83f9ce64e3510085d04a1bc927ee4a1e4a5b815`). Their backend workflows failed Ruff format before database or unit tests ran. PR #13 carries the remaining single-blank-line correction and is the active validation gate. Do not treat the lease lifecycle as accepted until exact-head PostgreSQL, Phase 2 and Phase 0 workflows pass.


## Outbox lease/recovery — exact-head validation passed

PR #13 exact head `89aacbaf7d5cd7b71219a1ff2c1d10a487091ff7` passed PostgreSQL/backend 82 tests (one warning), Phase 2 69 tests (one warning), and Phase 0 Ubuntu/Windows. PostgreSQL CI included fresh migration, repeat-upgrade, Alembic head, RLS and the new lease/recovery tests. PR #13 remains open for owner review; it has not been merged. No worker/consumer is enabled.


## Public Delhivery documentation review — source adapters remain gated — 2026-12-24

Public official documentation reviewed:
- [B2C Webhook Functionality](https://one.delhivery.com/developer-portal/document/b2c/detail/webhook_functionality) describes AWB-level shipment-status scan push and document push as separate configurations. It says the client supplies endpoint URL and authorization details through a requirement document, followed by provider technical testing before production release.
- [B2C NDR API](https://one.delhivery.com/developer-portal/document/b2c/detail/ndr-api) describes an asynchronous NDR action API that returns a UPL/request ID for RE-ATTEMPT or PICKUP_RESCHEDULE, plus a GET status lookup by that UPL ID.
- [Client Developer Portal](https://help.delhivery.com/home/docs/client-developer-portal-1) directs users to authenticated Delhivery One for detailed API request/response contracts and test execution.
- [API Token Generation](https://help.delhivery.com/docs/api-token-generation) and [B2C FAQ](https://one.delhivery.com/developer-portal/document/b2c/detail/faq) describe account/environment-specific API tokens. The public NDR example uses `Authorization: Token`.

The public material reviewed does not specify a webhook signature algorithm, signed-byte format, timestamp/nonce replay policy, stable delivery/event ID, redelivery/acknowledgement guarantee, or stable cursor for the repository's local page-number NDR feed. The public NDR action API is not evidence for an NDR read-feed contract.

The repository's `docs/tms-integration-spec.md` describes a CloudFront base URL, Bearer token and page-number NDR read feed. This may be a project-specific proxy or sandbox wrapper; the public documentation does not establish its provenance or mapping. Preserve the Phase 2A client unchanged until the owner/account POC confirms the service's identity and provides its current OpenAPI contract.

**Disposition:** webhook and polling source adapters remain BLOCKED. Do not guess authentication, event identity, replay behavior, pagination completeness or secret resolution. See [provider-contract evidence report](phase-2b-provider-contract-evidence.md).


## Tenant-scoped poll ingestion callback — implementation update — 2026-12-24

PR #19 implements the local AWB-HMAC shipment resolver and callback boundary described in this ADR. It uses Shipment.awb_lookup_hmac under the exact tenant RLS context, constructs the NDR fallback fingerprint from the opaque AWB token + reason code + attempt number + timezone-aware attempted_at, and delegates all durable writes to record_ndr_event in a caller-owned transaction.

The sandbox ndr_id remains excluded from NdrIngestionCandidate.external_ndr_id because the pack demonstrates uniqueness in its poll seed but does not establish that the same identifier is stable and reused across webhook and poll representations. The poller therefore admits records based on the fallback identity fields rather than requiring a provider ID.

The TenantNdrKeyResolver is an injected protocol boundary only. No concrete KMS/secret manager exists yet. It must resolve an AWB lookup key separately from the versioned fingerprint keyring. The schema does not store an AWB lookup-key version; keep that key stable for existing shipments until an explicit reindex/rotation migration is reviewed.

Still gated: production polling, snapshot/watermark completeness, shared per-key throttle and single-poller lease, tenant TMS-secret resolution, shipment provisioning/encryption/reindexing, downstream conversation consumer, and webhook registration. The local full-page sweep is not a lossless snapshot under concurrent feed mutation.


## Per-tenant poll composition — implementation update — 2026-12-24

PR #21 adds a one-invocation poll_tenant_ndr_feed composition function. It accepts a pre-authenticated, read-only page reader and the trusted tenant binding, creates the existing transaction-scoped AWB-HMAC ingestion callback, and hands that callback to the page-one sweep. The outbound TMS API credential and the NDR identity keyring are separate injected dependencies.

The function does not instantiate a TMS client from Tenant.tms_secret_ref, start a scheduler, coordinate multiple poller replicas, or claim a lossless snapshot. It can only ingest AWBs already present as tenant-scoped Shipment rows with an HMAC generated using the same stable lookup key. Shipment provisioning, encryption and AWB-key reindex/rotation remain separate design gates.