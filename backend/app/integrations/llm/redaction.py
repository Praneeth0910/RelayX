"""PII minimization for any future external LLM boundary.

The caller must provide exact sensitive values already known to the server
(customer name, address, phone, AWB and payment-link values). The helper also
masks common email, phone, URL, name/address-introduction and long numeric
identifier patterns. This is not a complete NER/DLP system; an external provider
must remain disabled until an approved upstream detector is integrated.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

_REDACTED = "[REDACTED]"
_PATTERNS = (
    re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE),
    re.compile(r"(?<!\w)(?:\+?91[\s-]?)?[6-9]\d{9}(?!\w)"),
    re.compile(r"(?<!\w)\d{8,16}(?!\w)"),
    re.compile(
        r"\b(?:awb|tracking(?:\s+id)?|shipment\s+id)\s*[:#-]?\s*[A-Z0-9-]{6,24}\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bmy\s+name\s+is\s+[\w'-]+(?:\s+[\w'-]+){0,2}", re.IGNORECASE),
    re.compile(
        r"\b(?:my\s+address\s+is|delivery\s+address\s+is|address\s*:)\s*[^.!?\n]{4,180}",
        re.IGNORECASE,
    ),
    re.compile(r"https?://[^\s<>]+", re.IGNORECASE),
    re.compile(r"\bwww\.[^\s<>]+", re.IGNORECASE),
)


@dataclass(frozen=True, slots=True)
class RedactedText:
    """Marker type created by the redaction helper, not by request parsing."""

    value: str
    replacements: int

    def __post_init__(self) -> None:
        if not isinstance(self.value, str) or self.replacements < 0:
            raise ValueError("invalid redacted-text value")
        if _contains_common_pii(self.value):
            raise ValueError("redacted text still contains a detectable PII pattern")


def _contains_common_pii(value: str) -> bool:
    return any(pattern.search(value) is not None for pattern in _PATTERNS)


def redact_customer_text(
    value: str,
    *,
    sensitive_values: Iterable[str] = (),
) -> RedactedText:
    """Redact known identifiers and common PII patterns before prompt assembly.

    Exact sensitive values are supplied from trusted server-side records and
    must include any known customer name, phone, address, AWB and payment link.
    """

    if not isinstance(value, str):
        raise TypeError("customer text must be a string")
    if len(value) > 8000:
        raise ValueError("customer text exceeds the configured input bound")
    redacted = value
    replacements = 0

    known_values = sorted(
        {item.strip() for item in sensitive_values if isinstance(item, str) and len(item.strip()) >= 3},
        key=len,
        reverse=True,
    )
    for item in known_values:
        count = redacted.casefold().count(item.casefold())
        if count:
            pattern = re.compile(re.escape(item), re.IGNORECASE)
            redacted, _ = pattern.subn(_REDACTED, redacted)
            replacements += count

    for pattern in _PATTERNS:
        redacted, count = pattern.subn(_REDACTED, redacted)
        replacements += count

    return RedactedText(value=redacted, replacements=replacements)
