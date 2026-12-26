# FORGE M1.2 — Runtime Consumer Contract and M3 Gap Map

| Field | Value |
|---|---|
| Milestone | M1.2 — application consumer contract and M3 gap map |
| Owner | FORGE |
| Accepted plan | [RelayX Master Implementation Plan](master-implementation-plan.md), MIP v1.0 |
| Repository | `Praneeth0910/RelayX` |
| Exact base | `2241ec5ff8dcfd8b591cc6e1c82f8fe46855a93c` |
| Branch | `agent/forge-m1-runtime-contract-post-pr115` |
| Scope | Documentation/readiness follow-up only; records merged PR #115; no runtime/application code changed by this branch |
| Prepared | 2026-12-25 |

---

## 1. Executive result

This report freezes the current application-facing contract and identifies the work needed to reach the MIP's M3 deterministic reattempt vertical slice.

**Finding:** Phase 5 provides the persistence/API foundation and PR #115 has added a local environment-backed customer key-provider loader plus conditional live customer and operator UI seams. The customer router remains default-off. The default Compose API service does not pass the customer acceptance flag, Origin allow-list or six provider-key variables to the API container, so the merged loader does not make the ordinary local Compose profile runnable. The operator token UI is a memory-only manual paste seam, not authentication/issuer integration. M2 still has no separately deployed worker lanes. M3 remains unimplemented and is a hard dependency for completing M6 live journeys.

**The backend has these implemented surfaces:**
- Session-bound customer link exchange, session/CSRF read and rotation, conversation read, inbound message acceptance, render acknowledgement, and explicit proposal confirmation.
- Tenant-scoped operator brand reads, conversation detail, takeover/release, and conversation timeline.
- Durable message/idempotency/Outbox, customer-turn claim/completion, pending proposal and confirmation persistence, and the accepted Action/Outbox dispatcher foundations.
- Bounded one-shot worker functions for NDR polling, customer-turn processing, web-chat read-model publication, Action dispatch and reconciliation.

**The following are not established by the merged code/CI:** a runnable persistent customer runtime through default local Compose; trusted operator login/token issuance/refresh (the UI only accepts a manually pasted externally issued bearer token); deployed worker/scheduler processes; a real external customer-channel sender; a live operator queue-list or dashboard-aggregate API; complete address-local parsing; an accepted upstream DLP layer; or an end-to-end M3 journey against PostgreSQL plus a fake TMS executor. PR #115's live UI paths are code integration seams, not evidence that M1/M3 prerequisites or M6 acceptance have passed.

Phase 5 CI evidence is preserved in the current-status ledger. It is evidence of code and test acceptance, not evidence that a running staging deployment or live customer/provider flow exists.

## 2. Baseline and audit method

- M1.2 was first dispatched on `5c3d88b4072d0717564caa46a4b545fb845d69d9`; PR #111 merged the owner decisions at `d30cdef81b5be13efcb5522482c25597338fdcc5`.
- PR #115 merged live-wiring changes at `916b648ee4cb91fb78aaf17c0c91d1e1e6a84258` (exact PR head `be1fedb053701873b4af2f4177d37b6e6d639d68`); FORGE's M1.2 report PR #114 then merged at `2241ec5ff8dcfd8b591cc6e1c82f8fe46855a93c`. This follow-up is based on that current main SHA and documents PR #115's runtime/UI delta and remaining blockers.
- Comparing the previous M1.2 base `d30cdef...` to `2241ec5...` includes PR #115 live-mode changes and the M1.2 report merge. Source references below are refreshed to `2241ec5...`.
- Binding owner decisions are recorded in [m1-owner-decisions-od01-od05.md](m1-owner-decisions-od01-od05.md): OD-01 local Docker Compose for M1–M3 dev/test; OD-02 purpose-separated local/dev resolver interface with cloud KMS deferred; OD-03 tenant-bound AES-GCM and dual-read lookup-HMAC rotation before re-key; OD-04 existing provider-neutral OIDC/JWKS, no new OIDC/BFF; OD-05 HttpOnly/SameSite=Lax, Secure on HTTPS, in-memory CSRF and explicit development Origin allow-list. OD-12 branch protection remains an owner action.
- Source references in this follow-up are pinned to current main `2241ec5ff8dcfd8b591cc6e1c82f8fe46855a93c`. The audit is static repository inspection; it did not launch an application, provision a database, exercise an identity provider, access customer data, call an LLM, send a customer message, or call/write to TMS.
- No credentials, sample secrets, customer conversation text, phone numbers, AWBs or addresses are included.

**Evidence classification:** this is a static source/contract audit. Application behavior and all application tests are **NOT RUN by FORGE for this report**. A route declaration or schema is not proof that a route is mounted in the normal app or usable with a trusted runtime identity. The customer router is conditional and remains absent from default `create_app()` composition because acceptance defaults false; when enabled without an explicitly injected graph it now attempts the env loader, which fails closed if required variables are missing. The operations router is included, but its handlers fail closed without a configured trusted JWKS verifier/principal. Worker functions are callable source units, not proof of deployed/running workers. Documentation CI is reported separately from application test evidence.

### 2.1 Important source files

