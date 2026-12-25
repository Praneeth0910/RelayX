"""Deterministic NDR policy validation; no LLM output can bypass these rules."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

from app.domain.conversation import AddressCorrectionFields, ReattemptSlot

BUSINESS_TIMEZONE = ZoneInfo("Asia/Kolkata")
REATTEMPT_HORIZON_DAYS = 3


class ValidationCode(StrEnum):
    VALID = "VALID"
    MISSING_DATE = "MISSING_DATE"
    MISSING_SLOT = "MISSING_SLOT"
    DATE_IN_PAST = "DATE_IN_PAST"
    DATE_OUT_OF_RANGE = "DATE_OUT_OF_RANGE"
    SUNDAY_NOT_ALLOWED = "SUNDAY_NOT_ALLOWED"
    MISSING_ADDRESS_LINE1 = "MISSING_ADDRESS_LINE1"
    MISSING_LANDMARK = "MISSING_LANDMARK"
    MISSING_CITY = "MISSING_CITY"
    MISSING_PINCODE = "MISSING_PINCODE"
    INVALID_PINCODE = "INVALID_PINCODE"
    PINCODE_UNVERIFIED = "PINCODE_UNVERIFIED"
    PINCODE_UNSERVICEABLE = "PINCODE_UNSERVICEABLE"


@dataclass(frozen=True, slots=True)
class PolicyValidation:
    valid: bool
    code: ValidationCode
    missing_fields: tuple[str, ...] = ()


def _local_today(now: datetime) -> date:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    return now.astimezone(BUSINESS_TIMEZONE).date()


def validate_reattempt(
    target_date: date | None,
    slot: ReattemptSlot | None,
    *,
    now: datetime,
) -> PolicyValidation:
    """Validate IST reattempt date (today through +3 days) and supported slot."""

    if target_date is None:
        return PolicyValidation(False, ValidationCode.MISSING_DATE, ("reattempt_date",))
    if slot is None:
        return PolicyValidation(False, ValidationCode.MISSING_SLOT, ("reattempt_slot",))

    today = _local_today(now)
    if target_date < today:
        return PolicyValidation(False, ValidationCode.DATE_IN_PAST, ("reattempt_date",))
    if target_date > today + timedelta(days=REATTEMPT_HORIZON_DAYS):
        return PolicyValidation(False, ValidationCode.DATE_OUT_OF_RANGE, ("reattempt_date",))
    if target_date.weekday() == 6:
        return PolicyValidation(False, ValidationCode.SUNDAY_NOT_ALLOWED, ("reattempt_date",))
    return PolicyValidation(True, ValidationCode.VALID)


def validate_address_fields(fields: AddressCorrectionFields | None) -> PolicyValidation:
    """Require the full address tuple before a pincode lookup or address proposal."""

    if fields is None:
        return PolicyValidation(
            False,
            ValidationCode.MISSING_ADDRESS_LINE1,
            ("address_line1", "landmark", "city", "pincode"),
        )
    missing: list[str] = []
    for name in ("address_line1", "landmark", "city", "pincode"):
        value = getattr(fields, name)
        if value is None or not str(value).strip():
            missing.append(name)
    if missing:
        first = {
            "address_line1": ValidationCode.MISSING_ADDRESS_LINE1,
            "landmark": ValidationCode.MISSING_LANDMARK,
            "city": ValidationCode.MISSING_CITY,
            "pincode": ValidationCode.MISSING_PINCODE,
        }[missing[0]]
        return PolicyValidation(False, first, tuple(missing))
    if re.fullmatch(r"\d{6}", fields.pincode or "") is None:
        return PolicyValidation(False, ValidationCode.INVALID_PINCODE, ("pincode",))
    return PolicyValidation(True, ValidationCode.VALID)


def validate_pincode_result(
    *,
    requested_pincode: str | None,
    validated_pincode: str | None,
    valid: bool | None,
    serviceable: bool | None,
) -> PolicyValidation:
    """Accept only a positive lookup bound to the exact requested pincode."""

    requested = requested_pincode.strip() if isinstance(requested_pincode, str) else None
    validated = validated_pincode.strip() if isinstance(validated_pincode, str) else None
    if (
        requested is None
        or validated is None
        or re.fullmatch(r"[0-9]{6}", requested) is None
        or validated != requested
    ):
        return PolicyValidation(False, ValidationCode.PINCODE_UNVERIFIED, ("pincode",))
    if valid is None or serviceable is None:
        return PolicyValidation(False, ValidationCode.PINCODE_UNVERIFIED, ("pincode",))
    if valid is not True:
        return PolicyValidation(False, ValidationCode.INVALID_PINCODE, ("pincode",))
    if serviceable is not True:
        return PolicyValidation(False, ValidationCode.PINCODE_UNSERVICEABLE, ("pincode",))
    return PolicyValidation(True, ValidationCode.VALID)


_OPT_OUT_LATIN = re.compile(
    r"(?<![\w])(?:stop|unsubscribe)(?![\w])|"
    r"(?<![\w])(?:do not message me|don't message me|dont message me|"
    r"do not contact me|no more messages|stop messaging)(?![\w])",
    re.IGNORECASE,
)
_NEGATED_OPT_OUT_LATIN = re.compile(
    r"(?<![\w])(?:do not|don't|dont|never|not)\s+"
    r"(?:(?:want|need|wish|ask(?:ing)?|tell(?:ing)?|mean|request(?:ing)?|think)"
    r"\s+(?:(?:you|me|we)\s+)?(?:to|should)\s+)?"
    r"(?:to\s+)?(?:stop|unsubscribe)(?![\w])",
    re.IGNORECASE,
)
_OPT_OUT_PHRASES = (
    "बंद करो",
    "मैसेज मत करो",
    "संदेश मत भेजो",
    "रोक दो",
    "message mat karo",
    "msg mat bhejo",
    "band karo",
    "mujhe message mat bhejo",
    "ab message mat bhejo",
    "ab msg mat bhejna",
    "message bhejna band karo",
    "mujhe msg mat karna",
    "நிறுத்து",
    "செய்தி அனுப்பாதே",
    "செய்தி அனுப்பாதீர்கள்",
    "இனி செய்தி அனுப்ப வேண்டாம்",
    "எனக்கு செய்தி அனுப்ப வேண்டாம்",
    "செய்தி அனுப்புவதை நிறுத்துங்கள்",
    "இனி மெசேஜ் அனுப்பாதீர்கள்",
)


def detect_opt_out(message: str) -> bool:
    """Conservative exact-phrase STOP detector for supported languages/scripts."""

    if not isinstance(message, str) or not message.strip():
        return False
    normalized = " ".join(message.casefold().split())
    # A negated request to keep communication active must not become an
    # irreversible customer-wide suppression. Remove only the negated STOP
    # clause; an independent positive STOP/unsubscribe elsewhere still wins.
    positive_candidate = _NEGATED_OPT_OUT_LATIN.sub(" ", normalized)
    if _OPT_OUT_LATIN.search(positive_candidate):
        return True
    return any(phrase.casefold() in positive_candidate for phrase in _OPT_OUT_PHRASES)


def normalize_language(value: str | None) -> str | None:
    """Normalize known tags/names without guessing unsupported languages."""

    if not isinstance(value, str):
        return None
    normalized = " ".join(value.casefold().replace("_", "-").split())
    aliases = {
        "en": "en",
        "en-us": "en",
        "english": "en",
        "hi": "hi",
        "hi-in": "hi",
        "hindi": "hi",
        "hinglish": "hinglish",
        "roman hindi": "hinglish",
        "hi-latn": "hinglish",
        "ta": "ta",
        "ta-in": "ta",
        "tamil": "ta",
    }
    return aliases.get(normalized)


def detect_script(text: str) -> str:
    """Identify the dominant writing system while preserving mixed-script input."""

    devanagari = tamil = latin = 0
    for character in text:
        codepoint = ord(character)
        if 0x0900 <= codepoint <= 0x097F:
            devanagari += 1
        elif 0x0B80 <= codepoint <= 0x0BFF:
            tamil += 1
        elif character.isascii() and character.isalpha():
            latin += 1
    present = sum(count > 0 for count in (devanagari, tamil, latin))
    if present == 0:
        return "UNKNOWN"
    if present > 1:
        return "MIXED"
    if tamil:
        return "TAMIL"
    if devanagari:
        return "DEVANAGARI"
    return "LATIN"


def utc_now() -> datetime:
    """Return an aware UTC timestamp for callers that need a default clock."""

    return datetime.now(UTC)
