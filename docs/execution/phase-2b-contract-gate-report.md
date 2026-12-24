# RelayX — Phase 2B Ingestion Contract Gate Report

- **Phase:** 2 — TMS integration and NDR event ingestion
- **Increment:** 2B0 — provider-contract and persistence design gate
- **Status:** DESIGN IN PROGRESS; no runtime ingestion code enabled
- **Branch:** phase/2b-ingestion-contract-gate
- **Base main:** 4910d726f3f2b7335f4f082a02c73d4001462c48
- **Phase 2A:** accepted and merged in PR #6
- **Live TMS:** not used; only public provider documentation was reviewed

## 1. Why this gate exists

Phase 2A delivered a read-only TMS client. A durable NDR poller or webhook receiver needs more than a working GET client: it needs a stable event identity, tenant-safe shipment mapping, timestamp semantics, a checkpoint strategy and a transactionally owned downstream intent.

The merged Phase 1 schema is not yet sufficient for that path. NdrEvent has a nullable external ID and required fingerprint/hash fields, while OutboxEvent currently allows only an Action or Message aggregate. A poller cannot safely insert an NDR and atomically enqueue downstream work with the current outbox cardinality.

## 2. Source-derived provider evidence

Public Delhivery materials reviewed on 2026-12-24:

- Webhook Functionality: https://one.delhivery.com/developer-portal/document/b2c/detail/webhook_functionality
  - Describes AWB-level shipment status push.
  - Status and document/POD push functions are separate.
  - Setup requires account details, endpoint URL and authorization details; Delhivery tests the configured endpoint before enabling.
- FAQ: https://one.delhivery.com/developer-portal/document/b2c/detail/faq
  - Tracking API is pull; Scan Push is an alternative for receiving scan details.
  - Failed scan pushes are retried immediately. If the retry also fails, the scan cannot be manually re-pushed and Track API is needed to recover current status.
  - The FAQ documents up to 50 AWBs per Tracking API request and up to 750 Tracking API requests per five-minute window. This is not evidence for the separate custom NDR feed quota.
- API Token Generation: https://help.delhivery.com/docs/api-token-generation
  - Tokens are account-scoped, test and production credentials are separate, and issuing a new token invalidates the old one.

The reviewed public material does not specify a cryptographic webhook signature, stable scan event ID, replay window, event ordering guarantee or complete acknowledgement contract.

## 3. Engineering conclusions

### NDR feed is not Scan Push

Only a validated NDR feed record may create NdrEvent. Scan Push is AWB-level shipment status and may only enrich shipment_timeline_events after the account-specific header/payload contract is confirmed. It must not create an NDR event, conversation, outbound message or TMS action.

### NDR identity must be confirmed

The observed NDR feed contains ndr_id, but its uniqueness scope and stability across repeat attempts, updates and open-to-closed transitions are not established. Do not substitute AWB + reason + poll time or a payload hash as a provider business event ID. Do not persist ambiguous records.

### AWB lookup needs a separate tenant secret

Shipment.awb_lookup_hmac is a keyed lookup. The AWB HMAC key must have its own tenant-scoped secret reference and resolver; it must not be derived from or reuse the TMS API token. The resolver must return exactly one shipment within the same tenant. No implicit Shipment creation is allowed.

### NDR persistence needs a schema change

OutboxEvent currently references exactly one Action or Message. It cannot represent an NDR ingestion event. Before the poller is implemented, decide whether to extend the outbox with a tenant-composite NDR reference or create a dedicated NDR ingestion outbox/checkpoint table. NdrEvent insert and downstream intent must commit atomically.

### Pagination/checkpoint is not solved by page numbers alone

The observed NDR feed uses next_page. Stable ordering, snapshot semantics, updated-since support and open/closed feed overlap have not been confirmed. Offset pages can shift while records change. A page number is not yet a proven lossless checkpoint.

## 4. Phase 2B work sequence

1. Obtain the account-specific NDR feed field/identity/pagination contract and Scan Push requirement document.
2. Confirm ndr_id stability, attempted_at meaning/timezone and open/closed state transition semantics.
3. Choose secret references/resolvers for the TMS API key, AWB HMAC key and optional webhook credential.
4. Design the NDR ingestion outbox/checkpoint migration and RLS/atomicity rules.
5. Implement a normalizer that refuses missing/ambiguous event IDs or timestamps and refuses unresolved/ambiguous AWBs.
6. Implement a single-worker polling path with verified overlap/checkpoint semantics, durable insert + outbox and restart/replay tests.
7. Consider Scan Push only as optional shipment timeline enrichment after auth, event ID/replay, payload and acknowledgement details are confirmed.
8. Add a shared per-key limiter/single-flight coordination before multiple poller processes or replicas are enabled.

## 5. Acceptance criteria

- Provider confirms stable NDR event identity and timestamp/timezone semantics.
- Exactly one tenant shipment is resolved by the approved AWB HMAC resolver; unknown/ambiguous references are quarantined without raw PII.
- NDR insert and downstream intent are atomic under tenant RLS.
- Checkpoint/overlap tests prove no missed records under page mutation and open/closed transitions.
- Duplicate, replay, restart and concurrent-worker tests pass on PostgreSQL.
- Scan Push remains disabled unless its account-specific authorization and delivery contract is implemented and reviewed.
- No customer messaging or TMS writes occur in Phase 2.

## 6. Current disposition

Phase 2A remains ACCEPTED / MERGED. Phase 2B is DESIGN ONLY and blocked on the contract/schema items above. ADR-007 is Proposed for owner review. No webhook receiver, poller, ingestion repository, database migration or external operation has been added by this branch.
