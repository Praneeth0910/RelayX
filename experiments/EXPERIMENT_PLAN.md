# Delhivery TMS Sandbox Validation — Experiment Plan

**Branch:** `experiment/tms-sandbox-validation`  
**Target Sandbox:** `https://d2fx6o52qv8n2b.cloudfront.net` (Authorization: `Bearer <TMS_API_KEY>`)  
**Safe Rate Ceiling:** `24` req/min across all scripts (hard sandbox ceiling: `30` req/min + `Retry-After` honoring)

---

## 1. Two-Stage Pre-Write Boundary

To prevent unauthorized live TMS mutations or unreviewed proxy behavior, execution is strictly split into two stages:

1. **Stage A — Phase 0 Reconnaissance, Harness Implementation & Local Verification (Current Run):**
   - Inspect repository state and document discrepancies (`experiments/RECONNAISSANCE.md`) and plan (`experiments/EXPERIMENT_PLAN.md`).
   - Implement the from-scratch localhost fault-injection proxy (`experiments/fault-proxy/`) and isolated test harness (`experiments/scripts/`).
   - Run offline local static checks (`lint_harness.py`) and automated unit/mock-server tests (`verify-harness.ps1`).
   - **HARD STOP:** Make **zero** live requests to `https://d2fx6o52qv8n2b.cloudfront.net` and create **zero** synthetic shipments until explicit human confirmation is granted and `TMS_API_KEY` is configured locally.
2. **Stage B — Live Sandbox Execution & ADR-002 Synthesis (Post-Confirmation Only):**
   - Create synthetic shipments A, B, and C via `POST /v1/sandbox/ndr` (`prepare-shipments.ps1 -ConfirmLiveWrites`) with provisioning payload `{"reason_code": "FUTURE_DELIVERY_REQUESTED", "language": "en", "customer_name": "RelayX Synthetic <label>"}`.
   - Execute Experiments A, B, and C against the live sandbox with explicit write confirmation flags.
   - Persist redacted JSON evidence under `experiments/evidence/experiment-{a,b,c}/` (keeping unredacted artifacts strictly in git-ignored `experiments/local/` and `experiments/evidence/raw/`).
   - Author `experiments/RESULTS.md`, `experiments/EVIDENCE_AND_ASSUMPTIONS_UPDATE.md`, and `experiments/ADR-002-RECOMMENDATION.md`.

---

## 2. Shared Safety, Rate-Limiting & Verification Guardrails

1. **Shared Cross-Script Rate Limiter (`lib/rate_limiter.py`):**
   - Coordinates all outbound TMS calls across processes via an atomic state file (`experiments/local/rate_limit_state.json`) guarded by a separate lockfile (`experiments/local/rate_limit_state.lock`) and intra-process mutex.
   - Default safe limit `24` req/min; rejects any configuration above the `30` req/min sandbox ceiling.
   - Any HTTP `429` response updates a shared `retry_after_until_epoch` timestamp from the `Retry-After` header so all scripts pause before dispatching further requests.
   - `GET` operations perform bounded retries with exponential backoff + full jitter on transient `5xx`/`429`/network errors; `POST` operations perform **no automatic retries** inside the HTTP client—all write retries follow explicit experiment decision rules.
2. **IST Date & Slot Validation (`lib/ist_dates.py`):**
   - Reattempt dates are computed strictly in `Asia/Kolkata` (`ZoneInfo("Asia/Kolkata")` with fixed `+05:30` fallback) within `today` through `today + 3 days` inclusive, excluding Sundays (`weekday() == 6`).
   - Allowed slots: `"morning"`, `"afternoon"`, `"evening"`.
3. **Synthetic-Origin & Pre-Write Baseline Verification (`lib/shipment_store.py`, `lib/runner_common.py`):**
   - Before any experiment write, the harness verifies:
     1. Local provenance in `experiments/local/synthetic_shipments.json` (`created_via == "POST /v1/sandbox/ndr"`, `synthetic_ndr_id`, `created_at_utc`). Any unknown or real customer AWB is refused.
     2. Live `GET /v1/shipments/{awb}` confirms `status == "NDR"` and captures initial `next_attempt` and **complete initial `timeline` entries** (not just event counts).
