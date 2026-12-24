"""Redaction, masking, hashing, and timestamp helpers for RelayX TMS evidence."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import re
from typing import Any, Iterable, Mapping

from .ist_dates import get_ist_timezone

SAFE_SHIPMENT_FIELDS: frozenset[str] = frozenset(
    {
        "status",
        "next_attempt",
        "opted_out",
        "payment_mode",
        "reason_code",
        "attempt_no",
        "timeline",
    }
)
SAFE_TIMELINE_FIELDS: frozenset[str] = frozenset({"at", "event", "detail"})
SAFE_ERROR_FIELDS: frozenset[str] = frozenset({"error", "code", "message", "detail"})

SENSITIVE_HEADER_NAMES: frozenset[str] = frozenset(
    {
        "authorization",
        "proxy-authorization",
        "x-api-key",
        "cookie",
        "set-cookie",
    }
)

_URL_RE = re.compile(r"(?:https?://|www\.)[^\s\"'<>]+", re.IGNORECASE)
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_BEARER_RE = re.compile(r"\bBearer\s+[A-Za-z0-9._\-+/=]+", re.IGNORECASE)
_KEY_TOKEN_RE = re.compile(
    r"\b(?:rlx|sk|pk|tok|key)_[A-Za-z0-9_\-]{6,}\b", re.IGNORECASE
)
_KV_SECRET_RE = re.compile(
    r"(?i)\b(?:api[_-]?key|token|secret|password)\s*[:=]\s*['\"]?[A-Za-z0-9._\-+/=]{6,}['\"]?"
)
_PHONE_RE = re.compile(
    r"(?<!\w)(?:\+?91[\s\-]?|0)?[6-9]\d{9}(?!\w)|(?<!\w)\+\d{1,3}[\s\-]?\d{6,12}(?!\w)"
)
_AWB_PREFIXED_RE = re.compile(
    r"(?i)\b(?:AWB|TRACKING)[\s:#=\-]*[A-Za-z0-9\-]{6,}\b"
)
_AWB_LIKE_RE = re.compile(
    r"\b(?:DLV|SYN|AWB)[A-Za-z0-9]{4,}\b|\b\d{10,16}\b", re.IGNORECASE
)


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format ending with Z."""
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def ist_now_iso() -> str:
    """Return current Asia/Kolkata timestamp in ISO-8601 format."""
    return datetime.now(get_ist_timezone()).isoformat()


def mask_awb(awb: str | None) -> str:
    """Mask AWB showing only the last 4 characters."""
    if not awb:
        return ""
    clean = str(awb).strip()
    if len(clean) <= 4:
        return "*" * len(clean)
    return "****" + clean[-4:]


def sha256_hex(value: str | bytes) -> str:
    """Return lowercase SHA-256 hex digest of UTF-8 string or raw bytes."""
    data = value.encode("utf-8") if isinstance(value, str) else value
    return hashlib.sha256(data).hexdigest()


def scrub_text(text: str, extra_awbs: Iterable[str] = ()) -> str:
    """Scrub URLs, emails, phone numbers, secrets, and full AWBs from free text."""
    result = str(text)
    for raw_awb in extra_awbs:
        if raw_awb and len(str(raw_awb).strip()) >= 4:
            token = str(raw_awb).strip()
            result = result.replace(token, mask_awb(token))

    result = _URL_RE.sub("[REDACTED_URL]", result)
    result = _EMAIL_RE.sub("[REDACTED_EMAIL]", result)
    result = _BEARER_RE.sub("Bearer [REDACTED_SECRET]", result)
    result = _KEY_TOKEN_RE.sub("[REDACTED_SECRET]", result)
    result = _KV_SECRET_RE.sub("[REDACTED_SECRET]", result)
    result = _PHONE_RE.sub("[REDACTED_PHONE]", result)
    result = _AWB_PREFIXED_RE.sub("[REDACTED_AWB]", result)
    result = _AWB_LIKE_RE.sub("[REDACTED_AWB]", result)
    return result


def redact_error_message(message: str, extra_awbs: Iterable[str] = ()) -> str:
    """Scrub PII, secrets, URLs, and AWBs from an error message."""
    return scrub_text(message, extra_awbs=extra_awbs)


