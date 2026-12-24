# RelayX — Current Engineering Status

**Last updated:** 2026-12-24
**Repository:** [Praneeth0910/RelayX](https://github.com/Praneeth0910/RelayX)

## At a glance

| Workstream | Status | Evidence |
|---|---|---|
| Phase 0 baseline and offline hardening | ACCEPTED / MERGED | PRs #2, #3 and #4 |
| ADR-002 — durable action execution | ACCEPTED | Owner-approved; TMS provider experiments A/B/C remain deferred/unverified |
| ADR-004 — canonical conversation states | ACCEPTED | Nine active and three terminal statuses |
| ADR-005 — backend technology and tenant boundary | ACCEPTED | Implemented in Phase 1 |
| Phase 1 backend foundation | ACCEPTED / MERGED | PR #5 merged at fccdc98d0d8a370cee8e87b2483ae19d807e5da1 |
| Phase 1 PostgreSQL/RLS baseline | PASS-CI | Fresh migration, repeated upgrade, Alembic head and RLS tests |
| Phase 2A read-only TMS client | ACCEPTED / MERGED | PR #6 merged at 4910d726f3f2b7335f4f082a02c73d4001462c48 |
| Phase 2A contract suite | PASS-CI | 59 passed, 1 warning, 0 failures on tested head |
| Phase 2B ingestion contract and schema gate | IN PROGRESS — DESIGN ONLY | Branch phase/2b-ingestion-contract-gate; ADR-007 proposed |
| Phase 2B webhook receiver / polling worker | NOT STARTED / BLOCKED | Stable NDR identity, AWB HMAC resolver, outbox ownership, pagination consistency and webhook auth/replay unresolved |
| Phase 3 durable action execution runtime | NOT STARTED | Schema exists; no dispatcher or TMS write path |
| Conversation engine / LLM | NOT STARTED | No customer conversation implementation |
| Frontend / Operations console | NOT STARTED | Scaffolds only |
| 300-case evaluation harness | NOT STARTED | Dataset is documented; no runnable evaluator claimed |
| Live TMS experiments A/B/C | DEFERRED / UNVERIFIED | No external writes or provider-side validation authorized |

## Repository and merge state

- Current main: 4910d726f3f2b7335f4f082a02c73d4001462c48.
- Phase 1: PR #5 merged at fccdc98d0d8a370cee8e87b2483ae19d807e5da1.
- Phase 2A: PR #6 merged at 4910d726f3f2b7335f4f082a02c73d4001462c48.
- PR #6 reviewed head: 67ad00db59b7b3a6971281017f6be0bd2504f1d9.
- PR #6 push/PR and Phase1/Phase0 regression runs on the exact reviewed head all succeeded: 51574000688, 51574002529, 51574002511 and 51574002517.
- Current work branch: phase/2b-ingestion-contract-gate, created directly from main 4910d726f3f2b7335f4f082a02c73d4001462c48.
- The previous phase/2-tms-read-client branch is historical after PR #6 and should not receive new work.

## Phase 1 and Phase 2A delivered

- FastAPI/Pydantic backend, JWT tenant context, request IDs and redaction-aware logging.
- PostgreSQL domain schema, tenant RLS, restricted runtime role and separate migration role.
- Frozen initial migration and durable Action/Attempt/Permit/Outbox foundation.
- Phase 2A GET-only TMS client for NDR pages, shipment snapshots and pincode lookup.
- HTTPS-only origin, redirects disabled, explicit SecretStr API credential, 2 MiB response cap, safe errors, PII-allowlisted DTOs, bounded GET retries, Retry-After, pagination guards and process-local 24/minute limiter.
- HTTPX INFO request-target suppression prevents AWBs and tenant keys appearing in request logs.
- Phase 1: 36 tests. Phase 2A: 59 tests. Both phases are merged and CI-verified.

## Phase 2B — current design gate

Branch: phase/2b-ingestion-contract-gate  
Base: 4910d726f3f2b7335f4f082a02c73d4001462c48  
Proposed ADR: ADR-007 — NDR Polling and Scan-Push Ingestion Boundaries.

The next ingestion stage is not a webhook-first implementation:

- The observed /v1/ndr feed is the only current source intended to create canonical NDR events.
- Delhivery's public Scan Push documentation describes AWB-level shipment status notifications, not NDR reason events. Scan Push must not create an NDR event, conversation or customer contact.
- NDR ndr_id is present in observed records, but stable uniqueness and behavior across delivery attempts/updates remain unverified.
- Shipment.awb_lookup_hmac requires a tenant-scoped HMAC key and trusted resolver; the TMS API token must not be reused as this key.
- Phase 1 OutboxEvent can reference only an Action or Message. It cannot atomically enqueue work for a newly ingested NDR event. Phase 2B needs a reviewed schema change or dedicated NDR ingestion outbox.
- The NDR feed uses page/next_page; stable ordering/snapshot behavior under concurrent updates is unknown.
- Scan Push authorization header, webhook event ID, replay, ordering and acknowledgement semantics require the account-specific requirement document and POC confirmation.
- The Phase 2A limiter is process-local. A shared per-key limiter/single-flight policy is required before multiple polling replicas run.

No Phase 2B webhook receiver, poll worker, database ingestion, checkpoint, customer message or TMS write has been implemented in this branch.

## Official provider evidence reviewed

- [Delhivery One Webhook Functionality](https://one.delhivery.com/developer-portal/document/b2c/detail/webhook_functionality): endpoint/auth details are configured with Delhivery; status and document/POD webhook functions are separate.
- [Delhivery One FAQ](https://one.delhivery.com/developer-portal/document/b2c/detail/faq): Scan Push is a shipment scan/status feed; failed pushes are retried immediately, and a scan still missed after retry must be recovered through Track API. The FAQ's 50-AWB / 750-requests-per-5-minutes limit applies to Tracking API, not the custom NDR feed.
- [Delhivery API Token Generation](https://help.delhivery.com/docs/api-token-generation): tokens are account-scoped; issuing a new token invalidates the old one, and token display is time-limited.

The public pages reviewed do not specify a cryptographic webhook signature algorithm, stable scan event ID or replay window. Obtain the account-specific webhook requirement document before implementing a receiver.

## Next acceptance gates

1. Confirm ndr_id uniqueness/stability and attempted_at timezone/meaning from the NDR feed contract or provider POC.
2. Define dedicated tenant TMS API and AWB HMAC secret references, rotation and trusted resolver interface.
3. Design shipment lookup outcomes for exactly one match, no match and ambiguity without logging/persisting raw AWBs.
4. Design the schema migration to extend outbox ownership for NDR events or add a dedicated ingestion outbox, proving NDR insert plus downstream intent atomicity.
5. Define polling overlap/checkpoint behavior for mutable offset pages and prove no omissions/replay.
6. Obtain the Scan Push requirement document and confirm authorization header support, event identity, replay/order, retry/ack and payload version. Keep Scan Push separate from NDR creation.
7. Add PostgreSQL migration/RLS/replay/restart/duplicate tests before enabling a worker.

Phase 2B remains a design gate until these contracts are approved. No TMS write is part of Phase 2. Phase 3 remains the first write-capable phase under ADR-002.
