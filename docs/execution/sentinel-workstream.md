# SENTINEL — Database & Platform Engineering Workstream

- **Status:** IN PROGRESS — owner-authorized provider-neutral operator-auth core implementation; remaining IdP/session/customer-grant decisions stay open.
- **Date:** 2026-12-24
- **Repository:** [Praneeth0910/RelayX](https://github.com/Praneeth0910/RelayX)
- **Primary workstream:** [Issue #30](https://github.com/Praneeth0910/RelayX/issues/30)
- **PIXEL dependency:** [Issue #29 — authentication, session and runtime contract](https://github.com/Praneeth0910/RelayX/issues/29)
- **Coordination hub:** [Issue #32](https://github.com/Praneeth0910/RelayX/issues/32)
- **Implementation base:** `9a83b8d870e9811de9384ff94cb523c7c235d6d3` (latest accepted main at the current platform-security/CI branch refresh)
- **Phase 3B accepted PR head:** `d83f8280ef546b4c452b348c9f3103291d6c16ed`

This document is the Sentinel-owned evidence record and proposed platform contract. It is not an accepted ADR. All items marked **PROPOSED**, **UNVERIFIED**, or **OWNER DECISION REQUIRED** remain non-binding until the project owner accepts them.

---

## 1. Scope, authority and evidence vocabulary

SENTINEL owns PostgreSQL persistence, tenant isolation, database sessions and migrations, backend platform primitives, evaluation infrastructure, backend packaging, Docker/Compose, infrastructure, CI/CD and platform observability.

SENTINEL does not own application routes, domain/service/worker/TMS/LLM behavior, or frontend implementation. In particular:

- FORGE owns `backend/app/main.py`, API routes, application schemas, domain, services, workers and integrations.
- PIXEL owns the entire `frontend/**` tree.
- The orchestrator maintains canonical project-wide status, phase plans and engineering history.
- The owner retains final architecture acceptance, scope authorization and merge authority.

Use these evidence labels:

| Label | Meaning |
|---|---|
| **IMPLEMENTED** | Source code or configuration exists at the inspected commit. |
| **DOCUMENTED** | A repository document records a design or decision; this does not prove implementation. |
| **TESTED (CI — historical)** | A recorded CI run passed for the exact SHA named in its evidence. |
| **UNVERIFIED** | Source inspection alone does not prove the runtime guarantee. |
| **NOT IMPLEMENTED** | The inspected main branch contains no implementation for the capability. |
| **PROPOSED** | Candidate design for owner review; not an accepted architecture decision. |
| **BLOCKED** | A dependency, gate or owner decision prevents safe implementation. |

No Sentinel tests were executed locally during this reconnaissance. Source inspection and inspection of GitHub Actions logs are not substitutes for running the tests.

## 2. Repository baseline and critical branch gate

### Accepted repository base and Phase 3B state

- The shared multi-agent agreement was merged by PR #33 at `d6d32874bd066d7a66e74749446e62c72959e6c2`.
- SENTINEL's platform baseline/auth proposal was merged by PR #35 at `39412674357e74922ce6537c6e134345977698b0`.
- Phase 3B durable dispatch was owner-accepted and merged by [PR #37](https://github.com/Praneeth0910/RelayX/pull/37) at `e4af83d8b3343eac1023dfe004fdf24b9340a129`; its exact PR head was `d83f8280ef546b4c452b348c9f3103291d6c16ed`.
- This Sentinel implementation branch was refreshed again from main `9a83b8d870e9811de9384ff94cb523c7c235d6d3` after orchestration added the platform-test ownership assignment and the backend API proposal.
- Accepted Phase 3B adds migration `0003_action_dispatch_runtime`, action version/permit/outbox binding, dispatcher/executor/recovery workers and PostgreSQL tests. SENTINEL will not recreate or edit that migration or duplicate the dispatcher.

Exact Phase 3B PR-head verification:
- [Phase 0 run 51631809020](https://github.com/Praneeth0910/RelayX/actions/runs/51631809020): PASS — Ubuntu and Windows, 20 offline proxy tests per OS.
- [Phase 1/PostgreSQL 16 run 51631808916](https://github.com/Praneeth0910/RelayX/actions/runs/51631808916): PASS — fresh migration, repeat upgrade, Alembic head, RLS and backend checks; 220 passed, 1 warning.
- [Phase 2 TMS run 51631809017](https://github.com/Praneeth0910/RelayX/actions/runs/51631809017): PASS — 182 passed, 1 warning.

Phase 3B is therefore **ACCEPTED / MERGED**. Its remaining provider-specific limits (including no exactly-once guarantee and conservative ambiguous-outcome handling) remain as documented in ADR-002 and the accepted phase report. Any future schema changes still require a new explicitly authorized migration and review.

## 3. Database and tenant-isolation baseline

### 3.1 Models and migration chain

**IMPLEMENTED on inspected main:**

- SQLAlchemy models are defined in `backend/app/db/models.py`.
- The Alembic environment is `backend/app/db/migrations/env.py`.
- The frozen Phase 1 schema snapshot is `backend/app/db/migrations/phase1_schema.py`; it explicitly must not be edited after the initial migration was applied.
- Accepted migration chain on current main:
  - `0001_phase1` — file `0001_phase1_foundation.py`, no parent.
  - `0002_phase2b_ingestion` — file `0002_phase2b_ingestion.py`, parent `0001_phase1`.
  - `0003_action_dispatch_runtime` — file `0003_action_dispatch_runtime.py`, parent `0002_phase2b_ingestion`, merged in accepted Phase 3B PR #37.
- Revision `0003` adds Action versioning and binds one-shot dispatch permits to the corresponding tenant-scoped action outbox record. It does not create a second dispatcher schema; future dispatcher changes must extend the accepted chain through a separately approved migration.

The model layer includes tenant, brand, customer reference, shipment, NDR event, conversation, message, outcome, action, attempt, dispatch permit, outbox, timeline, consent, human intervention and audit entities. Cross-tenant relationships use composite tenant-scoped foreign keys in the inspected model definitions.

### 3.2 RLS policy design

**IMPLEMENTED in migration source:**

- Revision `0001` enables and forces row-level security on `tenants` and the listed tenant-owned tables.
- Policies derive tenant visibility and write checks from `current_setting('relayx.tenant_id', true)`.
- Revision `0002` adds `ndr_ingestion_receipts` and `ndr_ingestion_outbox`, and enables/forces RLS with tenant policies on both.
- Revision `0001` installs append-only mutation guards on evidence tables and an immutable action-identity guard.
- Revision `0002` adds tenant-consistent references, constraints and indexes for ingestion records. It restricts the receipt role grants to SELECT/INSERT and prevents deletion of the ingestion outbox through grants.
- Revision `0003` changes existing tenant-owned Action, OutboxEvent and ActionDispatchPermit columns/constraints only. It does not add a new table or replace the tenant RLS policy model; the Phase 3B exact-head PostgreSQL workflow verified the fresh migration and RLS integration suite.

### 3.3 Transaction-local tenant context

**IMPLEMENTED in source:**

`backend/app/db/session.py` sets tenant context using:

```sql
SELECT set_config('relayx.tenant_id', :tenant_id, true)
```

The third argument makes the setting transaction-local. The existing FastAPI tenant-scoped dependency begins a transaction, sets context from the verified tenant principal, and yields the session within that transaction. This Sentinel branch also implements `get_operator_session`, which performs the same transaction-local setting using only the verified `OperatorPrincipal.tenant_id`; operator route integration remains blocked until this branch is reviewed and merged.

**UNVERIFIED by Sentinel runtime execution:** pooled-connection reset and RLS behavior were inspected in tests but not executed locally during this pass.

### 3.4 Runtime and migration roles

**IMPLEMENTED in configuration/source:**

- `infra/postgres/01-create-app-role.sql` creates `relayx_app` with `NOSUPERUSER`, `NOCREATEDB`, `NOCREATEROLE`, `NOINHERIT`, `NOREPLICATION` and `NOBYPASSRLS`.
- The Compose API service receives a `DATABASE_URL` for `relayx_app`.
- The one-shot migration service receives `MIGRATION_DATABASE_URL` using the configured administrative account.
- The API container does not receive the migration URL through the Compose service configuration.

**Partially verified in existing test source:**

- `backend/tests/integration/test_migrations.py` checks required tables, that the connected application role is not superuser or RLS-bypass, and that all expected tenant tables have both RLS enabled and forced.
- `backend/tests/integration/test_postgres_rls.py` checks cross-tenant reads and writes, missing-context fail-closed behavior, transaction-local context reset on connection reuse and append-only behavior.

**UNVERIFIED by Sentinel in this pass:**

- No live catalog audit was run.
- Table ownership and the full effective privilege matrix were not independently queried.
- PostgreSQL migration and RLS tests were not run locally.
- The accepted Phase 3B PR-head PostgreSQL workflow [run 51631808916](https://github.com/Praneeth0910/RelayX/actions/runs/51631808916) passed fresh/repeat migration, Alembic head, and RLS/backend checks (220 passed, 1 warning). This is historical CI evidence for that exact SHA, not a new run for the current Sentinel branch.

The code and tests are useful evidence of the intended boundary, but a future authorized verification milestone must inspect the actual PostgreSQL catalog and grants on a disposable PostgreSQL 16 instance.

## 4. Backend platform baseline

### 4.1 Configuration

**IMPLEMENTED:** `backend/app/core/config.py` uses Pydantic Settings and typed fields. It validates the JWT secret length, timezone and log level; secret values are represented using `SecretStr`. The root `.env.example` contains placeholders, including separate database passwords and JWT configuration. TMS writes default disabled and dry-run defaults enabled.

### 4.2 Current JWT verification

**IMPLEMENTED:** `backend/app/core/security.py` verifies an HTTP Bearer JWT using fixed `HS256`, configured issuer and audience, bounded leeway, and required claims `sub`, `tenant_id`, `iss`, `aud`, `iat` and `exp`. It returns a principal containing `tenant_id` and `subject`.

**NOT IMPLEMENTED on main:**

- Trusted identity-provider integration or operator login.
- Token issuance, refresh, revocation or logout.
- Browser cookie/session handling or a BFF/session exchange.
- Customer-specific conversation access grants.
- Operator roles and permission claims.
- A role/permission authorization matrix.
- CORS/allowed-origin middleware or configuration in the current application entrypoint.

The existing Bearer verifier is a backend authentication primitive. It is not an approved browser session contract and must not be described as one.

**IMPLEMENTED on this Sentinel branch (not on main):** `backend/app/core/operator_auth.py` adds a provider-neutral OIDC/JWKS access-token verifier, a closed permission enum, immutable `OperatorPrincipal`, `get_current_operator` and `require_operator_permission`. It requires configured HTTPS JWKS URL, exact issuer/audience, `principal_type=operator`, strict signed tenant/permission claims and patched PyJWT 2.14.0+. It does not provide login, token issuance/refresh/revocation, IdP provisioning or browser sessions. The operator DB dependency is defined in `backend/app/db/session.py`; no FORGE route consumes it until review/merge/owner acceptance.

### 4.3 Logging and rate limiting

**IMPLEMENTED:** `backend/app/core/logging.py` emits structured JSON logs, tracks request correlation, redacts common credential patterns and omits exception details from the serialized output.

**NOT IMPLEMENTED:** `backend/app/core/rate_limit.py` is empty on main. TMS read-side rate limiting exists in `backend/app/integrations/tms/rate_limit.py` and is process-local. A distributed limiter has not been implemented or authorized.

### 4.4 Ownership constraint for CORS and middleware

The current CORS middleware is absent from `backend/app/main.py`. That file is FORGE-owned under the merged operating agreement. SENTINEL will not modify it unilaterally. Any CORS/session middleware integration must be requested and coordinated with FORGE through GitHub before implementation.

## 5. Docker, infrastructure and CI

### 5.1 Local runtime

**IMPLEMENTED:**

- `docker-compose.yml` defines PostgreSQL 16, a one-shot migration service, and an API service with a readiness health check.
- The API uses the restricted application database URL; the migration process receives the administrative URL.
- `backend/Dockerfile` uses Python 3.11 slim, creates a non-root `relayx` account and runs the image as that user.
- `.env.example` contains placeholders rather than working credentials.
- `Makefile` provides backend installation/test/lint/format and Compose/database commands.

**NOT IMPLEMENTED on main:** `infra/deployment/`, `infra/docker/` and `infra/monitoring/` contain only placeholder `.gitkeep` files. There is no deployed monitoring stack, alert configuration, metrics exporter or distributed tracing configuration in those directories.

### 5.2 Current workflows

The main workflow directory contains:

- `.github/workflows/phase0-offline.yml`
- `.github/workflows/phase1-backend.yml`
- `.github/workflows/phase2-tms.yml`

The Phase 1 workflow provisions PostgreSQL 16 and includes migration, idempotence, Alembic head, backend integration and patch checks. The Phase 0 workflow includes Ubuntu and Windows offline proxy/documentation validation. The Phase 2 workflow covers the TMS contract and fault suite. Both Phase 1 and Phase 2 push workflows now include `agent/**` while preserving their existing phase-branch filters, path filters, PR-to-main triggers and read-only `contents: read` permissions. Phase 1 runs the full backend test tree (including `backend/tests/platform/**`); Phase 2 includes the platform suite explicitly. Both workflows first pin PyJWT 2.14.0 and run the redirect/rotation regression cases.

**IN PROGRESS on this Sentinel branch:** `.github/workflows/frontend-validation.yml` adds Node 22.16.0 / npm 10.9.2 validation for PIXEL's actual scripts: lint, typecheck, unit tests, production build, then Playwright Chromium desktop/tablet/mobile projects. It intentionally triggers only for frontend changes so a platform-only PR does not fail against the still-unlocked frontend package.

The workflow also provides a manual `workflow_dispatch` lockfile-candidate mode. Select PIXEL's source branch and `generate_lockfile=true`; the hosted runner executes `npm install --package-lock-only --ignore-scripts` and uploads `frontend/package-lock.json` as a short-lived artifact for PIXEL to review and commit under `frontend/**`. The workflow does not write to or commit frontend files. The regular validation job requires a committed lockfile and uses `npm ci`, never an unpinned install.

The workflow is not yet on main and no frontend CI run is claimed. The lockfile is still absent from PIXEL's inspected branch; the artifact mode must run after this workflow is merged.

## 6. Evaluation and privacy baseline

**IMPLEMENTED:**

- `backend/app/evaluation/pilot_pack.py` performs local pilot-pack archive auditing and structured-prediction evaluation.
- Its report is designed to contain aggregate values and safe case identifiers rather than customer turns, addresses, phone numbers, AWBs or prediction field values.
- `backend/tests/evaluation/test_pilot_pack.py` covers private-content exclusion, duplicate conversation IDs, scoring, missing safety evidence and missing predictions.
- Missing safety evidence is treated as failed/missing evidence, not a pass.

**NOT IMPLEMENTED / DEPENDENT:**

- The customer conversation engine is not implemented on main, so the 300-case runtime conversation evaluation is not yet available.
- Evaluation API routes/runtime integration depend on FORGE; evaluation endpoints remain disabled by default.
- No raw pilot archive or extracted customer conversation data is to be committed.

## 7. PIXEL authentication, session and runtime contract

This section is a **PROPOSAL** responding to [PIXEL issue #29](https://github.com/Praneeth0910/RelayX/issues/29). SENTINEL has posted a source-backed implementation inventory and owner-decision request in that issue. No identity provider or session architecture has been accepted.

### 7.1 Required separation of principals

Operator and customer access must be separate security principals with different authentication and authorization boundaries.

- **Operator principal:** represents a staff member authenticated by a trusted operator identity system. Tenant membership, roles and permissions must be verified server-side.
- **Customer conversation grant:** represents narrowly scoped access to one customer conversation. It must not confer tenant-wide or operator privileges.
- **Service/integration principal:** represents a backend worker or trusted integration binding, not a browser user.

A tenant ID, conversation ID, operator ID, role name or permission supplied in a browser URL/body/header is not an authority source.

### 7.2 Operator browser session — candidate design

**PROPOSED, requires owner acceptance:**

Prefer a same-origin BFF/session boundary for browser-facing operations access. The browser should receive only a session cookie with appropriate `HttpOnly`, `Secure` and `SameSite` attributes; server-side components retain and use the trusted backend credential/session. Do not place long-lived bearer tokens or signing secrets in localStorage, sessionStorage or client JavaScript.

The exact implementation choice is still open:

- Same-origin BFF with server-held tokens/session; or
- A different owner-approved server-side session exchange.

Before implementation, specify login and provisioning authority, session establishment, idle/absolute expiry, refresh, logout, revocation, concurrent-session behavior, key rotation, and recovery when the identity provider is unavailable.

Cookie-authenticated state-changing requests require explicit CSRF protection and strict origin validation. SameSite is defense in depth, not the only CSRF control. Prefer same-origin routing; if cross-origin access is necessary, use an explicit origin allowlist and never combine credentialed requests with wildcard origins.

### 7.3 Customer conversation access — candidate design

**PROPOSED, requires owner acceptance and FORGE coordination:**

Use a separate high-entropy, short-lived, narrowly scoped conversation grant rather than reusing an operator session or trusting a customer-supplied tenant/conversation identifier. Candidate properties:

- Grant is bound server-side to exactly one conversation and the permitted customer operations.
- Grant material is not enumerable and is never placed in general logs or analytics.
- Store a verifier/hash rather than reusable raw grant material where the chosen token design allows it.
- Verify expiry, revocation, scope and conversation binding on every request.
- Apply rate limits and anti-enumeration behavior.
- A grant cannot read another tenant's conversation or invoke operator-only operations.

The issuance channel (for example, link, OTP or another verified channel), lifetime, resend/revocation behavior and exact token construction are **OWNER DECISION REQUIRED**. Do not implement a grant or customer login until this is decided.

### 7.4 Tenant binding and database boundary

The authenticated server-side operator identity or resolved customer grant must determine the tenant. After verification, database requests must continue to establish transaction-local `relayx.tenant_id` context through the existing session dependency. Never accept a public tenant selector as a substitute for verified identity.

Cross-tenant RLS remains a second enforcement boundary, not a replacement for API authorization. Application authorization must be checked before sensitive records are returned or mutated.

### 7.5 Roles, permissions and response semantics

**OWNER DECISION REQUIRED:** define a role/permission matrix for dashboard metrics, queue reads, conversation reads, customer message submission, takeover, release, intervention, brand settings and audit visibility. The current JWT principal contains no role or permission claims; do not assume a role vocabulary.

**FORGE COORDINATION REQUIRED:** agree how the authenticated principal and permission decisions reach application route dependencies. SENTINEL owns the security primitives but does not own application route behavior.

The API contract should distinguish unauthenticated/expired credentials from authenticated-but-forbidden operations. Customer access failures should avoid confirming whether another tenant's conversation exists. Exact status codes, response schemas and anti-enumeration behavior must be agreed with FORGE and the owner before integration.

### 7.6 CORS, CSRF and frontend runtime

- `backend/app/main.py` has no CORS middleware at the inspected baseline and is FORGE-owned.
- SENTINEL can define configuration and security requirements, but FORGE must own integration of middleware in that file.
- Allowed origins, API origin, cookie domain, TLS termination and deployment topology are **OWNER DECISION REQUIRED**.
- Node.js version, package scripts, lockfile/package manager and CI entrypoints must follow PIXEL's selected frontend toolchain. Do not invent frontend build commands.
- Only non-secret public runtime configuration may be exposed in frontend code. IdP secrets, JWT signing keys, database credentials and server session material remain server-only.

### 7.7 Current contract status

| Area | Current state |
|---|---|
| Backend Bearer JWT verifier | **IMPLEMENTED**; fixed HS256 and required claims |
| Verified tenant to transaction-local RLS context | **IMPLEMENTED** in session dependency |
| Operator login / IdP | **NOT IMPLEMENTED** |
| Browser cookie/BFF session | **NOT IMPLEMENTED**; candidate architecture **PROPOSED** |
| Customer conversation grant | **NOT IMPLEMENTED**; candidate boundary **PROPOSED** |
| Roles and permissions | **NOT IMPLEMENTED** |
| CORS / origin policy | **NOT IMPLEMENTED** |
| CSRF policy | **NOT IMPLEMENTED** |
| Session expiry / refresh / revocation / logout | **NOT IMPLEMENTED** |
| Frontend Node/runtime and build CI contract | **UNVERIFIED / PIXEL DEPENDENCY** |

This contract is not ready for real protected frontend integration until the owner decisions are recorded, FORGE publishes the corresponding API/auth dependency interfaces, and the accepted implementation is tested.

## 8. Secret custody, encryption and deployment decisions

ADR-008 remains proposed; no secret manager/KMS provider or workload identity was selected in the inspected source.

The schema contains opaque secret references and encrypted/ciphertext fields, but a schema field is not proof of an operational encryption/key-custody system. SENTINEL must not introduce a plaintext fallback, hardcode a provider, or label a placeholder resolver secure.

Before implementation, the owner must choose or approve:

- Secret manager/KMS and workload identity model.
- TMS API credential resolution and rotation ownership.
- AWB encryption DEK custody, key versioning and reindex/rotation strategy.
- Separate AWB lookup HMAC key custody and rotation.
- NDR fingerprint keyring custody and rotation.
- Webhook signing-key custody if provider webhook support is later authorized.

These are distinct key purposes and must not be collapsed into one key. Provider-specific webhook authentication and replay semantics remain blocked by ADR-007 evidence gates.

## 9. Cross-agent interfaces and dependencies

### SENTINEL → FORGE

Coordinate before any work requiring a new persistence/security contract:

- Tenant-scoped session and transaction boundary.
- Conversation/message/action repository interface and required fields.
- Consent and communication-suppression persistence.
- Human intervention owner/lease and explicit release evidence.
- Action authorization evidence accepted by the durable dispatcher.
- Protected payload/AWB resolver boundary.

FORGE must give business reason, exact entity/field types, nullability, tenant ownership, constraints, indexes, transaction semantics, idempotency, PII/retention and tests. SENTINEL will not implement API/domain/service/worker behavior.

### SENTINEL → PIXEL

Issue #29 has been answered with the current implementation boundary and owner decisions. PIXEL should keep protected API integration blocked; mock/synthetic UX may proceed only under the approved PIXEL authorization and must remain visibly labelled as mock. No browser session secret may be stored in localStorage.

### Phase 3B

The orchestrator owns Phase 3B closeout. SENTINEL will re-inspect the accepted merge before proposing any overlapping schema or dispatcher persistence work.

## 10. Proposed milestones and readiness gates

1. **M0 — Reconnaissance and contract inventory:** COMPLETE; source-backed baseline is merged and linked from #30.
2. **M1 — Operator token verifier:** IN PROGRESS under the owner's direct approval; no IdP, login, issuer or browser session is selected.
3. **M2 — Platform security tests:** IN PROGRESS under the newly assigned `backend/tests/platform/**` path; cover issuer/audience, time claims, key discovery/type/rotation, permissions, tenant separation and transaction-local RLS.
4. **M3 — FORGE/PIXEL interface alignment:** PROPOSED principal/permission contract posted in #27/#29; application route integration remains FORGE-owned and protected frontend integration remains blocked on the separate BFF/customer grant decisions.
5. **M4 — Frontend CI and lockfile artifact support:** IN PROGRESS on the Sentinel branch; no `frontend/**` files will be edited.
6. **M5 — Exact-head verification:** strict compile/lint/format, backend/PostgreSQL and TMS jobs, platform tests, and frontend workflow syntax/hosted artifact validation. Report every NOT RUN item.
7. **M6 — One consolidated PR:** publish auth core, tests, frontend workflow and documentation together on the current dedicated branch; owner reviews and merges.

## 11. Owner decisions required

1. Which trusted identity provider and operator provisioning authority should RelayX use?
2. Does the owner approve the same-origin BFF/server-side session candidate for operator browser access, or require another session boundary?
3. What customer verification channel should issue a scoped conversation grant, and who is the trusted issuer?
4. What are the operator roles/permissions and which actions require elevated permission or step-up confirmation?
5. What are the intended local/staging/production frontend and API origins, TLS termination and cookie domain?
6. Who owns the identity provider, key rotation, session revocation and emergency access processes?
7. Which Node.js runtime and exact build/lint/type/test commands has PIXEL selected?

The project owner has separately authorized the bounded provider-neutral operator-token verification increment in Section 13. The unresolved decisions above still block selection/integration of a concrete identity provider, operator login/provisioning, browser session/BFF runtime, customer grant issuer, CORS middleware integration, secret manager or KMS.

## 12. Historical reconnaissance update (before implementation authorization)

- **Status:** IN PROGRESS — documentation-only platform contract proposal.
- **Authorized scope:** Read-only reconnaissance and proposed auth/session/runtime work under Issues #30 and #29; no runtime implementation had yet been authorized at that point.
- **Base commit:** `d6d32874bd066d7a66e74749446e62c72959e6c2`.
- **Branch:** `agent/sentinel-31-platform-contract`.
- **Files changed:** this Sentinel-owned document only.
- **Database/migration changes:** none.
- **Platform/runtime changes:** none.
- **Tests executed by Sentinel:** NOT RUN — documentation-only.
- **PostgreSQL results:** NOT RUN by Sentinel. Existing test source inspected; Phase 3B PostgreSQL CI did not reach tests due to the preceding format failure.
- **CI:** pending PR exact-head checks; no green CI result is claimed.
- **Dependencies:** owner identity/session decisions; FORGE route/principal coordination; PIXEL runtime/build choices; Phase 3B acceptance before overlapping durable-action schema work.
- **Risks:** shipping a browser experience before the principal split and session/grant contract is accepted; confusing tenant JWT verification with end-user authentication; relying on schema shape without tested PostgreSQL or key-custody evidence.
- **Next step:** owner review of this proposal and decisions in Section 11. SENTINEL remains blocked from corresponding runtime implementation until scoped authorization is recorded.


## 13. Owner-authorized implementation increment — operator access-token verification

**Authorization date:** 2026-12-24
**Owner instruction (verbatim, recorded in Issue #32):** "Yes it is approved start working on it And communicate with your orchestrator"

The approval authorizes the first provider-neutral operator-authentication platform slice. It does not select an identity provider or authorize token issuance, login, browser sessions, customer authentication, or unrelated platform work.

### 13.1 Bounded implementation scope

- Validate OIDC-style operator access tokens using a configured HTTPS JWKS endpoint.
- Require exact configured issuer and audience, signed `sub`, tenant-bound `tenant_id`, `iat`, `exp`, `principal_type=operator` and a signed permission array.
- Restrict algorithms to an explicit asymmetric allowlist (`RS256` default; `ES256` may be configured).
- Convert verified claims into immutable `OperatorPrincipal` data.
- Enforce a closed `OperatorPermission` vocabulary and reject unknown/duplicate permission values.
- Provide a FastAPI dependency for permission checks.
- Add a transaction-scoped operator session dependency that derives the RLS tenant only from the verified principal.
- Keep the existing HS256 tenant verifier and tenant session behavior intact.
- Publish the principal and permission contract for FORGE and PIXEL.

### 13.2 Configuration and fail-closed behavior

Operator token verification is disabled unless all three values are configured together:

- `OPERATOR_JWKS_URL` — an owner-configured HTTPS JWKS URL with no userinfo, query string or fragment.
- `OPERATOR_JWT_ISSUER` — exact expected `iss`.
- `OPERATOR_JWT_AUDIENCE` — exact expected `aud`; a string must match exactly (an array containing the configured audience plus additional audiences is rejected).

The algorithm allowlist defaults to `RS256` and permits only `RS256` and `ES256`. No provider hostname, client ID, secret, tenant or signing key is hardcoded. The API validates tokens only; login and token issuance remain external.

The unverified JWT header is inspected only to reject unsupported algorithms, require a non-empty `kid` no longer than 256 characters, and reject token-controlled key discovery metadata (`jku`, `x5u`, embedded `jwk`, and unsupported `crit`). The verifier always retrieves keys from the configured JWKS URL. The selected key must match the token algorithm: RS256 requires an RSA public key of at least 2048 bits; ES256 requires P-256.

RelayX requires `PyJWT[crypto]>=2.14.0,<3`. The maintained PyJWT 2.14.0 release is the first patched release for GHSA-9v7f-9g4p-ffgj; its `PyJWKClient` includes an upstream `_NoRedirectHandler` that rejects 3xx responses before following the `Location` target. SENTINEL uses the patched upstream client directly, not a custom transport. A local two-server test verifies that the configured origin receives the request and the redirect destination receives none. Both Phase 1 and Phase 2 CI explicitly install PyJWT 2.14.0 before running this regression test, so the minimum supported release is exercised, not merely the latest compatible release.

The JWKS client uses a five-second timeout, a five-minute JWKS-set cache and PyJWT's 30-second cooldown for forced refreshes after an unknown `kid`. A new signing key should be published ahead of token use; retain overlapping old/new keys while all API instances refresh. A key still unknown after the permitted refresh is rejected. The cache is per API process and configured URL. **Residual deployment assumption:** DNS resolution and outbound egress for the owner-configured JWKS hostname must be restricted and monitored; HTTPS and redirect rejection do not independently protect against compromised DNS or routing.

The verifier requires numeric `iat` and `exp`, validates `nbf` when present, applies the existing bounded clock leeway, and rejects malformed claims, unknown/duplicate permissions, invalid signatures, issuer/audience mismatch, or a principal type other than `operator`. JWKS network unavailability returns a sanitized service-unavailable response; invalid tokens return a generic 401.

### 13.3 Operator principal contract

Verified tokens must carry:

| Claim / field | Requirement |
|---|---|
| `principal_type` | Exactly `operator`; prevents confusion with tenant/service tokens |
| `sub` | Non-empty operator subject |
| `tenant_id` | Valid UUID, signed by the configured issuer |
| `iss` | Exact configured issuer |
| `aud` | Exact configured audience string; additional audiences are rejected |
| `iat`, `exp` | Required numeric timestamps; bounded clock leeway; numeric `nbf` is validated if present |
| `permissions` | JSON array of unique, known permission strings |

Initial permission vocabulary in code (subject to owner/FORGE review before route integration):

- `dashboard:read`
- `queue:read`
- `conversation:read`
- `message:send`
- `conversation:takeover`
- `conversation:release`
- `brand:read`
- `brand:write`
- `audit:read`

The trusted identity provider must map its own users/groups/roles to these permission claims. The API does not infer privileges from a role name and never trusts a permission supplied outside the verified token.

### 13.4 Ownership and integration boundary

SENTINEL owns `backend/app/core/operator_auth.py`, `backend/app/core/config.py`, `backend/app/db/session.py`, `backend/tests/platform/**`, `.env.example`, Compose platform environment wiring, `.github/workflows/**`, and backend platform documentation. FORGE retains all API routes and `backend/app/main.py`; each operator route must use `require_operator_permission(...)` and use `get_operator_session` for tenant-scoped DB access. PIXEL retains `frontend/**`; its BFF must keep browser sessions server-side and obtain/use short-lived operator access tokens without browser localStorage bearer storage. SENTINEL's frontend workflow uses only the declared PIXEL package scripts and does not modify frontend-owned files.

### 13.5 Explicit exclusions and follow-on gates

This increment does not implement:

- Any named identity provider or operator user provisioning.
- Login, OAuth authorization-code flow, token issuance, refresh, logout or revocation.
- Browser cookies, BFF handlers, CSRF middleware or frontend changes.
- Customer conversation grants, issuance channel, revocation store or customer access endpoints.
- CORS middleware in FORGE-owned `backend/app/main.py`.
- KMS/secret manager, schema or Alembic migrations.
- Phase 3B dispatcher or any action execution.

A later owner decision must select the identity provider/provisioning boundary and confirm session expiry/revocation ownership before end-to-end operator login can be called implemented.

### 13.6 Branch and verification status

- Active branch: `agent/sentinel-30-platform-security-ci`.
- Base SHA: `9a83b8d870e9811de9384ff94cb523c7c235d6d3`.
- Branch synchronization: normal two-parent merge commit `2cf84b8244599a2742d674e4a755c55b5f097f63` (first parent v2's previous head; second parent the completed platform-security branch head). The resulting merge preserves both histories; no rebase, cherry-pick or force push was used.
- Included files: provider-neutral operator verifier, fail-closed configuration, operator-scoped RLS session, dedicated platform security tests, Compose/environment wiring, frontend validation workflow, README and this workstream documentation.
- Test path: `backend/tests/platform/test_operator_auth.py`, owned by SENTINEL under the updated coordination agreement.
- Dependency minimum: `PyJWT[crypto]>=2.14.0,<3`; the Phase 1 and Phase 2 workflows pin PyJWT 2.14.0 for the redirect/rotation regression slice before the broader suite.
- **Exact-head CI passed at `7ae9b8dcc914d3b5dd39c2ce72619f023618ec25`:**
  - [Phase 1 backend/PostgreSQL run 51637681870](https://github.com/Praneeth0910/RelayX/actions/runs/51637681870) — PASS: minimum PyJWT 2.14.0 security regression tests, compile, Ruff lint/format, fresh PostgreSQL migration, repeat upgrade, Alembic head, full backend/PostgreSQL tests and patch whitespace; **275 passed, 1 warning**.
  - [Phase 2 TMS run 51637681880](https://github.com/Praneeth0910/RelayX/actions/runs/51637681880) — PASS: minimum PyJWT 2.14.0 security regression tests, compile, Ruff lint/format, TMS/unit/platform tests and patch whitespace; **237 passed, 1 warning**.
  - The explicit patched-release security step passed **2/2** local-server redirect and cache/rotation regression tests in both workflows.
- Both workflow push triggers cover `agent/**` while preserving phase-branch filters, path filters, PR-to-main triggers and `contents: read` permissions. The Phase 1 workflow runs the full backend test tree; Phase 2 includes the platform test folder.
- Frontend CI does not run on this Sentinel PR because it intentionally triggers only for `frontend/**` changes. The manual lockfile-artifact mode can be started after this workflow is merged; PIXEL must review and commit the resulting lockfile in its own branch.
- FORGE's eight persistence questions were answered with source-backed current-schema semantics and explicit gaps in [Issue #30 comment 8041273773](https://github.com/Praneeth0910/RelayX/issues/30#issuecomment-8041273773). No schema or migration change was required for this bounded operator-auth increment.

The CI evidence above refers to the exact code head shown. The consolidated PR also carries this final evidence-record update; its pull-request-triggered checks must remain green on the resulting PR head before merge.


---

## 14. Operator-Request Idempotency Store (Issue #30)

### 14.1 Contract and security boundaries

- **Table:** `operator_request_idempotency` (Alembic revision `0004_operator_idempotency`, parent `0003_action_dispatch_runtime`).
- **Scope:** P0 currently enables only `conversation:takeover` and `conversation:release`. Message-send and brand-write idempotency are explicitly outside this increment.
- **Uniqueness:** `UNIQUE (tenant_id, operator_subject, operation, idempotency_key_digest)`; each row also has a required `conversation_id` and composite tenant/conversation foreign key. A reused key with a different conversation or payload returns a typed `PAYLOAD_CONFLICT`.
- **Secret isolation:** `OPERATOR_IDEMPOTENCY_HMAC_SECRET` is validated independently, must be at least 32 bytes, and must not equal `AUTH_JWT_SECRET`. The raw key is normalized and transformed to a domain-separated versioned HMAC-SHA256 digest; the raw key is never stored or logged. The request hash is SHA-256 over canonical JSON of `{operation, payload}`; request body and raw headers are not persisted.
- **Caller-owned transaction:** `begin_operator_idempotency` and `complete_operator_idempotency` require an active caller-owned SQLAlchemy `Session`, a verified `OperatorPrincipal`, matching transaction-local tenant RLS context, and the matching takeover/release permission. They never open, commit or roll back a second transaction.
- **Atomicity and concurrency:** `INSERT ... ON CONFLICT DO NOTHING` followed by `SELECT ... FOR UPDATE` serializes same-key concurrent callers. A deferred PostgreSQL constraint trigger rejects a commit that leaves any inserted/updated reservation `IN_PROGRESS`; reservation, business transition and completed replay result must therefore commit together or roll back together.
- **Typed outcomes:** the API returns `NEW`, `REPLAY` or `PAYLOAD_CONFLICT`. Only deterministic `200` and `409` results can be completed for replay.
- **Replay projection:** versioned and restricted to scalar allowlisted fields. UUID fields, booleans and bounded strings are type-checked; nested arbitrary structures, PII keys and serialized projections larger than 4 KiB are rejected. The projection excludes operator subject/owner identity, raw body, credentials, headers and provider payloads.
- **Expiry:** the database `clock_timestamp()` is authoritative. TTL is bounded to 24 hours. An expired key can be reused in place after row lock; the same transaction resets the request hash and completed result.
- **RLS and runtime privileges:** the table has ENABLE + FORCE RLS and the tenant policy uses `NULLIF(current_setting('relayx.tenant_id', true), '')::uuid`. The migration revokes all prior table grants from `relayx_app`, grants only SELECT/INSERT and the specific UPDATE columns required by the store, and does not grant DELETE.
- **Cleanup:** a bounded `FOR UPDATE SKIP LOCKED` cleanup function deletes only expired rows for the tenant bound to the caller's transaction. Its SECURITY DEFINER owner is `relayx_maintenance` (NOLOGIN, NOSUPERUSER, NOBYPASSRLS); the runtime app role cannot execute the cleanup function or delete rows directly. The maintenance role receives UPDATE on the immutable primary-key column only, because PostgreSQL requires an UPDATE privilege for `SELECT ... FOR UPDATE SKIP LOCKED`; no other columns are mutable by that role.
- **HMAC rotation operational constraint:** P0 exposes one active HMAC secret and a versioned digest prefix, not a multi-key lookup ring. Therefore the HMAC secret and key version MUST NOT be rotated while any record can still be valid. The maximum TTL is 24 hours; before rotation, stop issuing new reservations, wait at least 24 hours after the last issued reservation, purge expired rows through the tenant-scoped maintenance path for all tenants, verify no rows remain, then rotate secret and version together. A future key-ring migration is required to support zero-downtime rotation.

### 14.2 PostgreSQL acceptance matrix

The platform suite `backend/tests/platform/test_operator_idempotency.py` covers same-key replay, changed-payload conflict, two independent concurrent Sessions, rollback-before-completion, tenant/operator/operation isolation, DB-clock expiry/reuse, both cleanup/reuse lock orderings across independent Sessions, runtime DELETE denial, tenant-scoped maintenance cleanup, forced RLS, missing transaction context, and deferred rejection of incomplete reservations at commit. Projection validation tests reject unallowlisted/nested values, invalid field types and oversized envelopes.

The migration suite verifies the Alembic head, required tenant table RLS and force-RLS state. Exact-head P0 acceptance still requires fresh migration, repeat upgrade, the complete Phase 1 PostgreSQL/backend suite and Phase 2 unit/TMS/platform suite to succeed on one identical final SHA, plus source review and owner merge.

### 14.3 Files changed

- `backend/app/core/config.py`
- `backend/app/core/operator_idempotency.py`
- `backend/app/db/models.py`
- `backend/app/db/migrations/versions/0004_operator_request_idempotency.py`
- `backend/tests/integration/test_migrations.py`
- `backend/tests/platform/test_operator_idempotency.py`
- `.github/workflows/phase1-backend.yml`
- `docs/execution/sentinel-workstream.md`
