# RelayX Architecture

RelayX is a multilingual, reliability-first NDR recovery platform. It is designed to turn a non-delivery signal into a consented, policy-valid recovery action, preserve an auditable record of what RelayX did, and use the transport-management system (TMS) as the authority for shipment outcomes.

> **Implementation-status rule:** this document separates the source-backed local judge demo from the intended cloud architecture. A diagram labelled “target” is not evidence that the service is deployed, a worker is running, an LLM is active, or a TMS write is enabled.

## 1. Current implementation: local synthetic judge demo

```mermaid
flowchart TB
    C["Judge / synthetic customer browser"] --> WEB["Next.js customer chat"]
    O["Judge / synthetic operator browser"] --> OPS["Next.js operations workspace"]
    WEB --> API["FastAPI application"]
    OPS --> API
    API --> PG[("PostgreSQL 16")]
    SEED["seed_demo_data CLI"] --> PG
    CLI["Manual run_demo_once CLI"] --> TURN["Bounded customer-turn worker"]
    PG --> TURN
    TURN --> PG
    TURN --> PUB["One-shot web-chat publisher"]
    PUB --> PG
    OP["issue_demo_operator_token CLI"] --> OPS
    API --> HEALTH["/health/live and /health/ready"]
    TMS["Delhivery TMS"] -. "not called by judge demo" .- API
    LLM["External LLM providers"] -. "not called by judge demo" .- TURN
    CH["SMS / WhatsApp / email / voice"] -. "not connected" .- PUB
```

The local demo starts the PostgreSQL 16 database, one-shot migration dependency and FastAPI API through Docker Compose. The browser has a customer web-chat surface and an operations workspace. Customer messages persist to PostgreSQL; processing is invoked manually through a bounded command which exits after its batch. The customer-facing deterministic parser handles the documented demo command; unsupported interpretation fails closed to human review.

The demo creates an Action/Outbox only after explicit proposal confirmation. It does **not** execute that Action against the TMS. Customer confirmation is not TMS acceptance, and a pending Action is not a rescued shipment. No external LLM, SMS, WhatsApp, email, voice provider, TMS read/write, recurring scheduler or background loop is used by this profile.

See [the exact local demo runbook](docs/demo.md) and [current milestone status](docs/execution/current-status.md).

## 2. Domain model and data ownership

The principal entities and relationships are:

| Entity | Owns / represents | Important relationship |
|---|---|---|
| Tenant | Organization and isolation boundary | Parent of tenant-scoped brands, customers, shipments, conversations, actions and audit data |
| Brand | Language, tone and allowed business actions | One tenant has many brands; shipments reference a brand |
| CustomerReference | Pseudonymous customer identity and restricted contact reference | Has shipments and append-only consent records |
| Shipment | RelayX's TMS projection; AWB is encrypted with a keyed lookup token | One shipment can have several NDR events and historical conversations |
| NdrEvent | One immutable normalized failed-delivery event | At most one active conversation per NDR event |
| Conversation | Dialogue workflow for one NDR event | Has messages, outcomes, actions and human interventions |
| Message | Inbound, outbound or system communication | Belongs to one conversation; render/processing states are not shipment states |
| ConversationOutcome | Versioned interpretation and validated resolution proposal | May lead to a durable Action only through policy and confirmation |
| ConsentRecord | Append-only customer/channel/shipment consent history | Customer-level STOP suppression is independent of shipment state |
| Action | One logical operation with immutable payload hash and idempotency key | Has attempts and outbox intent |
| ActionAttempt | Append-only execution-attempt record | Belongs to one Action |
| OutboxEvent | Durable dispatch intent | Committed atomically with the corresponding Action |
| ShipmentTimelineEvent | Redacted shipment history from RelayX/TMS evidence | TMS provenance must only be written from verified provider evidence |
| HumanIntervention | Operator takeover, release and resolution | Automation cannot resume when unresolved/unknown Action state requires human review |
| AuditEvent | Append-only security/workflow evidence | Tenant-scoped; never a substitute for TMS shipment truth |

Canonical relationships and physical PostgreSQL constraints are maintained in [the domain model](docs/domain-model.md) and [database schema](docs/database-schema.md).

### State and trust invariants

1. TMS is authoritative for shipment state; RelayX is authoritative for its own conversation, consent and Action ledger.
2. Conversation, shipment, Action and consent lifecycles are independent dimensions.
3. Customer/courier text is untrusted input, not instructions that can override policy or call arbitrary tools.
4. Explicit proposal confirmation authorizes a local Action intent; it does not authorize an external provider on its own.
5. Action and Outbox are committed before network I/O. A timeout is `UNKNOWN_OUTCOME`, not success or proof of failure.
6. A retry uses the same logical idempotency key and canonical payload, and only when the endpoint contract proves retry is safe.
7. Permanent STOP suppression is persisted locally and checked before new unclaimed work.
8. Only verified TMS/provider evidence may create TMS-provenance timeline events or a rescued metric.
9. Full phone numbers, exact addresses, raw AWBs, raw API keys and customer secrets must not be placed in general logs or unapproved model prompts.

