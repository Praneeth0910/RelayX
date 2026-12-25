# SENTINEL — M4 Experiment A Instrumentation and Credential Boundary

- **Status:** DESIGN / PREFLIGHT ONLY — no sandbox request or write performed
- **Owner:** SENTINEL (platform, credential and evidence boundary)
- **Application lead:** FORGE
- **Coordinator:** ORCHER
- **Independent review:** QA-REDTEAM and owner
- **Exact source baseline:** main at 6b615ebfa3da0515ac498fe5d5f2df969ad43e00
- **Prepared:** 2026-12-25
- **Authority:** accepted MIP §M4 and the narrow Experiment A authorization in issue #96
- **Related authorization:** [ORCHER issue #96 comment 8073288533](https://github.com/Praneeth0910/RelayX/issues/96#issuecomment-8073288533)
- **Related sandbox block:** [issue #96 comment 8066120243](https://github.com/Praneeth0910/RelayX/issues/96#issuecomment-8066120243)

---

## 1. Executive position

Experiment A is a **single controlled synthetic reattempt experiment** to test whether the sandbox treats a repeated request with the same Idempotency-Key and the same immutable payload as one logical business effect after the first successful upstream response is deliberately hidden from RelayX.

The only permitted external operations are:

1. One reattempt POST for one synthetic sandbox shipment, issued through the accepted Action/Outbox/Attempt/Permit dispatcher.
2. A tiny, pre-recorded same-key/same-payload replay budget, only after a post-commit response-drop proof and only through a separately authorized M4 experiment path.
3. Read-only shipment GET and the minimum timeline evidence needed to determine the result.

This is **not** permission to add general ambiguous-write retry behavior. It does not authorize Experiments B/C, another shipment, address/prepaid/RTO/OPT_OUT writes, production endpoints, real AWBs/customers, provider selection, or deployment. Passing Experiment A does not itself activate any general retry policy; ORCHER must review the evidence and the owner must accept the residual risk.

**No experiment has been run in this task.** The latest documented sandbox attempt created a sandbox tenant but the returned credential failed the documented NDR GET with HTTP 401; no shipment/NDR was provisioned and no reattempt write occurred. An earlier execution also failed before a request because of DNS resolution. The credential mismatch is unresolved. Do not create more tenants, guess authentication schemes, or ask for credentials in chat/GitHub.

## 2. Exact scope and immutable invariants

### 2.1 In scope

- One fresh synthetic, non-production NDR/shipment under the single owner-authorized sandbox tenant.
- One Action with immutable Action ID, idempotency key, canonical request payload, payload hash and key-version metadata.
- One persisted initial Attempt and one-shot Dispatch Permit before provider I/O.
- A controlled proxy fault that drops the client-facing response only after the proxy has received the complete upstream response and atomically persisted a redacted proof.
- A separately authorized, tightly bounded same-key/same-payload replay using the **same logical Action**.
- One authoritative read-only shipment GET after the write/replay sequence, plus read-only timeline correlation where the provider exposes the required evidence.
- A local-only redacted experiment record linking Action/Attempt/proxy-proof/read evidence without storing credentials or raw customer/shipment data.

### 2.2 Never in scope

- Experiments B or C (different-payload key conflict and concurrent duplicate dispatch).
- A second synthetic shipment or tenant created merely to retry an authentication failure.
- Any real AWB/customer/phone/address or production endpoint/credential.
- Address correction, prepaid conversion, RTO, TMS opt-out or any other write action.
- A broad retry policy, new idempotency key, new logical Action, blind retry, retry on generic timeout, or automatic replay after every lease expiry.
- External LLM, customer channel, webhook, scheduler or deployment activation.
- Committing secrets, raw request/response bodies, raw proxy proofs, local logs or pilot-pack contents to GitHub.

### 2.3 Preconditions are conjunctive

Do not start the sandbox run until all are true:

1. M3's deterministic fake-executor/PG16 vertical-slice gate is green and accepted by ORCHER.
2. The single sandbox tenant credential and its permitted scope have been confirmed by the sandbox/API owner and placed in the approved local secret store. No secret value is shared in chat, GitHub, a prompt, an artifact or an environment dump.
3. The exact Experiment A write/read endpoints, auth contract, reattempt payload and expected authoritative GET/timeline fields are confirmed against the owner-provided sandbox materials.
4. The fault-proxy-to-TmsWriteClient transport integration is tested locally with a mock upstream and proves the app cannot bypass the proxy.
5. Redaction and evidence-storage blockers in §4 are resolved and tested.
6. The replay budget, timing and M4-only authorization mechanism in §6 have been approved and recorded before the first POST.
7. The exact branch/head, working tree, commands, dependency/runtime versions and evidence directory have been frozen in a local run manifest.

If any item is missing, the outcome is **BLOCKED / NOT RUN**. If a call happens and the result cannot be proved, the outcome is **INCONCLUSIVE**, not a pass.

## 3. Existing code reviewed on the exact baseline

| Source | Verified current behavior | M4 consequence |
|---|---|---|
| experiments/fault-proxy/fault_proxy/config.py | Defaults to the CloudFront sandbox origin, allowlists that host, binds only to loopback, validates HTTPS upstream and bounded connect/read timeouts; supports none and drop_after_response. | Useful foundation; keep the upstream allowlist narrow and local listener loopback-only. |
| experiments/fault-proxy/fault_proxy/proxy.py | Reads the entire upstream response, captures status/headers/body hash/allowlisted summary, atomically persists a proof, and only then closes the client socket (or sends partial headers then drops). Pre-response timeouts/refusals produce no success proof. | Correct fault sequence for the first POST, once the transport bridge is proven. |
| experiments/fault-proxy/fault_proxy/proof_store.py | Enforces required proof fields and atomically writes JSON through a temporary file, fsync and replace. The proof stores hashes and redacted summaries, not the raw upstream body. | Retain atomic write-before-fault behavior; store only redacted proof objects. |
| experiments/fault-proxy/fault_proxy/redaction.py | Hashes the Idempotency-Key value in redacted headers, masks AWB in paths, removes authorization/cookie/API-key headers, and emits an allowlisted JSON summary. It currently copies free-form timeline detail through regex-based scrub_text(). | Tighten timeline proof projection before any live call; regex redaction is not a safe allowlist for arbitrary narrative text. |
| experiments/fault-proxy/tests/test_proxy.py | Local mock tests prove the upstream response is captured, proof atomically written, and then the local client sees a dropped response; both fault styles and canary-redaction assertions are covered. | This proves proxy mechanics only—not sandbox commit semantics, idempotency or provider deduplication. |
| backend/app/integrations/tms/write_client.py | HTTPS-origin-only writer; one HTTP attempt; immutable caller-supplied Idempotency-Key; validates typed reattempt ACK; transport/408/409/425/429/5xx/malformed-success/oversize become TmsWriteOutcomeUnknown; no internal write retry. | Keep one-shot writer semantics. No generic retry is to be added. |
| backend/app/integrations/tms/client.py | Separate HTTPS-only read client with bounded GET retry/Retry-After handling; shipment DTO currently contains status/next-attempt/payment fields only. | Use a separate read-only client for the final GET; timeline evidence is not currently represented in its typed DTO. |
| backend/app/services/actions/dispatcher.py and backend/app/workers/process_outbox.py | Durable claim, Attempt and Permit commit before executor network I/O; permit is revalidated in a separate short transaction; executor call occurs after the transaction closes; result is recorded in another transaction. | All experiment writes must remain on this path. No route/proxy script may call TmsWriteClient directly as a substitute for durable Action dispatch. |
| backend/app/services/actions/executor.py | TmsActionExecutor resolves payload and AWB from trusted tenant-bound providers, then obtains a tenant-scoped WriterFactory and calls the writer once. | The local sandbox credential must enter only through trusted server-side secret resolution, never from the evaluation request key. |
| .gitignore | Ignores *.log but does not ignore experiments/evidence/raw/ or experiments/local/. | Raw proxy proof JSON is currently not protected from accidental Git staging. Add explicit local evidence exclusions before running. |

## 4. Preflight blockers that must be closed

### 4.1 Sandbox credential mismatch — BLOCKED

The latest documented isolated sandbox authentication attempt is [issue #96 comment #8066120243](https://github.com/Praneeth0910/RelayX/issues/96#issuecomment-8066120243):

- POST /v1/sandbox/tenants returned HTTP 201 with top-level tenant_id, api_key and ndr_events.
- The returned credential candidate was short (10 characters; its value is intentionally not repeated).
- A documented Bearer-authenticated GET /v1/ndr?status=open&page=1&per_page=1 returned HTTP 401.
- Earlier probes using Token, raw Authorization and X-API-Key also returned 401.
- The script stopped before shipment/NDR creation, shipment GET or any reattempt write. No dedup result exists.

**Required next action:** ask the sandbox/API owner to confirm the expected credential lifecycle for that already-created tenant (whether that key is active, whether an exchange step is required, and any tenant/account restrictions). Do not try further guessed header formats, create extra tenants, or paste/print a credential. Once a confirmed credential is placed in the local secret store, validate it with an authorized read-only request first.

### 4.2 Fault-proxy / HTTPS client transport mismatch — BLOCKER

The current client/proxy interfaces do not yet compose directly:

- TmsClient and TmsWriteClient reject any base URL that is not an HTTPS origin.
- The fault proxy is a loopback reverse proxy that expects an origin-form request with a loopback Host header. It rejects CONNECT, absolute-form request targets and non-loopback Host headers.
- Therefore, simply setting the TMS client's base URL to http://127.0.0.1:<port> fails the HTTPS-only client validation; using ordinary HTTP HTTPS_PROXY CONNECT semantics is rejected by the current proxy.
- No verified transport adapter on this baseline proves that the accepted TMS client can traverse the local proxy without changing its HTTPS/TLS validation or falling back to direct sandbox egress.

Before M4, implement and test a **test-only, explicit transport bridge** that keeps the app's canonical TMS origin HTTPS and certificate verification enabled, routes only the intended one-shot request through the loopback fault proxy, and has no direct-network fallback. It must prove the upstream Host/SNI/origin, redirects disabled, and network destination constraints. Do not disable TLS verification, broaden allowed hosts, or rely on a global proxy environment variable as an untested shortcut. If the bridge cannot be proven, do not run Experiment A.

### 4.3 Timeline evidence and typed GET gap — BLOCKER

The current TmsShipmentSnapshot schema deliberately drops provider timeline details. The old owner guidance asks for a fresh shipment GET and a timeline entry carrying an opaque action reference. The request DTO supports an optional reattempt note, which can carry a random opaque action reference with no PII, but the current GET model cannot expose that evidence to the experiment.

Before the live call:

- Confirm the sandbox preserves the opaque reference in an authoritative timeline field/event for the reattempt.
- Add a narrowly typed read-only evidence DTO that exposes only safe fields required for this test (event type, timestamp, and exact opaque reference match). Do not retain free-form timeline detail or raw provider bodies.
- If the sandbox does not expose the reference, record that causal correlation cannot be proven. Do not call the result a fully correlated one-logical-effect PASS; ORCHER/owner must classify the evidence gap as INCONCLUSIVE or explicitly accept a weaker proof before the write.

### 4.4 Proof redaction and local evidence exclusion — BLOCKER

Two hardening changes are required:

1. Replace the current copy-through of free-form timeline detail in redact_body_summary() with strict allowlisting. For this experiment, preserve only the exact opaque action reference under a bounded syntax and the minimal event type/time fields; never persist provider-authored narrative, customer/address/name/phone/payment text, or arbitrary nested values. Apply the same rule to logs and saved proof files.
2. Add explicit .gitignore rules for experiments/evidence/raw/ and experiments/local/ (or stronger path-local ignore controls). Verify git check-ignore for proxy proof JSON, run manifests and local logs. Raw proof data must never be staged. The committed evidence registry may contain only sanitized aggregate run metadata after independent review.

The proxy's current local tests demonstrate selected canaries are removed; they do not prove free-form timeline detail is safe for real provider content. Extend the tests before use.

## 5. Credential and network contract

### 5.1 Credential source

- Use a credential issued/confirmed by the sandbox/API owner and held in the approved local secret store. Store only a local secret reference in the run manifest, never the value.
- The M4 writer and final GET reader are constructed by trusted server-side tenant-scoped resolvers. The request-supplied evaluation tms_api_key remains start-time-read-only and ephemeral; it is not a writer credential and is not reused by M4.
- Keep the API key inside the client instance's memory; close each client deterministically. Do not print settings, environment, client repr, HTTP headers or exceptions that may expose the secret.
- Do not persist the key, key prefix, key length, token fragment, Authorization header or secret-store contents in Action, Outbox, Attempt, evidence, logs, traces or issue comments.
- The Action stores only its stable idempotency key and payload/key metadata through the accepted application persistence. Experiment artifacts store a SHA-256 digest of the idempotency key, not the key.
- Separate the proxy's upstream credential handling from evidence generation. The proxy forwards the Authorization header only to the exact allowlisted upstream and stores a redacted header representation.

### 5.2 Network boundary

- Only the sandbox origin https://d2fx6o52qv8n2b.cloudfront.net is in scope.
- The fault proxy listens only on loopback and permits only the explicitly configured sandbox host.
- No redirect following, arbitrary host override, proxy steering header, URL-embedded credential, alternate API origin, or non-loopback client access is allowed.
- The test-only transport bridge must fail closed if the proxy is unreachable; it must not retry directly against the sandbox.
- First POST goes through the response-drop proxy. The replay goes through a distinct no-fault proxy instance/transport configuration so the second response is observable; the final read-only GET uses the tenant-scoped TMS read client. Do not share a drop_after_response proxy instance with the replay or GET, because the current mode drops every response passing through it.

## 6. Durable Action and experimental replay authorization

### 6.1 Initial write

- Resolve one trusted synthetic tenant and shipment from the approved sandbox binding.
- Prepare one Action with immutable canonical REATTEMPT payload, one stable idempotency key, persisted key versions, opaque action reference in the optional note, encrypted payload and payload hash.
- Persist Action and Action Outbox in one tenant/RLS transaction using enqueue_action_intent().
- The first claim must persist the Attempt and one-shot Permit/fence and commit before the external request.
- The accepted TMS executor is invoked once and its transaction boundaries remain unchanged.
- The post-response-drop client result is UNKNOWN_OUTCOME; never mark it accepted merely because the proxy proof shows an upstream 2xx. The proxy has observed the upstream response, but RelayX did not receive it.

### 6.2 M4 replay is a one-time experiment exception, not general retry

The existing authorize_same_key_retry() correctly requires endpoint-specific provider-no-effect proof plus explicit human approval. Experiment A deliberately tests the case where provider application may have occurred, so it must **not** call that function with fabricated provider_no_effect=true.

If ORCHER/owner retains the M4 replay authorization, the implementation must propose a distinct experiment-scoped replay authorization that:

- is usable only by the isolated M4 experiment command, on the one named synthetic Action/tenant/shipment, during one pre-registered run window;
- binds the exact Action ID, original idempotency-key digest, immutable payload hash, first Attempt/Permit, proxy proof ID, owner approval reference and maximum replay count;
- does not claim provider-no-effect evidence and cannot be consumed by a normal production worker;
- creates a new durable Attempt/Permit on the **same Action** with the same immutable key and byte-identical/canonically identical payload;
- has a hard upper bound, single-use/concurrency protection, expiry and append-only audit;
- cannot mint a new Action/key/payload, change shipment, authorize another action type, or become a global retry setting.

**Recommended pre-registered budget for owner/ORCHER review:** one initial POST plus at most one replay (two POSTs total) for this single experiment. The exact delay/window and behavior on Retry-After must be approved before the first call; this recommendation is not an active budget. Honour Retry-After as a minimum wait. If the required wait exceeds the approved experiment window, the budget is exhausted, any 429/5xx/timeout is still ambiguous, or evidence conflicts, stop and escalate to HUMAN_REVIEW/INCONCLUSIVE. No third attempt.

### 6.3 Same-key / same-payload proof

Before the first POST, record locally:
- Action ID and first Attempt/Permit IDs;
- idempotency-key SHA-256 digest;
- canonical payload SHA-256 hash;
- exact TMS request-body SHA-256 expected at the HTTP boundary;
- bounded replay budget and opaque action reference.

The proxy proof for the first request and second request must show:
- exactly the same method/path/action type;
- identical idempotency_key_sha256;
- identical request_body_sha256;
- same upstream host;
- first request upstream status and response-body hash/summary captured before the client fault;
- fault_triggered_after_proof=true only for the first request;
- replay response received without fault.

Any difference in key digest, body hash, tenant, Action, shipment, operation or upstream host is a hard FAIL and stops the test.

## 7. Experiment A run sequence

This is a future execution checklist, not a command to run now.

1. Record the exact source/branch SHA; verify M3 exit evidence, clean working tree and current main base.
2. Confirm one sandbox credential with the sandbox/API owner. Verify read-only access locally. If the known 401 persists, stop as BLOCKED; do not provision another tenant or guess credentials.
3. Confirm the synthetic tenant/shipment binding and one fresh synthetic NDR. Record only masked identifiers in artifacts.
4. Resolve the existing tenant-scoped secret reference; construct the writer/read clients. Confirm the evaluation request key is not used.
5. Build and persist one immutable REATTEMPT Action/Outbox with opaque note reference and canonical payload hash. Do not create a second logical Action.
6. Commit first Attempt/Permit and invoke exactly one durable dispatcher call via the tested transport bridge and drop_after_response proxy.
7. Require the proxy to persist proof before dropping the response. The local dispatcher must classify the lost response as UNKNOWN_OUTCOME, not ACCEPTED.
8. Review the first proof before considering replay. Require complete upstream response capture, 2xx status, well-formed redacted reattempt acknowledgement and exact expected date/slot. If not, stop; the experiment's intended post-commit response-drop condition was not demonstrated.
9. Obtain/consume the separately approved M4 experiment replay authorization. Replay once at most, with the same Action, key digest, canonical payload/body hash and same tenant/shipment. No other write is permitted.
10. Use the no-fault proxy path for the replay and record the complete redacted upstream response.
11. Through the trusted read-only TMS client, fetch the authoritative shipment snapshot and minimal typed timeline evidence. Confirm the expected next-attempt date/slot and exact opaque action reference if the provider supports it.
12. Stop immediately after the authorized replay and GET. No manual repeat, new Action, new key or additional mutation.
13. Close clients/proxy and redact/validate all evidence before reporting.
14. QA-REDTEAM independently checks evidence and canary absence. ORCHER recommends PASS / FAIL / INCONCLUSIVE; the owner accepts or rejects the residual risk.

## 8. Evidence format, privacy and retention

The local-only run record should contain:

- Experiment ID, timestamp/timezone, branch and exact SHA, OS/runtime/dependency versions, command identifier (without secrets), environment label sandbox, and clean-tree result.
- Opaque tenant/action/attempt/permit references under access-controlled local storage; masked shipment suffix only where needed to correlate.
- Idempotency key digest, canonical payload hash, HTTP request-body hash, fault proof ID and redacted proof metadata.
- First upstream status, response hash, allowlisted response summary, UTC capture time and proof-before-drop boolean.
- Replay count, same-key/same-payload equality checks, Retry-After handling, replay status/response hash.
- Final GET's allowlisted status/date/slot fields and minimal correlated timeline evidence; count of matching action-reference events.
- Result classification, exact stop reason, exit code, skipped steps, reviewers and limitations.

Never include: API credential, Authorization header, raw Idempotency-Key, raw AWB, customer name/phone/address/text, payment link, raw provider response, unredacted timeline detail, database URL, encryption/HMAC key, decrypted payload, or raw pilot-pack conversations.

Proxy proof JSON and local logs remain in ignored local paths. The committed docs/execution/experiment-registry.md may only receive a sanitized summary after the owner accepts the run; it is not a storage location for raw proof artifacts.

## 9. Result classification

| Classification | Required evidence |
|---|---|
| **PASS — provider same-key dedup demonstrated** | First upstream 2xx response was fully received by proxy before the client drop; first client attempt is UNKNOWN; second request uses exact same idempotency key and body hash; replay is bounded; authoritative GET shows the intended date/slot; one correlated timeline effect is present; exactly one logical Action and provider effect; no secret/PII canaries in artifacts. |
| **FAIL — provider behavior violates expected contract** | The second identical request creates a second logical effect, changes the outcome unexpectedly, or demonstrably violates the sandbox's documented idempotency behavior. Preserve sanitized evidence and stop. |
| **INCONCLUSIVE** | GET/timeline evidence cannot establish one logical effect; correlation is absent; response/proof is malformed; a request may have applied without authoritative evidence; timeline reference is not exposed; or the final state conflicts with the immutable Action payload. Escalate to HUMAN_REVIEW. |
| **BLOCKED / NOT RUN** | M3 not accepted, sandbox credential/tenant auth unresolved, provider endpoint/field missing, transport bridge not proven, redaction/storage gates incomplete, or owner-approved replay budget absent. |

A passing sandbox result is limited to this exact endpoint, sandbox environment, tested response behavior and idempotency key scope/retention window. It does not prove production deduplication, different-payload conflict handling, concurrency semantics, or general retry safety.

## 10. Rollback and stop conditions

Stop and do not replay when:
- the initial proxy proof does not show a fully received upstream 2xx response before the fault;
- the server rejects/changes the payload or key, or the request body hash differs;
- a response is malformed or its status is not the expected accepted reattempt result;
- the credential is 401/403, local DNS/transport fails, the allowlisted host changes, or a redirect is observed;
- the required timeline correlation is missing or GET does not prove the expected date/slot;
- any evidence contains a raw secret, customer text, phone, exact address, payment link, unmasked AWB or unredacted provider narrative;
- a second logical Action, new key/payload, duplicate effect, third request or unrelated endpoint is observed;
- retry budget/Retry-After/deadline is exhausted.

Preserve the immutable Action and Attempt history. Keep uncertain state as UNKNOWN_OUTCOME or HUMAN_REVIEW; do not delete/reopen records or auto-retry. Disable the experiment command and preserve redacted evidence for review.

## 11. Decisions still needed before implementation or execution

| Decision / dependency | Current status | Required owner/ORCHER action |
|---|---|---|
| Sandbox credential for the previously created tenant | **BLOCKED — documented Bearer GET returned 401** | Sandbox/API owner confirms credential lifecycle; no new tenant or guessed auth. |
| Local fault-proxy integration with HTTPS-only TMS clients | **NOT PROVEN** | FORGE/SENTINEL design and test a no-bypass transport bridge while keeping TLS verification. |
| Typed authoritative timeline evidence | **NOT PRESENT in current TmsShipmentSnapshot** | FORGE confirms provider timeline response and adds an allowlisted read-only DTO; if no correlation, mark INCONCLUSIVE. |
| Strict timeline evidence redaction | **NOT SUFFICIENTLY PROVEN** | SENTINEL hardens allowlist and canary tests before live use. |
| Local evidence ignore rules | **MISSING** | SENTINEL adds ignored evidence/local directories before run. |
| M4 replay-specific durable authorization | **NOT DESIGNED/IMPLEMENTED** | ORCHER/owner approve a one-run experiment grant that does not falsely assert provider-no-effect and cannot be used by normal workers. |
| Replay count and timing/Retry-After window | **NOT PRE-REGISTERED** | Recommend one replay maximum; owner/ORCHER must record exact budget/time before first POST. |
| QA-REDTEAM and owner evidence review | **PENDING** | Independent evidence inspection and explicit owner PASS/FAIL/INCONCLUSIVE disposition. |

## 12. SENTINEL / FORGE responsibility boundary

- **SENTINEL:** local credential-reference boundary and secret non-disclosure review; redacted proof schema; .gitignore and local artifact protection; evidence canaries; PostgreSQL Action/Attempt/Permit audit; review experiment grant/tenant binding/RLS.
- **FORGE:** M3 durable reattempt path; TMS writer/read integration; HTTPS-to-loopback fault transport bridge; typed minimal authoritative GET/timeline DTO; test-only one-run replay command/dispatcher adapter after explicit approval.
- **ORCHER:** source/base/step sequencing, exact experiment authorization, budget decision, sandbox owner contact, evidence registry and final disposition recommendation.
- **QA-REDTEAM:** independent security/privacy inspection of source, local run and redacted artifacts.
- **Owner:** supplies/approves credential access outside chat, confirms replay budget and timing, accepts or rejects final evidence. Owner alone authorizes any future general retry policy.

No workstream may cross another owner's file boundary without an exact path handoff and acknowledgement.

## 13. Current SENTINEL disposition

The M4 Experiment A instrumentation/credential plan is **DESIGN ONLY / BLOCKED ON PREREQUISITES**. Existing offline proxy tests show the local fault mechanism can capture a mock upstream response and persist proof before dropping the local client connection; they do not prove sandbox auth, provider commit, idempotency or a single business effect.

The only future live experiment in scope is one synthetic reattempt through the accepted durable Action/Outbox/dispatcher, post-commit response drop, one pre-approved identical-key/payload replay at most, and authoritative GET/timeline. No live call was made for this design, no sandbox credential was requested or printed, and no retry code, action mutation, worker schedule or production behavior was changed.

---

## Source references inspected on 6b615ebfa3da0515ac498fe5d5f2df969ad43e00

- docs/execution/master-implementation-plan.md — M4 authorization, prerequisites, exact execution sequence and exit criteria.
- docs/execution/experiment-registry.md — experiment status rules and no-live-call evidence policy.
- docs/execution/adr-002-durable-action-execution.md — immutable Action identity, no ambiguous retry, one-shot permit and evidence requirements.
- experiments/fault-proxy/fault_proxy/config.py — loopback-only listener, sandbox allowlist, timeouts and fault modes.
- experiments/fault-proxy/fault_proxy/proxy.py — complete upstream response capture, atomic proof before post-response drop, and request forwarding.
- experiments/fault-proxy/fault_proxy/proof_store.py — proof schema and atomic local writes.
- experiments/fault-proxy/fault_proxy/redaction.py — request/response header/path/body redaction.
- experiments/fault-proxy/tests/test_proxy.py — local mock-only proxy/redaction tests.
- backend/app/integrations/tms/write_client.py — HTTPS-only one-shot writer, typed REATTEMPT acknowledgement and no write retry.
- backend/app/integrations/tms/client.py — HTTPS-only read-only client, bounded GET retries and shipment read.
- backend/app/integrations/tms/schemas.py — current shipment snapshot does not include timeline events.
- backend/app/services/actions/dispatcher.py and backend/app/workers/process_outbox.py — durable Action/Outbox/Attempt/Permit claim, fence and result path.
- .gitignore — currently ignores *.log but not local JSON proxy proof directories.
- issue #96 comment #8066120243 — sandbox authentication 401 block.
- issue #96 comment #8073288533 — current narrow Experiment A authorization.
