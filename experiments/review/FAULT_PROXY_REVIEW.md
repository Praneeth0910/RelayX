# Phase 2 Review — Fault-Injection Proxy (`experiments/fault-proxy/`, Commit `b1fc89e`)

**Target Reviewed:** `experiments/fault-proxy/` at Stage A commit `b1fc89ee9066ad6478f2f9b77f00b0047a621df1`.  
**Scope:** Upstream target restrictions, request-smuggling defenses, HTTP forwarding fidelity, atomic proof persistence, and PII/secret redaction.

---

## 1. Verified Security & Redaction Controls (Passed on `b1fc89e`)

- **Section 4.1 Upstream & Host Restrictions:**
  - Loopback-only server bind enforcement (`127.0.0.1`, `localhost`, `::1`).
  - Default upstream locked to `https://d2fx6o52qv8n2b.cloudfront.net`; `--allow-local-mock-upstream` restricted strictly to loopback addresses.
  - Rejects `CONNECT`, absolute-URI request targets, authority-form targets, non-loopback `Host` headers, `X-Forwarded-Host`, `Forwarded`, and mixed `Content-Length` + `Transfer-Encoding` (`400`/`403` without upstream contact).
  - HTTP `302` redirects from upstream are returned verbatim and never followed by the proxy.
  - Self-signed / untrusted upstream TLS certificates are rejected with `502`.
- **Section 4.2 HTTP Forwarding & Section 4.4 Redaction Controls:**
  - Pre-redaction SHA-256 digests (`idempotency_key_sha256`, `request_body_sha256`, `upstream_body_sha256`) are computed over raw values before redaction.
  - Zero raw/unredacted request/response artifacts are persisted to disk by the proxy.

---

## 2. Confirmed Defects Reproduced on `b1fc89e` (7 Findings)

| # | Severity | File & Lines (`b1fc89e`) | Defect & Empirical Failure Mode | Required Remediation |
|---|---|---|---|---|
| 1 | **CRITICAL** | `fault_proxy/proxy.py:528-545` | **Proof/log storage failure mimics `drop_after_response`:** If `write_proof_atomically` or `append_redacted_log` raises `OSError`/exception, the outer handler catches it and drops the client socket with empty EOF (`b""`), indistinguishable from `drop_after_response` despite having no durable proof on disk. | Fail loudly with an explicit `500` error response (and never execute post-response drop) if durable proof persistence fails prior to client write; log storage errors without masquerading as a fault-injection drop. |
| 2 | **CRITICAL** | `fault_proxy/proxy.py:456-461` | **Truncated upstream headers accepted as `200`:** When an upstream closes EOF mid-header (before `\r\n\r\n`, with no `Content-Length` or `Transfer-Encoding`), `http.client` parses the truncated headers and returns `200`, causing the proxy to write a false receipt proof and trigger `drop_after_response`. | Validate upstream response completeness / detect truncated upstream EOF (or incomplete header/framing termination) and fail with `502` without writing post-response proof or triggering `drop_after_response`. |
| 3 | **HIGH** | `fault_proxy/proxy.py:60-62, 71-73` | **Non-ASCII `.isdigit()` in `Host` port:** `port_str.isdigit()` accepts Unicode superscript/non-ASCII digits (e.g., `'\xb2'` / `'²'`), which then raise an unhandled `ValueError` in `int(port_str)`, dropping the client connection instead of returning HTTP `400`. | Restrict port parsing strictly to ASCII digits (`isascii()` and `isdigit()`, or regex `^[0-9]+$`) and return `400` on invalid ports. |
| 4 | **MEDIUM** | `fault_proxy/proof_store.py:59-60` | **Temp proof filename matches `*.json`:** Crash-leftover temp files named `.tmp_proof_*.json` match `glob("*.json")` scans in the proof directory. | Use a non-`.json` temporary suffix (e.g., `.tmp`) or filter hidden/temp prefixes cleanly so partial temp files never appear in `*.json` proof scans. |
| 5 | **MEDIUM** | `fault_proxy/proxy.py:149, 208, 216-219, 235` | **Permissive HTTP/1.x parsing:** Accepts invalid `HTTP/1.9` versions, header-name whitespace before `:` (RFC 9112 smuggling risk), and underscore-grouped `1_0` `Content-Length` values (Python `int()` quirk). | Strictly allow only `HTTP/1.0` and `HTTP/1.1`, reject whitespace between header field-name and `:` with `400`, and reject non-ASCII-digit `Content-Length` values (`^[0-9]+$`). |
| 6 | **MEDIUM** | `fault_proxy/redaction.py` | **Redaction coverage gaps:** `SENSITIVE_HEADER_NAMES` omits `X-Auth-Token`, `Api-Key`, `X-Amz-Security-Token`, and `X-Access-Token`; protocol-relative paths like `//evil.example/v1/shipments/12345678` bypass path masking; `scrub_text` misses schemeless links and hyphenated phone numbers. | Expand `SENSITIVE_HEADER_NAMES`, normalize/handle leading `//` paths before ID masking, and extend `scrub_text` patterns for schemeless URLs/domains and hyphenated phone numbers. |
| 7 | **LOW** | `fault_proxy/proxy.py`, `fault_proxy/redaction.py` | **Protocol & redaction edge cases:** `HEAD` responses strip `Content-Length`; `Trailer` (singular) is missing from `HOP_BY_HOP_HEADERS`; `upstream_reason` is persisted unscrubbed; duplicate `Idempotency-Key` headers are joined/hashed inconsistently between proxy hashing and header redaction. | Preserve `Content-Length` on `HEAD` responses, add `"trailer"` to `HOP_BY_HOP_HEADERS`, scrub `upstream_reason`, and reject or consistently handle duplicate `Idempotency-Key` headers. |
