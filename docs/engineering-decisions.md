# RelayX engineering decisions

> This page is an index, not a replacement for the versioned decision records. The linked ADRs and owner-decision record remain canonical. The [Master Implementation Plan](execution/master-implementation-plan.md) governs milestone order, ownership, prerequisites and release acceptance.

## How to read decision status

An **accepted decision** records an approved choice within its stated scope. It does not mean every dependent feature is implemented, externally integrated, production-ready or authorized for activation. **Proposed** records are design inputs only until the owner accepts them. Where the decision text is more specific than this index, the decision record wins.

## Architecture decision records

| Record | Decision status | Decision boundary |
|---|---|---|
| [ADR-002 — Durable Action Execution](execution/adr-002-durable-action-execution.md) | **Accepted**; provider-risk experiments A/B/C deferred | Durable Action + Outbox intent, stable idempotency identity, fenced one-shot dispatch, explicit unknown-outcome handling and endpoint-specific reconciliation. No blind retry or exactly-once claim. |
| [ADR-003 — Offline Harness Network and Evidence Boundaries](execution/adr-003-offline-harness-network-boundaries.md) | **Proposed**; offline CI verification pending | Network-denial and evidence boundaries for the offline experiment harness. Do not treat the proposal as accepted policy. |
| [ADR-004 — Canonical Conversation Lifecycle States](execution/adr-004-canonical-conversation-states.md) | **Accepted** | Canonical conversation-state vocabulary, legal transitions and separation of conversation lifecycle from Action uncertainty and consent state. |
| [ADR-005 — Backend Foundation Technology and Tenant Boundary](execution/adr-005-backend-foundation-technology.md) | **Accepted for Phase 1** | Python/FastAPI foundation, PostgreSQL tenant boundary and database/runtime separation within the Phase 1 scope. Does not accept later deployment or worker capabilities. |
| [ADR-006 — Read-only TMS Client Boundary](execution/adr-006-read-only-tms-client.md) | **Proposed for owner review** | Read-only TMS client boundary and Phase 2A implementation evidence. Provider-facing activation and the proposed decision remain separately gated. |
| [ADR-007 — Webhook Trust, NDR Event Identity and Durable Ingestion](execution/adr-007-ndr-ingestion-contract.md) | **Accepted for internal Phase 2B core** | Normalized tenant-scoped ingestion, stable event identity and durable persistence. Provider-specific webhook/poll adapters remain gated by account-level evidence and authorization. |
| [ADR-008 — Tenant Secret Custody, AWB Encryption and Shipment Bootstrap](execution/adr-008-tenant-secret-custody-and-shipment-bootstrap.md) | **Proposed**; secret-manager and deployment decisions required | Secret resolution, shipment bootstrap, encryption and rotation direction. Do not infer a selected cloud KMS or production custody implementation. |
| [ADR-009 — Customer Chat Suppression, Idempotency and Delivery Safety](execution/adr-009-phase5-customer-chat-suppression-and-idempotency.md) | **Accepted** | Customer-wide permanent STOP suppression, message idempotency, lock/claim ordering, durable outbox and truthful separation of queued, displayed and TMS-confirmed outcomes. Live activation remains separately gated. |

## Owner decisions

The [M1 owner-decision record](execution/m1-owner-decisions-od01-od05.md) records the accepted OD-01 through OD-05 choices:

- **OD-01 — Development/deployment target:** local Docker Compose for M1–M3 development and tests; select the cloud target and workload identity before M8.
- **OD-02 — Secret custody:** purpose-separated local/dev resolver interface; cloud KMS adapter after the cloud target is selected.
- **OD-03 — Shipment identifier protection:** envelope AES-GCM with tenant-bound associated data; dual-read lookup-HMAC rotation before re-keying.
- **OD-04 — Operator identity:** retain the existing provider-neutral OIDC/JWKS verifier for the first slice; do not introduce a new OIDC/BFF layer.
- **OD-05 — Browser security:** HttpOnly/SameSite=Lax cookies (Secure on HTTPS), CSRF material in browser memory and an explicit non-production Origin allow-list.

**OD-12 remains an owner action:** configure and verify main branch protection/rulesets in GitHub Settings, including required pull requests and the aggregate **RelayX / required-pr-gate** check. See the owner-decision record for the exact settings intent.

## Related execution contracts and design records

These are important implementation or evidence documents, but are not ADRs:

- [Master Implementation Plan](execution/master-implementation-plan.md) — active authority for milestones and acceptance.
- [Current project status](execution/current-status.md) — live milestone disposition and current blockers.
- [Engineering log](execution/engineering-log.md) — dated decision/implementation history and merge receipts.
- [Worker invocation contract](execution/forge-m1-runtime-contract.md) — source-verified bounded one-shot callable contracts; it does not imply a scheduler or deployed workers.
- [M2 recovery-lane design](execution/m2-recovery-lane-design.md) — design and isolation requirements for recovery work.
- [M4 Experiment A instrumentation design](execution/m4-experiment-a-instrumentation-design.md) — narrow sandbox experiment design; not proof the experiment ran or that replay is generally authorized.
- [Evidence and assumptions register](evidence-and-assumptions.md) — separates verified facts, observations, assumptions and open evidence.

## Change discipline

1. Add a new ADR when an architectural or security decision must survive beyond an issue/PR discussion.
2. Record the owner, date, status, scope, alternatives and consequences in the ADR itself.
3. Keep proposals explicitly **PROPOSED** until owner acceptance is recorded.
4. Link implementation PRs and exact-head evidence without rewriting the original decision after the fact.
5. Update the index only after the canonical record changes; never use this page to silently change an accepted decision.
6. Distinguish design acceptance, implementation acceptance, milestone acceptance and production authorization.

---

**Maintainer note:** canonical ADR ownership and milestone authority live in the linked execution documents. This index is deliberately concise so contributors and reviewers can discover the decision trail without searching the entire engineering log.
