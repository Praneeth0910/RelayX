# RelayX — Domain Model

**Core principle:** TMS shipment state, RelayX conversation state, action execution state and customer consent are independent dimensions.

**Accepted architecture decision — ADR-001:** One conversation belongs to exactly one NDR event. A shipment may have multiple NDR events and multiple historical conversations. Each NDR event may have at most one active conversation at a time.

For PostgreSQL data types, constraints, indexes, transaction boundaries and open decisions, see [database-schema.md](database-schema.md).

## 1. Canonical relationships

- Tenant 1—many Brands, Customer References, Shipments, NDR Events, Conversations, Actions and Audit Events.
- Brand 1—many Shipments.
- Customer Reference 1—many Shipments and Consent Records.
- Shipment 1—many NDR Events, Conversations, Actions and Timeline Events.
- NDR Event 1—many historical Conversations; at most one active Conversation.
- Conversation 1—many Messages, Conversation Outcomes, Actions and Human Interventions.
- Action 1—many Action Attempts and Outbox Events.
- Every tenant-owned relationship is tenant-scoped and must be enforced with composite foreign keys.

## 2. Core entities

| Entity | Responsibility |
|---|---|
| Tenant | Organization boundary, TMS secret reference and tenant configuration. |
| Brand | Brand-specific tone, supported languages and allowed business actions. |
| CustomerReference | Tenant-scoped pseudonymous customer identity and restricted contact reference. |
| Shipment | TMS shipment projection; AWB stored encrypted with keyed lookup token. |
| NdrEvent | Immutable normalized record of one failed-delivery event, deduplicated across webhook and polling. |
| Conversation | One dialogue workflow for exactly one NDR event. |
| Message | Inbound, outbound or system message associated with a conversation. |
| ConversationOutcome | Versioned structured interpretation and validated proposed resolution. |
| Action | One logical business operation against the TMS, with immutable payload hash and idempotency key. |
| ActionAttempt | Append-only record of each outbound TMS request attempt. |
| OutboxEvent | Durable asynchronous dispatch intent committed with the corresponding domain change. |
| ShipmentTimelineEvent | Redacted TMS/RelayX shipment history. |
| ConsentRecord | Append-only customer/channel and shipment/channel consent history. |
| HumanIntervention | Operator ownership, takeover, release and resolution record. |
| AuditEvent | Append-only record of security- and workflow-relevant changes. |

## 3. Conversation ownership and uniqueness

A conversation must have both `tenant_id`, `shipment_id` and `ndr_event_id`. Its shipment must match the shipment referenced by its NDR event.

Do **not** enforce uniqueness on `(tenant_id, shipment_id)`: that would incorrectly prevent a shipment from having conversations for separate NDR events.

Instead, enforce one active conversation per NDR event with a PostgreSQL partial unique index over `(tenant_id, ndr_event_id)`. Historical conversations remain stored after closure.

## 4. Domain invariants

1. One conversation maps to exactly one NDR event.
2. One NDR event has at most one active conversation.
3. One shipment may have many NDR events and many historical conversations.
4. Every cross-table reference is tenant-safe.
5. One logical action has one stable idempotency key and immutable payload hash.
6. Action attempts are append-only; retries do not create a new logical action.
7. No outbound message is sent without a fresh consent check.
8. Customer-level opt-out overrides shipment-level opt-in; shipment-level opt-out suppresses that shipment only.
9. STOP suppression is persisted locally before the remote TMS opt-out call.
10. A pending or unknown TMS write blocks conflicting actions until reconciled.
11. A payment link or PREPAID_PENDING status is not proof of payment.
12. Customer success confirmation is sent only after the TMS outcome is accepted and recorded.
13. Shipment lifecycle, conversation lifecycle, action lifecycle and consent lifecycle are never collapsed into one status.
14. Raw API keys, full phone numbers and full addresses must not appear in model prompts or general logs.

## 5. Related documents

- [database-schema.md](database-schema.md) — proposed PostgreSQL physical schema
- [diagrams.md](diagrams.md) — architecture and workflow diagrams
- [workflow-state-machine.md](workflow-state-machine.md) — valid conversation and action transitions
- [safety-and-policy.md](safety-and-policy.md) — PII, consent and prompt-injection rules
- [tms-integration-spec.md](tms-integration-spec.md) — TMS endpoint and write semantics
