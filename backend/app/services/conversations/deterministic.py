"""Deterministic no-LLM extraction for an explicit, structured reattempt command.

This module is intentionally narrow: it recognizes only a single canonical
command with an IST-valid date and slot. Anything else returns None so the
turn processor fails closed through the accepted interpreter/human path.
It never parses addresses, phone numbers, AWBs or free-form customer text.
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
    r"^REATTEMPT\s+(\d{4}-\d{2}-\d{2})\s+(morning|afternoon|evening)$",
    re.IGNORECASE,
)


def extract_deterministic_reattempt(
    text: str,
    *,
    language: SupportedLanguage,
    now: datetime,
) -> ConversationExtraction | None:
    """Return a validated extraction only for one canonical reattempt command."""

    if not isinstance(text, str):
        return None
    match = _REATTEMPT_COMMAND.fullmatch(text.strip())
    if match is None:
        return None
    try:
        target_date = date.fromisoformat(match.group(1))
        slot = ReattemptSlot(match.group(2).casefold())
    except ValueError:
        return None
    if not validate_reattempt(target_date, slot, now=now).valid:
        return None
    return ConversationExtraction(
        language=language,
        script=TextScript.LATIN,
        intent=CustomerIntent.REATTEMPT_REQUEST,
        confidence=1.0,
        fields=ExtractedFields(reattempt_date=target_date, reattempt_slot=slot),
    )