4. **Strictly Read-Only Cleanup (`inspect-shipments.ps1`):**
   - Cleanup/inspection scripts execute **only** `GET /v1/shipments/{awb}` and `GET /v1/ndr?awb={awb}`. They **never** cancel, RTO, opt-out, or otherwise mutate shipments.
5. **PII & Secret Redaction:**
   - All committed logs, proxy proofs, and evidence JSONs mask AWBs (`****` + last 4 chars), hash `Idempotency-Key` and request bodies (`sha256`), strip `Authorization` / cookies / API keys, and filter response snapshots through an explicit safe-field allowlist (`status`, `next_attempt`, `opted_out`, `payment_mode`, `reason_code`, `attempt_no`, plus `SAFE_TIMELINE_FIELDS = {"at", "event", "detail"}`) with `scrub_text` pattern scrubbing applied to allowlisted string values (`at`, `event`, `detail`, `next_attempt`, etc.) and error text.

---

## 3. Fault-Injection Proxy Security & Proof Architecture (`experiments/fault-proxy/`)

Implemented from scratch with Python standard library (`socket`, `socketserver`, `http.client`, `urllib.parse`, `json`, `os`, `tempfile`, `threading`)—no third-party proxy frameworks:

- **Localhost-Only Binding:** Refuses any `listen_host` outside `{"127.0.0.1", "localhost", "::1"}`.
- **Target Restriction & Request-Smuggling Defense:**
  - Rejects `CONNECT`, absolute-URI request targets (`http://...`, `https://...`), authority-form targets, external `Host` headers, and `X-Forwarded-Host` / `Forwarded` upstream-steering headers (`400`/`403` without upstream contact).
  - Forwards only to `https://d2fx6o52qv8n2b.cloudfront.net` (with an explicit test-only `--allow-local-mock-upstream` guard restricted strictly to loopback addresses).
- **Header Hygiene:** Strips RFC 7230 hop-by-hop headers (`Connection`, `Keep-Alive`, `Proxy-Authenticate`, `Proxy-Authorization`, `TE`, `Trailers`, `Transfer-Encoding`, `Upgrade`, and headers named in `Connection`) while preserving `Authorization`, `Idempotency-Key`, `Content-Type`, and `Accept`. Sets `Accept-Encoding: identity` for structured response inspection.
- **Atomic Pre-Fault Durable Proof (`proof_store.py`):**
  - Wait for complete upstream response (bounded connect + read timeouts; pre-response failures return `502`/`504` and **never** trigger `drop_after_response` or write a post-response receipt proof).
  - Before dropping/closing the client connection in `drop_after_response` mode, atomically write (`tempfile` + `flush()` + `os.fsync()` + `os.replace()`) a redacted proof JSON containing `request_id`, `idempotency_key_sha256`, `request_body_sha256`, `upstream_status`, `upstream_body_sha256`, `upstream_received_at_utc`, and `fault_triggered_after_proof=True`.
  - Execute the post-response fault (`close_before_status` or `partial_headers_then_drop`) strictly **after** `os.replace()` completes.

---

## 4. Experiment Designs & Explicit Decision Rules

### 4.1 Experiment A — Lost Response After TMS Commit (Synthetic Shipment A)
- **Objective:** Prove whether an uncertain write caused by post-commit response loss can be safely reconciled via `GET /v1/shipments/{awb}` and retried idempotently without duplicate logical execution.
- **Execution Sequence (5-Step Decision Rule):**
  1. **Pre-check (direct to TMS):** Verify synthetic origin, `status == "NDR"`, `initial_next_attempt`, and complete `initial_timeline` on Shipment A.
  2. **Step 1 (via localhost `drop_after_response` proxy):** Send `POST /v1/shipments/{awb}/reattempt` with stable `Idempotency-Key` `K_A` and valid IST date + slot (`morning`).
  3. **Step 2 (Observe & Correlate):** Record the **actual observed client result** (`ConnectionResetError`, `RemoteDisconnected`, `IncompleteRead`, `TimeoutError`, etc.) without demanding one specific error mode. Inspect the proxy proof directory, correlating by `idempotency_key_sha256` and `upstream_received_at_utc >= step1_started_utc`, to confirm whether the upstream TMS returned a response prior to connection drop.
  4. **Step 3 (Reconcile direct to TMS):** Query `GET /v1/shipments/{awb}` and capture complete relevant `timeline` entries.
  5. **Step 4 (Uncertain-Outcome Stop Gate):** If no correlated durable proof of upstream receipt exists **or** TMS state is ambiguous/unexpected, **STOP** immediately, classify as `INCONCLUSIVE`, and require human approval before any further write.
  6. **Step 5 (Authorized Identical-Key Retry):** Only if outcome is reconciled/confirmed **and** explicit `-AuthorizeRetry` authorization is supplied, send the **exact same `Idempotency-Key` `K_A` and exact same payload** (never a new key), then re-query `GET /v1/shipments/{awb}` and capture complete `timeline` entries.
