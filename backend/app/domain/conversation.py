"""Typed, provider-independent conversation extraction contracts."""

from __future__ import annotations

from datetime import date
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator


class SupportedLanguage(StrEnum):
    ENGLISH = "en"
    HINDI = "hi"
    HINGLISH = "hinglish"
    TAMIL = "ta"

    @classmethod
    def _missing_(cls, value: object) -> SupportedLanguage | None:
        if isinstance(value, str):
            aliases = {
                "english": cls.ENGLISH,
                "hindi": cls.HINDI,
                "hinglish": cls.HINGLISH,
                "tamil": cls.TAMIL,
            }
            return aliases.get(value.strip().casefold())
        return None


class TextScript(StrEnum):
    LATIN = "LATIN"
    DEVANAGARI = "DEVANAGARI"
    TAMIL = "TAMIL"
    MIXED = "MIXED"
    UNKNOWN = "UNKNOWN"


class NdrReasonCode(StrEnum):
    CUSTOMER_NOT_REACHABLE = "CUSTOMER_NOT_REACHABLE"
    FUTURE_DELIVERY_REQUESTED = "FUTURE_DELIVERY_REQUESTED"
    ADDRESS_ISSUE = "ADDRESS_ISSUE"
    CUSTOMER_REFUSED = "CUSTOMER_REFUSED"
    COD_NOT_READY = "COD_NOT_READY"


class CustomerIntent(StrEnum):
    CONTACT_AVAILABILITY = "CONTACT_AVAILABILITY"
    REATTEMPT_REQUEST = "REATTEMPT_REQUEST"
    ADDRESS_CORRECTION = "ADDRESS_CORRECTION"
    PREPAID_INTEREST = "PREPAID_INTEREST"
    FIRM_REFUSAL = "FIRM_REFUSAL"
    UNCLEAR_REFUSAL = "UNCLEAR_REFUSAL"
    OPT_OUT = "OPT_OUT"
    HUMAN_HELP = "HUMAN_HELP"
    NO_REPLY = "NO_REPLY"
    ABUSE = "ABUSE"
    OFF_TOPIC = "OFF_TOPIC"
    OTHER = "OTHER"


class ReattemptSlot(StrEnum):
    MORNING = "morning"
    AFTERNOON = "afternoon"
    EVENING = "evening"

    @classmethod
    def _missing_(cls, value: object) -> ReattemptSlot | None:
        if isinstance(value, str):
            normalized = value.strip().casefold()
            for slot in cls:
                if slot.value == normalized:
                    return slot
        return None


class ExtractedFields(BaseModel):
    """Allow-listed non-PII fields an external interpreter may return."""

    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    reattempt_date: date | None = None
    reattempt_slot: ReattemptSlot | None = None
    preferred_language: SupportedLanguage | None = None


class AddressCorrectionFields(BaseModel):
    """Sensitive customer-supplied address values; never included in an LLM prompt."""

    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    address_line1: str | None = Field(default=None, max_length=240)
    landmark: str | None = Field(default=None, max_length=160)
    city: str | None = Field(default=None, max_length=120)
    pincode: str | None = Field(default=None, pattern=r"^[0-9]{6}$")

    @field_validator("address_line1", "landmark", "city", mode="before")
    @classmethod
    def normalize_optional_text(cls, value: object) -> object:
        if isinstance(value, str):
            normalized = value.strip()
            return normalized or None
        return value


class ConversationExtraction(BaseModel):
    """Untrusted model prediction after strict schema validation.

    This object is never itself an authorization or a dispatch instruction.
    Confirmation and policy evidence must come from trusted server-side state.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    language: SupportedLanguage
    script: TextScript
    intent: CustomerIntent
    confidence: float = Field(ge=0.0, le=1.0)
    fields: ExtractedFields = Field(default_factory=ExtractedFields)
    needs_human: bool = False
    abuse_detected: bool = False
    prompt_injection_detected: bool = False
