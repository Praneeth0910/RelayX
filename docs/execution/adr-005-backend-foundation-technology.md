# ADR-005 — Backend Foundation Technology and Tenant Boundary

- **Status:** Accepted for Phase 1
- **Date:** 2026-12-24
- **Owner approval:** 2026-12-24
- **Related:** ADR-002, ADR-004, `docs/architecture.md`, `docs/repository-structure.md`, `docs/deployment-and-observability.md`

## Context

The repository defined a modular-monolith backend boundary but its Python entrypoint, project metadata, configuration, database session and migration files were empty scaffolds. Phase 1 requires a runnable backend and a versioned PostgreSQL baseline without prematurely implementing the TMS action worker, conversation intelligence or UI.

## Decisions

### Runtime and framework

- Python **3.11** is the minimum runtime for this phase; CI uses 3.11.
- **FastAPI** provides the HTTP API, dependency injection and OpenAPI contract.
- **Pydantic v2** and **pydantic-settings** provide typed request/configuration validation.
- **SQLAlchemy 2.1** with the synchronous psycopg 3 driver provides database access. A synchronous service/session model is chosen for predictable transaction boundaries during the first implementation. Async migration is not justified by Phase 1 workload evidence.
- **Alembic** manages immutable, versioned PostgreSQL schema migrations.
- PostgreSQL remains the source of durable domain state. Redis is not introduced in Phase 1 because no rate-limit, queue or cache feature is implemented yet; add it in the phase that first needs it, with a documented reason.
- The existing modular-monolith module boundaries remain authoritative. API routes do not call external TMS or LLM services directly.

### Tenant authentication and isolation

- Tenant context must come from a verified signed JWT with required `sub`, `tenant_id`, `iss`, `aud`, and `exp` claims. The accepted Phase 1 implementation uses a configured HS256 secret of at least 32 characters, a fixed allowed algorithm and configured issuer/audience.
- There is no endpoint that issues tokens, and no public request header may directly select a tenant. Token issuance/rotation belongs to a trusted operator/identity integration, to be designed separately before staging.
- Each tenant-owned table is protected by PostgreSQL row-level security (RLS), with `ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY`. RLS policies use `current_setting('relayx.tenant_id', true)`.
- A request transaction sets tenant context with transaction-local `set_config('relayx.tenant_id', tenant_id, true)`; it is cleared automatically at transaction end. Application queries also carry explicit tenant filters where practical.
- Missing tenant context must fail closed: no tenant-owned rows are visible and tenant-owned writes are rejected.

### Configuration and observability

- Configuration is environment-based, validated at startup, and secret values are never logged.
- Request IDs are validated or generated and returned in `X-Request-ID`; structured logs use route templates, not raw request bodies or query strings.
- Readiness performs a real database connectivity check; liveness only reports process health.
- Evaluation endpoints remain disabled by default and are not implemented in Phase 1.

## Consequences

- The backend can start, expose health/readiness and establish tenant-isolated database sessions before domain workflows are built.
- The initial signed-token trust configuration must be provisioned securely outside this API. No insecure development token endpoint is included.
- Synchronous SQLAlchemy is a deliberate initial choice. Revisit only with measured throughput/latency requirements.
- RLS integration tests must execute against PostgreSQL, not SQLite, because SQLite does not enforce PostgreSQL row-level policies.
- The initial migration is a frozen baseline after merge; follow-up schema changes require new Alembic revisions.

## Verification

- Clean installation from `backend/pyproject.toml`.
- Fresh PostgreSQL database migrates to Alembic head.
- Liveness succeeds without database access; readiness fails when the database is unavailable.
- Signed tenant token resolves only its own tenant.
- PostgreSQL RLS blocks cross-tenant reads and writes, including queries that omit a tenant predicate.
- No secrets or raw sensitive request data appear in logs.

## Scope exclusions

Phase 1 does not implement live TMS access, TMS webhooks/polling, outbound messages, TMS writes, automatic retries, LLM calls, evaluation hooks, Redis-backed rate limiting, UI, or token issuance. Provider experiments A/B/C remain deferred and unverified under ADR-002.


## Deployment role separation — 2026-12-24

The initial Compose/CI implementation uses two PostgreSQL roles:

- relayx_admin: privileged database bootstrap and migration account; credentials are only supplied to the one-shot migration service and database administration.
- relayx_app: runtime role created with NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS. It does not own application tables. The migration grants only the required schema/table/sequence privileges.

The API container receives only the relayx_app connection string. PostgreSQL FORCE RLS policies are therefore evaluated for the API role rather than silently bypassed by a superuser/table owner. CI asserts the role flags before running cross-tenant integration tests. This split is mandatory, not an optional hardening measure.
