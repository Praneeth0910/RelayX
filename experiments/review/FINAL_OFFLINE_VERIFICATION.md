# Phase 5 Final Offline Verification Report (Post-Remediation)

**Verification State:** Post-Phase-4 remediation on branch `experiment/tms-sandbox-validation` (on top of Stage A commit `b1fc89ee9066ad6478f2f9b77f00b0047a621df1`).  
**Live Network / Credential Status:** `TMS_API_KEY` unset (`False`); `TMS_BASE_URL` unset (`False`); `d:\RelayX\experiments\.env` absent (`False`); **zero** live requests made to `https://d2fx6o52qv8n2b.cloudfront.net`.

---

## 1. Summary Matrix of Executed Offline Checks

| # | Check & Runtime | Exact Command | Observed Result | Exit |
|---|---|---|---|---|
| 1 | Environment secret booleans | `Test-Path Env:TMS_API_KEY`, `Test-Path Env:TMS_BASE_URL`, `Test-Path d:\RelayX\experiments\.env` | `Env:TMS_API_KEY=False`, `Env:TMS_BASE_URL=False`, `experiments\.env=False` | `0` |
| 2 | Full PowerShell 5.1 verification wrapper (`Python 3.11.9`) | `powershell -NoProfile -ExecutionPolicy Bypass -File d:\RelayX\experiments\scripts\verify-harness.ps1` | Lint `24` `.py` + `8` `.ps1` (`errors=0`); `unittest` `18` + `25`; `pytest` `43 passed, 64 subtests passed in 23.19s` | `0` |
| 3 | Static AST & PS 5.1 linter (`Python 3.11.9`) | `py -3.11 d:\RelayX\experiments\scripts\lint_harness.py --experiments-root d:\RelayX\experiments` | `checked 24 Python file(s) and 8 PowerShell file(s); errors=0.` | `0` |
| 4 | Static AST & PS 5.1 linter (`Python 3.12.7`) | `python d:\RelayX\experiments\scripts\lint_harness.py --experiments-root d:\RelayX\experiments` | `checked 24 Python file(s) and 8 PowerShell file(s); errors=0.` | `0` |
| 5 | `unittest` fault-proxy (`Python 3.12.7`, `D:\python.exe`) | `python -m unittest discover -s d:\RelayX\experiments\fault-proxy\tests -p "test_*.py" -v` | `Ran 18 tests in 10.771s` — `OK` (`0` failures, `0` errors, `0` skipped) | `0` |
| 6 | `unittest` scripts (`Python 3.12.7`, `D:\python.exe`, no `tzdata`) | `python -m unittest discover -s d:\RelayX\experiments\scripts\tests -p "test_*.py" -v` | `Ran 25 tests in 12.054s` — `OK` (`0` failures, `0` errors, `0` skipped) | `0` |
| 7 | `pytest.exe` (`9.2.0` on `Python 3.11.9`) | `C:\Users\prane\AppData\Local\Programs\Python\Python311\Scripts\pytest.exe d:\RelayX\experiments\fault-proxy\tests d:\RelayX\experiments\scripts\tests -v` | `43 passed, 64 subtests passed in 23.76s` (`0` failures/errors/skipped) | `0` |
| 8 | Runtime `socket.connect` & `getaddrinfo` loopback-only isolation audit (`Python 3.11.9`) | Monkeypatched `socket.socket.connect` + `socket.getaddrinfo` rejecting any host outside `{"127.0.0.1", "::1", "localhost"}` across all 43 tests | `Ran 43 tests in 23.410s -> OK`; `testsRun=43 failures=0 errors=0 skipped=0`; `hosts=[('connect', '127.0.0.1'), ('connect', '::1'), ('getaddrinfo', '127.0.0.1'), ('getaddrinfo', '::1')]` | `0` |

*Note: Gate 1 (`GATE_RESULT.md`) also independently recorded `py -3.11 -m unittest discover` for `fault-proxy` (`Ran 18 tests in 10.880s -> OK`) and `scripts` (`Ran 25 tests in 12.372s -> OK`), matching the `verify-harness.ps1` `unittest` runs.*

---

## 2. Test Breakdown by Suite

