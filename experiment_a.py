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
AUTH = None

SENSITIVE_KEYS = {
    "apikey", "tmsapikey", "tenantapikey", "token", "authorization", "secret", "key",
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


def _locate(obj, wanted, prefix=()):
    if isinstance(obj, dict):
        for key, value in obj.items():
            if _normalized(key) in wanted and isinstance(value, str):
                return ".".join((*prefix, str(key))), value
        for key, value in obj.items():
            found = _locate(value, wanted, (*prefix, str(key)))
            if found:
                return found
    elif isinstance(obj, list):
        for index, value in enumerate(obj):
            found = _locate(value, wanted, (*prefix, str(index)))
            if found:
                return found
    return None


def _locate_api_key(obj):
    # Prefer explicitly named credentials over a generic field named "key".
    for name in ("apikey", "tmsapikey", "tenantapikey", "token", "key"):
        found = _locate(obj, {name})
        if found:
            return found
    return None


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


def show(label, value):
    print(f"\n== {label}\n{json.dumps(_redact(value), indent=2, ensure_ascii=False)}")


status, tenant = call(
    "POST",
    "/v1/sandbox/tenants",
    {"name": "exp-a-" + uuid.uuid4().hex[:6]},
)
credential = _locate_api_key(tenant)
if not credential:
    fields = sorted(tenant.keys()) if isinstance(tenant, dict) else []
    raise SystemExit(
        f"no recognizable API-key field; HTTP {status}; response fields: {fields}"
    )

credential_path, KEY = credential
KEY = KEY.strip()
if not KEY:
    raise SystemExit("the tenant API-key field was empty")

print(
    "Tenant created; credential field:",
    credential_path,
    "| length:",
    len(KEY),
    "| already includes auth scheme:",
    KEY.lower().startswith(("bearer ", "token ")),
)

# Probe only read-only NDR access before attempting to create the synthetic NDR.
# The local RelayX spec says Bearer; public Delhivery material has shown Token,
# so test the documented candidates rather than guessing before a write.
probe_path = "/v1/ndr?status=open&page=1&per_page=1"
candidates = [
    ("Authorization", f"Bearer {KEY}", "Bearer"),
    ("Authorization", f"Token {KEY}", "Token"),
    ("Authorization", KEY, "raw Authorization"),
    ("X-API-Key", KEY, "X-API-Key"),
]
for header_name, header_value, label in candidates:
    probe_status, _ = call(
        "GET", probe_path, auth=(header_name, header_value)
    )
    print(f"Read-only auth probe {label}: HTTP {probe_status}")
    if probe_status == 200:
        AUTH = (header_name, header_value)
        print(f"Selected read-only auth form: {label}")
        break

if AUTH is None:
    raise SystemExit(
        "no tested authentication form succeeded on the read-only NDR endpoint; "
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
awb = _locate(ndr, {"awb"})
if not awb:
    raise SystemExit(
        f"no AWB in synthetic NDR response; HTTP {status}; "
        "response body omitted for safety"
    )
_, awb_value = awb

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
show(
    "write 2: same key, same body",
    call("POST", path, body, idempotency_key),
)
show("after write 2: inspect timeline for ONE reattempt", call("GET", shipment_path))
show(
    "write 3: same key, different slot",
    call("POST", path, {**body, "slot": "evening"}, idempotency_key),
)
show("after write 3", call("GET", shipment_path))
print(f"\nOpaque note reference: {body['note']}")
