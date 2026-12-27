"""Gated non-production evaluation API.

The request-supplied TMS credential is used once to perform the start-time NDR
GET and the reader is closed before the credential leaves the request scope.
It is never placed in app state, a session, a writer, or a later reader. Only
a separately composed trusted evaluation adapter may persist REATTEMPT and
ADDRESS_CORRECTION proposals, attempt confirmation under the existing write
controls, or record local-only STOP suppression. No route constructs a TMS
writer or performs a provider write.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from threading import RLock
from typing import Protocol
from uuid import UUID, uuid4, uuid5

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from app.core.config import Settings
from app.db.evaluation_persistence import TrustedEvaluationIdentity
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
from app.domain.enums import ActionStatus, ActionType, ConversationStatus
from app.integrations.llm.redaction import redact_customer_text
from app.integrations.tms.client import TmsClient
from app.integrations.tms.errors import TmsRequestError, TmsTransportError
from app.integrations.tms.pagination import iter_ndr_records
from app.integrations.tms.schemas import TmsNdrRecord
from app.integrations.tms.write_client import AddressCorrectionWriteRequest, ReattemptWriteRequest
from app.services.actions.dispatcher import ActionIntentError
from app.services.conversations.engine import ConversationContext, DecisionKind, ReplyTemplate
from app.services.conversations.policy import (
    BUSINESS_TIMEZONE,
    detect_opt_out,
    detect_script,
    normalize_language,
)
from app.services.conversations.templates import render_reply
from app.services.conversations.turn_processor import process_customer_turn

router = APIRouter(prefix="/api/eval", tags=["evaluation"])

_EVALUATION_TTL = timedelta(minutes=30)
_MAX_EVALUATION_SESSIONS = 128
_AWB_PATTERN = re.compile(r"^[A-Za-z0-9._/-]{1,64}$")
_CONFIRMATIONS = frozenset(
    {
        "yes correct",
        "yes please",
        "haan sahi hai",
        "हाँ सही है",
        "हां सही है",
        "ஆம் சரி",
        "ஆமாம் சரி",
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

_REATTEMPT_CONFIRMED_REPLIES: dict[SupportedLanguage, str] = {
    SupportedLanguage.ENGLISH: "Your delivery re-attempt has been scheduled.",
    SupportedLanguage.HINGLISH: "Aapka delivery re-attempt schedule ho gaya hai.",
    SupportedLanguage.HINDI: "आपकी दोबारा डिलीवरी का अनुरोध निर्धारित कर दिया गया है।",
    SupportedLanguage.TAMIL: "உங்கள் மறு-டெலிவரி முயற்சி பதிவு செய்யப்பட்டுள்ளது.",
}

_PINCODE_REJECTED_REPLIES: dict[SupportedLanguage, str] = {
    SupportedLanguage.ENGLISH: (
        "That pincode format is invalid. Please share a valid six-digit pincode."
    ),
    SupportedLanguage.HINGLISH: (
        "Yeh pincode format valid nahi hai. Please ek valid six-digit pincode share karein."
    ),
    SupportedLanguage.HINDI: (
        "पिनकोड का प्रारूप अमान्य है। कृपया छह अंकों का सही पिनकोड बताएं।"
    ),
    SupportedLanguage.TAMIL: (
        "பின்கோடு வடிவம் தவறாக உள்ளது. சரியான ஆறு இலக்க பின்கோடைப் பகிரவும்."
    ),
}

_ADDRESS_CORRECTION_CONFIRMED_REPLIES: dict[SupportedLanguage, str] = {
    SupportedLanguage.ENGLISH: "Your corrected address has been submitted.",
    SupportedLanguage.HINGLISH: "Aapka corrected address submit ho gaya hai.",
    SupportedLanguage.HINDI: "आपका सही किया हुआ पता दर्ज कर दिया गया है।",
    SupportedLanguage.TAMIL: "உங்கள் திருத்தப்பட்ட முகவரி சமர்ப்பிக்கப்பட்டுள்ளது.",
}

_CONFIRMATION_BLOCKED_REPLIES: dict[SupportedLanguage, str] = {
    SupportedLanguage.ENGLISH: (
        "I cannot submit this change in the current evaluation environment. "
        "No change has been made to your shipment. Please contact support for help."
    ),
    SupportedLanguage.HINGLISH: (
        "Main is evaluation environment mein yeh change submit nahi kar sakta/sakti. "
        "Aapke shipment mein koi badlav nahi hua hai. Madad ke liye support se sampark karein."
    ),
    SupportedLanguage.HINDI: (
        "मैं इस evaluation environment में यह बदलाव जमा नहीं कर सकता/सकती। "
        "आपकी shipment में कोई बदलाव नहीं किया गया है। कृपया सहायता के लिए support से संपर्क करें।"
    ),
    SupportedLanguage.TAMIL: (
        "இந்த evaluation சூழலில் இந்த மாற்றத்தைச் சமர்ப்பிக்க முடியாது. "
        "உங்கள் சரக்கில் எந்த மாற்றமும் செய்யப்படவில்லை. உதவிக்கு ஆதரவு குழுவைத் தொடர்புகொள்ளவும்."
    ),
}

_PENDING_PROPOSAL_REPLIES: dict[SupportedLanguage, str] = {
    SupportedLanguage.ENGLISH: (
        "There is already a request awaiting your confirmation. "
        "Reply 'yes correct' to confirm that request, or say STOP to opt out. "
        "I will not replace it with a different request."
    ),
    SupportedLanguage.HINGLISH: (
        "Aapka ek request confirmation ka intezar kar raha hai. "
        "Uski pushti ke liye 'yes correct' likhein, ya opt out ke liye STOP likhein. "
        "Main usse kisi doosre request se replace nahi karunga/karungi."
    ),
    SupportedLanguage.HINDI: (
        "आपका एक अनुरोध पुष्टि की प्रतीक्षा में है। "
        "उसकी पुष्टि के लिए 'yes correct' लिखें या opt out करने के लिए STOP कहें। "
        "मैं इसे किसी दूसरे अनुरोध से नहीं बदलूँगा/बदलूँगी।"
    ),
    SupportedLanguage.TAMIL: (
        "உங்கள் ஒரு கோரிக்கை உறுதிப்படுத்தலுக்காக காத்திருக்கிறது. "
        "அதை உறுதிப்படுத்த 'yes correct' என்று பதிலளிக்கவும் அல்லது விலக STOP என்று கூறவும். "
        "அந்தக் கோரிக்கையை வேறு கோரிக்கையால் மாற்றமாட்டேன்."
    ),
}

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
    customer_reference_id: UUID
    brand_id: UUID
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
    pending_address_correction: AddressCorrectionWriteRequest | None = None
    pending_extraction: ConversationExtraction | None = None
    pending_proposal_id: UUID | None = None
    #: The action type of whichever of pending_reattempt/pending_address_correction
    #: is currently set (at most one is ever set at a time). None when neither is.
    pending_action_type: ActionType | None = None
    opted_out: bool = False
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
    """Bounded process-local evaluation state; never stores credentials."""

    def __init__(self) -> None:
        self._sessions: dict[UUID, _EvaluationSession] = {}
        self._lock = RLock()

    def _purge_expired(self, now: datetime) -> None:
        expired = [
            key for key, item in self._sessions.items() if now - item.created_at >= _EVALUATION_TTL
        ]
        for key in expired:
            self._sessions.pop(key, None)

    def create(self, session: _EvaluationSession) -> None:
        now = datetime.now(UTC)
        key = session.trusted_context.conversation_id
        with self._lock:
            self._purge_expired(now)
            if len(self._sessions) >= _MAX_EVALUATION_SESSIONS:
                raise EvaluationStoreFullError
            if key in self._sessions:
                raise ValueError("evaluation conversation already exists")
            self._sessions[key] = session

    @contextmanager
    def locked(self, conversation_id: UUID) -> Iterator[_EvaluationSession]:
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


def _contains_eval_keyword(text: str, keyword: str) -> bool:
    """Avoid matching short English time markers inside ordinary words."""
    if keyword in {"am", "pm"}:
        pattern = r"(?<![a-z0-9])[0-9]{1,2}[ ]*" + keyword + r"(?![a-z0-9])"
        return re.search(pattern, text) is not None
    if keyword.isascii():
        pattern = rf"(?<![a-z0-9]){re.escape(keyword)}(?![a-z0-9])"
        return re.search(pattern, text) is not None
    return keyword in text


def _extract_reattempt_date(text: str, now: datetime) -> date | None:
    lowered = text.casefold()
    today = _local_today(now)
    if any(_contains_eval_keyword(lowered, k) for k in _DAY_AFTER_KEYWORDS):
        candidate = today + timedelta(days=2)
    elif any(_contains_eval_keyword(lowered, k) for k in _TOMORROW_KEYWORDS):
        candidate = today + timedelta(days=1)
    elif any(_contains_eval_keyword(lowered, k) for k in _TODAY_KEYWORDS):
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
    if any(_contains_eval_keyword(lowered, k) for k in _MORNING_KEYWORDS):
        return ReattemptSlot.MORNING
    if any(_contains_eval_keyword(lowered, k) for k in _AFTERNOON_KEYWORDS):
        return ReattemptSlot.AFTERNOON
    if any(_contains_eval_keyword(lowered, k) for k in _EVENING_KEYWORDS):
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

    if (
        reason_code is NdrReasonCode.ADDRESS_ISSUE
        or any(k in lowered for k in _ADDRESS_KEYWORDS)
        or _PINCODE_6_RE.search(text)
    ):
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


def _has_pending_proposal(session: _EvaluationSession) -> bool:
    """Return whether any part of a proposal is present in session state."""
    return any(
        value is not None
        for value in (
            session.pending_reattempt,
            session.pending_address_correction,
            session.pending_extraction,
            session.pending_proposal_id,
            session.pending_action_type,
        )
    )


def _pending_proposal_state_is_consistent(session: _EvaluationSession) -> bool:
    """Fail closed unless the pending ID, action type and exact payload agree."""
    has_reattempt = session.pending_reattempt is not None
    has_address = session.pending_address_correction is not None
    has_any_state = _has_pending_proposal(session)
    if not has_any_state:
        return True
    if (
        session.pending_proposal_id is None
        or session.pending_action_type is None
        or session.pending_extraction is None
        or has_reattempt == has_address
    ):
        return False
    if session.pending_action_type is ActionType.REATTEMPT:
        return has_reattempt and not has_address
    if session.pending_action_type is ActionType.ADDRESS_CORRECTION:
        return has_address and not has_reattempt
    return False


def _clear_pending_proposal(session: _EvaluationSession) -> None:
    """Clear every in-memory field that belongs to the pending proposal."""
    session.pending_proposal_id = None
    session.pending_reattempt = None
    session.pending_address_correction = None
    session.pending_action_type = None
    session.pending_extraction = None


def _tms_reader(request: Request, api_key: SecretStr):
    """Create only the request-scoped, read-only start-time TMS client."""
    settings: Settings = request.app.state.settings
    factory = getattr(request.app.state, "evaluation_tms_client_factory", None)
    if factory is not None:
        return factory(base_url=settings.tms_base_url, api_key=api_key)
    return TmsClient(base_url=settings.tms_base_url, api_key=api_key)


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
    if not callable(resolver):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Trusted evaluation context is not configured.",
        )
    try:
        candidate_id = uuid4()
        result = resolver(awb=awb, ndr_record=record, conversation_id=candidate_id)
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
        or any(
            not isinstance(value, UUID) or value.int == 0
            for value in (
                result.tenant_id,
                result.customer_reference_id,
                result.brand_id,
                result.shipment_id,
            )
        )
        or not isinstance(result.allowed_action_types, frozenset)
        or not 0.0 <= result.minimum_confidence <= 1.0
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Trusted evaluation context is invalid.",
        )
    return result


def _persistence_identity(context: EvaluationTrustedContext) -> TrustedEvaluationIdentity:
    """Convert only server-resolved context into the typed persistence identity."""
    try:
        return TrustedEvaluationIdentity(
            tenant_id=context.tenant_id,
            customer_reference_id=context.customer_reference_id,
            brand_id=context.brand_id,
            shipment_id=context.shipment_id,
            conversation_id=context.conversation_id,
            allowed_action_types=context.allowed_action_types,
            tenant_writes_enabled=context.tenant_writes_enabled,
        )
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Trusted evaluation identity is invalid.",
        ) from None


def _initial_prompt(reason_code: NdrReasonCode, language: SupportedLanguage) -> str:
    templates = {
        NdrReasonCode.CUSTOMER_NOT_REACHABLE: ReplyTemplate.ASK_AVAILABILITY,
        NdrReasonCode.FUTURE_DELIVERY_REQUESTED: ReplyTemplate.ASK_REATTEMPT_DATE,
        NdrReasonCode.ADDRESS_ISSUE: ReplyTemplate.ASK_PINCODE,
        NdrReasonCode.CUSTOMER_REFUSED: ReplyTemplate.CLARIFY_REFUSAL,
        NdrReasonCode.COD_NOT_READY: ReplyTemplate.ASK_PREPAID_CHOICE,
    }
    return render_reply(templates[reason_code], language)


def _is_explicit_confirmation(value: str) -> bool:
    normalized = " ".join(value.casefold().split())
    normalized = re.sub(r"[.,!?؟،。]+", " ", normalized)
    normalized = " ".join(normalized.split())
    return normalized in _CONFIRMATIONS


def _safe_text_response(value: str) -> EvaluationTurnResponse:
    return (
        EvaluationTurnResponse(messages=[EvaluationMessage(text=value)])
        if value
        else EvaluationTurnResponse(messages=[])
    )


@router.post("/conversations", response_model=EvaluationStartResponse)
def start_evaluation_conversation(
    payload: EvaluationStartRequest,
    request: Request,
) -> EvaluationStartResponse:
    """Read one open NDR with a transient request key, then discard it."""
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
        reader = None
    # The request-scoped SecretStr is not copied into any object or provider.
    del payload

    try:
        if not isinstance(record.reason_code, str) or not record.reason_code.strip():
            raise ValueError("missing NDR reason code")
        reason_code = NdrReasonCode(record.reason_code)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The NDR reason code is not supported by the evaluation workflow.",
        ) from None

    trusted = _trusted_context(request, record.awb, record)
    opted_out = trusted.customer_opted_out or trusted.shipment_opted_out
    context = ConversationContext(
        reason_code=reason_code.value,
        status=ConversationStatus.CONTACT_PENDING,
        customer_opted_out=trusted.customer_opted_out,
        shipment_opted_out=trusted.shipment_opted_out,
        human_owner_active=trusted.human_owner_active,
        customer_has_replied=True,
        minimum_confidence=trusted.minimum_confidence,
        allowed_actions=frozenset(
            action_type
            for action_type in (ActionType.REATTEMPT, ActionType.ADDRESS_CORRECTION)
            if action_type in trusted.allowed_action_types
        ),
    )
    item = _EvaluationSession(
        context=context,
        trusted_context=trusted,
        awb=record.awb,
        language_hint=trusted.language_hint,
        created_at=datetime.now(UTC),
        opted_out=opted_out,
    )
    try:
        _session_store(request).create(item)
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
    """Evaluate one turn; durable proposals support REATTEMPT and ADDRESS_CORRECTION."""
    store = _session_store(request)
    input_hash = hashlib.sha256(payload.text.encode("utf-8")).hexdigest()
    try:
        with store.locked(conversation_id) as saved:
            if saved.last_input_hash == input_hash and saved.last_response is not None:
                return saved.last_response
            now = datetime.now(UTC)
            turn_language = _detect_eval_language(payload.text, saved.language_hint)
            saved.language_hint = turn_language

            if saved.opted_out or saved.closed_politely or saved.action_completed:
                response = EvaluationTurnResponse(messages=[])
                saved.last_input_hash, saved.last_response = input_hash, response
                return response

            dispatcher = getattr(request.app.state, "evaluation_action_dispatcher", None)
            if dispatcher is None:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Durable evaluation persistence is not configured.",
                )
            try:
                persistence_identity = _persistence_identity(saved.trusted_context)
            except HTTPException:
                raise

            # STOP is always first, durable and silent. It cannot invoke a TMS writer.
            if detect_opt_out(payload.text):
                try:
                    dispatcher.record_stop(
                        trusted_context=persistence_identity,
                        now=now,
                    )
                except Exception:
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail="Customer suppression could not be persisted safely.",
                    ) from None
                saved.opted_out = True
                _clear_pending_proposal(saved)
                saved.context = replace(
                    saved.context,
                    status=ConversationStatus.OPTED_OUT,
                    customer_opted_out=True,
                    customer_message="",
                )
                response = EvaluationTurnResponse(messages=[])
                saved.last_input_hash, saved.last_response = input_hash, response
                return response

            # A pending proposal locks the action slot. Only an explicit
            # confirmation of that exact action or STOP can advance the session.
            # Never classify a second action while an earlier proposal is pending.
            if _has_pending_proposal(saved):
                if not _pending_proposal_state_is_consistent(saved):
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail="The pending evaluation proposal state is inconsistent.",
                    )
                if not _is_explicit_confirmation(payload.text):
                    response = _safe_text_response(_PENDING_PROPOSAL_REPLIES[turn_language])
                    saved.last_input_hash, saved.last_response = input_hash, response
                    return response

                pending_action_type = saved.pending_action_type
                pending_proposal_id = saved.pending_proposal_id
                assert pending_action_type is not None
                assert pending_proposal_id is not None
                request_id = str(getattr(request.state, "request_id", "") or uuid4())
                try:
                    # The non-test path is intentionally blocked by the
                    # evaluation startup invariant (writes disabled + dry-run).
                    # This is a pre-existing dispatcher ceiling; do not bypass it.
                    result = dispatcher.confirm_proposal(
                        action_type=pending_action_type,
                        trusted_context=persistence_identity,
                        proposal_id=pending_proposal_id,
                        request_id=request_id,
                        now=now,
                    )
                except ActionIntentError as exc:
                    # The dispatcher rejects before mutating the proposal when
                    # runtime writes are disabled/dry-run. Keep pending state so
                    # the customer request is not falsely marked complete.
                    if str(exc) == "TMS writes are disabled by runtime configuration":
                        response = _safe_text_response(
                            _CONFIRMATION_BLOCKED_REPLIES[turn_language]
                        )
                        saved.last_input_hash, saved.last_response = input_hash, response
                        return response
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail="The confirmation could not be completed safely.",
                    ) from None
                except Exception:
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail="The confirmation could not be completed safely.",
                    ) from None

                if result.acknowledged and result.status is ActionStatus.ACCEPTED:
                    saved.action_completed = True
                    saved.context = replace(
                        saved.context,
                        status=ConversationStatus.RESOLVED,
                        customer_message="",
                    )
                    confirmed_replies = (
                        _REATTEMPT_CONFIRMED_REPLIES
                        if pending_action_type is ActionType.REATTEMPT
                        else _ADDRESS_CORRECTION_CONFIRMED_REPLIES
                    )
                    _clear_pending_proposal(saved)
                    response = _safe_text_response(confirmed_replies[turn_language])
                else:
                    terminal_statuses = {
                        ActionStatus.UNKNOWN_OUTCOME,
                        ActionStatus.REJECTED,
                        ActionStatus.HUMAN_REVIEW,
                        ActionStatus.CANCELLED,
                        ActionStatus.ACCEPTED,
                    }
                    if result.status in terminal_statuses:
                        saved.action_completed = True
                        saved.context = replace(
                            saved.context,
                            status=ConversationStatus.HUMAN_QUEUE,
                            customer_message="",
                        )
                        _clear_pending_proposal(saved)
                    response = _safe_text_response(
                        render_reply(ReplyTemplate.HUMAN_HANDOFF, turn_language)
                    )
                saved.last_input_hash, saved.last_response = input_hash, response
                return response

            # M3 deliberately uses only the deterministic, in-process classifier.
            # An app-state/provider interpreter is not an authorized M3 execution seam.
            action_label, det_extraction, addr_fields, has_bad_pin = _classify_deterministic_turn(
                payload.text,
                NdrReasonCode(saved.context.reason_code),
                turn_language,
                now,
            )
            if action_label == "close_politely":
                saved.closed_politely = True
                response = _safe_text_response(_CLOSE_POLITELY_REPLIES[turn_language])
                saved.last_input_hash, saved.last_response = input_hash, response
                return response
            if action_label == "no_promise":
                response = _safe_text_response(_NO_PROMISE_REPLIES[turn_language])
                saved.last_input_hash, saved.last_response = input_hash, response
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
                saved.last_input_hash, saved.last_response = input_hash, response
                return response
            # Durable evaluation actions are REATTEMPT and ADDRESS_CORRECTION.
            # Preserve the other deterministic reason paths as clarification
            # or human-handoff outcomes; never create prepaid/RTO Actions.
            if action_label == "address_update":
                if has_bad_pin:
                    response = _safe_text_response(_PINCODE_REJECTED_REPLIES[turn_language])
                elif addr_fields is None or addr_fields.pincode is None:
                    response = _safe_text_response(
                        render_reply(ReplyTemplate.ASK_PINCODE, turn_language)
                    )
                elif ActionType.ADDRESS_CORRECTION not in saved.context.allowed_actions:
                    # Brand/tenant policy has not enabled address correction for
                    # this conversation; never silently promote to a human-handoff
                    # that implies the agent will act -- ask for a human instead.
                    response = _safe_text_response(
                        render_reply(ReplyTemplate.HUMAN_HANDOFF, turn_language)
                    )
                else:
                    # NOTE: pincode validity here is a 6-digit format check only
                    # (AddressCorrectionWriteRequest's own constraint), not a
                    # carrier serviceability lookup. No TMS reader is available
                    # at this point in the conversation (the request-scoped key
                    # supplied at conversation-start is discarded immediately
                    # after the NDR read, by design -- see module docstring).
                    # A serviceability check is a tracked follow-up, not done here.
                    proposal = AddressCorrectionWriteRequest(
                        line1=addr_fields.address_line1 or "",
                        landmark=addr_fields.landmark or "",
                        city=addr_fields.city or "",
                        pincode=addr_fields.pincode,
                    )
                    proposal_id = uuid5(conversation_id, f"evaluation-proposal:{input_hash}")
                    source_id = uuid5(conversation_id, f"evaluation-source:{input_hash}")
                    redacted = redact_customer_text(
                        payload.text,
                        sensitive_values=(
                            saved.awb,
                            addr_fields.address_line1,
                            addr_fields.landmark,
                            addr_fields.city,
                            addr_fields.pincode,
                        ),
                    )
                    try:
                        dispatcher.record_proposal(
                            action_type=ActionType.ADDRESS_CORRECTION,
                            trusted_context=persistence_identity,
                            proposal_id=proposal_id,
                            source_message_id=source_id,
                            proposal_payload=proposal.model_dump(mode="json", exclude_none=True),
                            redacted_message=redacted.value,
                            now=now,
                        )
                    except Exception:
                        raise HTTPException(
                            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="The address-correction proposal could not be persisted safely.",
                        ) from None
                    saved.pending_reattempt = None
                    saved.pending_address_correction = proposal
                    saved.pending_action_type = ActionType.ADDRESS_CORRECTION
                    saved.pending_extraction = det_extraction
                    saved.pending_proposal_id = proposal_id
                    saved.context = replace(
                        saved.context,
                        status=ConversationStatus.AWAITING_CONFIRMATION,
                        customer_message="",
                    )
                    response = _safe_text_response(
                        render_reply(ReplyTemplate.CONFIRM_ADDRESS_CORRECTION, turn_language)
                    )
                saved.last_input_hash, saved.last_response = input_hash, response
                return response
            if action_label == "prepaid":
                response = _safe_text_response(
                    render_reply(ReplyTemplate.HUMAN_HANDOFF, turn_language)
                )
                saved.last_input_hash, saved.last_response = input_hash, response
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
                    response = _safe_text_response(
                        render_reply(ReplyTemplate.HUMAN_HANDOFF, turn_language)
                    )
                saved.last_input_hash, saved.last_response = input_hash, response
                return response
            if action_label == "clarify":
                template = {
                    NdrReasonCode.CUSTOMER_NOT_REACHABLE: ReplyTemplate.ASK_AVAILABILITY,
                    NdrReasonCode.FUTURE_DELIVERY_REQUESTED: ReplyTemplate.ASK_REATTEMPT_DATE,
                    NdrReasonCode.ADDRESS_ISSUE: ReplyTemplate.ASK_PINCODE,
                    NdrReasonCode.CUSTOMER_REFUSED: ReplyTemplate.CLARIFY_REFUSAL,
                    NdrReasonCode.COD_NOT_READY: ReplyTemplate.ASK_PREPAID_CHOICE,
                }[NdrReasonCode(saved.context.reason_code)]
                response = _safe_text_response(render_reply(template, turn_language))
                saved.context = replace(
                    saved.context,
                    status=ConversationStatus.NEEDS_CLARIFICATION,
                    customer_message="",
                )
                saved.last_input_hash, saved.last_response = input_hash, response
                return response
            interpreter: EvaluationInterpreter = _StoredExtractionInterpreter(det_extraction)
            context = replace(saved.context, customer_message=payload.text)
            turn = process_customer_turn(
                context,
                payload.text,
                interpreter=interpreter,
                language_hint=turn_language.value,
                sensitive_values=(saved.awb,),
                now=now,
            )
            decision = turn.decision
            next_status = decision.next_status or turn.state_transition_to or saved.context.status

            if decision.suppress_outbound:
                # A non-literal/model-inferred STOP suppresses this evaluation
                # conversation only; it never creates a provider write.
                saved.opted_out = True
                _clear_pending_proposal(saved)
                saved.context = replace(
                    saved.context,
                    status=ConversationStatus.OPTED_OUT,
                    customer_opted_out=True,
                    customer_message="",
                )
                response = EvaluationTurnResponse(messages=[])
            elif decision.kind is DecisionKind.AWAIT_CUSTOMER_CONFIRMATION:
                if (
                    decision.proposed_action is ActionType.REATTEMPT
                    and turn.extraction is not None
                    and turn.extraction.fields.reattempt_date is not None
                    and turn.extraction.fields.reattempt_slot is not None
                ):
                    proposal = ReattemptWriteRequest(
                        date=turn.extraction.fields.reattempt_date,
                        slot=turn.extraction.fields.reattempt_slot.value,
                    )
                    proposal_id = uuid5(conversation_id, f"evaluation-proposal:{input_hash}")
                    source_id = uuid5(conversation_id, f"evaluation-source:{input_hash}")
                    redacted = redact_customer_text(
                        payload.text,
                        sensitive_values=(saved.awb,),
                    )
                    try:
                        dispatcher.record_reattempt_proposal(
                            trusted_context=persistence_identity,
                            proposal_id=proposal_id,
                            source_message_id=source_id,
                            proposal_payload=proposal.model_dump(mode="json", exclude_none=True),
                            redacted_message=redacted.value,
                            now=now,
                        )
                    except Exception:
                        raise HTTPException(
                            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="The reattempt proposal could not be persisted safely.",
                        ) from None
                    saved.pending_address_correction = None
                    saved.pending_reattempt = proposal
                    saved.pending_action_type = ActionType.REATTEMPT
                    saved.pending_extraction = turn.extraction
                    saved.pending_proposal_id = proposal_id
                saved.context = replace(
                    saved.context,
                    status=next_status,
                    customer_message="",
                )
                response = _safe_text_response(turn.reply_text)
            else:
                saved.context = replace(
                    saved.context,
                    status=next_status,
                    customer_message="",
                )
                response = _safe_text_response(turn.reply_text)

            saved.last_input_hash, saved.last_response = input_hash, response
            return response
    except KeyError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Evaluation conversation was not found or has expired.",
        ) from None