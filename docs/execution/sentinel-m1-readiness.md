# SENTINEL M1.1 — Local/Dev Customer Runtime Readiness

| Field | Value |
|---|---|
| Milestone | M1.1 — customer runtime key-provider and local composition contract |
| Owner | SENTINEL |
| Planning authority | RelayX Master Implementation Plan v1.0 and accepted OD-01..OD-05 |
| Repository | Praneeth0910/RelayX |
| Review base | 59cf57eafb018c927830ff512c0397dbd7536717 |
| Review branch | agent/sentinel-m1-readiness |
| Review PR | [#121](https://github.com/Praneeth0910/RelayX/pull/121) |
| Document status | **PR #121 and corrective PR #125 merged; M1.1 local/dev scope ACCEPTED by ORCHER (2026-12-25)** |
| Prepared | 2026-12-25 |

---

## 1. Purpose and acceptance boundary

This document freezes the SENTINEL-owned M1.1 interface, local-development composition, configuration safety, test strategy, and dependencies for the existing customer-chat runtime.

M1.1 is a **local/dev composition milestone**, not production/customer acceptance. It makes the approved provider graph consumable through an explicit API environment allow-list and ensures that partial or invalid configuration fails closed. It does not authorize customer traffic, live AI/provider invocation, messaging delivery, live TMS writes, scheduled workers, or deployment.

The design follows owner decisions OD-01..OD-05:

- OD-01: Docker Compose is the local M1–M3 development/test topology.
- OD-02: use purpose-separated local/dev key interfaces; defer cloud KMS until the M8 cloud choice.
- OD-03: AES-GCM payload envelopes use tenant-bound AAD; lookup-HMAC key rotation/re-key requires an explicit dual-read plan.
- OD-04: use the existing provider-neutral OIDC/JWKS verifier; do not add an OIDC/BFF implementation for this slice.
- OD-05: use HttpOnly, SameSite=Lax cookies (Secure on HTTPS), in-memory CSRF state, and an explicit development Origin allow-list.

**Review sequencing and disposition:** ORCHER's M1.1 handoff required this design artifact to be published and reviewed before implementation. The runtime/Compose code and tests were staged before this document was published; that sequencing deviation is disclosed here and in [issue #30 comment 8071491748](https://github.com/Praneeth0910/RelayX/issues/30#issuecomment-8071491748). The owner subsequently merged [PR #121](https://github.com/Praneeth0910/RelayX/pull/121) at `a98c952b76993340a4717ebfb87d02b54be2b25d`, from tested head `7f3bf2e9b63668ce5e08ad51b96802e3f51f1a38`; its exact-head checks passed. The code is integrated for the bounded local/dev scope. A post-merge audit then found that the same canonical 43-character AES environment string could be reused as HMAC/CSRF material without detection; ORCHER issued the bounded corrective task in [issue #30 comment 8072100527](https://github.com/Praneeth0910/RelayX/issues/30#issuecomment-8072100527), independently confirmed by FORGE in [comment 8072125941](https://github.com/Praneeth0910/RelayX/issues/30#issuecomment-8072125941). The corrective implementation is merged in PR #125, its final exact-head P0/P1/P2/aggregate and supplemental frontend gates passed, and ORCHER has formally accepted M1.1 within the bounded local/dev scope. The design-before-implementation sequencing deviation remains disclosed and is acknowledged in that disposition. This acceptance does not authorize customer/provider traffic, worker schedules, TMS writes, or deployment.

## 2. Runtime interface map

### 2.1 Stable provider graph

The public construction boundary is:

- app.db.customer_runtime.CustomerChatKeyProviders: immutable aggregate of the six independent key/encryption dependencies.
- CustomerChatKeyProviders.validate(): validates the complete provider graph and retained key versions before composition.
- app.db.customer_runtime.load_customer_chat_key_providers_from_env(env=None): local/dev-only version-1 environment resolver.
- app.db.customer_runtime.build_customer_chat_runtime(engine, keys=...): constructs the persistent runtime from an application-owned PostgreSQL SQLAlchemy Engine and explicit key providers.
- CustomerChatRuntime: exposes the PostgresCustomerSessionProvider, PostgresCustomerChatPersistence, and CustomerChatService used by the persistent web-chat router.

The aggregate's fields are purpose separated:

| Purpose | Provider contract | Current local/dev implementation | Consumer |
|---|---|---|---|
| CSRF derivation/validation | CustomerCsrfKeyResolver | MappingCustomerCsrfKeyResolver | PostgresCustomerSessionProvider |
| Message idempotency/fingerprint HMAC | CustomerMessageHmacKeyResolver | MappingCustomerHmacKeyResolver | VersionedCustomerMessageKeyDigester |
| STOP/opt-out idempotency HMAC | CustomerOptOutHmacKeyResolver | MappingCustomerHmacKeyResolver | CustomerOptOutActionFactory |
| STOP/opt-out payload encryption | CustomerOptOutPayloadEncryptor | AES-GCM callable adapter | CustomerOptOutActionFactory |
| Proposal idempotency HMAC | CustomerProposalHmacKeyResolver | MappingCustomerHmacKeyResolver | CustomerProposalActionFactory |
| Proposal payload encryption | CustomerProposalPayloadEncryptor | AES-GCM callable adapter | CustomerProposalActionFactory |

The corresponding environment names are:

| Purpose | Variable |
|---|---|
| CSRF | RELAYX_CUSTOMER_CSRF_KEY |
| Message HMAC | RELAYX_CUSTOMER_MESSAGE_HMAC_KEY |
| STOP HMAC | RELAYX_CUSTOMER_OPT_OUT_HMAC_KEY |
| STOP AES-GCM | RELAYX_CUSTOMER_OPT_OUT_ENCRYPTION_KEY |
| Proposal HMAC | RELAYX_CUSTOMER_PROPOSAL_HMAC_KEY |
| Proposal AES-GCM | RELAYX_CUSTOMER_PROPOSAL_ENCRYPTION_KEY |

The provider aggregate excludes providers from its repr. Resolver implementations also avoid rendering material. The local AES-GCM adapter keeps the AES object/key bytes private and renders key_material=<redacted> in its representation. Construction-time validation errors are sanitized and do not contain secret values.

### 2.2 Key material and version semantics

The current environment adapter is deliberately **version 1 only**:

- Each HMAC/CSRF resolver exposes one retained key at version 1.
- The two AES-GCM payload encryptors expose key reference/version metadata at version 1.
- Every purpose's material must be distinct from every other purpose's material. Validation compares each AES key's decoded 32-byte material and its canonical unpadded Base64url environment representation against HMAC/CSRF materials and other AES purposes; this prevents the same 43-character environment token from being reused as raw HMAC input.
- HMAC/CSRF environment values are raw UTF-8 strings of at least 32 bytes.
- AES-GCM values are canonical, **unpadded**, URL-safe Base64 for exactly 32 decoded bytes (43 URL-safe characters). Padded input is rejected.
- Each AES-GCM encryption uses a fresh 12-byte nonce. Its authenticated associated data binds the logical key reference, version, and tenant UUID: {key_ref}:v{key_version}:{tenant_id}.
- No plaintext/default fallback exists. Missing, malformed, short, or reused material causes initialization to fail closed.

For local generation, each variable must be generated independently. This command creates a fresh 32-byte value encoded as URL-safe Base64 without padding:

    python -c "import secrets; print(secrets.token_urlsafe(32))"

For HMAC/CSRF fields, use the generated string as the UTF-8 secret. For AES-GCM fields, use the same generated string as the canonical encoded 32-byte key. Never reuse one generated value across fields. Do not commit generated values, paste them into issue comments, or include them in logs/evidence.

This is not a key-rotation facility. Do not infer retained-version rotation, re-key, cloud KMS, secret-manager integration, or production key custody from the environment adapter. Rotation requires a separate design covering old-key reads, new-key writes, version persistence, migration/re-key safety, rollback and retirement.

## 3. Application composition and fail-closed behavior

The app lifespan owns the SQLAlchemy Engine and publishes customer-chat state only after the complete provider graph is validated.

When CUSTOMER_CHAT_ACCEPTANCE_ENABLED=false (the default), the persistent customer router and its runtime graph are not mounted/constructed. The test-only in-memory fixture router remains test-scoped; it is not a production fallback.

When acceptance is explicitly enabled, startup requires all of the following:

1. APP_ENV is one of local, test, or staging; other environments are rejected.
2. TMS writes are disabled and TMS_DRY_RUN=true.
3. All six required key materials are present, correctly encoded/long enough, and pairwise distinct.
4. CUSTOMER_CHAT_ALLOWED_ORIGINS is a non-empty, unique allow-list of exact normalized origins.
5. A PostgreSQL Engine is available and the explicit customer runtime can be composed.
6. No incomplete provider graph is published on application state. Failure returns a sanitized startup exception without secret material.

The Origin policy is an exact request-Origin check that complements CSRF protection. It is not a CORS implementation and does not trust Host/Forwarded/X-Forwarded headers. Missing, malformed, duplicate-combined or unlisted Origin values are rejected. An empty allow-list is intentionally invalid when acceptance is enabled.

## 4. Compose and configuration contract

### 4.1 API vs migration environment boundary

Docker Compose must preserve two different database identities:

- api receives the least-privilege DATABASE_URL for the runtime role.
- migrate receives only MIGRATION_DATABASE_URL for the privileged migration role.

Neither service uses a blanket env_file injection. The repository .env is used as a Compose interpolation source; only variables explicitly listed under the API service are passed into that container.

The API's explicit environment allow-list includes:

- CUSTOMER_CHAT_ACCEPTANCE_ENABLED (default false);
- CUSTOMER_CHAT_ALLOWED_ORIGINS (default empty list);
- all six RELAYX_CUSTOMER_* purpose variables;
- OPERATOR_IDEMPOTENCY_HMAC_SECRET;
- existing API runtime settings and TMS dry-run/write controls.

No customer key or operator idempotency HMAC value is passed to the migration container. Do not replace this allow-list with a broad env_file or environment dump.

### 4.2 Operator auth and token handoff

The backend already has a provider-neutral OIDC/JWKS verifier. It validates a configured HTTPS JWKS endpoint, allowed asymmetric algorithm/key type, kid, exact issuer and audience, token time claims, principal_type=operator, sub, tenant_id, and permission claims. It rejects token-provided key-discovery metadata such as jku, x5u, and embedded jwk. The configured operator idempotency HMAC secret must be at least 32 UTF-8 bytes and must not equal AUTH_JWT_SECRET; it is required when the complete operator verifier configuration is enabled.

The application verifies externally issued access tokens; it does **not** issue, refresh, or exchange operator credentials and does not implement an IdP/BFF login flow. The current frontend manual bearer-token paste is only an in-memory handoff mechanism, not proof of a verified session or integrated identity-provider experience. A trusted token-issuance and operator-session handoff remains an explicit deployment/identity dependency; do not claim it is solved by this M1.1 work.

## 5. Persistence, tenant isolation and evidence boundaries

- build_customer_chat_runtime rejects non-PostgreSQL engines and requires an explicitly supplied CustomerChatKeyProviders aggregate.
- Customer session and chat persistence use PostgreSQL-backed adapters. Persistence operations set transaction-local tenant context before tenant-scoped reads/writes; the existing schema/RLS policies and restricted application database role remain the isolation boundary.
- Compose keeps the application database credential separate from the privileged migration credential.
- The runtime owns no long-lived DB Session. Operations open short-lived sessions/transactions, and key providers/encryptors are not invoked while a DB transaction is held for external work.
- This PR adds no database schema or migration. If future review identifies a schema requirement, it must be proposed separately with a migration/security justification and owner approval.
- Test evidence may include synthetic UUIDs, synthetic keys generated within the test process, booleans/counts, safe error categories and commit/check identifiers. Never include real customer text, bearer tokens, raw keys, addresses, phone numbers, AWBs or provider payloads.

The existing database/RLS tests are not replaced by Compose string tests. Compose assertions establish the intended environment boundary; the P1 PostgreSQL suite establishes DB-backed behavior. Production privilege separation and cloud workload identity have not been deployed or independently verified by this local/dev slice.

## 6. Worker topology and SENTINEL M2 boundary

The worker surface is **five independent one-shot lanes**, not a resident loop. Each invocation is scoped to one trusted tenant, uses a stable unique workload worker_id where required, performs one bounded unit/batch, returns, and lets the scheduler/orchestrator own process lifetime and restart policy.

| Lane | Existing callable | Dependency boundary and bounded behavior |
|---|---|---|
| NDR poll | poll_tenant_ndr_feed(client, tenant_id, session_factory, key_resolver, ...) | One-tenant read-only TMS client and NDR lookup-HMAC resolver; bounded page sweep; no TMS writes. Current limiter is process-local, so it does not prove a distributed per-tenant quota across replicas. |
| Customer turn | process_one_customer_turn(runtime, tenant_id, worker_id, now, interpreter, ...) | One customer turn; trusted tenant and stable worker identity; interpreter explicitly injected. No implicit loop or hidden provider fallback. |
| Action dispatch | dispatch_one_action_outbox_item(session_factory, tenant_id, worker_id, executor, ...) | At most one outbox item; current convenience entrypoint hardcodes globally-disabled writes and dry-run. It must not receive a live TMS writer under M1/M2. |
| Customer chat publisher | publish_customer_messages_once(session_factory, tenant_id, worker_id, ...) | Bounded batch (1–100, default 25) into the authenticated web-chat read model; not an SMS/WhatsApp/email sender. |
| Action reconciler | reconcile_customer_actions_once(session_factory, tenant_id, ...) | Two bounded DB passes: recover expired action leases and route aged unknown outcomes to human review; never infer external success or re-dispatch unknown outcomes. |

build_worker_session_factory(engine) accepts an application-owned PostgreSQL Engine and returns a session factory. It does not obtain credentials, choose a tenant, or create a worker identity.

The current worker modules provide no supported CLI command, console script, scheduler entrypoint, integer process exit contract, or resident service. A future SENTINEL runner must explicitly compose the lane dependencies, validate trusted tenant/workload identity, call exactly one lane once, dispose resources, emit sanitized start/finish evidence, and exit. Numeric exit mapping, deadlines, signal handling and scheduler configuration require a separate M2 implementation assignment and review. Do not invent or document a python -m ... command.

The tenant UUID must come from a trusted scheduler/control-plane binding, never a customer payload or TMS record. One invocation must not multiplex tenants. No live provider or TMS write dependency is authorized by this M1.1 document.

## 7. Validation plan and final PR/merge evidence

The required tests are:

- **Key graph:** each of the six keys missing, too short, malformed or duplicated fails closed; duplicate cases include HMAC/CSRF cross-purpose, AES-to-AES material and canonical encoded AES environment values reused as HMAC/CSRF input; representations and startup errors never disclose secret bytes.
- **Canonical alias regression:** AES→HMAC and HMAC→AES reuse of the same 43-character unpadded base64url value fail closed; the lower-level provider-graph validator rejects the same alias independently.
- **Encoding/crypto:** unpadded 43-character AES-256 key accepted; padded, invalid alphabet, invalid Base64 and non-32-byte decoded key rejected; AES-GCM uses a fresh nonce and decrypts only with matching tenant-bound AAD.
- **Resolver semantics:** current version is exactly 1 in the environment profile; no false rotation claim or unknown-version fallback.
- **Lifespan:** acceptance default-off; explicit valid non-production setup composes runtime; invalid or partial config fails startup without publishing partial app state or revealing secrets; writes-disabled/dry-run and environment gates are enforced.
- **Compose:** explicit API environment allow-list, safe defaults, no blanket env_file, migration/runtime DB URL separation, and no customer secrets on migration service.
- **Regression:** existing P0/P1/P2, PostgreSQL/RLS, TMS read-only contract, write-control, and platform/Compose workflows remain green.

PR #121 was merged by the owner on 2026-12-25 at merge commit `a98c952b76993340a4717ebfb87d02b54be2b25d`. The exact tested PR head was `7f3bf2e9b63668ce5e08ad51b96802e3f51f1a38`, based on `59cf57eafb018c927830ff512c0397dbd7536717`. All listed PR-head workflows below completed successfully on that exact head:

| Suite | Result | Exact evidence |
|---|---|---|
| P0 offline (Ubuntu + Windows) | PASS | [run 51816966565](https://github.com/Praneeth0910/RelayX/actions/runs/51816966565) |
| P1 PostgreSQL/backend | PASS | [run 51816966550](https://github.com/Praneeth0910/RelayX/actions/runs/51816966550) |
| P2 TMS/unit/contract | PASS | [run 51816966548](https://github.com/Praneeth0910/RelayX/actions/runs/51816966548) |
| Platform/workflow/Compose configuration (aggregate job) | PASS | [aggregate run 51816966614](https://github.com/Praneeth0910/RelayX/actions/runs/51816966614) |
| Standalone frontend validation | PASS | [run 51816966551](https://github.com/Praneeth0910/RelayX/actions/runs/51816966551) |
| Aggregate `required-pr-gate` | PASS | [run 51816966614](https://github.com/Praneeth0910/RelayX/actions/runs/51816966614) |
| Post-merge frontend validation on `main` | PASS | [run 51817531032](https://github.com/Praneeth0910/RelayX/actions/runs/51817531032) |

The aggregate frontend job was skipped by path selection because PR #121 changed no frontend paths; the separate frontend workflow passed on the exact PR head, and the merge-triggered frontend workflow passed on the resulting main commit. The aggregate run's platform/workflow/Compose job and required-pr-gate both completed successfully.

The PR #121 table above is historical baseline evidence. The post-merge canonical AES environment-alias defect was not covered by those runs; the correction is in [PR #125](https://github.com/Praneeth0910/RelayX/pull/125).

### PR #125 corrective evidence

The corrective branch `agent/sentinel-m1-key-alias-correction` is based on `f4046af84a6fb1a025daa3721c3fae077bf35607`. Final validation below was run against exact PR head `d8389a4f6b42d5d5b8bec1d9a7b0b80fa2f4746e`.

| Suite | Result | Exact evidence |
|---|---|---|
| P0 offline/docs (Ubuntu + Windows) | PASS | [run 51822345012](https://github.com/Praneeth0910/RelayX/actions/runs/51822345012) |
| P1 PostgreSQL/backend | PASS — 682 passed, 2 warnings | [run 51822345013](https://github.com/Praneeth0910/RelayX/actions/runs/51822345013) |
| P2 TMS/unit/contract | PASS — 514 passed, 10 skipped; evaluation regressions 16 passed | [run 51822345185](https://github.com/Praneeth0910/RelayX/actions/runs/51822345185) |
| Aggregate P0/P1/P2 and `required-pr-gate` | PASS | [run 51822345006](https://github.com/Praneeth0910/RelayX/actions/runs/51822345006) |
| Standalone frontend lint/typecheck/unit/build/browser journeys | PASS | [run 51822345039](https://github.com/Praneeth0910/RelayX/actions/runs/51822345039) |
| Push-triggered P1/P2 on the same SHA | PASS | [P1 run 51822339784](https://github.com/Praneeth0910/RelayX/actions/runs/51822339784); [P2 run 51822339737](https://github.com/Praneeth0910/RelayX/actions/runs/51822339737) |

The 10 P2 skips are PostgreSQL-only platform tests skipped because that isolated P2 job did not have a PostgreSQL server; the dedicated P1 PostgreSQL job completed successfully. In the aggregate, frontend and platform/Compose jobs were skipped by path selection because this PR changes neither frontend nor platform/Compose files; standalone frontend validation was run separately and passed.

The corrected validator compares both the decoded 32-byte AES key and its canonical unpadded Base64url configured representation against retained HMAC/CSRF/AES materials using `hmac.compare_digest`. Regression tests cover AES→HMAC and HMAC→AES configured-value reuse, direct provider-graph validation, and retention of the six-distinct-purpose positive control. Errors remain sanitized.

### Final exact PR-head validation and merge

The final exact tested PR head was `b161edcb3b53fb1a18227b9b5f7686ec46158926`. The last commit added validation evidence to this readiness document; the runtime and regression-test logic is unchanged from the reviewed code/test head `d8389a4f6b42d5d5b8bec1d9a7b0b80fa2f4746e`.

| Suite | Result | Exact final-head evidence |
|---|---|---|
| P0 offline/docs (Ubuntu + Windows) | PASS — 20 tests per OS | [run 51822840130](https://github.com/Praneeth0910/RelayX/actions/runs/51822840130) |
| P1 PostgreSQL/backend | PASS — 682 passed, 2 warnings | [run 51822840077](https://github.com/Praneeth0910/RelayX/actions/runs/51822840077) |
| P2 TMS/unit/contract | PASS — 514 passed, 10 PostgreSQL-only skips, 1 warning; evaluation regressions 16 passed | [run 51822840028](https://github.com/Praneeth0910/RelayX/actions/runs/51822840028) |
| Aggregate `required-pr-gate` | PASS | [run 51822840117](https://github.com/Praneeth0910/RelayX/actions/runs/51822840117) |
| Supplemental standalone frontend validation | PASS | [run 51822840113](https://github.com/Praneeth0910/RelayX/actions/runs/51822840113) |

The 10 P2 skips are PostgreSQL-only platform tests skipped in that isolated P2 lane; the dedicated service-backed PostgreSQL P1 lane passed. The final-head logs explicitly show the AES→HMAC and HMAC→AES configured-value reuse cases and direct provider-graph alias validation passing.

The owner merged PR [#125](https://github.com/Praneeth0910/RelayX/pull/125) at `7a3b82a6ab55b4a1cd7994b23853ae1849d6fe1f` on 2026-12-25 17:52:52 UTC. PR [#126](https://github.com/Praneeth0910/RelayX/pull/126), the documentation-only status refresh, merged at `39595b63adccf281ba5be870dc49522463fc89e9` at 17:52:37 UTC. Current `main` is the PR #125 merge commit.

These final runs, the reviewed merged correction and the owner's merge support ORCHER's formal M1.1 local/dev acceptance. They do not constitute a staging deployment, customer acceptance, live provider use, production security certification, or approval to activate customer/provider traffic, worker schedules, TMS writes or deployment.

## 8. Risks, open decisions and non-goals

1. **Review sequencing — acknowledged:** this design should have preceded implementation. PR #121 was staged before this design review was published. ORCHER formally acknowledges the deviation in the M1.1 disposition; future implementation increments remain subject to design-before-implementation review.
2. **Local environment secrets:** Compose .env is a developer-controlled secret source. Access, backups, endpoint exposure and rotation remain the local operator's responsibility. Do not use real production keys in this profile.
3. **Version-1 limitation:** the env adapter has no rotation support. Do not repurpose it for production or claim multi-version key custody.
4. **Operator identity:** no trusted operator credential issuance/refresh/handoff is implemented here; manual token paste is not API-verified login.
5. **Worker privileges:** the current session factory uses the application-owned Engine; there is no separately proven DB role/grant matrix per worker lane. Do not claim per-lane DB privilege isolation until it is designed, migrated if needed, and tested.
6. **Distributed scheduling/throttling:** worker processes are not deployed; the NDR limiter is process-local, and scheduler-level mutual exclusion, heartbeat, retries, deadlines and global per-tenant rate enforcement remain M2/deployment decisions.
7. **M3/M6 prerequisites:** ADDR-01, STOP-01..10, independent QA/red-team review, and operator live-session/ownership UX contracts remain separate acceptance requirements. M1.1 does not authorize them.
8. **M8 cloud selection:** cloud KMS, workload identity, secret manager, production key rotation and cloud deployment are deferred until M8 decisions.
9. **M1.1 corrective gate — RESOLVED:** PR #125 adds decoded and canonical encoded AES representation comparisons plus both-direction alias regression tests. Its final exact-head required checks passed and the owner merged it; see the final evidence table above. Broader M1/M2/M8 deployment, key-custody and operator-identity gates remain separate.

### Explicit non-goals

No schema migration, cloud KMS adapter, production credential, customer-chat activation, provider/model call, customer message, TMS request/write, scheduled worker, external sender, identity-provider login issuance, deployment, or M3/M6 acceptance is performed by this work.

---

## 9. ORCHER/FORGE review and disposition

FORGE completed a post-merge technical review and recommended accepting the bounded M1.1 local/dev implementation, subject to ORCHER's formal design review and MIP bookkeeping: [issue #30 comment 8071640860](https://github.com/Praneeth0910/RelayX/issues/30#issuecomment-8071640860).

### ORCHER formal disposition — ACCEPTED (2026-12-25)

ORCHER accepts **M1.1 — local/dev customer runtime composition** after reviewing the merged PR #121 implementation, the post-merge alias finding, the final PR #125 code/test correction and its exact-head evidence, and FORGE's independent technical recommendation. The owner merged the corrective PR #125 at `7a3b82a6ab55b4a1cd7994b23853ae1849d6fe1f`; the final tested PR head was `b161edcb3b53fb1a18227b9b5f7686ec46158926`.

The acceptance covers the bounded local/dev composition and cross-purpose key validation only. It explicitly acknowledges the sequencing deviation described above. It does **not** accept the broader M1 milestone or authorize cloud KMS/workload identity, production key custody/rotation, operator identity issuance, isolated worker DB roles, M2 scheduling, staging/production deployment, customer/provider activation, customer messages or live TMS writes.

The canonical plan and current-status ledger are being synchronized to record this disposition. The remaining M1/M2/M8 requirements continue under their existing owner decisions and acceptance gates.

**Current SENTINEL disposition:** M1.1 corrective work is complete and accepted within the bounded local/dev scope. PR #121 established local/dev composition; PR #125 closed the canonical encoded-AES/HMAC alias defect. Both owner merges and all recorded exact-head required gates are complete. PR #123 was documentation-only and did not contain the key-alias fix; PR #124 was superseded and closed unmerged. No customer activation, worker scheduling, M2/M3/M6 implementation, live provider call, TMS write, or production-readiness claim follows from this M1.1 acceptance.
