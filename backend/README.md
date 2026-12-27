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

Allowed asymmetric algorithms are restricted to `RS256` and `ES256` (default `RS256`). The verified token must contain `principal_type=operator`, `tenant_id`, `sub`, `iat`, `exp`, and a `permissions` string array. The issuer and audience must match their configured values exactly; the audience must be one exact string, not an array with additional audiences. Timestamp claims must be numeric, and `nbf` is checked when present. Unknown or duplicate permission values are rejected. The current permission vocabulary is defined by `app.core.operator_auth.OperatorPermission`.

JWKS configuration is pinned to the operator's configured HTTPS URL. The URL cannot contain userinfo, query parameters or a fragment. The token header must provide a bounded `kid`; `jku`, `x5u`, embedded `jwk` and unsupported `crit` headers are rejected. A JWKS key must match the token algorithm: RS256 requires an RSA public key of at least 2048 bits; ES256 requires a P-256 elliptic-curve public key. The resolver uses a five-second network timeout and a five-minute JWKS-set cache. PyJWT refreshes the JWKS set once when a requested `kid` is not in the cached set; if the key is still unknown, verification fails closed. The cache is per configured JWKS URL within each API process; rotation therefore requires the issuer to publish overlapping old/new keys long enough for all API instances' cache windows to expire.

This is token verification only: it does not create users, log users in, issue or refresh tokens, or provide browser cookies. A same-origin BFF must keep browser sessions server-side and send the short-lived access token to the API over the trusted server boundary. Every operator route must enforce a permission dependency; database access must use `get_operator_session` so transaction-local RLS is established from the verified operator tenant.

Leave the JWKS URL, issuer and audience blank to keep operator verification disabled. Do not use the tenant HS256 secret as the operator signing key.

## Database roles and bootstrap

- relayx_admin is the privileged local bootstrap/migration account. It is never passed into the API container.
- relayx_app is the runtime account. It has no superuser or RLS-bypass attributes and does not own the tables.
- Migrations grant the runtime role the necessary DML privileges; PostgreSQL RLS continues to restrict its rows.
- For local tenant bootstrap, use the admin account through docker compose exec db psql -U relayx_admin -d relayx. Provision the tenant and brand through the trusted admin workflow. Do not expose admin credentials to the application or customers.

The app's JWT verification establishes the tenant id, then each request transaction sets relayx.tenant_id using transaction-local set_config(..., true). The value resets when the transaction ends, including when a connection is returned to the pool.

## Vercel deployment configuration

The hosted FastAPI project requires its own environment configuration. Keep these values in the Vercel backend project's encrypted/plain environment settings, never in source control:

- `AUTH_JWT_SECRET` — required, at least 32 characters; use a dedicated randomly generated secret.
- `DATABASE_URL` — required for readiness and application data; use the rotated Neon pooled connection as a SQLAlchemy-compatible `postgresql+psycopg://` URL.
- `APP_ENV=production-like` — use the hosted production profile.

Keep the safety gates explicit in Production and Preview until each capability has separate acceptance:

- `TMS_WRITES_ENABLED=false`
- `TMS_DRY_RUN=true`
- `CUSTOMER_CHAT_ACCEPTANCE_ENABLED=false`
- `ENABLE_EVAL_ENDPOINTS=false`
- `EVALUATION_GLOBAL_WRITES_ENABLED=false`

The liveness endpoint (`GET /health/live`) only confirms that the process can answer. The readiness endpoint (`GET /health/ready`) must return HTTP 200 before a deployment is treated as database-ready; HTTP 503 means PostgreSQL could not answer the readiness query. A successful Vercel build or liveness response is not proof of a working Neon connection.

Provider adapters are optional at process startup. The worker entrypoints defer importing the selected Groq or Gemini provider until `LLM_PROVIDER` and its corresponding key are configured. Do not enable a provider until its SDK is included in the deployed dependency lock and a real, non-customer test confirms the provider request/response path. Never put provider keys in `NEXT_PUBLIC_*` variables.

Operator OIDC settings remain disabled until a trusted issuer and the browser BFF/session flow have been approved. Configuring the verifier alone does not create a login system or safely issue browser sessions.

## Phase 1 exclusions

The foundation does not dispatch TMS actions, run outbox workers, call Delhivery, send customer messages, call an LLM, or expose competition evaluation hooks. ADR-002 and ADR-004 are accepted; provider experiments P0-TMS-A/B/C remain explicitly deferred and UNVERIFIED. Do not interpret creation of Action/Outbox tables as permission to execute writes.
