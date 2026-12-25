"""Experiment A: sandbox TMS Idempotency-Key behaviour.

Creates a disposable sandbox tenant and a synthetic NDR. Never uses production
credentials or real customer data. Run with: python experiment_a.py
"""
import json
import re
import time
import uuid
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

BASE = "https://d2fx6o52qv8n2b.cloudfront.net"
KEY = None
AUTH = None

SENSITIVE_KEYS = {
    "apikey", "tmsapikey", "tenantapikey", "accesstoken", "token",
    "authorization", "secret", "key",
}


def _normalized(value):
    return "".join(ch for ch in str(value).lower() if ch.isalnum())


def _redact(value):
    if isinstance(value, dict):
        return {
            k: "[REDACTED]" if _normalized(k) in SENSITIVE_KEYS else _redact(v)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_redact(v) for v in value]
    return value


def _safe_error_summary(raw):
    try:
        payload = json.loads(raw)
    except (TypeError, ValueError):
        return "non-JSON error body omitted"

    summaries = {}
    if isinstance(payload, dict):
        for key, value in payload.items():
            if _normalized(key) in {"error", "detail", "message", "code"}:
                if isinstance(value, (str, int, float, bool)):
                    message = str(value)
                    if KEY:
                        message = message.replace(KEY, "[REDACTED]")
                    message = re.sub(
                        r"(?i)(bearer|token)\\s+[^\\s,\\\"]+",
                        r"\\1 [REDACTED]",
                        message,
                    )
                    summaries[key] = message[:200]
    return summaries or "structured error body omitted"


def _locate_all(obj, wanted, prefix=()):
    found = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            if _normalized(key) in wanted and isinstance(value, str):
                found.append((".".join((*prefix, str(key))), value))
        for key, value in obj.items():
            found.extend(_locate_all(value, wanted, (*prefix, str(key))))
    elif isinstance(obj, list):
        for index, value in enumerate(obj):
            found.extend(_locate_all(value, wanted, (*prefix, str(index))))
    return found


def call(method, path, body=None, idem=None, auth=None):
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    selected_auth = auth if auth is not None else AUTH
    if selected_auth:
        header_name, header_value = selected_auth
        headers[header_name] = header_value
    if idem:
        headers["Idempotency-Key"] = idem

    data = None if body is None else json.dumps(
        body, separators=(",", ":"), sort_keys=True
    ).encode()

    # Only GET or a write carrying the same Idempotency-Key may be retried.
    # Tenant/NDR setup POSTs are single-shot to avoid duplicate setup resources.
    retry_safe = method == "GET" or bool(idem)
    max_attempts = 5 if retry_safe else 1

    for attempt in range(1, max_attempts + 1):
        request = urllib.request.Request(
            BASE + path, data=data, headers=headers, method=method
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                raw = response.read()
                parsed = json.loads(raw) if raw else {}
                return response.status, _redact(parsed)
        except urllib.error.HTTPError as error:
            raw_error = error.read()
            if error.code != 429 and error.code < 500:
                return error.code, {
                    "error": f"HTTP {error.code}",
                    "provider_detail": _safe_error_summary(raw_error),
                }
            if not retry_safe or attempt == max_attempts:
                raise SystemExit(
                    f"stopped after ambiguous HTTP {error.code} on {method} {path}"
                ) from None
            try:
                wait = max(1, min(10, int(error.headers.get("Retry-After", "3"))))
            except ValueError:
                wait = 3
            print(f"  {method} {path}: HTTP {error.code}; retry {attempt} in {wait}s")
        except OSError as error:
            if not retry_safe or attempt == max_attempts:
                raise SystemExit(
                    f"stopped after ambiguous {type(error).__name__} on {method} {path}"
                ) from None
            wait = 3
            print(f"  {method} {path}: {type(error).__name__}; retry {attempt}")
        time.sleep(wait)
    raise SystemExit(f"gave up on {method} {path}")


def show(label, value):
    print(f"\n== {label}\n{json.dumps(_redact(value), indent=2, ensure_ascii=False)}")


status, tenant = call(
    "POST",
    "/v1/sandbox/tenants",
    {"name": "exp-a-" + uuid.uuid4().hex[:6]},
)
credential_names = {
    "apikey", "tmsapikey", "tenantapikey", "accesstoken", "token", "key"
}
credentials = _locate_all(tenant, credential_names)
print(
    "Tenant creation HTTP:",
    status,
    "| top-level response fields:",
    sorted(tenant.keys()) if isinstance(tenant, dict) else type(tenant).__name__,
)
if not credentials:
    raise SystemExit("tenant response contained no recognizable credential field")

# Print names and lengths only; never print credential material.
unique_credentials = []
seen_values = set()
for field_path, value in credentials:
    value = value.strip()
    if value and value not in seen_values:
        unique_credentials.append((field_path, value))
        seen_values.add(value)
    print(f"Credential candidate: {field_path} | length: {len(value)}")

probe_path = "/v1/ndr?status=open&page=1&per_page=1"
for field_path, candidate in unique_credentials:
    KEY = candidate
    auth = ("Authorization", f"Bearer {candidate}")
    probe_status, probe_result = call("GET", probe_path, auth=auth)
    print(
        f"Read-only Bearer probe using {field_path}: HTTP {probe_status} | "
        f"detail: {probe_result.get('provider_detail') if isinstance(probe_result, dict) else 'none'}"
    )
    if probe_status == 200:
        KEY = candidate
        AUTH = auth
        print(f"Selected documented Bearer credential field: {field_path}")
        break

if AUTH is None:
    raise SystemExit(
        "no returned credential succeeded with documented Bearer auth on read-only NDR; "
        "stopped before synthetic NDR or shipment writes"
    )

status, ndr = call(
    "POST",
    "/v1/sandbox/ndr",
    {
        "reason_code": "CUSTOMER_NOT_REACHABLE",
        "language": "en",
        "customer_name": "Test User",
    },
)
awb_match = _locate_all(ndr, {"awb"})
if not awb_match:
    raise SystemExit(
        f"no AWB in synthetic NDR response; HTTP {status}; "
        f"provider detail: {ndr.get('provider_detail') if isinstance(ndr, dict) else 'omitted'}"
    )
awb_value = awb_match[0][1]

day = datetime.now(timezone(timedelta(hours=5, minutes=30))).date() + timedelta(days=1)
if day.weekday() == 6:
    day += timedelta(days=1)
body = {
    "date": day.isoformat(),
    "slot": "morning",
    "note": "ref-" + uuid.uuid4().hex[:12],
}
path = f"/v1/shipments/{awb_value}/reattempt"
shipment_path = f"/v1/shipments/{awb_value}"
idempotency_key = str(uuid.uuid4())

show("shipment before", call("GET", shipment_path))
show("write 1", call("POST", path, body, idempotency_key))
show("after write 1", call("GET", shipment_path))
show("write 2: same key, same body", call("POST", path, body, idempotency_key))
show("after write 2: inspect timeline for ONE reattempt", call("GET", shipment_path))
show(
    "write 3: same key, different slot",
    call("POST", path, {**body, "slot": "evening"}, idempotency_key),
)
show("after write 3", call("GET", shipment_path))
print(f"\nOpaque note reference: {body['note']}")