- **Outcome Criteria:**
  - `PASS`: Correlated durable proof confirms upstream `2xx` response was received before the downstream drop; client observed a transport failure; Step 3 reconciled `REATTEMPT_SCHEDULED`; Step 5 identical-key retry succeeded without creating duplicate logical execution or duplicate `REATTEMPT_SCHEDULED` timeline effects.
  - `FAIL`: Proxy dropped before upstream response, upstream rejected/failed unexpectedly, or identical-key retry created duplicate logical effects or failed idempotency.
  - `INCONCLUSIVE`: Missing/uncorrelated proof, ambiguous TMS state at Step 3 (halted at Step 4), or retry authorization withheld (`-AuthorizeRetry` omitted).

### 4.2 Experiment B — Idempotency-Key Payload Conflict (Synthetic Shipment B)
- **Objective:** Determine how Delhivery TMS handles reuse of an `Idempotency-Key` with a conflicting payload (`slot: "morning"` vs. `slot: "evening"` on the same valid IST date).
- **Execution Sequence:**
  1. **Pre-check:** Verify synthetic origin, `status == "NDR"`, `initial_next_attempt`, and complete `initial_timeline` on Shipment B.
  2. **Request 1:** Send `POST /v1/shipments/{awb}/reattempt` with `date = D`, `slot = "morning"`, and `Idempotency-Key` `K_B`.
  3. **Request-1 Commit Guard:** Verify Request 1 returned `2xx`. If Request 1 suffered a `5xx`/network error, reconcile via `GET /v1/shipments/{awb}` and halt as `INCONCLUSIVE` (`request_1_did_not_commit`) without sending Request 2, preventing false attribution to Request 2.
  4. **Request 2:** Send `POST /v1/shipments/{awb}/reattempt` with `date = D`, `slot = "evening"`, and the **exact same `Idempotency-Key` `K_B`**.
  5. **Reconcile:** Query `GET /v1/shipments/{awb}` and capture complete relevant `timeline` entries.
- **6-Class Behavioral Taxonomy (evaluated via BOTH response equivalence AND final TMS state/timeline, never HTTP status alone):**
  - `CONFLICT_REJECTED` — Request 2 rejected (e.g., `409`/`422`/`400`); final TMS `next_attempt.slot == "morning"` with single reattempt.
  - `ORIGINAL_RESPONSE_REPLAYED` — Request 2 returned `2xx` equivalent to Request 1 (`slot == "morning"`); final TMS `next_attempt.slot == "morning"` with single reattempt.
  - `SECOND_PAYLOAD_EXECUTED` — Final TMS `next_attempt.slot == "evening"` (or Request 2 applied instead of Request 1). **Marks `external_idempotency_safe = False`.**
  - `BOTH_PAYLOADS_EXECUTED` — Timeline/state shows both `"morning"` and `"evening"` logical executions occurred. **Marks `external_idempotency_safe = False`.**
  - `OTHER` — Deterministic non-standard behavior clearly observed across response + TMS state.
  - `INCONCLUSIVE` — Request 1 failed to commit or TMS state/timeline cannot disambiguate behavior.
- **Top-Level Experiment Outcome (`PASS` / `FAIL` / `INCONCLUSIVE`):**
  - `PASS` if Request 1 committed, Request 2 completed with a clear response, and final state + complete timeline deterministically established a concrete classification (`CONFLICT_REJECTED`, `ORIGINAL_RESPONSE_REPLAYED`, `SECOND_PAYLOAD_EXECUTED`, `BOTH_PAYLOADS_EXECUTED`, or `OTHER`). (Note: `PASS` measures *experimental determinacy*; `external_idempotency_safe` separately flags whether ADR-002 can trust external conflict rejection.)
  - `INCONCLUSIVE` if Request 1 did not commit or final state/timeline is ambiguous.
  - `FAIL` on harness/protocol violation or unexpected state corruption.

