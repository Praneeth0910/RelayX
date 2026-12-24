from __future__ import annotations

from collections.abc import Iterable, Mapping
import hashlib
import json
import re
from typing import Any
from urllib.parse import unquote, unquote_plus, urlsplit

SENSITIVE_HEADER_NAMES: frozenset[str] = frozenset(
    {
        "authorization",
        "proxy-authorization",
        "proxy-authenticate",
        "www-authenticate",
        "x-api-key",
        "x-auth-token",
        "api-key",
        "x-access-token",
        "x-api-token",
        "x-amz-security-token",
        "cookie",
        "set-cookie",
    }
)

ALLOWLISTED_TOP_LEVEL_STRINGS: frozenset[str] = frozenset(
    {"status", "payment_mode", "reason_code"}
)
ALLOWLISTED_ERROR_TEXT_KEYS: frozenset[str] = frozenset({"error", "message", "detail"})

_URL_PATTERN = re.compile(r"(?:https?://|\bwww\.)[^\s\"'<>]+", re.IGNORECASE)
_SHORTLINK_PATTERN = re.compile(
    r"(?i)\b(?:rzp\.io|bit\.ly|tinyurl\.com|pay\.delhivery\.com)/[^\s\"'<>]+"
)
_BEARER_TOKEN_PATTERN = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-+/=]{8,}")
_EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
_AWB_ASSIGN_PATTERN = re.compile(
    r"(?i)\b(awb\s*[:=]\s*)(?!\*{4}|\[REDACTED)[A-Za-z0-9_\-]{1,24}\b"
)
_AWB_PREFIX_PATTERN = re.compile(
    r"(?i)\b(awb[\s#\-]+)(?:[A-Z0-9]{6,20}|(?=[A-Z0-9]*\d)[A-Z0-9]{3,20})\b"
)
_TEXT_PATH_ID_SEGMENT_PATTERN = re.compile(r"(?i)/(shipments|ndr)/([^/?#\s\"'<>,;)]+)")
_ALNUM_TRACKING_PATTERN = re.compile(r"\b[A-Za-z]{2,5}\d{6,16}\b")
_PATH_ID_SEGMENT_PATTERN = re.compile(r"(?i)/(shipments|ndr)/([^/?#]+)")
_FALLBACK_QUERY_AWB_PATTERN = re.compile(r"(?i)([?&])(awb)=([^&#\s]+)")
_ISO_TIMESTAMP_PATTERN = re.compile(
    r"\b\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)?\b"
)
_PHONE_INTL_PATTERN = re.compile(r"(?<!\d)\+\d{1,3}[\s\-]?(?:\(?\d{2,5}\)?[\s\-]?){1,3}\d{3,6}(?!\d)")
_PHONE_GROUPED_10_PATTERN = re.compile(
    r"(?<!\d)(?:\(\d{3}\)\s*|\d{3}[-.\s])\d{3}[-.\s]\d{4}(?!\d)"
)
_PHONE_IN_LOCAL_PATTERN = re.compile(r"(?<!\d)[6-9]\d{4}[\s\-]?\d{5}(?!\d)")
_LONG_DIGIT_PATTERN = re.compile(r"(?<!\d)\d{10,18}(?!\d)")


def sha256_prefixed(value: str | bytes) -> str:
    raw = value.encode("utf-8") if isinstance(value, str) else value
    return f"sha256:{hashlib.sha256(raw).hexdigest()}"


def mask_tracking_id(value: str) -> str:
    cleaned = value.strip()
    if len(cleaned) <= 4:
        return "****"
    return f"****{cleaned[-4:]}"


