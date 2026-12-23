# RelayX
**Multilingual, reliability-first NDR recovery and operations platform**

RelayX helps delivery operations recover eligible non-delivery reports (NDRs) through customer conversations, validated actions, reliable TMS write-back, and human-supervised operations.

> AI understands the customer. Deterministic policy decides what is allowed. Durable workflows execute actions. The TMS remains authoritative for shipment state.

## Current phase
Pre-implementation design. This repository pack contains specifications and a proposed structure; application code has not started.

## Evidence baseline
- Pilot pack v1.1 contains a client brief, kickoff transcript, 2,000 NDR events and 300 labelled conversations.
- TMS sandbox contract supplied in the competition brief and verified interactively for tenant creation, NDR pagination, shipment retrieval, pincode lookup and the five write operations.
- See `docs/evidence-and-assumptions.md` for what is verified versus still unproven.

## Visual architecture and workflows

See [docs/diagrams.md](docs/diagrams.md) for the end-to-end architecture, ingestion resilience, conversation/TMS sequence, reason-based routing, lifecycle state machine, human takeover, conceptual ER model, and deployment view.

## Documentation
- `docs/discovery.md` — users, workflow, goals and scope
- `docs/architecture.md` — system architecture and boundaries
- `docs/tms-integration-spec.md` — sandbox contract and resilience
- `docs/domain-model.md` — entities, relationships and invariants
- `docs/workflow-state-machine.md` — conversation/action lifecycle
- `docs/safety-and-policy.md` — consent, PII, customer promises and policy
- `docs/evaluation.md` — labelled dataset, metrics and acceptance tests
- `docs/ops-console.md` — operations workflows and metrics
- `docs/deployment-and-observability.md` — environments, secrets and runbooks
- `docs/evidence-and-assumptions.md` — verified facts, assumptions and open questions

## Proposed repository layout
See `docs/repository-structure.md`.

## Important
Never commit `.env`, API keys, real customer data, raw screenshots containing identifiers, or unmasked logs. The sandbox API key shown in an earlier screenshot should be considered exposed; use a fresh tenant/key for future testing.
