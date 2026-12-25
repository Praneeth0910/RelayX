"""Experiment A: sandbox TMS Idempotency-Key behaviour.

Creates a disposable sandbox tenant and a synthetic NDR. Never uses production
credentials or real customer data. Run with: python experiment_a.py
"""
import json
import time
import uuid
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

BASE = "https://d2fx6o52qv8n2b.cloudfront.net"
KEY = None

SENSITIVE_KEYS = {
    "apikey", "tmsapikey", "token", "authorization", "secret", "key",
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


def call(method, path, body=None, idem=None):
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if KEY:
        headers["Authorization"] = f"Bearer {KEY}"
    if idem:
        headers["Idempotency-Key"] = idem
    data = None if body is None else json.dumps(
        body, separators=(",", ":"), sort_keys=True
    ).encode()

    # Only GET or an operation carrying the same Idempotency-Key may be retried.
    # Tenant/NDR setup POSTs are single-shot to avoid duplicate setup resources
    # after an ambiguous network failure.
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
            if error.code != 429 and error.code < 500:
                # Do not print response bodies: avoid leaking any unexpected
                # credential or customer fields from a provider error.
                return error.code, {"error": f"HTTP {error.code}; body omitted"}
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


def find(obj, names):
    wanted = {_normalized(name) for name in names}
    if isinstance(obj, dict):
        for key, value in obj.items():
            if _normalized(key) in wanted and isinstance(value, str):
                return value
        for value in obj.values():
            found = find(value, names)
            if found:
                return found
    elif isinstance(obj, list):
        for value in obj:
            found = find(value, names)
            if found:
                return found
    return None


def show(label, value):
    print(f"\n== {label}\n{json.dumps(_redact(value), indent=2, ensure_ascii=False)}")


status, tenant = call(
    "POST",
    "/v1/sandbox/tenants",
    {"name": "exp-a-" + uuid.uuid4().hex[:6]},
)
KEY = find(tenant, {"api_key", "key", "token", "tms_api_key"})
if not KEY:
    fields = sorted(tenant.keys()) if isinstance(tenant, dict) else []
    raise SystemExit(f"no API key field found; HTTP {status}; response fields: {fields}")

status, ndr = call(
    "POST",
    "/v1/sandbox/ndr",
    {
        "reason_code": "CUSTOMER_NOT_REACHABLE",
        "language": "en",
        "customer_name": "Test User",
    },
)
awb = find(ndr, {"awb"})
if not awb:
    raise SystemExit(f"no AWB in synthetic NDR response; HTTP {status}")

day = datetime.now(timezone(timedelta(hours=5, minutes=30))).date() + timedelta(days=1)
if day.weekday() == 6:
    day += timedelta(days=1)

body = {
    "date": day.isoformat(),
    "slot": "morning",
    "note": "ref-" + uuid.uuid4().hex[:12],
}
path = f"/v1/shipments/{awb}/reattempt"
shipment_path = f"/v1/shipments/{awb}"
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