def redact_headers(
    headers: Mapping[str, str],
    extra_awbs: Iterable[str] = (),
) -> dict[str, str]:
    """Redact credential headers, hash Idempotency-Key, and scrub non-sensitive values."""
    redacted: dict[str, str] = {}
    for key, value in headers.items():
        lower_key = key.lower()
        if lower_key in SENSITIVE_HEADER_NAMES:
            if lower_key == "authorization" and str(value).lower().startswith("bearer "):
                redacted[key] = "Bearer ***REDACTED***"
            else:
                redacted[key] = "***REDACTED***"
        elif lower_key == "idempotency-key":
            redacted[key] = f"sha256:{sha256_hex(str(value))}"
        else:
            redacted[key] = scrub_text(str(value), extra_awbs=extra_awbs)
    return redacted


def _redact_next_attempt(value: Any, known_awbs: tuple[str, ...]) -> Any:
    if value is None:
        return None
    if not isinstance(value, dict):
        return None
    out: dict[str, Any] = {}
    if "date" in value and value["date"] is not None:
        out["date"] = scrub_text(str(value["date"]), extra_awbs=known_awbs)
    if "slot" in value and value["slot"] is not None:
        out["slot"] = scrub_text(str(value["slot"]), extra_awbs=known_awbs)
    return out


def _redact_timeline(entries: Any, known_awbs: tuple[str, ...]) -> list[dict[str, Any]]:
    if not isinstance(entries, list):
        return []
    redacted_entries: list[dict[str, Any]] = []
    for item in entries:
        if not isinstance(item, dict):
            continue
        clean_item: dict[str, Any] = {}
        if "at" in item and item["at"] is not None:
            clean_item["at"] = str(item["at"])
        if "event" in item and item["event"] is not None:
            clean_item["event"] = scrub_text(str(item["event"]), extra_awbs=known_awbs)
        if "detail" in item and item["detail"] is not None:
            clean_item["detail"] = scrub_text(str(item["detail"]), extra_awbs=known_awbs)
        redacted_entries.append(clean_item)
    return redacted_entries


def redact_shipment_snapshot(
    payload: Any,
    known_awbs: Iterable[str] = (),
) -> dict[str, Any]:
    """Keep only allowlisted safe shipment fields and scrub timeline details."""
    if not isinstance(payload, dict):
        return {}

    awb_tuple = tuple(str(a) for a in known_awbs if a)
    if isinstance(payload.get("awb"), str) and payload["awb"]:
        awb_tuple = awb_tuple + (payload["awb"],)

    redacted: dict[str, Any] = {}
    if "status" in payload:
        status_val = payload["status"]
        redacted["status"] = (
            scrub_text(str(status_val), extra_awbs=awb_tuple)
            if status_val is not None
            else None
        )
    if "next_attempt" in payload:
        redacted["next_attempt"] = _redact_next_attempt(payload["next_attempt"], awb_tuple)
    if "opted_out" in payload and isinstance(payload["opted_out"], bool):
        redacted["opted_out"] = payload["opted_out"]
    if "payment_mode" in payload:
        pm = payload["payment_mode"]
        redacted["payment_mode"] = (
            scrub_text(str(pm), extra_awbs=awb_tuple) if pm is not None else None
        )
    if "reason_code" in payload:
        rc = payload["reason_code"]
        redacted["reason_code"] = (
            scrub_text(str(rc), extra_awbs=awb_tuple) if rc is not None else None
        )
    if "attempt_no" in payload and isinstance(payload["attempt_no"], int):
        redacted["attempt_no"] = payload["attempt_no"]
    if "timeline" in payload:
        redacted["timeline"] = _redact_timeline(payload["timeline"], awb_tuple)

    return redacted


def redact_response_body(
    body_bytes: bytes,
    known_awbs: Iterable[str] = (),
) -> dict[str, Any]:
    """Produce a safe structural summary of an HTTP response body without raw PII."""
    awb_tuple = tuple(str(a) for a in known_awbs if a)
    summary: dict[str, Any] = {
        "byte_length": len(body_bytes),
        "sha256": sha256_hex(body_bytes),
    }
    if not body_bytes:
        return summary
    try:
        parsed = json.loads(body_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        summary["non_json_or_encoded"] = True
        return summary

    if isinstance(parsed, dict):
        snapshot = redact_shipment_snapshot(parsed, known_awbs=awb_tuple)
        if snapshot:
            summary["shipment_fields"] = snapshot
        error_fields: dict[str, str] = {}
        for err_key in SAFE_ERROR_FIELDS:
            if err_key in parsed and parsed[err_key] is not None:
                error_fields[err_key] = scrub_text(
                    str(parsed[err_key]), extra_awbs=awb_tuple
                )
        if error_fields:
            summary["error_fields"] = error_fields
    elif isinstance(parsed, list):
        summary["json_type"] = "list"
        summary["item_count"] = len(parsed)
    else:
        summary["json_type"] = type(parsed).__name__
    return summary
