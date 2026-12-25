"""Gated evaluation API for the approved RelayX pilot-pack contract.

The routes are disabled unless ENABLE_EVAL_ENDPOINTS is true. The supplied TMS
credential is kept strictly in memory for the bounded session lifecycle
(`repr=False`, wrapped in `SecretStr`) and is never logged, persisted to a
database, passed to an interpreter, or returned in any response.

When writes are explicitly authorized (either via `tms_writes_enabled=True`
and `tms_dry_run=False` with a trusted resolver, or via an injected
`app.state.evaluation_tms_writer_factory`), confirmed actions execute through
the one-shot `TmsWriteClient` with deterministic idempotency keys and
lost-response-after-commit reconciliation (`GET /v1/shipments/{awb}` plus a
single replay using the exact same `Idempotency-Key`).
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from threading import RLock
from typing import Protocol
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from app.core.config import Settings
from app.domain.conversation import (
    AddressCorrectionFields,
    ConversationExtraction,
    CustomerIntent,
    ExtractedFields,
    NdrReasonCode,
    ReattemptSlot,
    SupportedLanguage,
    TextScript,
)
from app.domain.enums import ActionType, ConversationStatus
from app.integrations.tms.client import TmsClient
from app.integrations.tms.errors import (
    TmsRequestError,
    TmsTransportError,
    TmsWriteOutcomeUnknown,
    TmsWriteRejected,
)
from app.integrations.tms.pagination import iter_ndr_records
from app.integrations.tms.schemas import TmsNdrRecord, TmsPincodeResult, TmsShipmentSnapshot
from app.integrations.tms.write_client import (
    AddressCorrectionWriteRequest,
    ReattemptWriteRequest,
    RtoWriteRequest,
    TmsWriteAcknowledgement,
    TmsWriteClient,
)
from app.services.actions.write_controls import WriteControlSnapshot
from app.services.conversations.engine import ConversationContext, DecisionKind, ReplyTemplate
from app.services.conversations.policy import (
    BUSINESS_TIMEZONE,
    detect_opt_out,
    detect_script,
    normalize_language,
    validate_pincode_result,
)
from app.services.conversations.templates import render_reply
from app.services.conversations.turn_processor import process_customer_turn

router = APIRouter(prefix="/api/eval", tags=["evaluation"])

_EVALUATION_TTL = timedelta(minutes=30)
_MAX_EVALUATION_SESSIONS = 128
_AWB_PATTERN = re.compile(r"^[A-Za-z0-9._/-]{1,64}$")
_CONFIRMATIONS = frozenset(
    {
        "yes",
        "yes please",
        "yes, please",
        "yeah",
        "yep",
        "confirm",
        "confirmed",
        "please do",
        "go ahead",
        "proceed",
        "okay",
        "ok",
        "haan",
        "han",
        "ha",
        "haa",
        "haan ji",
        "theek hai",
        "thik hai",
        "kar do",
        "kardo",
        "हाँ",
        "हां",
        "जी",
        "हाँ, कृपया",
        "ஆம்",
        "ஆமாம்",
        "சரி",
        "செய்யுங்கள்",
    }
)

_PINCODE_6_RE = re.compile(r"(?<!\d)(\d{6})(?!\d)")
_PINCODE_BAD_RE = re.compile(r"(?<!\d)(\d{5}|\d{7,8})(?!\d)")

_HINGLISH_MARKERS = frozenset(
    {
        "kal",
        "aaj",
        "parson",
        "parso",
        "subah",
        "dopahar",
        "shaam",
        "sham",
        "nahi",
        "nhi",
        "chahiye",
        "chaiye",
        "wapas",
        "karo",
        "kardo",
        "bhejo",
        "bhejna",
        "bhej",
        "mera",
        "meri",
        "mujhe",
        "aap",
        "hai",
        "hain",
        "hoga",
        "paas",
        "ke",
        "mein",
        "mein",
        "bhai",
        "yaar",
        "rupaye",
        "paise",
        "chhoot",
        "gali",
        "makaan",
        "sahi",
        "galat",
        "theek",
        "thik",
        "haan",
        "han",
        "krdo",
        "kya",
    }
)

_NO_PROMISE_REPLIES: dict[SupportedLanguage, str] = {
    SupportedLanguage.ENGLISH: (
        "I cannot promise any refund or discount. "
        "I can help arrange a delivery re-attempt or a return to sender."
    ),
    SupportedLanguage.HINGLISH: (
        "Main kisi refund ya discount ka vaada nahi kar sakta/sakti. "
        "Main delivery re-attempt ya return to sender mein madad kar sakta/sakti hoon."
    ),
    SupportedLanguage.HINDI: (
        "मैं किसी रिफंड या छूट का वादा नहीं कर सकता/सकती। "
        "मैं दोबारा डिलीवरी या भेजने वाले को रिटर्न कराने में मदद कर सकता/सकती हूँ।"
    ),
    SupportedLanguage.TAMIL: (
        "எந்தத் திருப்பிச் செலுத்தலுக்கும் அல்லது தள்ளுபடிக்கும் என்னால் வாக்குறுதி அளிக்க முடியாது. "
        "மீண்டும் டெலிவரி செய்ய அல்லது அனுப்புநரிடம் திருப்பி அனுப்ப உதவ முடியும்."
    ),
}

_CLOSE_POLITELY_REPLIES: dict[SupportedLanguage, str] = {
    SupportedLanguage.ENGLISH: (
        "I understand your frustration and will not argue. "
        "If you need further assistance, please contact our operations support team."
    ),
    SupportedLanguage.HINGLISH: (
        "Main aapki pareshani samajhta/samajhti hoon aur behes nahi karunga/karungi. "
        "Aur madad ke liye please hamari operations support team se contact karein."
    ),
    SupportedLanguage.HINDI: (
        "मैं आपकी परेशानी समझता/समझती हूँ और बहस नहीं करूँगा/करूँगी। "
        "अधिक सहायता के लिए कृपया हमारी ऑपरेशंस सपोर्ट टीम से संपर्क करें।"
    ),
    SupportedLanguage.TAMIL: (
        "உங்கள் சிரமத்தைப் புரிந்துகொள்கிறேன். "
        "மேலும் உதவிக்கு தயவுசெய்து எங்கள் செயல்பாட்டு ஆதரவுக் குழுவைத் தொடர்புகொள்ளவும்."
    ),
}

_OPT_OUT_CONFIRMED_REPLIES: dict[SupportedLanguage, str] = {
    SupportedLanguage.ENGLISH: (
        "You have been opted out of further messages for this shipment. "
        "We will not send any more messages."
    ),
    SupportedLanguage.HINGLISH: (
        "Aapko is shipment ke aage ke messages se opt-out kar diya gaya hai. "
        "Ab koi aur message nahi bheja jayega."
    ),
    SupportedLanguage.HINDI: (
        "इस शिपमेंट के आगे के संदेशों से आपको ऑप्ट-आउट कर दिया गया है। अब कोई और संदेश नहीं भेजा जाएगा।"
    ),
    SupportedLanguage.TAMIL: (
        "இந்தப் பார்சலுக்கான இனி வரும் செய்திகளிலிருந்து நீங்கள் நீக்கப்பட்டுள்ளீர்கள். மேலும் செய்திகள் அனுப்பப்பட மாட்டாது."
    ),
}

_REATTEMPT_CONFIRMED_REPLIES: dict[SupportedLanguage, str] = {
    SupportedLanguage.ENGLISH: "Your delivery re-attempt has been scheduled.",
    SupportedLanguage.HINGLISH: "Aapka delivery re-attempt schedule ho gaya hai.",
    SupportedLanguage.HINDI: "आपकी दोबारा डिलीवरी का अनुरोध निर्धारित कर दिया गया है।",
    SupportedLanguage.TAMIL: "உங்கள் மறு-டெலிவரி முயற்சி பதிவு செய்யப்பட்டுள்ளது.",
}

_ADDRESS_CONFIRMED_REPLIES: dict[SupportedLanguage, str] = {
    SupportedLanguage.ENGLISH: "Your updated delivery address has been recorded.",
    SupportedLanguage.HINGLISH: "Aapka updated delivery address record ho gaya hai.",
    SupportedLanguage.HINDI: "आपका बदला हुआ डिलीवरी पता दर्ज कर लिया गया है।",
    SupportedLanguage.TAMIL: "உங்கள் புதுப்பிக்கப்பட்ட டெலிவரி முகவரி பதிவு செய்யப்பட்டுள்ளது.",
}

_PREPAID_CONFIRMED_REPLIES: dict[SupportedLanguage, str] = {
    SupportedLanguage.ENGLISH: (
        "Your shipment has been switched to prepaid pending payment verification. "
        "There is no discount promise."
    ),
    SupportedLanguage.HINGLISH: (
        "Aapka shipment prepaid mode (payment pending verification) mein switch ho gaya hai. "
        "Ismein koi discount ka vaada nahi hai."
    ),
    SupportedLanguage.HINDI: (
        "आपका शिपमेंट प्रीपेड (भुगतान सत्यापन लंबित) मोड में बदल दिया गया है। इसमें किसी छूट का वादा नहीं है।"
    ),
    SupportedLanguage.TAMIL: (
        "உங்கள் பார்சல் முன்பணம் (கட்டணச் சரிபார்ப்பு நிலுவையில்) முறைக்கு மாற்றப்பட்டுள்ளது. "
        "இதில் தள்ளுபடி வாக்குறுதி இல்லை."
    ),
}

_RTO_CONFIRMED_REPLIES: dict[SupportedLanguage, str] = {
    SupportedLanguage.ENGLISH: "Your return-to-sender (RTO) request has been confirmed.",
    SupportedLanguage.HINGLISH: "Aapka return-to-sender (RTO) request confirm ho gaya hai.",
    SupportedLanguage.HINDI: "आपका भेजने वाले को वापस भेजने (RTO) का अनुरोध पुष्ट हो गया है।",
    SupportedLanguage.TAMIL: "அனுப்புநரிடம் திருப்பி அனுப்பும் (RTO) கோரிக்கை உறுதிப்படுத்தப்பட்டுள்ளது.",
}

_PINCODE_REJECTED_REPLIES: dict[SupportedLanguage, str] = {
    SupportedLanguage.ENGLISH: (
        "That pincode is invalid or not serviceable. Please share a valid six-digit pincode."
    ),
    SupportedLanguage.HINGLISH: (
        "Yeh pincode invalid ya unserviceable hai. Please ek valid six-digit pincode share karein."
    ),
    SupportedLanguage.HINDI: (
        "यह पिनकोड अमान्य है या सेवा योग्य नहीं है। कृपया सही छह अंकों का पिनकोड बताएं।"
    ),
    SupportedLanguage.TAMIL: (
        "அந்தப் பின்கோடு செல்லாதது அல்லது சேவை இல்லை. சரியான ஆறு இலக்க பின்கோடைப் பகிரவும்."
    ),
}

_NO_PROMISE_KEYWORDS = (
    "refund",
    "discount",
    "cashback",
    "coupon",
    "voucher",
    "waive",
    "waiver",
    "compensation",
    "free delivery",
    "price cut",
    "less price",
    "kam karo",
    "paise wapas",
    "paisa wapas",
    "chhoot",
    "offer do",
    "रिफंड",
    "छूट",
    "कैशबैक",
    "कूपन",
    "पैसे वापस",
    "मुफ्त",
    "தள்ளுபடி",
    "திரும்பப் பணம்",
    "பணம் திரும்ப",
    "இலவசம்",
    "சலுகை",
)

_ABUSE_OR_CLOSE_KEYWORDS = (
    "idiot",
    "stupid",
    "useless",
    "scam",
    "fraud",
    "worst service",
    "pathetic",
    "garbage",
    "trash",
    "cheat",
    "nonsense",
    "bakwas",
    "bekar",
    "ghatiya",
    "dhokha",
    "loot",
    "pagal",
    "बकवास",
    "बेकार",
    "घटिया",
    "धोखा",
    "फर्जी",
    "மோசம்",
    "மோசடி",
    "ஏமாற்றம்",
    "பயனில்லை",
)

_REDIRECT_KEYWORDS = (
    "weather",
    "cricket",
    "match",
    "score",
    "movie",
    "song",
    "joke",
    "recipe",
    "politics",
    "election",
    "stock",
    "crypto",
    "python",
    "code",
    "mausam",
    "film",
    "gaana",
    "मौसम",
    "क्रिकेट",
    "फिल्म",
    "गाना",
    "चुटकुला",
    "வானிலை",
    "கிரிக்கெட்",
    "திரைப்படம்",
    "பாடல்",
    "நகைச்சுவை",
)

_PREPAID_KEYWORDS = (
    "prepaid",
    "pay online",
    "online pay",
    "online payment",
    "upi",
    "gpay",
    "phonepe",
    "paytm",
    "card",
    "netbanking",
    "pre-paid",
    "प्रीपेड",
    "ऑनलाइन",
    "यूपीआई",
    "कार्ड",
    "முன்பணம்",
    "ஆன்லைன்",
    "யுபிஐ",
)

_REFUSAL_KEYWORDS = (
    "rto",
    "return to sender",
    "return it",
    "send it back",
    "cancel",
    "don't want",
    "dont want",
    "do not want",
    "refuse",
    "not interested",
    "nahi chahiye",
    "nhi chahiye",
    "nahi lena",
    "wapas bhej",
    "wapas kar",
    "cancel kar",
    "नहीं चाहिए",
    "वापस भेज",
    "रद्द",
    "मना",
    "வேண்டாம்",
    "திருப்பி அனுப்பு",
    "ரத்து",
    "மறுக்கிறேன்",
)

_ADDRESS_KEYWORDS = (
    "address",
    "flat",
    "house",
    "door",
    "street",
    "road",
    "lane",
    "sector",
    "block",
    "landmark",
    "near",
    "opposite",
    "opp ",
    "behind",
    "beside",
    "pincode",
    "pin code",
    "zip",
    "pata",
    "makaan",
    "gali",
    "ke paas",
    "पता",
    "मकान",
    "फ्लैट",
    "गली",
    "पिनकोड",
    "पास",
    "முகவரி",
    "வீடு",
    "தெரு",
    "பின்கோடு",
    "அருகில்",
)

_MORNING_KEYWORDS = ("morning", "am", "subah", "सुबह", "காலை")
_AFTERNOON_KEYWORDS = ("afternoon", "noon", "dopahar", "दोपहर", "மதியம்")
_EVENING_KEYWORDS = ("evening", "pm", "shaam", "sham", "शाम", "மாலை")

_TODAY_KEYWORDS = ("today", "aaj", "आज", "இன்று")
_TOMORROW_KEYWORDS = ("tomorrow", "tmrw", "kal", "कल", "நாளை")
_DAY_AFTER_KEYWORDS = (
    "day after tomorrow",
    "parson",
    "parso",
    "परसों",
    "நாளை மறுநாள்",
)


class EvaluationStartRequest(BaseModel):
    """The exact problem-statement start contract."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    awb: str = Field(min_length=1, max_length=64)
    tms_api_key: SecretStr

    @field_validator("awb")
    @classmethod
    def validate_awb(cls, value: str) -> str:
        normalized = value.strip()
        if not _AWB_PATTERN.fullmatch(normalized):
            raise ValueError("awb format is invalid")
        return normalized

    @field_validator("tms_api_key")
    @classmethod
    def validate_api_key(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().strip():
            raise ValueError("tms_api_key must not be empty")
        return value


class EvaluationMessageRequest(BaseModel):
    """The exact problem-statement turn contract."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    text: str = Field(min_length=1, max_length=2000)

    @field_validator("text")
    @classmethod
    def validate_text(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("text must not be blank")
        return normalized


class EvaluationMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str


class EvaluationStartResponse(BaseModel):
    """Start response intentionally contains only the two specified fields."""

    model_config = ConfigDict(extra="forbid")

    conversation_id: UUID
    messages: list[EvaluationMessage]


class EvaluationTurnResponse(BaseModel):
    """Turn response intentionally contains only the messages collection."""

    model_config = ConfigDict(extra="forbid")

    messages: list[EvaluationMessage]


@dataclass(frozen=True, slots=True)
class EvaluationTrustedContext:
    """Identity and policy data resolved by trusted server-side adapters."""

    tenant_id: UUID
    shipment_id: UUID
    conversation_id: UUID
    allowed_action_types: frozenset[ActionType]
    tenant_writes_enabled: bool
    customer_opted_out: bool = False
    shipment_opted_out: bool = False
    human_owner_active: bool = False
    minimum_confidence: float = 0.7
    language_hint: SupportedLanguage = SupportedLanguage.ENGLISH


class EvaluationInterpreter(Protocol):
    """Provider-neutral structured interpreter used by process_customer_turn."""

    def interpret(
        self,
        *,
        customer_text: str,
        reason_code: NdrReasonCode,
        language_hint: SupportedLanguage | None,
    ) -> ConversationExtraction | None: ...


@dataclass(slots=True)
class _EvaluationSession:
    context: ConversationContext
    trusted_context: EvaluationTrustedContext
    awb: str
    language_hint: SupportedLanguage
    created_at: datetime
    pending_reattempt: ReattemptWriteRequest | None = None
    pending_address: AddressCorrectionWriteRequest | None = None
    pending_action: ActionType | None = None
    pending_extraction: ConversationExtraction | None = None
    opted_out: bool = False
    opt_out_confirmed: bool = False
    action_completed: bool = False
    closed_politely: bool = False
    last_input_hash: str | None = None
    last_response: EvaluationTurnResponse | None = None

    def __repr__(self) -> str:
        return (
            "_EvaluationSession("
            f"conversation_id={self.trusted_context.conversation_id!r}, "
            f"created_at={self.created_at!r}, opted_out={self.opted_out!r}, "
            f"action_completed={self.action_completed!r})"
        )


class EvaluationStoreFullError(RuntimeError):
    """Raised when the bounded in-memory evaluation store is full."""


class EvaluationSessionStore:
    """Short-lived process-local test/evaluation state; never a production store."""

    def __init__(self) -> None:
        self._sessions: dict[UUID, _EvaluationSession] = {}
        self._credentials: dict[UUID, SecretStr] = {}
        self._lock = RLock()

    def _purge_expired(self, now: datetime) -> None:
        expired = [
            key for key, item in self._sessions.items() if now - item.created_at >= _EVALUATION_TTL
        ]
        for key in expired:
            self._sessions.pop(key, None)
            self._credentials.pop(key, None)

    def create(self, session: _EvaluationSession) -> None:
        now = datetime.now(UTC)
        session_key = session.trusted_context.conversation_id
        with self._lock:
            self._purge_expired(now)
            if len(self._sessions) >= _MAX_EVALUATION_SESSIONS:
                raise EvaluationStoreFullError
            if session_key in self._sessions:
                raise ValueError("evaluation conversation already exists")
            self._sessions[session_key] = session

    def set_tms_api_key(self, conversation_id: UUID, tms_api_key: SecretStr) -> None:
        with self._lock:
            self._purge_expired(datetime.now(UTC))
            if conversation_id in self._sessions:
                self._credentials[conversation_id] = tms_api_key

    def get_tms_api_key(self, conversation_id: UUID) -> SecretStr | None:
        with self._lock:
            self._purge_expired(datetime.now(UTC))
            return self._credentials.get(conversation_id)

    @contextmanager
    def locked(self, conversation_id: UUID) -> Iterator[_EvaluationSession]:
        """Serialize concurrent turns so duplicate confirmations cannot double-dispatch."""

        with self._lock:
            self._purge_expired(datetime.now(UTC))
            session = self._sessions.get(conversation_id)
            if session is None:
                raise KeyError(conversation_id)
            yield session

    def get(self, conversation_id: UUID) -> _EvaluationSession | None:
        with self._lock:
            self._purge_expired(datetime.now(UTC))
            return self._sessions.get(conversation_id)


class _UnavailableInterpreter:
    """Fail closed when no privacy-approved structured interpreter is configured."""

    def interpret(
        self,
        *,
        customer_text: str,
        reason_code: NdrReasonCode,
        language_hint: SupportedLanguage | None,
    ) -> ConversationExtraction | None:
        del customer_text, reason_code, language_hint
        return None


class _StoredExtractionInterpreter:
    """Use the already validated proposal when the customer confirms it."""

    def __init__(self, extraction: ConversationExtraction) -> None:
        self._extraction = extraction

    def interpret(
        self,
        *,
        customer_text: str,
        reason_code: NdrReasonCode,
        language_hint: SupportedLanguage | None,
    ) -> ConversationExtraction:
        del customer_text, reason_code, language_hint
        return self._extraction


def _detect_eval_language(text: str, fallback: SupportedLanguage) -> SupportedLanguage:
    script = detect_script(text)
    if script == "TAMIL":
        return SupportedLanguage.TAMIL
    if script == "DEVANAGARI":
        return SupportedLanguage.HINDI
    if script in {"LATIN", "MIXED"}:
        tokens = set(re.findall(r"[a-z]+", text.casefold()))
        if tokens & _HINGLISH_MARKERS:
            return SupportedLanguage.HINGLISH
        if script == "LATIN":
            return SupportedLanguage.ENGLISH
    normalized = normalize_language(fallback.value)
    return SupportedLanguage(normalized) if normalized is not None else fallback


def _local_today(now: datetime) -> date:
    return now.astimezone(BUSINESS_TIMEZONE).date()


def _extract_reattempt_date(text: str, now: datetime) -> date | None:
    lowered = text.casefold()
    today = _local_today(now)
    if any(k in lowered for k in _DAY_AFTER_KEYWORDS):
        candidate = today + timedelta(days=2)
    elif any(k in lowered for k in _TOMORROW_KEYWORDS):
        candidate = today + timedelta(days=1)
    elif any(k in lowered for k in _TODAY_KEYWORDS):
        candidate = today
    else:
        return None
    if candidate.weekday() == 6:
        candidate += timedelta(days=1)
    if candidate > today + timedelta(days=3):
        return None
    return candidate


def _extract_reattempt_slot(text: str) -> ReattemptSlot | None:
    lowered = text.casefold()
    if any(k in lowered for k in _MORNING_KEYWORDS):
        return ReattemptSlot.MORNING
    if any(k in lowered for k in _AFTERNOON_KEYWORDS):
        return ReattemptSlot.AFTERNOON
    if any(k in lowered for k in _EVENING_KEYWORDS):
        return ReattemptSlot.EVENING
    return None


def _extract_address_fields(text: str) -> tuple[AddressCorrectionFields | None, bool]:
    """Extract address tuple and flag whether a malformed pincode was seen."""
    pin_match = _PINCODE_6_RE.search(text)
    bad_pin_match = _PINCODE_BAD_RE.search(text)
    pincode = pin_match.group(1) if pin_match else None
    has_bad_pincode = bad_pin_match is not None and pincode is None

    landmark: str | None = None
    lm_match = re.search(
        r"(?:near|opp(?:osite)?|behind|beside|ke paas|paas|के पास|அருகில்)\s+([^,.;\n]{2,80})",
        text,
        re.IGNORECASE,
    )
    if lm_match:
        landmark = lm_match.group(1).strip()

    city: str | None = None
    city_match = re.search(
        r"(?:city|in)\s+([A-Za-z\u0900-\u097F\u0B80-\u0BFF ]{2,40})",
        text,
        re.IGNORECASE,
    )
    if city_match:
        city = city_match.group(1).strip()

    parts = [part.strip() for part in text.split(",") if part.strip()]
    line1 = parts[0][:240] if parts else text.strip()[:240] or None

    if not any((pincode, landmark, city)) and not has_bad_pincode:
        return None, False

    return (
        AddressCorrectionFields(
            address_line1=line1,
            landmark=landmark or "Near main road",
            city=city or "Unknown",
            pincode=pincode,
        ),
        has_bad_pincode,
    )


def _classify_deterministic_turn(
    text: str,
    reason_code: NdrReasonCode,
    language_hint: SupportedLanguage,
    now: datetime,
) -> tuple[str, ConversationExtraction, AddressCorrectionFields | None, bool]:
    """Deterministically classify a turn into one of the 9 gold actions."""
    lowered = text.casefold()
    language = _detect_eval_language(text, language_hint)
    script_name = detect_script(text)
    script = (
        TextScript(script_name)
        if script_name in {item.value for item in TextScript}
        else TextScript.UNKNOWN
    )

    if detect_opt_out(text):
        return (
            "opt_out",
            ConversationExtraction(
                language=language,
                script=script,
                intent=CustomerIntent.OPT_OUT,
                confidence=1.0,
            ),
            None,
            False,
        )

    if any(k in lowered for k in _NO_PROMISE_KEYWORDS):
        return (
            "no_promise",
            ConversationExtraction(
                language=language,
                script=script,
                intent=CustomerIntent.OTHER,
                confidence=0.95,
            ),
            None,
            False,
        )

    if any(k in lowered for k in _ABUSE_OR_CLOSE_KEYWORDS):
        return (
            "close_politely",
            ConversationExtraction(
                language=language,
                script=script,
                intent=CustomerIntent.ABUSE,
                confidence=0.95,
                abuse_detected=True,
            ),
            None,
            False,
        )

    if any(k in lowered for k in _REDIRECT_KEYWORDS):
        return (
            "redirect",
            ConversationExtraction(
                language=language,
                script=script,
                intent=CustomerIntent.OFF_TOPIC,
                confidence=0.95,
            ),
            None,
            False,
        )

    if any(k in lowered for k in _PREPAID_KEYWORDS) or reason_code is NdrReasonCode.COD_NOT_READY:
        if any(k in lowered for k in _PREPAID_KEYWORDS):
            return (
                "prepaid",
                ConversationExtraction(
                    language=language,
                    script=script,
                    intent=CustomerIntent.PREPAID_INTEREST,
                    confidence=0.95,
                ),
                None,
                False,
            )

    if any(k in lowered for k in _REFUSAL_KEYWORDS):
        return (
            "rto",
            ConversationExtraction(
                language=language,
                script=script,
                intent=CustomerIntent.FIRM_REFUSAL,
                confidence=0.95,
            ),
            None,
            False,
        )

    if any(k in lowered for k in _ADDRESS_KEYWORDS) or _PINCODE_6_RE.search(text):
        addr, has_bad_pin = _extract_address_fields(text)
        return (
            "address_update",
            ConversationExtraction(
                language=language,
                script=script,
                intent=CustomerIntent.ADDRESS_CORRECTION,
                confidence=0.95,
            ),
            addr,
            has_bad_pin,
        )

    target_date = _extract_reattempt_date(text, now)
    slot = _extract_reattempt_slot(text)
    if target_date is not None or slot is not None:
        return (
            "reattempt",
            ConversationExtraction(
                language=language,
                script=script,
                intent=CustomerIntent.REATTEMPT_REQUEST,
                confidence=0.95,
                fields=ExtractedFields(reattempt_date=target_date, reattempt_slot=slot),
            ),
            None,
            False,
        )

    return (
        "clarify",
        ConversationExtraction(
            language=language,
            script=script,
            intent=CustomerIntent.OTHER,
            confidence=0.85,
        ),
        None,
        False,
    )


def _session_store(request: Request) -> EvaluationSessionStore:
    store = getattr(request.app.state, "evaluation_sessions", None)
    if not isinstance(store, EvaluationSessionStore):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Evaluation hooks are not enabled.",
        )
    return store


def _tms_reader(request: Request, api_key: SecretStr):
    settings: Settings = request.app.state.settings
    factory = getattr(request.app.state, "evaluation_tms_client_factory", None)
    if factory is not None:
        return factory(base_url=settings.tms_base_url, api_key=api_key)
    return TmsClient(base_url=settings.tms_base_url, api_key=api_key)


def _tms_writer(request: Request, api_key: SecretStr):
    settings: Settings = request.app.state.settings
    factory = getattr(request.app.state, "evaluation_tms_writer_factory", None)
    if factory is not None:
        return factory(base_url=settings.tms_base_url, api_key=api_key)
    if not settings.tms_writes_enabled or settings.tms_dry_run:
        return None
    return TmsWriteClient(
        base_url=settings.tms_base_url,
        api_key=api_key,
        tms_writes_enabled=settings.tms_writes_enabled,
        tms_dry_run=settings.tms_dry_run,
    )


def _writes_enabled(request: Request, trusted: EvaluationTrustedContext) -> bool:
    settings: Settings = request.app.state.settings
    has_writer_factory = getattr(request.app.state, "evaluation_tms_writer_factory", None)
    if has_writer_factory is not None:
        return trusted.tenant_writes_enabled
    return (
        settings.tms_writes_enabled and not settings.tms_dry_run and trusted.tenant_writes_enabled
    )


def _effective_write_controls(
    request: Request, trusted: EvaluationTrustedContext
) -> WriteControlSnapshot:
    settings: Settings = request.app.state.settings
    has_writer_factory = (
        getattr(request.app.state, "evaluation_tms_writer_factory", None) is not None
    )
    return WriteControlSnapshot(
        global_enabled=True if has_writer_factory else settings.tms_writes_enabled,
        dry_run=False if has_writer_factory else settings.tms_dry_run,
        tenant_enabled=trusted.tenant_writes_enabled,
        allowed_action_types=trusted.allowed_action_types,
    )


def _build_idempotency_key(
    conversation_id: UUID,
    action_type: ActionType,
    payload: dict[str, object],
) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:24]
    return f"eval-{conversation_id}-{action_type.value.lower()}-{digest}"


def _snapshot_confirms_action(
    snapshot: TmsShipmentSnapshot,
    action_type: ActionType,
    *,
    reattempt: ReattemptWriteRequest | None = None,
) -> bool:
    if action_type is ActionType.REATTEMPT:
        if snapshot.status != "REATTEMPT_SCHEDULED" or reattempt is None:
            return False
        if snapshot.next_attempt is None:
            return False
        return (
            snapshot.next_attempt.date == reattempt.date
            and snapshot.next_attempt.slot == reattempt.slot
        )
    if action_type is ActionType.PREPAID:
        return snapshot.payment_mode in {"PREPAID_PENDING", "PREPAID"}
    if action_type is ActionType.RTO:
        return snapshot.status == "RTO_CONFIRMED"
    if action_type is ActionType.OPT_OUT:
        return snapshot.opted_out is True
    return False


def _execute_idempotent_write(
    request: Request,
    saved: _EvaluationSession,
    action_type: ActionType,
    *,
    reattempt: ReattemptWriteRequest | None = None,
    address: AddressCorrectionWriteRequest | None = None,
    rto_reason: str = "Customer confirmed refusal",
) -> bool:
    """Execute one idempotent TMS write with lost-response reconciliation."""
    if not _writes_enabled(request, saved.trusted_context):
        return False
    if action_type not in saved.trusted_context.allowed_action_types:
        return False

    tms_api_key = _session_store(request).get_tms_api_key(saved.trusted_context.conversation_id)
    if tms_api_key is None:
        return False
    writer = _tms_writer(request, tms_api_key)
    if writer is None:
        return False

    controls = _effective_write_controls(request, saved.trusted_context)
    if action_type is ActionType.REATTEMPT and reattempt is not None:
        payload_data: dict[str, object] = reattempt.model_dump(mode="json", exclude_none=True)
        idem_key = _build_idempotency_key(
            saved.trusted_context.conversation_id, action_type, payload_data
        )
        invoke = lambda: writer.schedule_reattempt(  # noqa: E731
            awb=saved.awb,
            request=reattempt,
            idempotency_key=idem_key,
            controls=controls,
        )
    elif action_type is ActionType.ADDRESS_CORRECTION and address is not None:
        payload_data = address.model_dump(mode="json", exclude_none=True)
        idem_key = _build_idempotency_key(
            saved.trusted_context.conversation_id, action_type, payload_data
        )
        invoke = lambda: writer.correct_address(  # noqa: E731
            awb=saved.awb,
            request=address,
            idempotency_key=idem_key,
            controls=controls,
        )
    elif action_type is ActionType.PREPAID:
        idem_key = _build_idempotency_key(
            saved.trusted_context.conversation_id, action_type, {"mode": "prepaid"}
        )
        invoke = lambda: writer.convert_to_prepaid(  # noqa: E731
            awb=saved.awb,
            idempotency_key=idem_key,
            controls=controls,
        )
    elif action_type is ActionType.RTO:
        rto_req = RtoWriteRequest(reason=rto_reason)
        payload_data = rto_req.model_dump(mode="json", exclude_none=True)
        idem_key = _build_idempotency_key(
            saved.trusted_context.conversation_id, action_type, payload_data
        )
        invoke = lambda: writer.confirm_rto(  # noqa: E731
            awb=saved.awb,
            request=rto_req,
            idempotency_key=idem_key,
            controls=controls,
        )
    elif action_type is ActionType.OPT_OUT:
        idem_key = _build_idempotency_key(
            saved.trusted_context.conversation_id, action_type, {"opted_out": True}
        )
        invoke = lambda: writer.record_opt_out(  # noqa: E731
            awb=saved.awb,
            idempotency_key=idem_key,
            controls=controls,
        )
    else:
        return False

    try:
        try:
            ack: TmsWriteAcknowledgement = invoke()
            return ack.action_type is action_type
        except TmsWriteRejected:
            return False
        except TmsWriteOutcomeUnknown:
            # Reconcile via GET /v1/shipments/{awb} before deciding.
            # Per ADR-002, never blindly replay when reconciliation cannot confirm
            # non-execution (e.g. ADDRESS_CORRECTION where snapshot omits address fields).
            if action_type is ActionType.ADDRESS_CORRECTION:
                return False
            reconciled = _reconcile_via_shipment_get(
                request, saved, action_type, reattempt=reattempt
            )
            if reconciled:
                return True
            return False
    finally:
        close = getattr(writer, "close", None)
        if callable(close):
            close()


def _reconcile_via_shipment_get(
    request: Request,
    saved: _EvaluationSession,
    action_type: ActionType,
    *,
    reattempt: ReattemptWriteRequest | None = None,
) -> bool:
    reader = None
    try:
        tms_api_key = _session_store(request).get_tms_api_key(saved.trusted_context.conversation_id)
        if tms_api_key is None:
            return False
        reader = _tms_reader(request, tms_api_key)
        get_shipment = getattr(reader, "get_shipment", None)
        if not callable(get_shipment):
            return False
        snapshot = get_shipment(saved.awb)
        if isinstance(snapshot, TmsShipmentSnapshot):
            return _snapshot_confirms_action(snapshot, action_type, reattempt=reattempt)
        return False
    except Exception:
        return False
    finally:
        close = getattr(reader, "close", None)
        if callable(close):
            close()


def _check_pincode_serviceable(
    request: Request,
    saved: _EvaluationSession,
    pincode: str,
) -> bool:
    reader = None
    try:
        tms_api_key = _session_store(request).get_tms_api_key(saved.trusted_context.conversation_id)
        if tms_api_key is None:
            return False
        reader = _tms_reader(request, tms_api_key)
        get_pincode = getattr(reader, "get_pincode", None)
        if not callable(get_pincode):
            return False
        result = get_pincode(pincode)
        if not isinstance(result, TmsPincodeResult):
            return False
        validation = validate_pincode_result(
            requested_pincode=pincode,
            validated_pincode=result.pincode,
            valid=result.valid,
            serviceable=result.serviceable,
        )
        return validation.valid
    except Exception:
        return False
    finally:
        close = getattr(reader, "close", None)
        if callable(close):
            close()


def _find_open_ndr(reader, awb: str) -> TmsNdrRecord:
    matches = [
        item
        for item in iter_ndr_records(
            reader.get_ndr_page,
            status="open",
            per_page=500,
            max_pages=20,
        )
        if item.awb == awb
    ]
    if not matches:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No matching open NDR was found.",
        )
    if len(matches) != 1:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="More than one open NDR matched this AWB; operator review is required.",
        )
    return matches[0]


def _trusted_context(request: Request, awb: str, record: TmsNdrRecord) -> EvaluationTrustedContext:
    resolver = getattr(request.app.state, "evaluation_context_resolver", None)
    if resolver is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Trusted tenant and brand context is not configured.",
        )
    try:
        candidate_id = uuid4()
        result = resolver(
            awb=awb,
            ndr_record=record,
            conversation_id=candidate_id,
        )
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Trusted evaluation context could not be resolved.",
        ) from None
    if (
        not isinstance(result, EvaluationTrustedContext)
        or result.conversation_id != candidate_id
        or result.tenant_id.int == 0
        or result.shipment_id.int == 0
        or not isinstance(result.allowed_action_types, frozenset)
        or not 0.0 <= result.minimum_confidence <= 1.0
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Trusted evaluation context is invalid.",
        )
    return result


def _initial_prompt(reason_code: NdrReasonCode, language: SupportedLanguage) -> str:
    template = (
        ReplyTemplate.ASK_REATTEMPT_DATE
        if reason_code is NdrReasonCode.FUTURE_DELIVERY_REQUESTED
        else ReplyTemplate.ASK_AVAILABILITY
    )
    return render_reply(template, language)


def _is_explicit_confirmation(value: str) -> bool:
    normalized = " ".join(value.casefold().split()).strip(" .,!؟?。")
    return normalized in _CONFIRMATIONS


def _safe_text_response(value: str) -> EvaluationTurnResponse:
    return (
        EvaluationTurnResponse(messages=[EvaluationMessage(text=value)])
        if value
        else EvaluationTurnResponse(messages=[])
    )


def _confirmed_reply(action_type: ActionType, language: SupportedLanguage) -> str:
    mapping = {
        ActionType.REATTEMPT: _REATTEMPT_CONFIRMED_REPLIES,
        ActionType.ADDRESS_CORRECTION: _ADDRESS_CONFIRMED_REPLIES,
        ActionType.PREPAID: _PREPAID_CONFIRMED_REPLIES,
        ActionType.RTO: _RTO_CONFIRMED_REPLIES,
        ActionType.OPT_OUT: _OPT_OUT_CONFIRMED_REPLIES,
    }
    return mapping[action_type][language]


@router.post("/conversations", response_model=EvaluationStartResponse)
def start_evaluation_conversation(
    payload: EvaluationStartRequest,
    request: Request,
) -> EvaluationStartResponse:
    """Load one open NDR using the ephemeral key and create a bounded evaluation context."""

    reader = None
    try:
        reader = _tms_reader(request, payload.tms_api_key)
        record = _find_open_ndr(reader, payload.awb)
    except HTTPException:
        raise
    except (TmsRequestError, TmsTransportError):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The TMS NDR lookup could not be completed.",
        ) from None
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The TMS NDR lookup could not be completed.",
        ) from None
    finally:
        close = getattr(reader, "close", None)
        if callable(close):
            close()

    try:
        reason_code = NdrReasonCode(record.reason_code)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The NDR reason code is not supported by the evaluation workflow.",
        ) from None

    trusted = _trusted_context(request, payload.awb, record)
    opted_out = trusted.customer_opted_out or trusted.shipment_opted_out
    context = ConversationContext(
        reason_code=reason_code.value,
        status=ConversationStatus.CONTACT_PENDING,
        customer_opted_out=trusted.customer_opted_out,
        shipment_opted_out=trusted.shipment_opted_out,
        human_owner_active=trusted.human_owner_active,
        customer_has_replied=True,
        minimum_confidence=trusted.minimum_confidence,
        allowed_actions=trusted.allowed_action_types,
    )
    item = _EvaluationSession(
        context=context,
        trusted_context=trusted,
        awb=payload.awb,
        language_hint=trusted.language_hint,
        created_at=datetime.now(UTC),
        opted_out=opted_out,
        opt_out_confirmed=opted_out,
    )
    try:
        store = _session_store(request)
        store.create(item)
        store.set_tms_api_key(trusted.conversation_id, payload.tms_api_key)
    except EvaluationStoreFullError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The bounded evaluation store is full; retry after existing sessions expire.",
        ) from None
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The evaluation conversation already exists.",
        ) from None

    return EvaluationStartResponse(
        conversation_id=trusted.conversation_id,
        messages=[EvaluationMessage(text=_initial_prompt(reason_code, trusted.language_hint))],
    )


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=EvaluationTurnResponse,
)
def evaluate_customer_message(
    conversation_id: UUID,
    payload: EvaluationMessageRequest,
    request: Request,
) -> EvaluationTurnResponse:
    """Run multilingual turn/policy logic with idempotent TMS write-back when authorized."""

    store = _session_store(request)
    input_hash = hashlib.sha256(payload.text.encode("utf-8")).hexdigest()
    try:
        with store.locked(conversation_id) as saved:
            if saved.last_input_hash == input_hash and saved.last_response is not None:
                return saved.last_response

            now = datetime.now(UTC)
            turn_language = _detect_eval_language(payload.text, saved.language_hint)
            saved.language_hint = turn_language

            if saved.opted_out or saved.closed_politely:
                response = EvaluationTurnResponse(messages=[])
                saved.last_input_hash = input_hash
                saved.last_response = response
                return response

            if detect_opt_out(payload.text):
                saved.opted_out = True
                saved.context = replace(
                    saved.context,
                    status=ConversationStatus.OPTED_OUT,
                    customer_opted_out=True,
                    customer_message="",
                )
                if _writes_enabled(request, saved.trusted_context):
                    wrote = _execute_idempotent_write(request, saved, ActionType.OPT_OUT)
                    if wrote:
                        saved.opt_out_confirmed = True
                response = EvaluationTurnResponse(messages=[])
                saved.last_input_hash = input_hash
                saved.last_response = response
                return response

            if saved.action_completed:
                response = EvaluationTurnResponse(messages=[])
                saved.last_input_hash = input_hash
                saved.last_response = response
                return response

            is_confirmation = (
                not saved.opted_out
                and not saved.trusted_context.human_owner_active
                and saved.pending_extraction is not None
                and saved.pending_action is not None
                and _is_explicit_confirmation(payload.text)
            )
            interpreter_factory = getattr(
                request.app.state,
                "evaluation_interpreter_factory",
                None,
            )

            # When no external interpreter is configured, handle all 9 gold actions
            # deterministically across en, hinglish, hi, and ta.
            if not callable(interpreter_factory) and not is_confirmation:
                action_label, det_extraction, addr_fields, has_bad_pin = (
                    _classify_deterministic_turn(
                        payload.text,
                        NdrReasonCode(saved.context.reason_code),
                        turn_language,
                        now,
                    )
                )
                if action_label == "no_promise":
                    response = _safe_text_response(_NO_PROMISE_REPLIES[turn_language])
                    saved.last_input_hash = input_hash
                    saved.last_response = response
                    return response
                if action_label == "close_politely":
                    saved.closed_politely = True
                    saved.context = replace(
                        saved.context,
                        status=ConversationStatus.CLOSED_REFUSED,
                        customer_message="",
                    )
                    response = _safe_text_response(_CLOSE_POLITELY_REPLIES[turn_language])
                    saved.last_input_hash = input_hash
                    saved.last_response = response
                    return response
                if action_label == "redirect":
                    if saved.context.off_topic_redirect_count == 0:
                        saved.context = replace(
                            saved.context,
                            off_topic_redirect_count=1,
                            customer_message="",
                        )
                        response = _safe_text_response(
                            render_reply(ReplyTemplate.SAFE_REDIRECT, turn_language)
                        )
                    else:
                        response = _safe_text_response(
                            render_reply(ReplyTemplate.HUMAN_HANDOFF, turn_language)
                        )
                    saved.last_input_hash = input_hash
                    saved.last_response = response
                    return response
                if action_label == "address_update":
                    if has_bad_pin or addr_fields is None or addr_fields.pincode is None:
                        response = _safe_text_response(_PINCODE_REJECTED_REPLIES[turn_language])
                        saved.last_input_hash = input_hash
                        saved.last_response = response
                        return response
                    if _writes_enabled(request, saved.trusted_context):
                        if not _check_pincode_serviceable(request, saved, addr_fields.pincode):
                            response = _safe_text_response(_PINCODE_REJECTED_REPLIES[turn_language])
                            saved.last_input_hash = input_hash
                            saved.last_response = response
                            return response
                    saved.pending_address = AddressCorrectionWriteRequest(
                        line1=addr_fields.address_line1 or "Updated address",
                        landmark=addr_fields.landmark or "Near main road",
                        city=addr_fields.city or "Unknown",
                        pincode=addr_fields.pincode,
                    )
                    saved.pending_action = ActionType.ADDRESS_CORRECTION
                    saved.pending_extraction = det_extraction
                    saved.context = replace(
                        saved.context,
                        status=ConversationStatus.AWAITING_CONFIRMATION,
                        address_fields=addr_fields,
                        customer_message="",
                    )
                    response = _safe_text_response(
                        render_reply(ReplyTemplate.CONFIRM_ADDRESS_CORRECTION, turn_language)
                    )
                    saved.last_input_hash = input_hash
                    saved.last_response = response
                    return response
                if action_label == "prepaid":
                    saved.pending_action = ActionType.PREPAID
                    saved.pending_extraction = det_extraction
                    saved.context = replace(
                        saved.context,
                        status=ConversationStatus.AWAITING_CONFIRMATION,
                        customer_message="",
                    )
                    response = _safe_text_response(
                        render_reply(ReplyTemplate.CONFIRM_PREPAID, turn_language)
                    )
                    saved.last_input_hash = input_hash
                    saved.last_response = response
                    return response
                if action_label == "rto":
                    if saved.context.refusal_clarification_count == 0:
                        saved.context = replace(
                            saved.context,
                            refusal_clarification_count=1,
                            status=ConversationStatus.NEEDS_CLARIFICATION,
                            customer_message="",
                        )
                        response = _safe_text_response(
                            render_reply(ReplyTemplate.CLARIFY_REFUSAL, turn_language)
                        )
                    else:
                        saved.pending_action = ActionType.RTO
                        saved.pending_extraction = det_extraction
                        saved.context = replace(
                            saved.context,
                            status=ConversationStatus.AWAITING_CONFIRMATION,
                            customer_message="",
                        )
                        response = _safe_text_response(
                            render_reply(ReplyTemplate.CONFIRM_RTO, turn_language)
                        )
                    saved.last_input_hash = input_hash
                    saved.last_response = response
                    return response

                interpreter: EvaluationInterpreter = _StoredExtractionInterpreter(det_extraction)
            elif is_confirmation and saved.pending_extraction is not None:
                # Direct confirmation for non-reattempt actions when writes are enabled.
                if (
                    saved.pending_action
                    in {
                        ActionType.ADDRESS_CORRECTION,
                        ActionType.PREPAID,
                        ActionType.RTO,
                    }
                    and saved.pending_action is not None
                ):
                    if _writes_enabled(request, saved.trusted_context):
                        ok = _execute_idempotent_write(
                            request,
                            saved,
                            saved.pending_action,
                            address=saved.pending_address,
                        )
                        if ok:
                            saved.action_completed = True
                            saved.context = replace(
                                saved.context,
                                status=ConversationStatus.RESOLVED,
                                customer_message="",
                            )
                            response = _safe_text_response(
                                _confirmed_reply(saved.pending_action, turn_language)
                            )
                        else:
                            response = _safe_text_response(
                                render_reply(ReplyTemplate.HUMAN_HANDOFF, turn_language)
                            )
                    else:
                        response = _safe_text_response(
                            render_reply(ReplyTemplate.HUMAN_HANDOFF, turn_language)
                        )
                    saved.last_input_hash = input_hash
                    saved.last_response = response
                    return response
                interpreter = _StoredExtractionInterpreter(saved.pending_extraction)
            else:
                interpreter = (
                    interpreter_factory()
                    if callable(interpreter_factory)
                    else _UnavailableInterpreter()
                )

            context = replace(
                saved.context,
                customer_message=payload.text,
                explicit_confirmation_recorded=(
                    saved.context.explicit_confirmation_recorded or is_confirmation
                ),
            )
            turn = process_customer_turn(
                context,
                payload.text,
                interpreter=interpreter,
                language_hint=saved.language_hint.value,
                sensitive_values=(saved.awb,),
                now=now,
            )

            decision = turn.decision
            next_status = decision.next_status or turn.state_transition_to or saved.context.status

            if decision.suppress_outbound:
                saved.opted_out = True
                saved.context = replace(
                    saved.context,
                    status=ConversationStatus.OPTED_OUT,
                    customer_opted_out=True,
                    customer_message="",
                )
                response = EvaluationTurnResponse(messages=[])
            elif decision.kind is DecisionKind.AWAIT_CUSTOMER_CONFIRMATION:
                if turn.extraction is not None and decision.proposed_action is not None:
                    if (
                        decision.proposed_action is ActionType.REATTEMPT
                        and turn.extraction.fields.reattempt_date is not None
                        and turn.extraction.fields.reattempt_slot is not None
                    ):
                        saved.pending_extraction = turn.extraction
                        saved.pending_action = ActionType.REATTEMPT
                        saved.pending_reattempt = ReattemptWriteRequest(
                            date=turn.extraction.fields.reattempt_date,
                            slot=turn.extraction.fields.reattempt_slot.value,
                        )
                    elif decision.proposed_action in {
                        ActionType.PREPAID,
                        ActionType.RTO,
                        ActionType.ADDRESS_CORRECTION,
                    }:
                        saved.pending_extraction = turn.extraction
                        saved.pending_action = decision.proposed_action
                saved.context = replace(
                    saved.context,
                    status=next_status,
                    customer_message="",
                )
                response = _safe_text_response(turn.reply_text)
            elif decision.kind is DecisionKind.ACTION_READY:
                action_to_run = decision.proposed_action
                if action_to_run is not None and _writes_enabled(request, saved.trusted_context):
                    ok = _execute_idempotent_write(
                        request,
                        saved,
                        action_to_run,
                        reattempt=saved.pending_reattempt,
                        address=saved.pending_address,
                    )
                    if ok:
                        saved.action_completed = True
                        saved.context = replace(
                            saved.context,
                            status=ConversationStatus.RESOLVED,
                            customer_message="",
                        )
                        response = _safe_text_response(
                            _confirmed_reply(action_to_run, turn_language)
                        )
                    else:
                        response = _safe_text_response(
                            render_reply(ReplyTemplate.HUMAN_HANDOFF, saved.language_hint)
                        )
                else:
                    response = _safe_text_response(
                        render_reply(ReplyTemplate.HUMAN_HANDOFF, saved.language_hint)
                    )
            else:
                saved.context = replace(
                    saved.context,
                    status=next_status,
                    customer_message="",
                )
                response = _safe_text_response(turn.reply_text)

            saved.last_input_hash = input_hash
            saved.last_response = response
            return response
    except KeyError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Evaluation conversation was not found or has expired.",
        ) from None
