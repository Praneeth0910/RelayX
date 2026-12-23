## Visual reference

The visual system context, data-flow, and deployment diagrams are maintained in [docs/diagrams.md](docs/diagrams.md).

# RelayX Architecture

RelayX is a multilingual, reliability-first NDR recovery platform. It ingests failed-delivery events, conducts structured customer conversations, validates allowed recovery actions, writes outcomes to the Dellivery TMS and gives operations teams a live command center.

## Core architecture
- FastAPI modular backend; Next.js operations/customer interface.
- PostgreSQL durable source of truth for RelayX workflows and action ledger.
- Redis for coordination, rate limiting and background job transport.
- TMS adapter is the only component allowed to call Dellivery.
- LLM produces constrained intent/entity/outcome structures; deterministic policy authorizes actions.
- Transactional outbox and stable idempotency keys protect write operations.
- Shipment GET/timeline reconciliation handles uncertain writes.
- Human takeover pauses automation and reminders.

## Trust boundaries
Customer content is untrusted. PII is masked before model prompts and logs. TMS is authoritative for shipment state; RelayX is authoritative for its conversation and audit state. Payment link creation is not payment completion. Consent is independent of shipment status.

See `docs/architecture.md`, `docs/tms-integration-spec.md` and `docs/safety-and-policy.md` for details.