- **Fault-Proxy Suite (`experiments/fault-proxy/tests/test_proxy.py`):** **18 test methods**
  - `TestProxyConfig`: `4` tests (valid sandbox & local mock configs, bounded timeouts, non-loopback listen rejection, non-sandbox/non-HTTPS upstream rejection).
  - `TestProxyBehavior`: `13` tests (drop-after-response atomic proof styles, chunked upstream response, IPv6 loopback listener, AWB/header redaction, non-ASCII port `400`, pre-response `504`/`502` zero-proof, proof persistence failure `500` & post-proof log warning, `.tmp` proof temp suffix, strict HTTP/1.x / header syntax / duplicate `Idempotency-Key`, extended headers including `X-Amz-Security-Token` + `//` paths + shortlinks + grouped phones + `upstream_reason` + `Trailer` + `HEAD` `Content-Length`, smuggling rejection, hop-by-hop stripping, truncated upstream headers `502` + empty `200`/`204`).
  - `TestProxyCliEntrypoints`: `1` test (`python experiments/fault-proxy --help` and `python -m fault_proxy --help`).
- **Harness Scripts Suite (`experiments/scripts/tests/`):** **25 test methods**
  - `test_ist_dates.py`: `3` tests (Sunday exclusion & validation, UTC vs. IST midnight boundary, `ZoneInfo` & fixed `+05:30` fallback).
  - `test_rate_limiter.py`: `8` tests (corrupt/empty/non-finite/clock-skew state recovery, multiprocess contention, multithreaded Windows lock, `parse_retry_after` negative/cap, cross-instance `Retry-After` pause, `bool`/non-finite rejections, `> 30` rpm ceiling rejection, sliding window throttling).
  - `test_runners.py`: `14` tests (Exp A 5-step rule with/without `-AuthorizeRetry`, Exp A `502`/`504` `INCONCLUSIVE` + reconciliation `GET` error + `_find_correlated_proof` rules, Exp A Step 4 stop gate, Exp B classifications + Req-1 guard, Exp B no-op Req-1 + `OTHER` `external_idempotency_safe=False` + shared `note` + non-equivalent empty JSON + reconciliation `GET` error, Exp C barrier & abort, Exp C sequential ticket acquisition + `PASS` gates + reconciliation `GET` error, `prep_shipments` incremental save + duplicate guards + `FUTURE_DELIVERY_REQUESTED` default, `prepare` + read-only `inspect`, PII/allowlist redaction, `tms_client` `429` malformed `Retry-After` fallback backoff, `tms_client` retry gating, baseline synthetic/NDR gate, baseline `opted_out`/`next_attempt`/`awb`/prior-mutation rejection).
- **Combined Totals:** `18 + 25 = 43` test methods, `64` subtests, `0` failures, `0` errors, `0` skipped.

---

## 3. Observed Warnings & Expected Diagnostic Output

1. **`PytestDeprecationWarning` (`pytest 9.2.0` on Python 3.11.9):**
   - `pytest_asyncio\plugin.py:306: PytestDeprecationWarning: The configuration option "asyncio_default_fixture_loop_scope" is unset.` (benign global plugin warning; harness tests are synchronous `unittest` cases).
2. **Expected Mock Upstream `ConnectionAbortedError: [WinError 10053]` Tracebacks:**
   - During `test_pre_response_timeout_504_and_refused_502_write_no_proof` (`test_proxy.py`) and `test_exp_a_proxy_502_504_reconcile_get_error_and_proof_correlation_rules` (`test_runners.py`), the mock upstream server intentionally sleeps past `read_timeout_sec` so the proxy closes the upstream socket and returns `504`. When the mock server thread subsequently attempts `self.wfile.write(...)`, `socketserver` logs `ConnectionAbortedError: [WinError 10053]` to stderr while both assertions verify `504` / `INCONCLUSIVE` and zero proof written.
3. **Expected Proof-Persistence & Log-Failure Diagnostic Lines:**
   - `test_proof_persistence_failure_returns_500_and_log_failure_still_completes` intentionally simulates unwritable proof directories, `OSError("simulated disk full")`, and `OSError("simulated log write failure")`, verifying `fault_proxy: error: proof persistence failed ...` -> HTTP `500` and `fault_proxy: warning: failed to append redacted log ...` -> clean completion.

---

## 4. Network Isolation & Pre-Stage-B Cleanliness Confirmation

- Runtime `socket.socket.connect` and `socket.getaddrinfo` instrumentation confirmed **100% loopback-only network activity** (`127.0.0.1` and `::1` only) across all 43 tests.
- `d:\RelayX\experiments\local\`, `d:\RelayX\experiments\evidence\raw\`, `d:\RelayX\experiments\.env`, and `d:\RelayX\.env` do not exist (`False`).
- `TMS_API_KEY` remains unset (`False`); zero live TMS calls have occurred.