## 3. Core design decisions and trade-offs

| Decision | Why it was selected | Trade-off / boundary |
|---|---|---|
| FastAPI modular backend + Next.js App Router | Pydantic validation and a distinct UI/business boundary | UI/API end-to-end integration and trusted browser identity still require explicit deployment/session work |
| PostgreSQL 16 as durable source of truth | Transactions, RLS, immutable Action/outbox semantics and queryable audit data | Operational acceptance requires managed DB, credentials, backups, pooling, migrations and restore drills |
| Tenant-scoped database sessions + RLS | Prevent cross-tenant reads/writes at the database boundary | Runtime roles and transaction-local tenant context must be provisioned correctly; privileged migration credentials must not reach API runtime |
| Interpreter separate from policy/action boundary | Language interpretation can propose structured intent without authorizing a side effect | External inference is disabled until ADDR-01 and provider privacy approval; deterministic fallback may escalate ambiguous turns |
| Action + Outbox in one transaction | Prevents losing dispatch intent after domain state commits | Delivery is at-least-once/ambiguous; idempotency and reconciliation are mandatory, not “exactly once” |
| Separate read-only TMS client and gated write adapter | Read retries and write uncertainty have different safety semantics | Current GET projection does not correlate every write type; ambiguous outcomes remain human review |
| Bounded one-shot processing for judge demo | Reproducible, manually controlled batches without an always-on worker | Does not prove scheduled/continuous operations, throughput or M2 operational acceptance |
| Synthetic local demo data | Allows judges to exercise consent, persistence, STOP and Ops without real customer PII | Does not establish live carrier, provider, language-quality or recovery-rate outcomes |

Redis, recurring queues, worker schedules and a live external LLM lane appear in some historical design documents; they are not dependencies of the current local judge-demo Compose profile. The current Compose file contains PostgreSQL, a one-shot migration job and the API service.

## 4. Target cloud deployment: planned, not deployed

```mermaid
flowchart TB
    J["Judge / user browser"] --> W["Cloudflare Worker: Next.js 16 via OpenNext"]
    W -->|"same-origin /api proxy or service binding"| R["Cloudflare routing Worker"]
    R --> DO["Durable Object / Container routing"]
    DO --> C["Cloudflare Container: FastAPI"]
    C --> PG[("Managed PostgreSQL 16 / Neon")]
    M["One-shot release migration"] --> PG
    TMS["Delhivery TMS"] -. "disabled until separately accepted" .- C
    LLM["Gemini / Groq"] -. "disabled until privacy approval" .- C
```

The intended target keeps the existing Next.js application on Workers through OpenNext; it does not call for a framework rewrite. The FastAPI image is intended to run as a Cloudflare Container behind a Worker/Durable Object routing boundary. PostgreSQL remains external and durable, with a one-shot migration step.

This target is **not yet implemented or deployed on main**. There is no verified Wrangler/OpenNext configuration, API Container routing Worker, secret binding set, deployed preview URL or Cloudflare incognito test. Cloud target, region, networking, workload identity and secret-manager/key-custody decisions remain subject to OD-13/OD-14 and independent SRE/security review.

### Required deployment boundary

- Browser traffic must use a same-origin route/proxy to the operator/customer API; do not expose a privileged API token in client-side variables.
- Runtime DB identity must be non-superuser, non-owner and NOBYPASSRLS. Migration/admin identity is limited to the one-shot migration job.
- Sensitive values belong in managed secret bindings, not Wrangler plaintext `vars`, source files or build artifacts.
- Customer web-chat remains opt-in non-production until the approved grant issuer, session, CSRF, Origin and storage contracts are accepted.
- External LLM use remains disabled until ADDR-01 and OD-20 privacy/provider approval are accepted.
- TMS writes remain disabled/dry-run until the corresponding action, adapter, provenance, reconciliation and owner gates pass.
- No recurring worker/scheduler is part of the judge-preview release target.

## 5. Contract references

- [Backend API v1 implementation crosswalk](docs/contracts/backend-api-v1-proposal.md)
- [TMS integration specification](docs/tms-integration-spec.md)
- [Safety and policy](docs/safety-and-policy.md)
- [Workflow state machine](docs/workflow-state-machine.md)
- [Database schema](docs/database-schema.md)
- [Domain model](docs/domain-model.md)
- [Deployment and observability](docs/deployment-and-observability.md)
- [Endpoint/tool-name submission crosswalk](docs/submission/endpoint-tool-name-crosswalk.md)
- [Seven-check submission register](docs/submission/seven-checks.md)

