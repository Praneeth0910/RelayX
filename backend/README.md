# RelayX Backend — Phase 1 Foundation

## Requirements

- Python 3.11
- Docker Engine + Docker Compose v2
- PostgreSQL 16 for local integration tests
- A local .env copied from the root .env.example

## Local setup

From the repository root:

~~~powershell
Copy-Item .env.example .env
# Edit .env and set separate random POSTGRES_PASSWORD,
# RELAYX_APP_PASSWORD and AUTH_JWT_SECRET values.
python -m pip install -e "backend[dev]"
docker compose up -d db
docker compose run --rm migrate
python -m pytest -c backend/pyproject.toml backend/tests -v
~~~

For the complete container stack:

~~~powershell
docker compose up --build
~~~

The Compose stack runs a one-shot migrate service with the privileged migration credential before starting the API. The API receives only the relayx_app connection. The database init script creates that role as NOSUPERUSER NOBYPASSRLS. Do not place MIGRATION_DATABASE_URL in the root .env: Compose injects it only into the migrate service.

To run the API directly:

~~~powershell
$env:PYTHONPATH = "backend"
uvicorn app.main:app --reload --app-dir backend
~~~

## Endpoints implemented in Phase 1

- GET /health/live — process liveness; does not query PostgreSQL.
- GET /health/ready — database readiness; returns 503 if PostgreSQL cannot answer.
- GET /api/v1/tenants/self — returns only the authenticated tenant.

The tenant endpoint requires a JWT signed by the trusted issuer using the configured HS256 secret, issuer and audience. Required claims: sub, tenant_id, iss, aud, iat, exp. There is intentionally no public token-issuance endpoint and no X-Tenant-ID override.

## Operator token verification (platform primitive)

The API can optionally validate operator access tokens using a provider-neutral OIDC/JWKS verifier. It remains disabled unless all three settings are configured together:

- `OPERATOR_JWKS_URL` — HTTPS JWKS endpoint for the selected trusted issuer.
- `OPERATOR_JWT_ISSUER` — exact expected `iss` claim.
- `OPERATOR_JWT_AUDIENCE` — exact API audience.

Allowed asymmetric algorithms are restricted to `RS256` and `ES256` (default `RS256`). The verified token must contain `principal_type=operator`, `tenant_id`, `sub`, `iat`, `exp`, and a `permissions` string array. Unknown permission values are rejected. The current allowed permission vocabulary is defined by `app.core.operator_auth.OperatorPermission`.

This is token verification only: it does not create users, log users in, issue or refresh tokens, or provide browser cookies. A same-origin BFF must keep browser sessions server-side and send the short-lived access token to the API over the trusted server boundary. Every operator route must enforce a permission dependency; database access must use `get_operator_session` so transaction-local RLS is established from the verified operator tenant.

Leave the JWKS URL, issuer and audience blank to keep operator verification disabled. Do not use the tenant HS256 secret as the operator signing key.

## Database roles and bootstrap

- relayx_admin is the privileged local bootstrap/migration account. It is never passed into the API container.
- relayx_app is the runtime account. It has no superuser or RLS-bypass attributes and does not own the tables.
- Migrations grant the runtime role the necessary DML privileges; PostgreSQL RLS continues to restrict its rows.
- For local tenant bootstrap, use the admin account through docker compose exec db psql -U relayx_admin -d relayx. Provision the tenant and brand through the trusted admin workflow. Do not expose admin credentials to the application or customers.

The app's JWT verification establishes the tenant id, then each request transaction sets relayx.tenant_id using transaction-local set_config(..., true). The value resets when the transaction ends, including when a connection is returned to the pool.

## Phase 1 exclusions

The foundation does not dispatch TMS actions, run outbox workers, call Delhivery, send customer messages, call an LLM, or expose competition evaluation hooks. ADR-002 and ADR-004 are accepted; provider experiments P0-TMS-A/B/C remain explicitly deferred and UNVERIFIED. Do not interpret creation of Action/Outbox tables as permission to execute writes.