def scrub_text(text: str) -> str:
    if not text:
        return text

    # Preserve ISO-8601 dates/timestamps while scrubbing tracking IDs and phones.
    iso_tokens: list[str] = []

    def _stash_iso(match: re.Match[str]) -> str:
        idx = len(iso_tokens)
        iso_tokens.append(match.group(0))
        return f"__ISO_TS_{idx}__"

    scrubbed = _ISO_TIMESTAMP_PATTERN.sub(_stash_iso, text)
    scrubbed = _URL_PATTERN.sub("[REDACTED_URL]", scrubbed)
    scrubbed = _SHORTLINK_PATTERN.sub("[REDACTED_URL]", scrubbed)
    scrubbed = _BEARER_TOKEN_PATTERN.sub("Bearer [REDACTED_TOKEN]", scrubbed)
    scrubbed = _EMAIL_PATTERN.sub("[REDACTED_EMAIL]", scrubbed)
    scrubbed = _AWB_ASSIGN_PATTERN.sub(lambda m: f"{m.group(1)}[REDACTED_AWB]", scrubbed)
    scrubbed = _AWB_PREFIX_PATTERN.sub(lambda m: f"{m.group(1)}[REDACTED_AWB]", scrubbed)
    scrubbed = _TEXT_PATH_ID_SEGMENT_PATTERN.sub(
        lambda m: f"/{m.group(1)}/{mask_tracking_id(m.group(2))}",
        scrubbed,
    )
    scrubbed = _ALNUM_TRACKING_PATTERN.sub(lambda m: mask_tracking_id(m.group(0)), scrubbed)
    scrubbed = _PHONE_INTL_PATTERN.sub("[REDACTED_PHONE]", scrubbed)
    scrubbed = _PHONE_GROUPED_10_PATTERN.sub("[REDACTED_PHONE]", scrubbed)
    scrubbed = _PHONE_IN_LOCAL_PATTERN.sub("[REDACTED_PHONE]", scrubbed)
    scrubbed = _LONG_DIGIT_PATTERN.sub("[REDACTED_ID]", scrubbed)

    for idx, token in enumerate(iso_tokens):
        scrubbed = scrubbed.replace(f"__ISO_TS_{idx}__", token)
    return scrubbed


def _is_sensitive_name(name: str) -> bool:
    normalized = re.sub(r"[^a-z0-9]", "", name.lower())
    tokens = re.findall(r"[a-z0-9]+", name.lower())
    return "key" in tokens or any(
        marker in normalized
        for marker in (
            "auth",
            "token",
            "secret",
            "credential",
            "password",
            "passwd",
            "apikey",
            "keyid",
            "signature",
        )
    ) or normalized.endswith("key")


def _redact_query(query: str) -> str:
    redacted_parts: list[str] = []
    for part in re.split(r"([&;])", query):
        if part in {"&", ";"}:
            redacted_parts.append(part)
            continue
        key, separator, value = part.partition("=")
        if not separator:
            redacted_parts.append(part)
            continue

        decoded_key = unquote_plus(key).lower()
        if _is_sensitive_name(decoded_key):
            redacted_parts.append(f"{key}=***REDACTED***")
        elif decoded_key == "awb":
            redacted_parts.append(f"{key}={mask_tracking_id(unquote_plus(value))}")
        else:
            redacted_parts.append(part)
    return "".join(redacted_parts)


def redact_path_and_query(path: str) -> str:
    if not path:
        return path

    try:
        parsed = urlsplit(path)
    except ValueError:
        masked = _PATH_ID_SEGMENT_PATTERN.sub(
            lambda m: f"/{m.group(1)}/{mask_tracking_id(unquote(m.group(2)))}",
            path,
        )
        masked = _FALLBACK_QUERY_AWB_PATTERN.sub(
            lambda m: f"{m.group(1)}{m.group(2)}={mask_tracking_id(unquote(m.group(3)))}",
            masked,
        )
        query_start = masked.find("?")
        if query_start >= 0:
            query_end = masked.find("#", query_start)
            if query_end < 0:
                query_end = len(masked)
            masked = (
                masked[: query_start + 1]
                + _redact_query(masked[query_start + 1 : query_end])
                + masked[query_end:]
            )
        # Fragments are not valid in HTTP request-targets. They can still arrive
        # in rejected requests, so never persist their contents in proxy evidence.
        if "#" in masked:
            masked = masked.split("#", 1)[0] + "#***REDACTED***"
        return scrub_text(masked)

    masked_path = _PATH_ID_SEGMENT_PATTERN.sub(
        lambda m: f"/{m.group(1)}/{mask_tracking_id(unquote(m.group(2)))}",
        parsed.path,
    )
    masked_query = _redact_query(parsed.query)

    if parsed.scheme:
        rebuilt = f"{parsed.scheme}://{parsed.netloc}{masked_path}"
    elif parsed.netloc or path.startswith("//"):
        rebuilt = f"//{parsed.netloc}{masked_path}"
    else:
        rebuilt = masked_path

    if parsed.query:
        rebuilt = f"{rebuilt}?{masked_query}"
    elif "?" in path and not parsed.fragment:
        rebuilt = f"{rebuilt}?"
    if parsed.fragment:
        # Do not preserve untrusted fragment contents in proof files or logs.
        rebuilt = f"{rebuilt}#***REDACTED***"
    return scrub_text(rebuilt)


def _mask_header_value(header_name_lower: str, value: str) -> str:
    if header_name_lower in {"authorization", "proxy-authorization"}:
        parts = value.strip().split(None, 1)
        if parts and parts[0].lower() in {"bearer", "basic"}:
            return f"{parts[0]} ***REDACTED***"
    return "***REDACTED***"


