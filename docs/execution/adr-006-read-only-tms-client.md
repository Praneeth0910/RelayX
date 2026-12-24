# ADR-006 — Read-only TMS Client Boundary

- **Status:** Accepted by owner through merge of PR #6 on 2026-12-24
- **Date:** 2026-12-24
- **Related:** ADR-002, ADR-005, TMS integration specification, Phase 2 report

## Context

Phase 1 established the backend runtime, tenant-scoped PostgreSQL foundation, RLS and the durable Action/Attempt/Permit/Outbox schema. The TMS integration package and polling/webhook worker files were empty placeholders after the Phase 1 merge. The endpoint inventory and some response observations are documented, but webhook authentication/event identity and several response-shape details remain unverified.

Phase 2 should not start by enabling external writes or by persisting unredacted provider payloads. The first increment therefore establishes a read-only adapter and executable offline contracts. It does not perform persistent ingestion or webhook acknowledgement.

## Decisions proposed for Phase 2A

1. **Single HTTP boundary:** Only backend/app/integrations/tms may issue provider HTTP requests. Routes, workers, domain services and LLM code must depend on this adapter rather than calling HTTPX directly.
2. **Tenant credential is explicit:** Construct a client with a tenant's key supplied as SecretStr by a trusted caller. This phase does not implement resolution of Tenant.tms_secret_ref, tenant onboarding or token provisioning. Never put a key in a URL, query parameter, log or persisted provider response.
3. **TLS-only origin:** Require an HTTPS origin with no embedded credentials, query, fragment or path. Keep certificate verification enabled and redirects disabled.
4. **Read-only surface:** Implement only GET operations for the observed NDR page feed, shipment projection and pincode lookup. No POST, PATCH, PUT or DELETE method exists in this client. Write dispatch remains Phase 3 and is subject to ADR-002.
5. **Allow-listed response DTOs:** Parse only fields needed for read workflows. Ignore unknown fields by default; do not retain customer objects, address fields, courier remarks, item details or free-form timeline details in these DTOs. Raw provider bodies are not logged or persisted.
6. **Bounded read retries:** Retry only GET transport failures and provider 5xx responses using bounded exponential backoff with full jitter. For 429, honor a valid Retry-After; if the delay exceeds the configured local wait budget, surface a typed rate-limit error carrying the delay instead of retrying early. Non-retryable 4xx responses are surfaced without retry.
7. **Rate limit conservatively:** Default to a strict 24-request sliding window per API-key fingerprint per 60 seconds, below the documented 30/minute provider ceiling. Fingerprint the key with SHA-256 for in-memory bucket lookup; do not retain it as the map key. The current limiter is process-local and must be shared among clients in that process. It is not a distributed/tenant-wide limit across multiple processes or replicas.
8. **Follow provider pagination:** Follow next_page, allow page size to be configured, and fail closed on repeated/backward page numbers or an excessive page count.
9. **Sanitize failures:** Typed exceptions may include status code or exception class, but must not contain response bodies, raw request URLs, credentials or PII. Pydantic validation errors are not chained because they can echo raw input values.
10. **No inferred provider guarantees:** The client makes no claim about idempotency, webhook trust, event identity, write retry safety or reconciliation correlation. P0-TMS-A/B/C remain deferred under ADR-002.

## Deliberately deferred

- Resolving Tenant.tms_secret_ref through a KMS/secret manager.
- Webhook signature verification, event identity, tenant binding, replay prevention and acknowledgement semantics.
- Polling checkpoint persistence, NDR normalization, shipment/customer projection upsert and dedupe transaction.
- Stable event fingerprint definition where ndr_id is absent or not stable.
- Storage/redaction of courier remarks and any provider PII.
- A distributed rate-limit coordinator. Do not deploy multiple polling processes against the same TMS key until this exists.
- All TMS writes, synthetic shipment creation and provider-side experiments.

## Consequences

- Phase 2A is testable offline using HTTPX MockTransport and synthetic responses; no live API credential or network request is required.
- The adapter provides a safe transport substrate but does not yet create database records or enqueue conversations.
- Process-local throttling is safe only when all clients using one key share the limiter instance within one process. Multi-replica deployment requires a shared limiter before polling is enabled.
- Webhook and polling ingestion remain blocked on provider-contract questions and an explicit persistence/redaction design.
- Phase 3 must create its own write-capable adapter surface under ADR-002. The Phase 2A read client must stay read-only.

## Verification required

- Contract tests for headers, request paths/params, response validation and PII field omission.
- Pagination tests for multiple pages, next_page termination, cycles and page limits.
- Retry tests for transport errors, 5xx, 429 with delta/date Retry-After, excessive Retry-After and non-retryable 4xx.
- Rate-limit tests for per-key isolation and strict sliding-window expiry.
- Error-sanitization tests prove credentials/provider body/customer data do not appear in raised exceptions.
- CI must run compile, Ruff, unit + TMS contract tests and patch-whitespace checks on the reviewed Phase 2A head.


## Implementation evidence — 2026-12-24

The proposed boundary is implemented on `phase/2-tms-read-client` and verified by [CI run 51571877302](https://github.com/Praneeth0910/RelayX/actions/runs/51571877302), tested head `5a7b0571079ac27492baf9caaa2a900a1a375bc5`:

- 59 tests passed, 1 warning, 0 failures/errors.
- HTTPS-only origin validation, credential header handling, redirect refusal and response body size cap are exercised offline.
- PII-minimal DTOs, sanitized provider errors, retry policy, Retry-After, pagination and per-key process-local limiter are exercised with HTTPX MockTransport.
- Regression test ensures HTTPX INFO request-target logs do not contain AWBs or tenant API keys.
- Full-history fetch and `git diff --check` pass.

The ADR remains Proposed until owner review. No live provider contract or TMS write was exercised.


## Owner disposition — 2026-12-24

ADR-006 was included in PR [#6](https://github.com/Praneeth0910/RelayX/pull/6), reviewed and merged by the owner at 4910d726f3f2b7335f4f082a02c73d4001462c48. The read-only boundary is accepted. This acceptance does not certify live provider behavior, webhook trust, event identity or distributed rate limiting; those remain separate Phase 2B gates.
