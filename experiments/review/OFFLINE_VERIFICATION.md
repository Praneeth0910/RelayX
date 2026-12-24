# Phase 1.3 Offline Verification Baseline — Stage A Commit `b1fc89e`

**Baseline Scope:** Exact pre-remediation offline verification outputs on Stage A commit **`b1fc89ee9066ad6478f2f9b77f00b0047a621df1`** (prior to Phase 4 code remediation).  
**Live Network Isolation:** Zero live TMS calls were made. `TMS_API_KEY` was unset (`False`), and offline test execution was verified both statically and via a runtime `socket.connect` / `socket.getaddrinfo` hook permitting loopback addresses only.

---

## 1. Environment & Isolation Checks (`b1fc89e`)

| Check | Observed Value |
|---|---|
| `TMS_API_KEY` set in environment | `False` |
| `TMS_BASE_URL` set in environment | `False` |
| `experiments/.env` present | `False` |
| Live outbound non-loopback `socket.connect` / `getaddrinfo` calls during tests | `0` (verified via loopback-only socket/DNS guard) |

---

## 2. Python `3.12.7` (`D:\python.exe`) — No `pytest`, No `tzdata`

| Suite / Command | Result on `b1fc89e` | Notes |
|---|---|---|
| `lint_harness.py` | **0 errors** across **24 Python files + 8 PS1 files** | Verified `py_compile`, Python AST rules, and Windows PowerShell 5.1 parser checks |
| `python -m unittest discover -s experiments/fault-proxy/tests -p "test_*.py" -v` | **12 tests OK** | Loopback mock upstream + stdlib proxy unit tests |
| `python -m unittest discover -s experiments/scripts/tests -p "test_*.py" -v` | **17 tests OK** | `ist_dates` fixed `+05:30` fallback verified without `tzdata` |

---

## 3. Python `3.11.9` (`py -3.11`) — With `tzdata` & `pytest 9.2.0`

| Suite / Command | Result on `b1fc89e` | Notes |
|---|---|---|
| `lint_harness.py` | **0 errors** across **24 Python files + 8 PS1 files** | Clean AST & PowerShell 5.1 syntax pass |
| `py -3.11 -m unittest discover -s experiments/fault-proxy/tests -p "test_*.py" -v` | **12 tests OK** | Passed |
| `py -3.11 -m unittest discover -s experiments/scripts/tests -p "test_*.py" -v` | **17 tests OK** | Passed using `ZoneInfo("Asia/Kolkata")` backed by `tzdata` |
| `py -3.11 -m pytest experiments/fault-proxy/tests experiments/scripts/tests -v` | **29 passed, 34 subtests passed** | Emits `PytestDeprecationWarning` from installed `pytest_asyncio` plugin |
| `powershell -NoProfile -ExecutionPolicy Bypass -File experiments/scripts/verify-harness.ps1` | **Exit 0** | Full PowerShell 5.1 wrapper suite passed on `b1fc89e` |

---

## 4. Baseline Interpretation

On Stage A commit `b1fc89e`, all existing Stage A checks (`lint_harness.py`, `unittest`, `pytest`, and `verify-harness.ps1`) pass cleanly with zero live network access. However, targeted adversarial reviews in **Phase 2 (`FAULT_PROXY_REVIEW.md`)** and **Phase 3 (`HARNESS_REVIEW.md`)** uncovered 7 proxy defects and 14 harness defects not covered by the original Stage A test suite, requiring Phase 4 remediation and regression test expansion.
