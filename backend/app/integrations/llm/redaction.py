"""PII minimization for any future external LLM boundary.

The caller must provide exact sensitive values already known to the server
(customer name, address, phone, AWB and payment-link values). The helper also
masks common email, phone, URL, name/address-introduction and long numeric
identifier patterns. This is not a complete NER/DLP system; deployments must
not enable an external provider until an approved upstream detector is
integrated and reviewed.

`RedactedText` cannot be constructed through its public initializer. Only
`redact_customer_text` creates an instance carrying this module's private
provenance token. This protects against accidental marker forgery at the
application boundary; it is not a security boundary against arbitrary code
execution inside the Python process.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

_REDACTED = "[REDACTED]"
_REDACTION_PROVENANCE = object()
_PATTERNS = (
    re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE),
    re.compile(r"(?<!\w)(?:\+?91[\s-]?)?[6-9]\d{9}(?!\w)"),
    re.compile(r"(?<!\w)\d{8,16}(?!\w)"),
    re.compile(r"(?<!\d)\d{6}(?!\d)"),
    re.compile(
        r"\b(?:awb|tracking(?:\s+id)?|shipment\s+id)\s*[:#-]?\s*[A-Z0-9-]{6,24}\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bmy\s+name\s+is\s+[\w'-]+(?:\s+[\w'-]+){0,2}", re.IGNORECASE),
    re.compile(
        r"\b(?:my\s+address\s+is|delivery\s+address\s+is|address\s*:)\s*[^.!?\n]{4,180}",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?<!\w)\d{1,5}[A-Z]?(?:[-/]\w+)?\s*[,/-]?\s*[^.!?\n]{2,100}?"
        r"\b(?:street|st|road|rd|nagar|colony|layout|avenue|ave|cross|main|lane|ln)\b"
        r"[^.!?\n]{0,80}",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?<!\w)(?:\d{1,5}\s*[,/-]\s*)?[^.!?\n]{0,100}"
        r"(?:தெரு|சாலை|நகர்|காலனி)[^.!?\n]{0,80}"
    ),
    re.compile(
        r"(?<!\w)(?:\d{1,5}\s*[,/-]\s*)?[^.!?\n]{0,100}"
        r"(?:सड़क|मार्ग|नगर|कॉलोनी|गली)[^.!?\n]{0,80}"
    ),
    re.compile(r"https?://[^\s<>]+", re.IGNORECASE),
    re.compile(r"\bwww\.[^\s<>]+", re.IGNORECASE),
)


@dataclass(frozen=True, slots=True, init=False)
class RedactedText:
    """Text created by the trusted redaction function, not request parsing."""

    value: str
    replacements: int
    _provenance: object = field(repr=False, compare=False)

    def __init__(self, *_args: object, **_kwargs: object) -> None:
        raise TypeError("RedactedText must be created by redact_customer_text")


def is_redacted_text(value: object) -> bool:
    """Check that a text marker originated from this module's redactor."""

    return (
        isinstance(value, RedactedText)
        and getattr(value, "_provenance", None) is _REDACTION_PROVENANCE
    )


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
        {
            item.strip()
            for item in sensitive_values
            if isinstance(item, str) and len(item.strip()) >= 3
        },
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

    if _contains_common_pii(redacted):
        raise ValueError("redaction left a detectable PII pattern in the prompt text")

    instance = object.__new__(RedactedText)
    object.__setattr__(instance, "value", redacted)
    object.__setattr__(instance, "replacements", replacements)
    object.__setattr__(instance, "_provenance", _REDACTION_PROVENANCE)
    return instance