def _iter_header_pairs(
    headers: Mapping[str, str] | Iterable[tuple[str, str]],
) -> Iterable[tuple[str, str]]:
    if isinstance(headers, Mapping):
        return headers.items()
    if hasattr(headers, "items") and callable(headers.items):
        return headers.items()
    return headers


def redact_headers(
    headers: Mapping[str, str] | Iterable[tuple[str, str]],
) -> dict[str, str]:
    redacted: dict[str, str] = {}
    idem_canonical_name: str | None = None
    idem_raw_values: list[str] = []

    for raw_name, raw_value in _iter_header_pairs(headers):
        name = str(raw_name)
        value = str(raw_value)
        name_lower = name.lower()

        if name_lower == "idempotency-key":
            if idem_canonical_name is None:
                idem_canonical_name = name
            idem_raw_values.append(value)
            continue

        if name_lower in SENSITIVE_HEADER_NAMES or _is_sensitive_name(name_lower):
            sanitized = _mask_header_value(name_lower, value)
        else:
            sanitized = scrub_text(value)

        existing_key = next((k for k in redacted if k.lower() == name_lower), None)
        if existing_key is None:
            redacted[name] = sanitized
        elif name_lower in SENSITIVE_HEADER_NAMES or _is_sensitive_name(name_lower):
            redacted[existing_key] = sanitized
        else:
            redacted[existing_key] = f"{redacted[existing_key]}, {sanitized}"

    if idem_canonical_name is not None:
        redacted[idem_canonical_name] = sha256_prefixed(", ".join(idem_raw_values))

    return redacted


def redact_body_summary(body_bytes: bytes) -> dict[str, Any]:
    digest = hashlib.sha256(body_bytes).hexdigest()
    summary: dict[str, Any] = {
        "byte_length": len(body_bytes),
        "sha256": digest,
    }
    if not body_bytes:
        summary["empty"] = True
        return summary

    try:
        decoded = body_bytes.decode("utf-8")
        parsed = json.loads(decoded)
    except (UnicodeDecodeError, json.JSONDecodeError):
        summary["non_json_or_encoded"] = True
        return summary

    if not isinstance(parsed, dict):
        summary["non_json_or_encoded"] = True
        return summary

    for key in ALLOWLISTED_TOP_LEVEL_STRINGS:
        val = parsed.get(key)
        if isinstance(val, str):
            summary[key] = scrub_text(val)

    opted_out = parsed.get("opted_out")
    if isinstance(opted_out, bool):
        summary["opted_out"] = opted_out

    attempt_no = parsed.get("attempt_no")
    if isinstance(attempt_no, int) and not isinstance(attempt_no, bool):
        summary["attempt_no"] = attempt_no

    next_attempt = parsed.get("next_attempt")
    if next_attempt is None and "next_attempt" in parsed:
        summary["next_attempt"] = None
    elif isinstance(next_attempt, dict):
        safe_next_attempt: dict[str, str] = {}
        for sub_key in ("date", "slot"):
            sub_val = next_attempt.get(sub_key)
            if isinstance(sub_val, str):
                safe_next_attempt[sub_key] = scrub_text(sub_val)
        summary["next_attempt"] = safe_next_attempt

    timeline = parsed.get("timeline")
    if isinstance(timeline, list):
        safe_timeline: list[dict[str, str]] = []
        for entry in timeline:
            if not isinstance(entry, dict):
                continue
            safe_entry: dict[str, str] = {}
            for tl_key in ("at", "event"):
                tl_val = entry.get(tl_key)
                if isinstance(tl_val, str):
                    safe_entry[tl_key] = scrub_text(tl_val)
            detail_val = entry.get("detail")
            if isinstance(detail_val, str):
                safe_entry["detail"] = scrub_text(detail_val)
            if safe_entry:
                safe_timeline.append(safe_entry)
        summary["timeline"] = safe_timeline

    for err_key in ALLOWLISTED_ERROR_TEXT_KEYS:
        err_val = parsed.get(err_key)
        if isinstance(err_val, str):
            summary[err_key] = scrub_text(err_val)
        elif isinstance(err_val, dict):
            safe_err: dict[str, str] = {}
            for sub_key in ("code", "message", "detail"):
                sub_val = err_val.get(sub_key)
                if isinstance(sub_val, str):
                    safe_err[sub_key] = scrub_text(sub_val)
            if safe_err:
                summary[err_key] = safe_err

    return summary
