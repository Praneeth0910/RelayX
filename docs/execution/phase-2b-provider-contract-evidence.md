# RelayX — Phase 2B Provider-Contract Evidence Report

- **Phase:** 2 — TMS integration and NDR ingestion
- **Increment:** Public Delhivery contract reconciliation
- **Status:** PUBLIC-DOCUMENT REVIEW COMPLETE; ACCOUNT-SPECIFIC ADAPTER GATES BLOCKED
- **Reviewed:** 2026-12-24
- **Base main:** `47621e3552b594a7d50ac24efce6614d6e5840d4`
- **Branch:** `phase/2b-provider-contract-evidence`
- **External API calls:** none; research only

## 1. Executive finding

The internal Phase 2B persistence and outbox lease/recovery increments are merged and CI-validated. The next step is not to activate the webhook or poller yet. Public Delhivery documentation does not establish all account-specific source contracts that RelayX needs.

A material interface mismatch exists between the repository's local TMS specification and the publicly visible Delhivery B2C documentation:

- RelayX local spec: CloudFront host, Bearer authorization, GET page-number NDR feed (`/v1/ndr?status=open&page=...`) and project-specific `next_page` pagination.
- Public Delhivery B2C NDR docs: an asynchronous NDR action API returning a UPL/request ID for RE-ATTEMPT/PICKUP_RESCHEDULE, plus a separate GET status lookup by UPL ID.
- Public Delhivery webhook docs: AWB-level shipment scan push and document push, configured through separate webhook requirements.

The CloudFront service may be an intentional proxy or test harness that normalizes Delhivery into the local interface. Public material does not identify its provenance. Do not replace the local contract or assume equivalence without the owner/account POC's confirmation.

## 2. What public official documentation establishes

### 2.1 B2C webhook configuration

Delhivery's public [Webhook Functionality documentation](https://one.delhivery.com/developer-portal/document/b2c/detail/webhook_functionality) states that B2C webhooks can push shipment-status scans and document updates. Scan Push and Document Push are separate webhook configurations. The client supplies its account, endpoint URL and authorization details via the Webhook Requirement Document. Delhivery tests the status push and releases it to production after successful testing. Additional data or a custom payload can be mapped based on client requirements.

This establishes a provider-managed configuration/test process. It does not, in the public material reviewed, establish:
- cryptographic request signatures/HMAC algorithm or signed-byte canonicalization;
- timestamp or nonce validation and replay window;
- stable webhook delivery/event ID;
- delivery retries, duplicate policy, ordering guarantee, or acknowledgement semantics;
- whether a delivery failure is retried or permanently dropped.