| Surface | Source |
|---|---|
| Persistent customer routes | [customer_web_chat.py](https://github.com/Praneeth0910/RelayX/blob/2241ec5ff8dcfd8b591cc6e1c82f8fe46855a93c/backend/app/api/routes/customer_web_chat.py) |
| Customer request/response schemas | [customer_chat.py](https://github.com/Praneeth0910/RelayX/blob/2241ec5ff8dcfd8b591cc6e1c82f8fe46855a93c/backend/app/schemas/customer_chat.py) |
| Customer runtime composition | [customer_runtime.py](https://github.com/Praneeth0910/RelayX/blob/2241ec5ff8dcfd8b591cc6e1c82f8fe46855a93c/backend/app/db/customer_runtime.py) |
| Application/lifespan composition | [main.py](https://github.com/Praneeth0910/RelayX/blob/2241ec5ff8dcfd8b591cc6e1c82f8fe46855a93c/backend/app/main.py) |
| Runtime settings | [config.py](https://github.com/Praneeth0910/RelayX/blob/2241ec5ff8dcfd8b591cc6e1c82f8fe46855a93c/backend/app/core/config.py) |
| Operator routes | [operations.py](https://github.com/Praneeth0910/RelayX/blob/2241ec5ff8dcfd8b591cc6e1c82f8fe46855a93c/backend/app/api/routes/operations.py) |
| Operator schemas | [schemas/__init__.py](https://github.com/Praneeth0910/RelayX/blob/2241ec5ff8dcfd8b591cc6e1c82f8fe46855a93c/backend/app/schemas/__init__.py) |
| One-shot worker entrypoints | [entrypoints.py](https://github.com/Praneeth0910/RelayX/blob/2241ec5ff8dcfd8b591cc6e1c82f8fe46855a93c/backend/app/workers/entrypoints.py) |
| Durable turn worker | [process_customer_turns.py](https://github.com/Praneeth0910/RelayX/blob/2241ec5ff8dcfd8b591cc6e1c82f8fe46855a93c/backend/app/workers/process_customer_turns.py) |
| NDR poll | [poll_ndr.py](https://github.com/Praneeth0910/RelayX/blob/2241ec5ff8dcfd8b591cc6e1c82f8fe46855a93c/backend/app/workers/poll_ndr.py) |
| Customer web-chat publisher | [publish_customer_chat.py](https://github.com/Praneeth0910/RelayX/blob/2241ec5ff8dcfd8b591cc6e1c82f8fe46855a93c/backend/app/workers/publish_customer_chat.py) |
| Action dispatch worker | [process_outbox.py](https://github.com/Praneeth0910/RelayX/blob/2241ec5ff8dcfd8b591cc6e1c82f8fe46855a93c/backend/app/workers/process_outbox.py) |
| Action reconciliation | [reconcile_actions.py](https://github.com/Praneeth0910/RelayX/blob/2241ec5ff8dcfd8b591cc6e1c82f8fe46855a93c/backend/app/workers/reconcile_actions.py) |
| Turn interpreter | [client.py](https://github.com/Praneeth0910/RelayX/blob/2241ec5ff8dcfd8b591cc6e1c82f8fe46855a93c/backend/app/integrations/llm/client.py) |
| Redaction boundary | [redaction.py](https://github.com/Praneeth0910/RelayX/blob/2241ec5ff8dcfd8b591cc6e1c82f8fe46855a93c/backend/app/integrations/llm/redaction.py) |
| Turn processor | [turn_processor.py](https://github.com/Praneeth0910/RelayX/blob/2241ec5ff8dcfd8b591cc6e1c82f8fe46855a93c/backend/app/services/conversations/turn_processor.py) |

## 3. Customer web-chat contract

The persistent router is in `backend/app/api/routes/customer_web_chat.py`. It is deliberately not the in-memory test fixture router.

### 3.1 Routes

| Method and path | Request / required headers | Response / semantics |
|---|---|---|
| `POST /api/v1/customer/session/exchange` | JSON `{token}`; exactly one allowlisted Origin | Consumes a pre-issued one-time grant on explicit POST and sets the customer session cookie. GET must never consume a grant. |
| `GET /api/v1/customer/session` | Session cookie | Returns session/conversation expiry timestamps and current CSRF token. GET may touch sliding idle expiry, but does not rotate CSRF. |
| `POST /api/v1/customer/session/csrf/rotate` | Session cookie, allowlisted Origin, `X-CSRF-Token` | Explicitly rotates session CSRF material; previous token has no grace window. |
| `GET /api/v1/customer/conversation` | Session cookie | Returns only the conversation bound to the session; no browser-supplied conversation ID. Includes conversation, messages and request ID. |
| `POST /api/v1/customer/conversation/messages` | JSON `{text, language_hint?}`; session cookie, allowlisted Origin, `X-CSRF-Token`, `Idempotency-Key` | HTTP 202 with `{message_id, status:"QUEUED", request_id}`. Queue acceptance is not customer display or delivery. |
| `POST /api/v1/customer/conversation/messages/{message_id}/render-ack` | Session cookie, allowlisted Origin, `X-CSRF-Token`, `Idempotency-Key` | Records `DISPLAYED` only for the matching session/message after the outbound bubble actually renders. |
| `POST /api/v1/customer/conversation/proposals/{proposal_id}/confirm` | Session cookie, allowlisted Origin, `X-CSRF-Token`, `Idempotency-Key` | Records explicit confirmation of the opaque server-issued proposal ID. This does not itself call TMS. |

### 3.2 Stable DTO contract

- Session exchange returns `conversation_id`, `expires_at`, `idle_expires_at`, `absolute_expires_at` and `request_id`.
- Session read returns the same expiry values plus `csrf_token`, `csrf_expires_at` and `request_id`.
- Conversation projection contains the server-owned conversation, a bounded message projection and `request_id`. The optional `pending_proposal` is nullable; when exposed it is only `{proposal_id, status:"PENDING", expires_at}`. It is returned only for a pending, unexpired proposal. Do not expose action payload, address, phone, AWB or browser-created proposal identifiers.
- Customer message acceptance is `QUEUED`; outbound read-model availability and authenticated `DISPLAYED` render-ACK are later states.
- Confirmation returns `{proposal_id, status:"CONFIRMED", confirmed_at, replayed, request_id}`. A replay must preserve the original persisted confirmation/request identity. It is not a TMS receipt or delivery result.

### 3.3 Security and error semantics

- Cookie name: `relayx_customer_session`; HttpOnly, Secure, SameSite=Lax, Path=/, no Domain attribute (host-only).
- Session policy: 30-minute sliding idle expiry, capped by an immutable 8-hour absolute expiry.
- Every unsafe customer request requires the exact allowlisted Origin, session-bound CSRF and operation Idempotency-Key where defined. CSRF is kept in browser memory; do not place bearer/session secrets in localStorage or sessionStorage.
- The customer error envelope is `{error:{code,message,retryable,request_id,field_errors}}`; validation does not echo submitted values. Relevant classes are invalid/expired session or grant (401), bad Origin/CSRF (403), missing idempotency key (400), schema validation (422), conflict (409) and persistence unavailable (503).
- Never automatically retry an ambiguous customer submit/confirmation with a new business idempotency key. The browser may recover only the explicitly documented CSRF-invalid case while retaining the same operation key.

### 3.4 Runtime activation boundary — env loader merged; local Compose wiring and verification still pending

OD-01 approves local Docker Compose for M1–M3 development/test. OD-02 approves a purpose-separated local/dev resolver interface for M1, while deferring a cloud KMS adapter until the cloud target is selected. OD-05 approves explicit development Origin allow-listing and the cookie/CSRF posture. PR #115 adds a first env-backed provider loader, but the standard API Compose service does not pass its required values; the accepted local runtime is not yet composed or verified.

`CUSTOMER_CHAT_ACCEPTANCE_ENABLED` defaults to false. The settings validator restricts it to local/test/staging, requires TMS writes disabled and dry-run true, and requires a non-empty unique exact-Origin allowlist.

More importantly, when persistent chat is enabled, `create_app(settings, customer_chat_keys=...)` requires the complete `CustomerChatKeyProviders` graph. PR #115 now makes the application lifespan use an explicitly injected graph if present, otherwise calls `load_customer_chat_key_providers_from_env()`. The env loader is reached only when `CUSTOMER_CHAT_ACCEPTANCE_ENABLED=true`; the existing local/test/staging, TMS-writes-off, dry-run and exact-Origin checks still apply. The module-level app remains disabled by default. If the flag is enabled but any key/origin/provider is absent or invalid, startup fails closed with a sanitized error.

The six purpose-specific provider dependencies currently required by `CustomerChatKeyProviders` are:
1. Customer session CSRF key resolver.
2. Customer-message idempotency HMAC key resolver.
3. Customer STOP HMAC key resolver.
4. Customer STOP payload encryptor.
5. Customer proposal-confirmation HMAC key resolver.
6. Customer proposal payload encryptor.

PR #115's `load_customer_chat_key_providers_from_env()` currently reads four HMAC values (minimum 32 UTF-8 bytes) and two AES-GCM values (base64url decoding to exactly 32 bytes). Each HMAC resolver is instantiated at version 1 only; the env loader does not expose a configurable retained-version keyring/rotation input. `CustomerChatKeyProviders.validate()` checks distinctness among the four HMAC resolver materials, including CSRF, but the AES keys are hidden behind encryptor closures and validation only checks that the encryptors are callable; it does not prove that AES keys are distinct from each other or from the HMAC purposes. The loader docstring says reused keys are rejected, but this is not demonstrated for both AES purposes. Add explicit construction-time purpose separation and regression tests before marking OD-02 complete.

The loader reads process `os.environ`. The Compose `api` service uses an explicit environment allow-list and does not pass `CUSTOMER_CHAT_ACCEPTANCE_ENABLED`, `CUSTOMER_CHAT_ALLOWED_ORIGINS`, any of the six `RELAYX_CUSTOMER_*` values, or `OPERATOR_IDEMPOTENCY_HMAC_SECRET`. `.env.example` contains the acceptance flag and Origin list but does not document the six key variables or operator HMAC secret; the API service also has no `env_file`. Consequently, host `.env` values do not reach the API container through the standard Compose path. SENTINEL must add a purpose-separated local/dev config path and safe Compose mappings, while preserving default-off and no committed key material. Cloud KMS remains deferred until cloud-target selection.

The exchange endpoint consumes a grant, but this route family is not itself a grant-issuance service. The trusted non-production grant/bootstrap source and one-time-link distribution still need an explicit safe local/dev composition path; OD-05 does not itself create or issue grants.

## 4. Operator API contract

The operations router is mounted by the application, but each operation requires a verified `OperatorPrincipal` and tenant-scoped DB session. Its currently registered surface is:

| Method and path | Permission | Request / result |
|---|---|---|
| `GET /api/v1/ops/brands` | `brand:read` | Tenant-scoped allowlisted brand list. |
| `GET /api/v1/ops/brands/{brand_id}` | `brand:read` | Tenant-scoped allowlisted brand detail. |
| `GET /api/v1/ops/conversations/{conversation_id}` | `conversation:read` | Safe tenant-scoped detail and bounded transcript page; missing and foreign-tenant IDs share the safe 404. |
| `POST /api/v1/ops/conversations/{conversation_id}/takeover` | `conversation:takeover` | Strict `{reason}` body and required `Idempotency-Key`; returns authoritative conversation/intervention ownership projection. |
| `POST /api/v1/ops/conversations/{conversation_id}/release` | `conversation:release` | Strict `{reason}` body and required `Idempotency-Key`; release is explicit and audited. |
| `GET /api/v1/ops/conversations/{conversation_id}/timeline` | `conversation:read` | Bounded cursor page with source-labelled, redacted event projection and evidence-backed progress status. |

- Detail transcript pagination uses `message_limit` (1–100) and opaque `message_cursor`. Message text is included only when `pii_scrubbed=true`, with explicit redaction/truncation metadata. AWB display is explicitly unavailable; provider processing state is not inferred.
- Timeline pagination uses `limit` (1–100) and opaque `cursor`. Progress states are `CONTACTED`, `RECOVERY_SECURED`, `RESOLVED`, `RESCUED`, and `NOT_YET_KNOWN`. Queued messages or Action creation do not prove Contacted/Recovery secured/Rescued.
- The timeline has TMS, RelayX and audit source types; audit-only records remain permission-gated separately. A lack of `audit:read` must not remove the rest of the operational timeline.
- **No queue-list endpoint and no dashboard-aggregate/metrics endpoint are registered in the current operations router.** PR #115's connected queue is a manual conversation-UUID lookup, not a queue list. Its connected dashboard queries `GET /api/v1/ops/brands` for a live brand count only; Contacted/Recovery secured/Resolved/Rescued/cost metrics remain Not yet known because there is no authoritative summary API. Do not infer queue counts or business KPIs from detail calls.
- OD-04 selects the existing provider-neutral OIDC/JWKS verification pattern and explicitly rejects a new OIDC/BFF layer for the first slice. The backend remains a token verifier, not a token issuer/login/BFF. The expected token is a signed bearer token from the existing trusted JWKS issuer with `principal_type="operator"`, tenant, subject, issue/expiry, issuer, audience and permission claims. Accepted algorithms are RS256/ES256. Issuer/JWKS/audience settings are all-or-nothing; `OPERATOR_IDEMPOTENCY_HMAC_SECRET` is mandatory when operator auth is enabled and must be separate from `AUTH_JWT_SECRET`.
- PR #115 adds a manual “paste externally issued bearer token” handoff stored in React memory only. It does not implement OIDC login, token acquisition or refresh. `isConnected` currently becomes true for any non-empty pasted string before a protected API call validates signature, expiry, tenant and permissions; do not treat token presence as authenticated session state.
- The API Compose service does not map `OPERATOR_IDEMPOTENCY_HMAC_SECRET`, which is mandatory whenever operator auth is enabled, so the standard Compose path cannot enable the verifier until SENTINEL wires it. Do not create a local token-minting endpoint or store bearer credentials in browser storage.

## 5. Worker invocation contract for M2 consumers

The worker module explicitly contains one-shot functions. It starts no background loop, scheduler, network client or implicit task. Scheduling, process lifetime, identity and credential isolation belong to SENTINEL's M2 deployment/runtime work.

| Lane / entrypoint | Bounded invocation and result | Network/side-effect boundary | Consumer requirements |
|---|---|---|---|
| NDR poller — `poll_tenant_ndr_feed(client, tenant_id, session_factory, key_resolver, status, per_page=50, max_pages=1000)` | One full page-one sweep; `NdrPollSummary` contains aggregate counts only. Repeated feed records are expected and ingestion must be idempotent. Pagination/callback errors propagate; a partial sweep is not called successful. | Read-only TMS page reader; ingestion callback performs tenant-scoped transactional persistence. No TMS writes. | Trusted scheduler supplies tenant ID and separate NDR HMAC key resolver; the client is pre-authenticated using a tenant's read-only TMS credential. No scheduling or shipment bootstrap is included. |
| Customer-turn worker — `process_one_customer_turn(runtime, tenant_id, worker_id, now, interpreter, lease_seconds=60)` | One durable turn claim; lease 5–300 seconds (default 60); returns `CustomerTurnCompletion` or `None`. Claim must be committed before pure processing; completion is fenced and atomic. | Does not create Actions or call TMS. It calls only an explicitly injected `ConversationInterpreter`; current composition must supply it. | DB/session runtime plus interpreter dependency. Worker claim carries redacted text, tenant/conversation/message IDs, policy flags, lease and fencing token. Stale completion must be rejected. |
| Web-chat read-model publisher — `publish_customer_messages_once(..., batch_size=25)` | Publishes at most 100 per call; valid batch 1–100; returns count. | No external provider is called. It makes pending outbound web-chat messages available to the session-authenticated conversation GET/read model; PUBLISHED here is not an external SMS/WhatsApp delivery receipt. | Tenant-scoped PostgreSQL session factory; STOP/customer ownership revalidated in the claim transaction. |
| Action dispatcher — `dispatch_one_action_outbox_item(..., executor, outbox_id=None)` | One accepted Action/Outbox dispatch invocation; returns `ActionDispatchRun`. Underlying dispatcher commits claim before executor call, revalidates lease/permit, then records result in a separate transaction. | Sole TMS write path. Executor is injected. The current convenience entrypoint hard-codes globally disabled writes and dry-run true and does not construct a TMS writer. | M2 identity must be the only write-capable runtime identity, separately gated and default-off. M3 uses an isolated fake executor at the dispatcher boundary; never bypass Phase 3B. |
| Action recovery/reconciliation — `reconcile_customer_actions_once(..., batch_size=25, minimum_unknown_age=2m)` | Bounded 1–100 batch; returns expired-lease recovery and unknown-outcome escalation counts. | Database-only recovery/escalation. Old unknown outcomes move to HUMAN_REVIEW; no automatic replay or TMS call. | Separate least-privilege DB lane. Any authoritative TMS GET reconciliation is a distinct read-only function/identity and requires its own evidence contract. |
| Reminder/maintenance scheduler | No application reminder worker is currently implemented in `workers/reminders.py` (empty module). | No schedule or customer sends. | Treat as NOT IMPLEMENTED. Any future reminder must enforce at-most-one rule, STOP and human-control revalidation immediately before claim, plus owner-approved cadence. |

### 5.1 Common worker invariants

- OD-01 selects local Docker Compose for M1–M3 development/test. This is a local isolated runtime choice, not authorization for staging/production deployment or recurring writes. Cloud provider/region/workload identity remain due before M8.
- `build_worker_session_factory(engine)` accepts only a PostgreSQL Engine and returns short-lived SQLAlchemy Sessions. Each task must set tenant context inside its own transaction.
- Claim/persist and commit before network I/O; never hold a DB transaction or customer row lock while calling TMS, a model provider or a channel provider.
- Keep monotonically increasing fencing tokens and lease expiry; stale workers cannot update newer results.
- Keep lanes separate as set out in MIP M2: API; DB-only recovery; read-only TMS poller; customer-turn; customer-message publisher; sole TMS dispatcher; read-only reconciliation; reminder/maintenance scheduler; privileged one-shot migration.
- The current NDR poller performs one full sweep and explicitly does not claim a lossless provider snapshot when the feed mutates concurrently. No scheduler or cursor/checkpoint service is composed by the application.
- The current web-chat publisher is not a WhatsApp/SMS adapter. It publishes into the web-chat read model only.
- The current reconciliation function routes unresolved Action outcomes to HUMAN_REVIEW because a correlated read contract is not available for every action type. It must not be interpreted as provider deduplication proof.

## 6. Interpreter, deterministic policy and privacy boundary

### 6.1 Provider-neutral interpreter contract

The current boundary is `StructuredCompletionProvider.complete_json(system_prompt, user_prompt, prompt_version) -> str`. `ConversationInterpreter` validates that response into the strict `ConversationExtraction` schema. It has no implicit network client and exposes no TMS, SQL, browser or message-sending tools to a model. A provider must be explicitly injected.

`CustomerTurnWorker` currently requires a non-null interpreter. If no provider is configured, `ConversationInterpreter` raises `LLMNotConfigured`, and the pure turn processor catches that and falls back to no extraction/safe deterministic policy handling. This is a fail-closed fallback, not a completed M3 deterministic no-LLM implementation or evidence of model quality.

**FORGE code-review item for M3:** `process_customer_turn` currently sets `interpreter_used=True` immediately before calling the interpreter. If the interpreter raises `LLMNotConfigured`, it catches the exception and leaves `interpreter_used=True`. That metadata can incorrectly imply interpreter/provider use when no provider call succeeded. Correct this and test provider-not-configured, provider failure, STOP skip and successful injected provider separately before using the field in evaluation/telemetry.

### 6.2 Address and PII handling

The worker claim exposes `customer_text_redacted`, not raw address fields. It includes only address-readiness booleans and serviceability flags; the current worker builds `ConversationContext` with `validated_pincode=None`, `address_fields=None`, and calls the processor with `sensitive_values=()`. The existing redactor masks common patterns and known server values, but its own module documentation explicitly says it is not a complete NER/DLP system.

Consequences:
- Do not send an address-bearing customer turn to an external model. Before any interpreter invocation, apply a local deterministic address-bearing classifier/capture/bypass. For this first REATTEMPT slice, do not collect or change addresses; safely clarify or escalate.
- M3's first reattempt path should be deterministic and local: validated NDR context, closed action allowlist, server-side date/slot policy, local address parsing only if explicitly needed by a separately scoped action (not needed for reattempt), and safe clarification/escalation.
- A complete trusted address extraction/validation contract and upstream PII/DLP acceptance remain independent gates before any external provider call.
- M5 external 300-case model scoring remains BLOCKED until the provider, secret custody, upstream detector, processing/retention and independent privacy approval are in place. Do not claim model accuracy, latency or cost without a real approved run.

### 6.3 Mandatory M3 test contract — ADDR-01: address-bearing turns bypass the interpreter

The first REATTEMPT slice does not collect, change or promise an address. Any address-bearing input is handled locally before the interpreter boundary. If the turn is not safely classifiable without address processing, return a safe clarification or route to human review; do not pass the address-bearing turn to the interpreter as a fallback.

**Required test:** `test_address_bearing_customer_turn_has_zero_interpreter_calls`.

1. Use synthetic address-bearing customer turns covering English, Hindi, Hinglish and Tamil scripts. Never use a real customer's address in the test fixture or CI output.
2. Run the normal M3 customer-turn claim/worker/complete path with PostgreSQL-backed persistence and an injected spy `ConversationInterpreter` / `StructuredCompletionProvider`. The local deterministic address classifier/capture/bypass must execute before any interpreter call.
3. Assert `interpret_call_count == 0` **and** `complete_json_call_count == 0` for every address-bearing turn. The spy must make no network request.
4. Assert the turn is clarified safely or escalated; it does not produce an address update, a reattempt proposal whose correctness depends on an address change, or an Action. Assert no outbound customer bubble includes the address.
5. Assert the raw address is absent from the spy's captured provider requests (empty), application logs, trace attributes, exception text, Outbox/evidence payloads and Action payloads. Any local-only address capture must not be serialized into those surfaces.
6. Add a regression case showing that generic regex redaction alone does not satisfy this contract: if the deterministic local classifier cannot prove a turn is address-free, interpreter invocation remains blocked.

**M3 exit evidence:** include this exact test name, parameterized language/script cases, test result, exact tested commit SHA and proof that both call counters are zero. Do not report ADDR-01 as passed until it has run in the PostgreSQL-backed application suite. M3's deterministic REATTEMPT baseline must use no external interpreter/provider for the full first-slice path; ADDR-01 is an explicit, high-signal privacy regression gate.

## 7. M3 implementation gap map

M3 is FORGE-led, SENTINEL-backed and requires independent QA-REDTEAM review. Its goal is a real PostgreSQL-backed, deterministic reattempt journey ending in an authoritative fake TMS outcome, not a live TMS action.

| M3 slice | Existing foundation | Remaining work / dependency | Owner |
|---|---|---|---|
| Non-production app/runtime composition | Customer route, six-provider aggregate, runtime factory and env-backed loader now exist; lifespan calls the loader only behind the explicit acceptance flag. | Map acceptance flag, exact Origins and all six purpose materials into API Compose safely; add six-key purpose-separation tests including both AES keys; add retained-version config and safe rotation tests; provide synthetic grant issuance/distribution; prove full app startup and session/message path against PostgreSQL. Keep default off and TMS writes disabled. | SENTINEL + FORGE consumes |
| Operator identity | Token verifier and permission dependencies plus manual in-memory bearer-token paste UI exist. Detail/takeover/release/timeline routes exist. | Configure the existing provider-neutral OIDC/JWKS verifier and operator HMAC env in Compose; document actual issuer/audience/token lifetime and approved token acquisition source; prove token accepted/expired/wrong-tenant/permission-denied cases. Manual paste is not login or verified connection. No new OIDC/BFF. | SENTINEL + owner; FORGE consumes |
| Inbound message acceptance | Session-bound POST route, message idempotency, message/Outbox persistence and tenant-scoped path exist. | Connect accepted runtime to M2 process; verify duplicate/same-payload replay and changed-payload conflict through the full composition. Ensure no hidden fallback to fixture router. | FORGE + SENTINEL |
| Durable turn worker | Claim/completion protocol, persisted work claim, lease/fencing and one-shot worker exist. | M2 separately deployable customer-turn lane; prove duplicate invocation, crash/reclaim, stale-fence rejection and exact result projection on PostgreSQL 16. | SENTINEL runtime + FORGE worker |
| Deterministic NDR-to-policy path | Pure turn processor, reason-code/domain policy, STOP detection, allowlist and safe templates exist. | Implement/verify the first no-LLM deterministic reattempt path with strict slot/date, IST, non-Sunday and no-promise validation. Remove the false `interpreter_used` signal. Fail closed on unsupported/missing data. Include ADDR-01 zero-interpreter-call proof for address-bearing turns. | FORGE |
| Local sensitive/address handling / ADDR-01 | Claim carries redacted text and readiness flags; redactor masks common patterns. | Implement local deterministic address-bearing classifier/capture/bypass before interpreter. For reattempt, do not collect/change addresses; safely clarify/escalate. Add `test_address_bearing_customer_turn_has_zero_interpreter_calls` and assert both interpreter/provider counters are zero across synthetic EN/HI/Hinglish/TA cases plus no address in logs/trace/Outbox/Action/outbound text. | FORGE + SENTINEL; QA-REDTEAM/PRIVACY-REVIEW review |
| Proposal and explicit confirmation | Pending proposal persistence/projection, opaque proposal DTO, explicit session/CSRF/idempotent confirm and original request-ID replay are present. | Prove the API -> persistence -> single Action/Outbox transaction with STOP, ownership, expiry and policy revalidation on PostgreSQL; no Action before confirmation. | FORGE + SENTINEL |
| Customer response lifecycle | QUEUED, PUBLISHED/read-model available, DISPLAYED render-ACK contracts exist. | Compose the web-chat publisher lane; prove GET/read visibility, render ACK binding/replay and that Contacted is set only by committed render ACK. This is web chat, not external carrier message delivery. | FORGE + SENTINEL; PIXEL later |
| Action / Outbox dispatch | Phase 3B durable dispatcher, leases, attempts, permits, fencing and executor boundary exist. | M3 fake-executor end-to-end test must create exactly one logical reattempt Action and use only the accepted dispatcher. Current convenience entrypoint is hard-coded write-disabled/dry-run; tests must use an isolated test-only fake-executor composition without introducing a live writer. | FORGE + SENTINEL |
| Authoritative fake result and timeline | Operator timeline projection and Action/TMS timeline sources exist. | Add end-to-end fake-executor result and authoritative fake shipment read/reconciliation evidence; verify progress labels never infer success from queue/Outbox/HTTP alone. | FORGE + SENTINEL |
| STOP-01–STOP-10 | Permanent customer-wide STOP suppression, cancellation/suppression and core persistence protections exist. | Run the complete multilingual, cross-shipment, send race, in-flight, duplicate, queued work, takeover and cross-tenant STOP matrix through actual customer-chat services and PostgreSQL. | FORGE + SENTINEL; QA-REDTEAM reviews |
| Operator path | Conversation detail/timeline/takeover/release APIs exist; PR #115 adds live detail UI and manual session-token seam. | Fix frontend idempotency-key format (43 canonical base64url chars encoding 32 CSPRNG bytes), retain same key/payload for ambiguous replay, and add explicit confirmation before ownership mutations. Add live tests for 401/403, success, replay and timeline evidence. Use verified principals; prove takeover pauses automation and release is explicit/audited without changing permanent STOP. Queue listing/metrics remain absent. | FORGE + SENTINEL + PIXEL |
| M3 evidence / acceptance | Phase 5 P1/P2/P0/frontend and aggregate code gates passed. | Run the M3 suite on current accepted main-derived candidate; PostgreSQL 16 mandatory with zero DB skips; evidence exact SHA, commands, tests, fake executor result, STOP matrix and no external effects. Obtain independent QA-REDTEAM review. | FORGE + SENTINEL + QA-REDTEAM + ORCHER |

### 7.1 M3 must not expand scope

- First action is REATTEMPT only. Address update, prepaid, RTO and opt-out Action flows are not added to this vertical slice.
- No LLM provider is required for the deterministic baseline. No model scores are produced by M3.
- No live TMS call is needed; use a fake executor and authoritative fake shipment read in tests.
- No real customer, production AWB, customer message provider or deployment is used.
- Any Action is created only after explicit authenticated customer confirmation and final tenant/expiry/policy/STOP/human-ownership revalidation.
- All TMS writes must remain on the accepted Phase 3B dispatcher; no direct client write route.
- Unknown/ambiguous outcomes remain UNKNOWN_OUTCOME/HUMAN_REVIEW. No blind retry and no new-key replay.

## 8. Interfaces needed from SENTINEL before M3 composition

SENTINEL owns the following interfaces and implementation boundaries. The product decisions are now accepted in OD-01..OD-05; the outstanding work is implementation and evidence. FORGE's consumer requirements are:

1. **Provider graph:** stable import paths and typed construction for all six `CustomerChatKeyProviders` dependencies; implement the OD-02 purpose-separated local/dev resolver interface; state exactly how local development material is supplied without committing key bytes; purpose/version identifiers; startup validation; rotation overlap and revocation behavior; disposal/lifespan behavior. Do not expose key bytes in repr/logs. Defer cloud KMS adapter until cloud target selection.
2. **App lifespan:** accepted application factory/composition function that supplies the providers and Origin policy before router mounting; safe startup failure diagnostics; no module-global default secret or in-memory fallback.
3. **Worker sessions:** lifecycle for `Engine` and PostgreSQL session factory; tenant context setup; whether each worker process owns its Engine or receives a factory. Migration identity must remain separate.
4. **M2 runtime lanes:** exact process entrypoint, CLI/environment contract, bounded batch controls, lease/fencing, timeout/shutdown behavior, health/heartbeat/readiness, run identifier and exit codes for each lane. Distinguish application callable API from the deployable process wrapper.
5. **Operator identity:** trusted issuer/JWKS configuration, exact claim contract, audience, expiry expectation and approved browser token acquisition mechanism. Preserve no-new-OIDC/BFF.
6. **Compose and credentials:** mapping of each lane to least-privilege DB role and external credentials. API must not receive migration credentials; NDR poller is read-only TMS; only dispatcher receives separately gated write capability; reconciliation uses read-only TMS; customer-turn provider access only after privacy approval.
7. **Verification:** exact PostgreSQL 16/RLS/key-rotation/runtime tests required for M1/M2 acceptance. FORGE will add corresponding application integration tests only after the interfaces are frozen.

## 9. External effect and decision register

| Decision / effect | Current status | Required authority |
|---|---|---|
| Deployment platform, region and workload identity | Local Docker Compose accepted for M1–M3 dev/test; cloud provider/region/workload identity deferred until before M8 | Owner |
| KMS/secret manager and key lifecycle | Purpose-separated local/dev env loader merged; Compose config, AES-key uniqueness verification and retained-key rotation contract remain outstanding; cloud KMS deferred | Owner decision accepted; SENTINEL implementation |
| AWB encryption and lookup-HMAC rotation/reindex strategy | Envelope AES-GCM with tenant-bound AAD; dual-read lookup-HMAC rotation before any re-key | Owner decision accepted; SENTINEL implementation/evidence |
| Trusted operator issuer and browser token handoff | Existing provider-neutral OIDC/JWKS verifier selected; PR #115 adds manual memory-only token paste, not login/acquisition/refresh or server-verified connected state. Compose HMAC secret is missing | Owner decision accepted; SENTINEL implementation/owner identifies issuer |
| Non-production Origin/cookie host and customer link bootstrap | Explicit development Origin allow-list and cookie/CSRF posture approved; Compose does not pass the Origin list or customer keys; synthetic grant issuance/distribution still needs implementation | Owner decision accepted; SENTINEL implementation |
| QA-REDTEAM, SRE-REVIEW, PRIVACY-REVIEW, ML-EVAL or qualified human equivalents | Assignment/availability must be confirmed | Owner + ORCHER |
| External LLM provider and upstream PII/DLP | BLOCKED | Owner + independent privacy review |
| 300-case model benchmark | BLOCKED; no accepted model result | Owner + PRIVACY-REVIEW + ML-EVAL |
| Experiment A | Narrow owner authorization only; M1 and M3 preconditions not met | Owner acceptance after evidence |
| General ambiguous-write retry, production writes, real customers, external sends, deployment | NOT AUTHORIZED | Separate owner decision |

OD-12 branch protection remains a governance blocker. The owner-approved decision requires PR-only changes, the `RelayX / required-pr-gate` check, and blocking force-push/deletion. The latest live audit reports `main.protected=false`; only the owner can enable and verify those rules in GitHub Settings.



### 9.1 Owner-approved M1 defaults (binding)

The following decisions were approved by the project owner and merged in PR #111 at `d30cdef81b5be13efcb5522482c25597338fdcc5`; they remain binding in current main `2241ec5ff8dcfd8b591cc6e1c82f8fe46855a93c`. The binding decision record is [m1-owner-decisions-od01-od05.md](m1-owner-decisions-od01-od05.md).

- **OD-01:** Local Docker Compose for M1–M3 development/test. Cloud provider, region and workload identity are selected before M8 staging.
- **OD-02:** Purpose-separated local/dev resolver interface for M1. The cloud KMS adapter is deferred until OD-01 cloud selection.
- **OD-03:** Envelope AES-GCM with tenant-bound AAD; dual-read lookup-HMAC rotation is required before any re-keying.
- **OD-04:** Existing provider-neutral OIDC/JWKS verifier; no new OIDC/BFF layer for the first slice.
- **OD-05:** HttpOnly and SameSite=Lax cookies (Secure on HTTPS), CSRF held in memory, explicit development Origin allow-list.
- **OD-12:** Branch protection remains an owner-side GitHub Settings task; current live branch metadata is still unprotected.

These are accepted product choices. SENTINEL owns implementation in its paths; FORGE consumes the stable runtime/provider interfaces. M1/M2 remain subject to their technical exit criteria and CI evidence; no production or external-effect permission is implied.

### 9.2 PR #115 live-wiring merge — current implementation delta and exact-head evidence

PR #115, `feat(m1,m6): wire env-backed customer runtime, live chat mode, and operator token handoff`, merged at `916b648ee4cb91fb78aaf17c0c91d1e1e6a84258`. Its exact tested head was `be1fedb053701873b4af2f4177d37b6e6d639d68`; current main also includes FORGE's M1.2 report merge #114 at `2241ec5ff8dcfd8b591cc6e1c82f8fe46855a93c`.

#### Current UI/API behavior introduced by PR #115

- Customer chat page has an explicit `NEXT_PUBLIC_CUSTOMER_CHAT_MODE=live` switch. The live client uses same-origin cookie credentials and in-memory CSRF/idempotency state for session exchange, message submission, render ACK and proposal confirmation. It does not silently convert live API failures into fixture success. This is UI wiring, not proof that customer runtime/Compose/grant issuance is ready.
- Operator shell has a manual externally-issued bearer-token paste field; token storage is React memory only. It does not implement OIDC login, issuer integration, token acquisition or refresh. `isConnected` tracks non-empty token presence, not authenticated state.
- Conversation detail/timeline/ownership screens call the existing operator APIs. Queue has no server list route and connected mode is manual conversation-UUID lookup. Dashboard queries live brand count from `GET /api/v1/ops/brands`; operational outcome and cost KPIs remain unavailable because no summary API exists.
- No worker/scheduler services or external customer-channel sender were added to Compose. The customer one-time grant issuer/distribution path remains unimplemented.

#### Verified M6 frontend blockers

1. **Ownership Idempotency-Key is rejected by the API.** The UI builds `takeover-${crypto.randomUUID()}` / `release-${crypto.randomUUID()}`. Backend `normalize_idempotency_key()` at [operator_idempotency.py](https://github.com/Praneeth0910/RelayX/blob/2241ec5ff8dcfd8b591cc6e1c82f8fe46855a93c/backend/app/core/operator_idempotency.py) requires exactly 43 canonical unpadded base64url characters encoding 32 CSPRNG bytes. The prefixed UUID is invalid and ownership POSTs are rejected before transition. The UI must generate 32 random bytes, encode canonical base64url, and preserve the same key plus payload when retrying an ambiguous mutation.
2. **Takeover/release lacks explicit confirmation.** The current workspace calls mutation directly from the button handler. MIP M6 step 12 explicitly requires permission checks, explicit confirmation, ownership expiry and auditable timeline.
3. **Token-presence state is not authentication.** A non-empty pasted token makes `isConnected=true` before a protected API call validates signature/expiry/tenant/permissions; the UI can show a connected state for malformed or expired tokens. Add server-verified connection state and 401/403/expiry coverage.
4. No live-mode browser journeys prove token validation, detail/timeline, ownership confirmation, same-key replay, timeout ambiguity, 401/403 or timeline result.

#### Exact-head CI and review evidence for PR #115

| Suite | Run | Result |
|---|---:|---|
| P0 offline (Ubuntu + Windows) | [51810281873](https://github.com/Praneeth0910/RelayX/actions/runs/51810281873) | PASS |
| P1 PostgreSQL 16/backend | [51810281877](https://github.com/Praneeth0910/RelayX/actions/runs/51810281877) | PASS |
| P2 TMS/unit/contract | [51810281843](https://github.com/Praneeth0910/RelayX/actions/runs/51810281843) | PASS |
| Frontend validation | [51810281894](https://github.com/Praneeth0910/RelayX/actions/runs/51810281894) | **FAIL** |
| Aggregate required gate | [51810281875](https://github.com/Praneeth0910/RelayX/actions/runs/51810281875) | **FAIL** |

Frontend lint, TypeScript, unit/component tests and production build passed. Playwright reported 51 passed and 3 failed: desktop, tablet and mobile disconnected-preview journeys all failed the same stale copy assertion at `frontend/tests/e2e/shell.spec.ts:8`. The test expected “Only the fixture count is derived. Operational KPIs remain Not yet known.” while the dashboard rendered “Operational KPIs remain Not yet known until summary endpoints exist.” The merge-triggered frontend validation also failed in [run 51810602725](https://github.com/Praneeth0910/RelayX/actions/runs/51810602725).

The only PR review event was Copilot's `COMMENTED` notice that it could not review because of insufficient quota; no human approval or inline review thread was recorded. Branch-protection metadata remained `protected=false`; the failed aggregate did not block merge. This is a governance/acceptance blocker, not a reason to relabel merged code as accepted.

#### M6 disposition

PR #115 is merged code, but **M6 is not accepted**. The MIP makes M6 dependent on stable M1/M3 contracts and requires tested backend API integration. Customer runtime remains default-off and is not configured through default Compose; M3 has not supplied the end-to-end deterministic customer journey; and current live operator ownership mutation cannot pass its backend idempotency contract. ORCHER/owner must reconcile the early UI wiring with the milestone sequence and issue a bounded remediation assignment. FORGE does not modify PIXEL or SENTINEL paths under this documentation assignment.

## 10. FORGE disposition and next handoff

**M1.2's original consumer-contract deliverable was merged in PR #114.** This post-merge addendum refreshes application/runtime/UI facts to current main `2241ec5...`. The next FORGE implementation milestone remains M3, but the accepted MIP orders it after M1 and M2; PR #115 did not establish those dependencies or make M6 accepted. This report is not permission to bypass the MIP sequence.

Requested next actions:
- SENTINEL: publish the M1.1 stable consumer contract and M2 runtime-lane interface/acceptance plan; implement the approved local/dev resolver and Compose composition defaults, while keeping cloud KMS and M8 deployment decisions deferred.
- ORCHER: review this contract against SENTINEL M1.1, confirm the M1/M2 exit dependencies and issue M3 only on a fresh owner-authorized base/branch.
- PIXEL: treat PR #115 as merged code, not M6 acceptance. Correct the stale Playwright dashboard disclosure assertion; generate canonical 32-byte base64url idempotency keys for takeover/release; require explicit confirmation; retain keys across ambiguous retries; and prove token authentication before labelling a session connected. Queue and metrics APIs remain absent.

**Change/evidence statement:** this branch changes only this FORGE-owned documentation file. No backend/runtime/frontend/DB/infra/workflow changes, no tests run for application behavior, no database/provider access, no customer messages, no LLM request, no TMS write, no deployment and no scheduler activation.

---

## 11. M2 worker invocation contract refresh — 2026-12-26

| Field | Value |
|---|---|
| Owner | FORGE |
| MIP authority | RELAYX-MIP-001 §6 M2 and §7 M2, step 1 |
| Exact inspected base | `78f28606e85b44e64152468c495f7180a4d642e1` |
| Working branch | `agent/forge-27-m2-worker-invocation-contract` |
| Scope | Source-verified application invocation contract; documentation only |
| Runtime disposition | One-shot callables exist; no deployed worker process, CLI, scheduler or recurring cadence is implemented by FORGE |

This addendum refreshes the earlier M1.2 worker summary against the current merged source. It does not authorize a scheduler, recurring work, customer/provider sends, live TMS writes, a new worker identity, or deployment. SENTINEL owns the runtime process, deployment, secrets/configuration and least-privilege DB identity work in M2; OD-06 still reserves cadence, rate-limit and retry-budget choices to the owner.

### 11.1 Invocation-wide contract

- **Trusted tenant binding:** each tenant-scoped invocation receives a trusted `tenant_id` from its caller/control plane. It must not be accepted from customer input, a provider record or a webhook payload. The current callables do not resolve tenant credentials or decide which tenants are eligible.
- **Database runtime:** `build_worker_session_factory(engine)` accepts only a SQLAlchemy PostgreSQL `Engine` and returns a short-lived session factory. It does not create an Engine, obtain credentials, establish worker identity or select a tenant. DB-backed worker transactions set transaction-local RLS context with `set_tenant_context(session, tenant_id)`.
- **Transaction lifetime:** claim/lease and persistence transactions are short and closed before any external call. A worker must not retain an ORM session or DB transaction over a TMS/model/channel network request. The customer-turn path commits its claim before processing and completes through a separate persistence transaction.
- **One-shot only:** these are Python callables, not standalone executables. No worker CLI, process supervisor, main loop, recurring scheduler, OS signal/shutdown contract, heartbeat endpoint or standardized process exit-code mapping is implemented in `backend/app/workers/**`. Python return values and raised exceptions are the only current invocation outcomes; do not invent scheduler exit codes or imply a service is running.

### 11.1.1 Proposed process exit-code adapter — NOT IMPLEMENTED / NOT YET ACCEPTED

The Python callables do not set OS exit codes. For a future one-shot process wrapper, FORGE proposes the following common mapping so schedulers can distinguish handled work from conditions that must not be retried. This is a **contract proposal only**; SENTINEL/SRE-REVIEW should reconcile it with the actual process supervisor and the owner must accept it before a runtime implements it.

| Proposed code | Meaning | Required caller behavior |
|---:|---|---|
| `0` | Invocation completed and all expected database/evidence transactions committed, with no unresolved Action outcome requiring operator intervention. Includes no work available, zero rows published, a completed NDR sweep, or a recovery pass that safely reaps leases without routing unresolved outcomes to `HUMAN_REVIEW`. | Record the typed result/aggregate counts. Do not infer delivery, resolution or TMS success from process success. |
| `10` | Transient dependency failure where the lane's persisted state does not indicate an ambiguous external write. | The caller may schedule a later bounded invocation only under that lane's replay rules and approved backoff. NDR may repeat its page-one sweep because ingestion is fingerprint-idempotent; a failed customer turn remains lease-controlled and must not be hot-looped before reclaim eligibility. |
| `20` | Invalid invocation, untrusted/missing tenant binding, missing or invalid required configuration/credential, or a fail-closed authorization/policy gate. | Do not retry unchanged. Stop this tenant/lane and require configuration or authorization correction. |
| `30` | Invocation completed and durably recorded one or more Action outcomes requiring operator intervention, including `UNKNOWN_OUTCOME` or `HUMAN_REVIEW` (for example, the aged-unknown recovery pass routes an unresolved Action to `HUMAN_REVIEW`). This is a handled, non-zero business disposition, not an indication that the database transaction failed. | Surface the structured result/counts to the operator process. Do not automatically retry, create a new idempotency identity or re-dispatch; preserve the durable Action/attempt evidence. |
| `40` | Programming, schema, data-integrity or invariant failure that makes the invocation unsafe to continue. | Stop the lane, alert and investigate. No blind automatic retry. |

This mapping is intentionally conservative and is not represented by existing code. A future wrapper must preserve the callable's structured result and sanitized failure reason alongside the exit code. Codes `0` and `30` are disjoint: a fully committed invocation with no operator-required Action outcome returns `0`; a fully committed invocation that records `UNKNOWN_OUTCOME` or `HUMAN_REVIEW` returns `30`. Code `30` is a durable operator-attention disposition, not permission to retry and not evidence that a transaction failed. The current hard-disabled Action dispatch convenience entrypoint cannot make a live provider request; these codes are a future wrapper contract, not a claim that this entrypoint currently sends TMS writes. If a process is terminated or times out before it can emit a code after a possible external effect, the supervisor must treat the result as unknown and enter the separately approved reconciliation/human-review path; it must never infer code `0` or automatically replay the write.
- **Bounded work:** the callable's item/batch and time limits below are authoritative. A caller must not wrap them in an unbounded in-process loop or silently increase the bounds.
- **No hidden retries:** errors from polling and customer-turn processing propagate to the caller. The Action dispatcher makes one executor call at most per successful claim and contains no network retry loop. Recovery never re-dispatches an expired permit.
- **Identity separation:** a future runtime must keep API, recovery, read-only polling, customer-turn processing, read-model publication, Action dispatch, authoritative read reconciliation and privileged migrations as separate permission/credential lanes. The present Python signatures do not establish those process identities.

### 11.2 Implemented one-shot callables

| Lane / callable | Input bound and result | Persistence / idempotency / failure behavior | Network and side-effect boundary |
|---|---|---|---|
| **NDR poll** — `poll_tenant_ndr_feed(client, *, tenant_id, session_factory, key_resolver, status="open", per_page=50, max_pages=1000)` | One page-one sweep for `open` or `closed` NDRs. `per_page` is 1–500; `max_pages` must be positive (defaults 50 / 1000). Returns aggregate-only `NdrPollSummary`: pages, records, accepted, duplicates, conflicts, unmatched and unidentified counts. | Resolves the tenant AWB-lookup/fingerprint key material before fetching. Each identified record is persisted by a callback in its own short tenant-scoped transaction. Existing fingerprint identity makes repeated page-one scans safe for duplicate ingestion. Records without fallback identity (aware `attempted_at` plus `attempt_no`) are counted unidentified and not ingested. Pagination cycles, malformed page progression, page-limit exhaustion and callback errors raise; a partial sweep is not returned as success. | Accepts an already constructed, pre-authenticated **read-only** TMS page reader. Does not resolve the TMS API credential, construct the client, provision/match new shipments, store unmatched raw records, resume a durable cursor, schedule itself or perform TMS writes. The provider does not expose a stable snapshot cursor here; a page-one overlap sweep is not a lossless snapshot under concurrent feed mutation. Raw AWB exists only in process memory to derive tenant HMAC. |
| **Customer-turn processor** — `process_one_customer_turn(runtime, *, tenant_id, worker_id, now, interpreter, lease_seconds=60)` | One turn claim per call. Lease range is 5–300 seconds (default 60). Returns `CustomerTurnCompletion` or `None` when no claim is available. `worker_id` is non-empty after trim and at most 160 characters; `now` must be timezone-aware. | Persistence commits the claim before interpretation. The claim is validated for tenant, worker, redacted text, policy snapshot, lease and fencing token. Completion is persisted through the persistence adapter with the original claim/fence. Stale completion is rejected; provider/completion exceptions propagate and the lease becomes eligible for normal expiry/reclaim. The processor does not create Actions. | Calls only the explicitly injected `ConversationInterpreter`; no default interpreter/provider is constructed. The claim exposes `Message.body_redacted` through `customer_text_redacted` plus safe policy fields, not raw address fields. **The field name is not proof that free-form addresses are absent:** the current redactor masks common patterns and known server-side values but is not complete NER/DLP, and the worker supplies `sensitive_values=()`. The MIP's ADDR-01 local deterministic address-bearing classifier/capture/bypass and PostgreSQL zero-interpreter/zero-`complete_json` tests remain open; the current worker does not itself establish that complete gate. Do not treat generic regex redaction or `pii_scrubbed` as sufficient proof. External LLM/provider use remains blocked pending ADDR-01 plus M5 independent privacy/DLP and provider approval. No TMS call. |
| **Customer web-chat read-model publisher** — `publish_customer_messages_once(session_factory, tenant_id, *, worker_id, now=None, batch_size=25)` | Publishes at most one batch; `batch_size` is 1–100 (default 25). Returns the integer count published. `now` must be timezone-aware when supplied; `worker_id` must be non-empty and at most 160 characters. | Performs tenant-scoped candidate discovery, then reclaims/revalidates each candidate with the CustomerReference-first persistence helper and completes the Outbox `LEASED → PUBLISHED` transition in a short transaction. Rechecks customer-wide STOP suppression and human ownership before publication. | **Database-only read-model publication.** The browser subsequently reads the authenticated conversation endpoint. It does not send SMS, WhatsApp, email or any external channel message. `PUBLISHED` means available to the web-chat read model; it does not mean rendered, delivered or Contacted. `DISPLAYED` requires the separate authenticated render acknowledgement after the bubble renders. |
| **Action dispatcher convenience entrypoint** — `dispatch_one_action_outbox_item(session_factory, tenant_id, *, worker_id, executor, outbox_id=None, now=None)` | One Action Outbox item / one invocation. Optional `outbox_id` narrows the candidate. Returns `ActionDispatchRun`. | Underlying dispatcher performs a tenant-scoped claim transaction, commits before executor work, revalidates the lease/permit in another transaction, calls the injected executor once when gates permit, and records the result in a separate transaction. It does not retry a network call. | This public convenience entrypoint constructs `WriteControlSnapshot()` and hard-codes `global_writes_enabled=False` and `dry_run=True`; it does not construct a TMS writer. A live executor must not be wired into this entrypoint as a workaround. The accepted Phase 3B dispatcher remains the sole TMS write pathway, but a future separately authorized write-capable runtime is not implemented by this wrapper. |
| **Action recovery / age escalation** — `reconcile_customer_actions_once(session_factory, tenant_id, *, now=None, minimum_unknown_age=timedelta(minutes=2), batch_size=25)` | One invocation runs two bounded DB passes; batch is 1–100 (default 25), and `minimum_unknown_age` cannot be negative (default two minutes). Returns `ActionReconciliationRun(expired_leases_recovered, unknown_outcomes_routed_to_human_review)`. | The expired-lease recovery helper runs in one tenant-scoped transaction. A second transaction selects aged `UNKNOWN_OUTCOME` Actions with `FOR UPDATE SKIP LOCKED`, moves them to `HUMAN_REVIEW`, and records redacted attempt/audit evidence. It does not mint a new permit or retry an expired write. | The callable is DB-only: it does not call TMS, a model or a customer channel. **Important qualification:** the current underlying `recover_expired_action_leases()` helper is broader than metadata-only lease cleanup: when a matching persisted response event is already present, it can project that existing evidence into Action `ACCEPTED` or `REJECTED`. This is not an external call or a new inference from lease expiry, but it means the current combined entrypoint is **not strictly lease-only**. See §11.4 and SENTINEL's M2 recovery design before assigning it to an isolated recovery-only process. |

### 11.3 Not implemented — do not infer these from the current callables

| Capability | Current verified state | Required owner / dependency |
|---|---|---|
| External customer-channel sender / delivery receipts | **NOT IMPLEMENTED.** The web-chat publisher only exposes messages to the authenticated GET read model. | SENTINEL runtime identity/configuration plus a separately accepted channel contract; no WhatsApp Business API, SMS or email sender is implied. |
| Authoritative TMS shipment reconciliation worker | **NOT IMPLEMENTED.** Current aged-unknown routing is DB-only escalation to `HUMAN_REVIEW`, not a TMS GET or provider correlation lookup. | FORGE application contract/integration, SENTINEL read-only credential/runtime lane and accepted provider evidence semantics. |
| Reminder worker and reminder scheduler | **NOT IMPLEMENTED.** `backend/app/workers/reminders.py` is an empty placeholder. There is no reminder send or cadence implementation. | MIP at-most-one reminder + STOP/human-ownership checks, OD-06 owner-approved cadence and an accepted channel sender. |
| Per-tenant TMS client/secret resolution | **NOT IMPLEMENTED in the poll entrypoint.** The caller injects the already-authenticated read client. | SENTINEL purpose-separated credential resolver and trusted tenant/job binding. |
| Worker executable / scheduler / process topology | **NOT IMPLEMENTED.** No CLI, recurring loop, scheduler, supervisor, health/heartbeat, shutdown protocol or OS exit-code contract is defined here. | SENTINEL M2 runtime/deployment design; cadence and retry budget require OD-06 owner decision. |
| Strict metadata-only Action recovery | **NOT IMPLEMENTED.** Current helper may also apply already-persisted response evidence to Action status. | SENTINEL should split/narrow the recovery API before assigning a recovery-only process, following the separate M2 recovery design. |
| Privileged migration runner | Not an application worker callable in this module; migration credentials remain a separate one-shot platform/deployment job. | SENTINEL; migration identity must not be mounted into API or ordinary workers. |

### 11.4 M2 integration and acceptance handoff

1. **SENTINEL runtime design:** publish each worker's trusted input binding, database identity, secret references, process boundary, batch/lease limits, heartbeat, graceful shutdown and safe restart behavior. Do not assume a single worker role may inherit every credential.
2. **Recovery-lane design alignment:** before wiring a database-only recovery process, split or explicitly narrow the Action recovery helper so that the designated first recovery lane cannot project business `ACCEPTED` / `REJECTED` outcomes. Preserve the existing attempt/result evidence; do not weaken Action constraints, fencing or append-only audit.
3. **FORGE application contracts:** keep NDR read polling, customer-turn processing, web-chat read-model publication and Action dispatch callable independently. Add a distinct authoritative TMS GET reconciliation callable only after provider correlation/freshness semantics are documented. Do not label age-based HUMAN_REVIEW escalation as provider reconciliation.
4. **Scheduler decision:** no cadence, concurrency, rate budget, reminder time or recurring write schedule is inferred from these Python defaults. OD-06 and the relevant deployment decisions remain required.
5. **Testing evidence:** source review found existing unit coverage in `backend/tests/unit/test_worker_entrypoints.py` and `backend/tests/unit/test_poll_ndr.py` for PostgreSQL-engine enforcement, one-turn invocation, disabled/dry-run dispatch controls, publisher bounds, one-pass reconciliation, poll pagination, repeated page-one scans, fallback identity, and partial-sweep failure. These tests were **NOT RUN by FORGE for this documentation refresh**; no new test or runtime behavior is claimed.
6. **External effects:** none. No DB was provisioned, no customer or provider data was accessed, no LLM called, no message sent, no TMS request/write executed, no deployment or scheduler activated.

**Disposition:** FORGE's MIP M2 step-1 invocation-contract refresh is **DOCUMENTED / SOURCE-VERIFIED** on the inspected merged baseline. It does not accept M2, satisfy SENTINEL's deployment/runtime gate, or establish M3's PostgreSQL fake-executor end-to-end gate. Owner acceptance and exact PR review remain required.
