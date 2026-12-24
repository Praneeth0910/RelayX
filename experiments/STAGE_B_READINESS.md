# Stage B Readiness Package — Delhivery TMS Sandbox Validation

**Status:** **READY FOR HUMAN STAGE B REVIEW & EXPLICIT AUTHORIZATION** (Zero live TMS requests executed; zero synthetic shipments created)  
**Target Branch:** `experiment/tms-sandbox-validation`  
**Target Sandbox:** `https://d2fx6o52qv8n2b.cloudfront.net` (`Authorization: Bearer <TMS_API_KEY>`, safe target `24` req/min, hard ceiling `30` req/min)

---

## 1. Git State & Branch Provenance

- **Current branch:** `experiment/tms-sandbox-validation` (branched from local `main` at `32d1dbaafdf0750a22d712c5eb4cbfb56d7ca138` on `2026-12-24 11:53:20 +0530`).
- **Stage A baseline commit:** `b1fc89ee9066ad6478f2f9b77f00b0047a621df1` (`2026-12-24 12:11:34 +0530`), already pushed to `origin/experiment/tms-sandbox-validation` at `2026-12-24 12:13:17 +0530` (1m43s after commit).
- **Remote `main` discrepancy:** Local `main` and stale local `refs/remotes/origin/main` remain at `32d1dbaafdf0750a22d712c5eb4cbfb56d7ca138`, whereas `git ls-remote origin` shows remote `HEAD` and `refs/heads/main` moved ahead to `9a46d6bfa51f4739c46046bf160ddec5843615a4`. `experiment/tms-sandbox-validation` remains unmerged.
- **Uncommitted working-tree delta (Phase 4/5 remediation & review artifacts):** All post-`b1fc89e` edits and new review files reside strictly under `d:\RelayX\experiments\` (`EXPERIMENT_PLAN.md`, `RECONNAISSANCE.md`, `STAGE_B_READINESS.md`, `fault-proxy/*`, `scripts/*`, `review/*`) and remain uncommitted/unpushed relative to `b1fc89e`. Zero edits were made to `docs/*`, `backend/*`, `frontend/*`, `eval/*`, `infra/*`, or root `scripts/*`.
- Full reflog and diff inventory: [`experiments/review/GIT_STATE_REVIEW.md`](review/GIT_STATE_REVIEW.md).

---

## 2. Reconnaissance & Experiment Plan Review Summary

- Cross-checking `experiments/RECONNAISSANCE.md` and `experiments/EXPERIMENT_PLAN.md` against `docs/domain-model.md`, `docs/architecture.md`, `docs/tms-integration-spec.md`, `docs/evidence-and-assumptions.md`, `docs/deployment-and-observability.md`, and `docs/safety-and-policy.md` confirmed all **8 ADR-002 discrepancies** (`docs/database-schema.md` absent, missing `ActionAttempt.STARTED`, missing `OutboxEvent` leases/epochs, missing canonical payload storage & `ACTION.status` enum placement, `tms-integration-spec.md` §5 Mermaid vs. table `5xx` contradiction, `Action`/`Message` outbox cardinality mismatch, unbacked single-flight index, and Tier 4 unproven `Idempotency-Key` assumptions).
- **Phase 1.2 doc-accuracy updates applied:** Fixed the post-commit push & remote `main` discrepancy in `RECONNAISSANCE.md` §1.1, corrected `§0` -> `header block` and separated Tier 1 / Tier 3 / Tier 4 contracts in `RECONNAISSANCE.md` §2 (`Not Verified Live in Stage A`), and aligned `EXPERIMENT_PLAN.md` (`FUTURE_DELIVERY_REQUESTED` / `language="en"` provisioning payload in §1, `SAFE_TIMELINE_FIELDS = {"at", "event", "detail"}` + `scrub_text` in §2.5, `slot="afternoon"` default in §4.3).
- Full review: [`experiments/review/RECONNAISSANCE_REVIEW.md`](review/RECONNAISSANCE_REVIEW.md).

---

## 3. Fault-Proxy Review Summary

- Verified upstream target restrictions (loopback-only bind, default sandbox `https://d2fx6o52qv8n2b.cloudfront.net`, loopback-only `--allow-local-mock-upstream`, rejection of `CONNECT`/absolute-URI/authority/non-loopback `Host`/`X-Forwarded-Host`/`Forwarded`/`CL+TE`, non-following of `302`, TLS verification rejection `502`) and pre-redaction SHA-256 + zero-raw-disk-artifact controls.
- Identified and remediated **7 defects** on `b1fc89e` (**2 CRITICAL, 1 HIGH, 3 MEDIUM, 1 LOW**, plus the `"x-amz-security-token"` gap caught by the regression test): proof persistence failures returning `500` instead of silent EOF drops, truncated upstream headers rejected as `502`, non-ASCII `Host` port `400`, `.tmp` proof temp suffix, strict HTTP/1.x + header-syntax + `Content-Length`/chunk-size parsing, expanded sensitive headers/protocol-relative path/shortlink/grouped-phone redaction, and `HEAD` `Content-Length` / `Trailer` / `upstream_reason` / duplicate `Idempotency-Key` handling.
- Full review: [`experiments/review/FAULT_PROXY_REVIEW.md`](review/FAULT_PROXY_REVIEW.md).

---

## 4. Harness Review Summary

- Verified clean `ist_dates.py` (`ZoneInfo` + `+05:30` fallback, `today..today+3` IST, Sunday exclusion), zero automatic `POST` retries in `tms_client.py`, strictly read-only `inspect_shipments.py`, and Windows PowerShell 5.1 wrappers + AST linter.
- Identified and remediated **14 defects** on `b1fc89e` (**5 HIGH, 7 MEDIUM, 2 LOW**): baseline `awb`/`opted_out`/`next_attempt`/prior-mutation timeline checks, corrupt/non-finite/clock-skew rate-limiter recovery, incremental per-shipment `synthetic_shipments.json` saves & duplicate guards, `OTHER` marked `external_idempotency_safe = False`, sequential pre-barrier ticket acquisition & cleanup in Exp C, `FUTURE_DELIVERY_REQUESTED` default reason code, bounded `429` malformed `Retry-After` fallback backoff on `GET`, Exp A `502`/`504` -> `INCONCLUSIVE`, `_find_correlated_proof` datetime/`POST`/body-hash/skew rules, reconciliation `GET` `TmsClientError` handling across Exp A/B/C, Exp B `status`/`date`/equivalence hardening, Exp C `2xx` + `next_attempt` `PASS` gating, `extra_awbs=[awb]` header redaction, and shared `note` in Exp B.
- Full review: [`experiments/review/HARNESS_REVIEW.md`](review/HARNESS_REVIEW.md).

---

## 5. Remediation Summary

- All **26 Phase 1.2, Phase 2, and Phase 3 items** (including the `"x-amz-security-token"` header gap caught by regression testing) are resolved and paired with permanent regression tests in `test_proxy.py`, `test_rate_limiter.py`, and `test_runners.py`.
- Full defect-to-fix-to-test traceability: [`experiments/review/REMEDIATION_LOG.md`](review/REMEDIATION_LOG.md).

---

## 6. Final Offline Verification Results

- **Static Linter (`lint_harness.py`):** **24 Python files + 8 PowerShell 5.1 files, 0 errors** on both Python 3.11.9 and Python 3.12.7.
- **Test Suites (`unittest` + `pytest.exe` 9.2.0):** **43 tests** (`18` `fault-proxy` + `25` `scripts`), **64 subtests**, **0 failures, 0 errors, 0 skipped** across Python 3.11.9 and Python 3.12.7 (`verify-harness.ps1` exit `0`).
- **Runtime Network Isolation Audit:** Monkeypatched `socket.socket.connect` and `socket.getaddrinfo` across all 43 tests confirmed loopback-only traffic (`127.0.0.1` and `::1` only).
- Full baseline & final verification logs: [`experiments/review/OFFLINE_VERIFICATION.md`](review/OFFLINE_VERIFICATION.md), [`experiments/review/FINAL_OFFLINE_VERIFICATION.md`](review/FINAL_OFFLINE_VERIFICATION.md).

---

## 7. Secret Configuration Status (Boolean Only)

- **`TMS_API_KEY configured locally: NO`** (`Test-Path Env:TMS_API_KEY` -> `False`; `Test-Path d:\RelayX\experiments\.env` -> `False`; `Test-Path d:\RelayX\.env` -> `False`).
- *(Do **not** paste secrets into chat; configure `TMS_API_KEY` locally in git-ignored `d:\RelayX\experiments\.env` or shell `$env:TMS_API_KEY` only when executing authorized Stage B commands.)*

---

## 8. Live-Write Isolation Confirmation

- **Confirmed:** **ZERO** live requests to `https://d2fx6o52qv8n2b.cloudfront.net` and **ZERO** synthetic shipments have been created during Stage A or Phases 1–5 (`experiments/local/` and `experiments/evidence/raw/` do not exist).

---

## 9. Planned Stage B PowerShell Commands (Post-Authorization Only)

```powershell
# 1. Provision 3 synthetic NDR shipments (A, B, C) with reason_code=FUTURE_DELIVERY_REQUESTED, language=en
powershell -NoProfile -ExecutionPolicy Bypass -File d:\RelayX\experiments\scripts\prepare-shipments.ps1 -ConfirmLiveWrites

# 2. Terminal 1 — Start localhost fault-injection proxy in drop_after_response mode (used for Experiment A Step 1)
powershell -NoProfile -ExecutionPolicy Bypass -File d:\RelayX\experiments\scripts\start-fault-proxy.ps1 -FaultMode drop_after_response

# 3a. Experiment A — Step 1–4 only (halts before Step 5 retry unless -AuthorizeRetry is separately authorized)
powershell -NoProfile -ExecutionPolicy Bypass -File d:\RelayX\experiments\scripts\run-experiment-a.ps1 -ConfirmLiveWrites

# 3b. Experiment A — With separate explicit Step 5 identical-key retry authorization
powershell -NoProfile -ExecutionPolicy Bypass -File d:\RelayX\experiments\scripts\run-experiment-a.ps1 -ConfirmLiveWrites -AuthorizeRetry

# 4. Experiment B — Idempotency-Key payload conflict (morning vs. evening with identical key & note)
powershell -NoProfile -ExecutionPolicy Bypass -File d:\RelayX\experiments\scripts\run-experiment-b.ps1 -ConfirmLiveWrites

# 5. Experiment C — Concurrent duplicate dispatch (barrier-synchronized dual clients, slot=afternoon)
powershell -NoProfile -ExecutionPolicy Bypass -File d:\RelayX\experiments\scripts\run-experiment-c.ps1 -ConfirmLiveWrites

# 6. Strictly read-only inspection/cleanup check (GET /v1/shipments/{awb} & GET /v1/ndr?awb={awb} only)
powershell -NoProfile -ExecutionPolicy Bypass -File d:\RelayX\experiments\scripts\inspect-shipments.ps1
```

---

## 10. Risks & Remaining Limitations

1. **Offline mocks do not prove live TMS semantics:** Mock server behavior in Stage A validates harness/proxy logic only; `POST /v1/sandbox/ndr` exact response schema, `GET /v1/ndr?awb={awb}` list-vs-object shape, lost-response recovery, payload-conflict classification, and concurrent duplicate execution remain unproven (Tier 4) until Stage B live execution.
2. **Shared sandbox rate ceiling (`30` req/min):** Live runs must respect the `24` req/min shared rate limiter and `Retry-After` pauses; concurrent external usage of the same `TMS_API_KEY` could still trigger `429` responses.
3. **Non-mutating cleanup leaves 3 synthetic shipments in sandbox:** `inspect-shipments.ps1` is strictly read-only and never cancels, RTOs, or opts out shipments, so the 3 synthetic shipments (`A`, `B`, `C`) remain in their post-experiment state in the sandbox.
4. **Harness-side `experiments/scripts/lib/redaction.py` header set:** The proxy redactor (`fault_proxy/redaction.py`) scrubs 12 sensitive headers including `X-Amz-Security-Token`, whereas `scripts/lib/redaction.py` scrubs the core 5 (`authorization`, `proxy-authorization`, `x-api-key`, `cookie`, `set-cookie`); neither forwards credentials to committed JSON when `Authorization` / `TMS_API_KEY` is used.

---

## 11. Explicit Separate Authorization Requirements

Stage B execution requires local `TMS_API_KEY` setup **plus** explicit human approval for **each** authorization tier below (never inferred across tiers):

1. **Authorization 1 — Synthetic Shipment Provisioning:**
   - Explicit approval to execute `prepare-shipments.ps1 -ConfirmLiveWrites`, creating **3 synthetic NDR shipments** (`A`, `B`, `C`) via `POST /v1/sandbox/ndr` with `reason_code="FUTURE_DELIVERY_REQUESTED"` and `language="en"`.
2. **Authorization 2 — Live Experiments (Separate Per-Experiment & Retry Permissions):**
   - **Experiment A (Initial Write + Reconciliation):** Permission to run `run-experiment-a.ps1 -ConfirmLiveWrites` (Step 1 `POST /v1/shipments/{awb}/reattempt` through local `drop_after_response` proxy + Step 3 direct `GET` reconciliation).
   - **Experiment A Step 5 (Identical-Key Retry — Separate Explicit Authorization):** Explicit permission to pass `-AuthorizeRetry`, which **must never be inferred** from Authorization 1 or Experiment A initial-write approval.
   - **Experiment B (Payload Conflict):** Permission to run `run-experiment-b.ps1 -ConfirmLiveWrites` (Request 1 `morning` + Request-1 commit guard + Request 2 `evening` with identical `Idempotency-Key` and `note`).
   - **Experiment C (Concurrent Duplicate Dispatch):** Permission to run `run-experiment-c.ps1 -ConfirmLiveWrites` (barrier-synchronized dual `POST` writes with identical `Idempotency-Key` and `slot="afternoon"`).
