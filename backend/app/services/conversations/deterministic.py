"""Deterministic no-LLM extraction for a strict multilingual reattempt command.

The parser accepts an explicit ISO date and a closed set of morning/afternoon/evening
slot words in English, Hinglish, Hindi or Tamil. It does not interpret free-form text
or parse addresses, phone numbers, AWBs or arbitrary customer-provided fields.
"""

from __future__ import annotations

import re
from datetime import date, datetime

from app.domain.conversation import (
    ConversationExtraction,
    CustomerIntent,
    ExtractedFields,
    ReattemptSlot,
    SupportedLanguage,
    TextScript,
)
from app.services.conversations.policy import validate_reattempt

_REATTEMPT_COMMAND = re.compile(
    r"^REATTEMPT\s+(\d{4}-\d{2}-\d{2})\s+"
    r"(morning|afternoon|evening|subah|dopahar|shaam|सुबह|दोपहर|शाम|காலை|மதியம்|மாலை)$",
    re.IGNORECASE,
)

_SLOT_WORDS = {
    "morning": ReattemptSlot.MORNING,
    "afternoon": ReattemptSlot.AFTERNOON,
    "evening": ReattemptSlot.EVENING,
    "subah": ReattemptSlot.MORNING,
    "dopahar": ReattemptSlot.AFTERNOON,
    "shaam": ReattemptSlot.EVENING,
    "सुबह": ReattemptSlot.MORNING,
    "दोपहर": ReattemptSlot.AFTERNOON,
    "शाम": ReattemptSlot.EVENING,
    "காலை": ReattemptSlot.MORNING,
    "மதியம்": ReattemptSlot.AFTERNOON,
    "மாலை": ReattemptSlot.EVENING,
}


def _language_and_script(
    slot_word: str,
    fallback_language: SupportedLanguage,
) -> tuple[SupportedLanguage, TextScript]:
    if any("\u0900" <= character <= "\u097f" for character in slot_word):
        return SupportedLanguage.HINDI, TextScript.DEVANAGARI
    if any("\u0b80" <= character <= "\u0bff" for character in slot_word):
        return SupportedLanguage.TAMIL, TextScript.TAMIL
    if slot_word in {"subah", "dopahar", "shaam"}:
        return SupportedLanguage.HINGLISH, TextScript.LATIN
    return fallback_language, TextScript.LATIN


def extract_deterministic_reattempt(
    text: str,
    *,
    language: SupportedLanguage,
    now: datetime,
) -> ConversationExtraction | None:
    """Return a validated extraction for one exact command and supported language."""
    if not isinstance(text, str):
        return None
    match = _REATTEMPT_COMMAND.fullmatch(text.strip())
    if match is None:
        return None

    try:
        target_date = date.fromisoformat(match.group(1))
        slot_word = match.group(2).casefold()
        slot = _SLOT_WORDS[slot_word]
    except (KeyError, ValueError):
        return None
    if not validate_reattempt(target_date, slot, now=now).valid:
        return None

    resolved_language, script = _language_and_script(slot_word, language)
    return ConversationExtraction(
        language=resolved_language,
        script=script,
        intent=CustomerIntent.REATTEMPT_REQUEST,
        confidence=1.0,
        fields=ExtractedFields(reattempt_date=target_date, reattempt_slot=slot),
    )