### 4.3 Experiment C — Concurrent Duplicate Dispatch (Synthetic Shipment C)
- **Objective:** Test whether two concurrent independent clients sending the exact same payload and `Idempotency-Key` `K_C` produce one logical operation or duplicate effects.
- **Execution Sequence:**
  1. **Pre-check:** Verify synthetic origin, `status == "NDR"`, `initial_next_attempt`, and complete `initial_timeline` on Shipment C.
  2. **Pre-Barrier Setup:** Two independent workers (`Client-1`, `Client-2`) each pre-acquire a `RateLimitTicket` from `SharedRateLimiter` and open independent `http.client.HTTPSConnection` sockets **before** entering `threading.Barrier(2, timeout=30.0)`. Any pre-barrier failure calls `barrier.abort()` so the sibling never hangs.
  3. **Synchronized Dispatch:** On barrier release, both clients simultaneously call `POST /v1/shipments/{awb}/reattempt` with identical payload (`date = D`, `slot = "afternoon"` default in `exp_c.py`, configurable via `--slot`) and identical `Idempotency-Key` `K_C`, recording per-client start/completion UTC timestamps, HTTP status, and redacted response metadata.
  4. **Reconcile:** Query `GET /v1/shipments/{awb}` and capture complete relevant `timeline` entries. (Two `200` responses alone do **not** prove two logical operations; timeline entries and `next_attempt` determine `duplicate_effects_detected`.)
- **Outcome Criteria:**
  - `PASS`: Both clients cleared the barrier concurrently without accidental serialization or `BrokenBarrierError`, and final TMS state + complete timeline deterministically established whether single execution (`duplicate_effects_detected=False`) or duplicate execution (`duplicate_effects_detected=True`) occurred.
  - `INCONCLUSIVE`: Barrier aborted/timed out or final state/timeline cannot disambiguate single vs. duplicate execution.
  - `FAIL`: Harness invariant violation or unexpected state corruption.

---

## 5. Pre-Test Risks & Mitigations

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| **30 rpm sandbox rate-limit exhaustion (`429`)** | Medium | Stalls/contaminates concurrent Exp C or retry steps | Shared file-locked `SharedRateLimiter` capped at `24` rpm (`<= 30`), pre-barrier ticket acquisition in Exp C, global `Retry-After` honoring. |
| **Transient `GET` `500` during pre-check or reconciliation** | High (observed in docs) | False experiment abort | Bounded `GET` retries with exponential backoff + jitter inside `tms_client.py` (while `POST` performs zero automatic retries). |
| **Accidental write to non-synthetic or real AWB** | Low (catastrophic) | Mutates real customer data | Mandatory local provenance gate (`synthetic_shipments.json`) + Stage A stop gate + read-only cleanup + strict `--confirm-live-writes` CLI flags. |
| **Python 3.12 `zoneinfo('Asia/Kolkata')` failure without `tzdata`** | High (verified in Phase 0) | Date validation crash on `D:\python.exe` | `lib/ist_dates.py` falls back to fixed `timezone(timedelta(hours=5, minutes=30), name="Asia/Kolkata")`; PowerShell wrappers prefer Python 3.11 when available. |
| **Windows file lock `PermissionError` during `os.replace`** | Medium | Rate limiter crash under Exp C concurrency | Lock a separate `rate_limit_state.lock` file (`msvcrt.locking` + `threading.Lock`) and release locks before sleeping, keeping `rate_limit_state.json` free for atomic `os.replace()`. |
| **Sunday IST date boundary during test execution** | Weekly (1/7 days) | Sandbox rejects reattempt date | `ist_dates.py` automatically skips Sundays (`weekday() == 6`) across `today..today+3` and validates before any write. |
| **PII / secret leakage into committed artifacts** | Medium | Credential/PII exposure in git | Dedicated `experiments/.gitignore`, allowlist-only redaction in proxy and runners, masked AWBs, hashed keys, and post-run hygiene verification. |