The public [Client Developer Portal overview](https://help.delhivery.com/home/docs/client-developer-portal-1) directs clients to authenticated Delhivery One to read detailed API request/response contracts and execute staging tests. Account-specific documentation is therefore required before implementation.

### 2.2 Public NDR API is an action API, not a read-feed specification

The public [B2C NDR API page](https://one.delhivery.com/developer-portal/document/b2c/detail/ndr-api) describes an asynchronous NDR action API:
- the request submits a waybill and an action;
- the response returns a UPL/request ID;
- the GET NDR Status API is called with that UPL ID;
- documented action values include RE-ATTEMPT and PICKUP_RESCHEDULE.

This is not evidence for the local page-number NDR read feed. It is also not authorized for use by this Phase 2B work; it is an external action path and remains outside the current scope.

### 2.3 Authentication/token observations

The public [API Token Generation guide](https://help.delhivery.com/docs/api-token-generation) and [B2C FAQ](https://one.delhivery.com/developer-portal/document/b2c/detail/faq) describe client/account-specific tokens and environment separation. The NDR example uses an `Authorization: Token` header. The local RelayX spec instead documents Bearer authorization against the CloudFront host.

Do not change the Phase 2A client based on this apparent difference until the CloudFront host's role is confirmed. A proxy can intentionally expose a different auth scheme and API shape. If direct Delhivery integration is intended, reconcile that contract in a separately reviewed change.

## 3. Comparison: local RelayX interface vs. public Delhivery material

| Contract area | RelayX local spec | Public Delhivery B2C material | Disposition |
|---|---|---|---|
| API host | CloudFront distribution host | Public docs expose Delhivery B2C portal/API docs | CloudFront provenance needs owner confirmation |
| Auth header | Bearer | Public NDR example uses Token | Do not infer equivalence |
| NDR read | GET page-number feed | Public NDR page describes action API and UPL status lookup | Read-feed contract unresolved |
| Webhook | Local spec lists a webhook-registration endpoint | AWB-level scan push configured through a requirement document | Exact payload/auth/delivery semantics unresolved |
| Stable event ID | Optional `ndr_id` in local normalized DTO | Public material reviewed does not define a delivery/event ID | Do not assume `ndr_id` is stable |
| Pagination completeness | `page`, `per_page`, `next_page` | Public docs reviewed do not define a stable NDR cursor/snapshot | Polling remains disabled |
| Retry/ack | Local behavior not provider-verified | Public webhook overview reviewed does not define it | No acknowledgement/retry assumption |

## 4. Required provider/owner evidence

Before a webhook receiver or poller is enabled, obtain and record:

1. **Interface provenance:** Is `https://d2fx6o52qv8n2b.cloudfront.net` the official RelayX sandbox proxy, a test harness, or a direct provider endpoint? Who owns it? Supply its latest OpenAPI/spec and environment mapping.
2. **Webhook requirement:** The account-specific Scan Push Webhook Requirement Document, exact endpoint headers, auth scheme, test payloads, required HTTP response, response-time limit, and Delhivery's test/release checklist.
3. **Webhook trust:** Is there a signature? If yes, exact algorithm, raw-body signing format, key distribution/rotation and timestamp/nonce semantics. If not, confirm the accepted network controls or static authorization-header model, secret rotation, IP ranges and failure response behavior.
4. **Delivery semantics:** Stable delivery/event ID, retry schedule, max attempts, replay/manual redelivery, duplicate behavior, event ordering, timeout and acknowledgement requirements.
5. **NDR source/read contract:** Whether a dedicated NDR feed exists for this account; endpoint and response schema; stable event identifiers; pagination cursor/snapshot/watermark; ordering guarantees; rate limits and backfill semantics.
6. **Field stability:** Authoritative definitions for AWB, NDR reason, attempt number, timestamps, status codes and any field approved for fallback event identity. Confirm whether a custom webhook payload can include a stable event identifier.
7. **Secrets:** Tenant/account binding and secret-manager reference for outbound API credentials; separate inbound webhook authorization material where applicable; rotation and revocation behavior.

## 5. Engineering decisions

- Keep current Phase 2A GET client unchanged until the local CloudFront host and its OpenAPI contract are confirmed.
- Keep the persistence service's candidate source restricted to POLL; do not accept WEBHOOK candidates before the webhook trust adapter exists.
- Keep webhook route and polling worker disabled.
- Do not claim a page-number feed is complete merely because `next_page` reaches null. Require provider snapshot/cursor semantics or a quantified, owner-accepted bounded-overlap strategy.
- Do not compose fallback identity from fields that are not provider-confirmed stable.
- Keep outbound API credentials and inbound webhook authorization secrets logically separate.
- Do not use the public NDR action API in this phase. Phase 3 is the first TMS-write-capable stage and remains separately gated by ADR-002 and owner approval.

## 6. Safe next implementation sequence

1. Reconcile the CloudFront host and local schema with account-specific OpenAPI documentation.
2. Implement the secret-resolver contract only after the secret store and tenant/account mapping are specified.
3. Implement a webhook receiver behind a disabled feature flag only after exact authentication, tenant binding, replay and acknowledgement contracts are documented and tested.
4. Implement a poller only after a complete read source and stable cursor/overlap bound are established, plus shared per-key rate limiting.
5. Run account-approved staging tests with synthetic shipments only; no production operations.

## 7. Sources

- [Delhivery B2C Webhook Functionality](https://one.delhivery.com/developer-portal/document/b2c/detail/webhook_functionality)
- [Delhivery B2C NDR API](https://one.delhivery.com/developer-portal/document/b2c/detail/ndr-api)
- [Delhivery Client Developer Portal](https://help.delhivery.com/home/docs/client-developer-portal-1)
- [Delhivery API Token Generation](https://help.delhivery.com/docs/api-token-generation)
- [Delhivery B2C FAQ](https://one.delhivery.com/developer-portal/document/b2c/detail/faq)


## Supplied hackathon pilot pack v1.1 — contract and data now available

On 2026-12-24 the owner supplied the Dellivery pilot pack ZIP. This is the primary source for the hackathon deployment scope and supersedes the assumption that the project must wait for separate account-specific correspondence.

The archive README states:
- Sandbox origin: https://d2fx6o52qv8n2b.cloudfront.net
- Sandbox documentation is served from the origin root.
- A sandbox key is created with POST /v1/sandbox/tenants.
- Every key receives its own copy of the 2,000 NDR seed events, with key-specific AWB/NDR ID prefixes and fresh attempt times.

The supplied client brief defines the pilot targets and constraints: contact every NDR customer within 30 minutes in their language; support reattempt, address correction and prepaid; do not expose customer phone numbers or addresses to third-party AI logs; honour STOP; do not offer refunds, discounts or free delivery; and permit reattempt dates from today through three days ahead, excluding Sundays.

The kickoff transcript adds implementation facts for this sandbox: NDR polling is paginated at 50 records per page; a webhook exists but may drop events, so polling remains necessary; rate limit is 30 requests/minute/key; transient 500 responses occur; and write requests must carry Idempotency-Key because the sandbox does not deduplicate writes without it.

The repository TMS integration spec records the sandbox routes, payloads and response observations used by the Phase 2A mock contract tests. Together, these owner-provided artifacts are sufficient to proceed with polling, mock-backed write contracts, conversation workflows and evaluation. The archive does not contain a standalone OpenAPI JSON/YAML file or a completed webhook requirement form; neither is required to continue the hackathon implementation. Do not invent webhook signature/replay guarantees. Treat polling as the recovery path, preserve the supplied idempotency requirements for writes, and mark any remaining sandbox assumptions in tests and engineering notes.

The raw pilot pack is local-only and must not be committed. The 300 labelled conversations are evaluation inputs; keep their raw text and customer-like identifiers out of logs, traces, LLM provider prompts, PR diffs and aggregate reports.


## Hackathon-supplied feed — polling implementation basis — 24 Dec 2026

The owner-provided Dellivery pack resolves the earlier ambiguity about whether polling is part of the hackathon scope. Its kickoff transcript explicitly says the NDR feed is paginated at 50 records per page and webhook deliveries may be dropped, so the system must poll even when a webhook exists. It also specifies a per-key ceiling of 30 requests/minute and intermittent HTTP 500 responses. The existing Phase 2A read client applies a more conservative 24 requests/minute process-local limiter and bounded GET retries.

The supplied seed has a unique ndr_id for each of its 2,000 records, and the README says each sandbox key receives a key-specific copy with prefixed IDs/AWBs. The polling runner therefore requires a non-empty NDR ID and timezone-aware attempt timestamp before passing a record to ingestion. Its consumer must use the existing tenant-scoped HMAC identity/receipt/outbox path so repeat full scans become duplicates rather than duplicate conversation work.

The pack does not define a stable snapshot token/cursor or ordering during concurrent feed mutation. The current approach restarts from page one on every invocation and relies on idempotent overlap. This reduces dependence on webhook delivery and persistent pagination checkpoints, but does not prove lossless polling while pages are mutating. A later improvement may add a bounded overlap/watermark strategy after it is measurable against the sandbox.
