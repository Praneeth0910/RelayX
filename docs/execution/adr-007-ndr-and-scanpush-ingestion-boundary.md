# ADR-007 — NDR Polling and Scan-Push Ingestion Boundaries

- **Status:** Proposed for owner review; no Phase 2B ingestion code is authorized by this ADR alone
- **Date:** 2026-12-24
- **Related:** ADR-002, ADR-005, ADR-006, Phase 2 report, TMS integration specification

## Context

Phase 2A is merged through PR #6. It provides a verified GET-only TMS client and offline contracts. Phase 2A deliberately does not persist NDR records, run a polling worker, accept webhooks or create conversations.

The next increment must distinguish three separate identities/contracts:

1. **NDR feed record:** a provider object from the observed `GET /v1/ndr` feed, used to create a canonical `NdrEvent`.
2. **Shipment scan push:** an AWB-level status/timeline notification, used only to enrich a shipment timeline.
3. **TMS action:** a mutation, out of scope until Phase 3 and ADR-002's durable dispatch controls.

These are not interchangeable. A shipment scan is not proof that a new NDR event occurred, and a webhook delivery is not a durable record of every scan.

## Provider documentation reviewed

The following public Delhivery materials were reviewed on 2026-12-24:

- [Webhook Functionality — Delhivery One Developer Portal](https://one.delhivery.com/developer-portal/document/b2c/detail/webhook_functionality): describes shipment-status push at AWB level, separate status and document/POD push configurations, and a setup process in which the client provides account details, endpoint URL and authorization details for Delhivery testing/enabling.
- [Frequently Asked Questions — Delhivery One Developer Portal](https://one.delhivery.com/developer-portal/document/b2c/detail/faq): describes Tracking API as a pull operation; Scan Push as an alternative for receiving scan details; says failed scan pushes are retried immediately and, if the retry also fails, that scan cannot be manually re-pushed and the Track API must be used to recover current status. It also documents up to 50 AWBs per tracking request and up to 750 tracking requests per 5-minute window. **That limit is documented for the Tracking API and must not be assumed to be the custom NDR feed's rate limit.**
- [API Token Generation — Delhivery Help Center](https://help.delhivery.com/docs/api-token-generation): documents account-specific tokens, separate test/production credentials, immediate invalidation of the old token when a new token is generated, and short-lived one-time visibility of the token.

These public pages do **not** publish a cryptographic webhook signature algorithm, a stable scan event ID, replay-window semantics, event ordering guarantees or full retry/acknowledgement contract. The exact account-specific Scan Push requirement document and the custom NDR sandbox contract remain required sources before enabling those paths.

## Decisions proposed

### 1. Separate NDR and shipment-scan pipelines

- Only a validated NDR feed record may create an `NdrEvent`.
- A Scan Push callback is a shipment-status/timeline signal only. It must never create an NDR event, conversation, outbound message or TMS action by itself.
- Treat Scan Push as a latency optimization for shipment timeline enrichment, not as the source of truth. A missed scan must be recoverable from the Track API, subject to the provider's documented pull behavior.
- Do not combine POD/document webhook payloads with status scan payloads; provider documentation describes separate webhook functions.

### 2. Gate NDR persistence on event identity

The Phase 1 schema has:
- `NdrEvent.external_ndr_id` (nullable) and a partial unique index on `(tenant_id, external_ndr_id)`;
- mandatory `dedupe_fingerprint` and `payload_hash`;
- a tenant/shipment composite foreign key;
- `occurred_at` as a required timestamp.

The observed NDR feed includes an `ndr_id` field, but the available evidence does not yet prove its uniqueness scope, stability across polling pages, whether it changes between delivery attempts, or whether an NDR record is updated in place.

Therefore:

- Do not use AWB + reason code + current poll time as a fallback identity.
- Do not persist an NDR row or enqueue conversation work when `ndr_id` is absent, blank or ambiguous.
- Do not treat a payload hash as a provider business event ID. A hash may identify an exact repeated payload for diagnostics, but it cannot prove two semantically distinct delivery attempts are the same event.
- Before persistence is enabled, obtain provider confirmation of `ndr_id` semantics and test repeated attempts, updates, open-to-closed transitions, page overlap and replay.
- Require a valid event timestamp and confirm its timezone/meaning. Do not silently substitute poll time for `occurred_at`.

### 3. Resolve AWB to an existing tenant shipment; never create one implicitly

- `Shipment.awb_lookup_hmac` is a keyed lookup token, not a plaintext AWB index.
- The AWB HMAC key must be a dedicated tenant-scoped secret reference and must not be derived from or reused as the TMS API token.
- A trusted secret/crypto provider must perform the lookup. Raw AWBs may exist transiently in the adapter boundary but must not be logged, stored in generic ingestion JSON, metrics labels or quarantine records.
- If the AWB does not resolve to exactly one shipment under the same tenant, do not create a shipment or NDR row. Route the candidate to a privacy-safe unresolved-reference outcome for operator review.
- Do not introduce a tenant-secret resolver by reading plaintext values from `Tenant.config` or a request header.

### 4. Make NDR persistence and downstream intent atomic

The Phase 1 `OutboxEvent` currently references exactly one Action or Message. It cannot represent a newly ingested NDR event. Before an ingestion worker is enabled, choose and migrate one explicit design:

- extend the outbox aggregate contract to support an `ndr_event_id` with a composite tenant FK and an allow-listed `NDR_INGESTED` / conversation-eligibility event; or
- introduce a dedicated tenant-scoped NDR ingestion outbox/checkpoint table with equivalent dedupe, lease and fencing properties.

In either design, persist the `NdrEvent` and its downstream intent in one database transaction. Do not create the customer conversation directly in the poller. A separate orchestrator must evaluate shipment state, brand policy, consent and contact eligibility.

### 5. Polling traversal must not assume a stable page snapshot

The observed NDR API is page/next-page based. No stable snapshot token, event-time cursor, sort order or `updated_since` guarantee has been established. Inserts/updates while traversing pages can shift page boundaries.

Before a durable checkpoint is chosen, verify:
- page ordering and its stability while new NDRs arrive;
- whether `next_page` is a snapshot cursor or only an integer page;
- whether open/closed feeds overlap and how records move between them;
- whether `ndr_id` remains stable on status/attempt updates;
- whether a time-window filter or modified-since cursor exists.

Until then, do not persist a page number as if it were a lossless cursor. Poll overlap plus idempotent insert may mitigate duplicates but cannot prove there are no omissions when offset pages shift.

### 6. Scan Push authentication and delivery semantics are a separate gate

The public Delhivery pages say clients provide endpoint and authorization details, but they do not specify a cryptographic signature or event ID. Before implementing an enabled receiver, obtain the account-specific requirement document and confirm:

- exact method, content type, header names and how Delhivery stores/sends the configured header;
- whether arbitrary client-provided bearer/custom headers are supported, or a provider-generated signature is used;
- secret provisioning, rotation and revocation procedure;
- dev/prod endpoint and account mapping;
- payload schema/version, event identifier, timestamp and ordering semantics;
- delivery timeout, acknowledgement status codes, retry count/backoff and replay behavior;
- IP allow-listing requirements;
- whether status push excludes customer PII for this account/version.

Never invent an HMAC header, signature algorithm or replay window. If the provider supports only a static configured header, use a dedicated random webhook credential distinct from the TMS API token, store only a secret reference/hash as appropriate, compare in constant time, and keep the endpoint disabled until the tenant binding is verified.

Even after enabled, scan push remains best-effort status enrichment. The provider's FAQ says an immediately retried failed scan may still be missed and must be recovered through Track API. Reconcile; do not assume every scan arrives.

### 7. Rate limiting and worker deployment

- The Phase 2A 24-per-60-second limiter is process-local.
- Do not run multiple poller processes/replicas with the same API key until there is a shared per-key coordinator and a single-flight/lease policy.
- The public Track API limit (50 AWBs/request, 750 requests/5 minutes) applies to that documented tracking endpoint only. It is not evidence for the separate custom NDR feed limit. Keep the observed 30 requests/minute/key limit for the custom NDR sandbox as the current conservative working limit until the account-specific contract says otherwise.
- Phase 2B must separate read throttling from Phase 3 write dispatch; write retries remain governed by ADR-002.

## Required Phase 2B implementation sequence

1. **Contract confirmation:** obtain the NDR feed identity/time/pagination semantics and the account-specific Scan Push requirement document.
2. **Secret and shipment resolution:** define secret-manager interfaces for the TMS key, AWB HMAC key and optional webhook credential. Implement exact tenant-scoped shipment lookup; no implicit shipment creation.
3. **Schema change:** add NDR downstream outbox/checkpoint or a dedicated ingestion outbox; add quarantine for identity/mapping failures using only approved non-PII metadata.
4. **Normalizer:** validate NDR id, reason, timestamp and shipment mapping; produce the canonical NdrEvent input; refuse to manufacture missing identity.
5. **Poller:** one worker per tenant key initially, overlap/reconciliation strategy verified with mutable-page fixtures, atomic insert + outbox, restart and duplicate tests.
6. **Webhook (optional status enrichment):** implement only after the header/auth/replay contract is confirmed. It appends a shipment timeline event only and never creates an NDR event.
7. **End-to-end tests:** poll/webhook overlap, repeated pages, open/closed transitions, missing IDs, unknown AWBs, DB restart, tenant isolation, duplicate/out-of-order callbacks, missed webhook recovery, and privacy canaries.

## Explicit exclusions

- No live provider write or synthetic shipment creation.
- No assumption that a scan push equals an NDR.
- No automatic NDR persistence without confirmed stable identity.
- No plaintext AWB/key storage or logs.
- No multiple poller replicas until distributed rate limiting is in place.
- No conversation creation, outbound message or TMS action from ingestion directly.

## Acceptance gate

This ADR and Phase 2B design remain Proposed until owner review and provider contract evidence are attached. The approved Phase 2A read-only client remains merged and unchanged. Phase 3 remains the first TMS write-capable phase under ADR-002.
