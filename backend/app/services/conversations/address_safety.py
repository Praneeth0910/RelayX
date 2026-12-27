"""Conservative local screening for address-bearing customer chat input.

This detector is an upstream privacy guard, not a general-purpose address parser.
It returns only a classification and never returns or logs matched text. Unknown
scripts and malformed inputs fail closed to the same fixed placeholder path.
"""

from __future__ import annotations

import re
import unicodedata

ADDRESS_CONTENT_PLACEHOLDER = "[ADDRESS_CONTENT_WITHHELD]"
ADDRESS_CONTENT_CLASSIFICATION = "ADDRESS_BLOCKED"
ADDRESS_HANDOFF_MESSAGE_INTENT = "ADDRESS_BLOCKED_HANDOFF"
ADDRESS_BLOCKED_HANDOFF_MESSAGES = {
    "en": "For your privacy, please do not share address details in this chat. Our support team will review your delivery safely.",
    "hi": "आपकी गोपनीयता के लिए, कृपया इस चैट में पता साझा न करें। हमारी सहायता टीम आपकी डिलीवरी की सुरक्षित रूप से समीक्षा करेगी।",
    "hinglish": "Aapki privacy ke liye please is chat mein address details share na karein. Hamari support team aapki delivery ko safely review karegi.",
    "ta": "உங்கள் தனியுரிமைக்காக, இந்த உரையாடலில் முகவரி விவரங்களைப் பகிர வேண்டாம். எங்கள் ஆதரவுக் குழு உங்கள் டெலிவரியை பாதுகாப்பாக பரிசீலிக்கும்.",
    "te": "మీ గోప్యత కోసం, ఈ చాట్‌లో చిరునామా వివరాలను పంచుకోవద్దు. మా సహాయ బృందం మీ డెలివరీని సురక్షితంగా పరిశీలిస్తుంది.",
}
ADDRESS_BLOCKED_HANDOFF_REPLIES = tuple(ADDRESS_BLOCKED_HANDOFF_MESSAGES.values())


def detect_address_handoff_language(value: str, preferred_language: str | None = None) -> str:
    """Derive a safe static-handoff language from Unicode script or known transliteration."""
    normalized = unicodedata.normalize("NFKC", value).casefold()
    for character in normalized:
        if not character.isalpha():
            continue
        name = unicodedata.name(character, "")
        if "TELUGU" in name:
            return "te"
        if "TAMIL" in name:
            return "ta"
        if "DEVANAGARI" in name:
            return "hi"
    if re.search(
        r"\b(?:naa|maa|mana)\s+(?:illu|intiki|chirunama)\b|\b(?:inti|veedhi|veethi|veedi|roaddu)\b",
        normalized,
    ):
        return "te"
    if re.search(r"\b(?:veetu|theru|theroo|salai|mugavari)\b", normalized):
        return "ta"
    if preferred_language in ADDRESS_BLOCKED_HANDOFF_MESSAGES:
        return preferred_language
    return "en"


def address_blocked_handoff_message(language: str | None) -> str:
    """Return one fixed approved string; never interpolate screened customer text."""
    if isinstance(language, str):
        normalized = language.strip().casefold()
        aliases = {
            "english": "en",
            "hindi": "hi",
            "hinglish": "hinglish",
            "tamil": "ta",
            "telugu": "te",
        }
        key = aliases.get(normalized, normalized)
        if key in ADDRESS_BLOCKED_HANDOFF_MESSAGES:
            return ADDRESS_BLOCKED_HANDOFF_MESSAGES[key]
    return ADDRESS_BLOCKED_HANDOFF_MESSAGES["en"]


CLEAR_CONTENT_CLASSIFICATION = "CLEAR"

_ADDRESS_MARKER_PATTERNS = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        # Explicit English address/home/delivery language.
        r"\b(?:address|delivery\s+address|postal\s+address|residential\s+address)\b",
        r"\b(?:deliver\s+to|drop\s+at|send\s+to\s+my|my\s+(?:home|house)\s+address)\b",
        r"\b(?:house|flat|door|plot|apartment|building)\s*(?:no\.?|number|#)\s*[a-z0-9/-]+\b",
        r"\b(?:h\.?\s*no|d\.?\s*no|door\s*no|flat\s*no|plot\s*no)\s*[:#-]?\s*[a-z0-9/-]+\b",
        r"\b(?:house|flat|door|plot|apartment|building)\s+(?:no\.?\s*)?[0-9][a-z0-9/-]*\b",
        # Address-shaped unit/locality strings often omit the word address.
        r"\b(?:flat|apt|apartment|block|tower|wing|building|floor|unit)\s+[a-z0-9-]+(?:\s*,\s*[a-z][a-z -]+){1,2}",
        r"\b\d+(?:st|nd|rd|th)\s+floor\b",
        r"\b(?:near|opposite|opp\.?|behind|beside|next\s+to)\s+(?:the\s+)?[a-z][a-z -]+,\s*[a-z][a-z -]+",
        # Address-shaped location clauses embedded in ordinary conversation.
        # The locality itself is not enough: require a location-intent verb/preposition
        # immediately before the numbered street/locality tuple. This catches wrapped
        # disclosures without treating generic nearby-place discussion as an address.
        r"\b(?:come|go|deliver|drop|send|bring|reach|meet|wait|stay|live|reside|be|am|is|are|was|were|m|located|situated)(?:s|ed|ing)?\s+(?:(?:me|us|you|him|her|them|there)\s+)?(?:to|at|near|opposite|behind|beside|in)\s+#?\d{1,5}(?:[-/]\d{1,4})?\s+[a-z][a-z-]*(?:\s+[a-z][a-z-]*){0,2}\s*,\s*[a-z][a-z-]*(?:\s+[a-z][a-z-]*){0,1}\b",
        # Direct "visit [house number]" and address-shaped localities without a comma.
        r"\bvisit\s+#?\d{1,5}(?:[-/]\d{1,4})?\s+[a-z][a-z-]*(?:\s+[a-z][a-z-]*){0,1}\s*,\s*[a-z][a-z-]*(?:\s+[a-z][a-z-]*){0,1}\b",
        r"\b(?:come|go|deliver|drop|send|bring|reach|meet|wait|stay|live|reside|be|am|is|are|was|were|m|located|situated)(?:s|ed|ing)?\s+(?:(?:me|us|you|him|her|them|there)\s+)?(?:to|at|near|opposite|behind|beside|in)\s+(?!temples?\b|schools?\b|markets?\b|hospitals?\b|parks?\b|stations?\b|churches?\b|mosques?\b)\s+#?\d{1,5}(?:[-/]\d{1,4})?\s+[a-z][a-z-]*(?:\s+[a-z][a-z-]*){0,1}\s+[a-z][a-z-]*(?:\s+[a-z][a-z-]*){0,1}\b",
        # Natural-language residence disclosures and place-relative delivery locations.
        r"\b(?:i|we)\s+(?:live|stay|reside)\s+(?:in|at|near|opposite|behind|beside)\s+[a-z][a-z -]{2,50}(?:,\s*[a-z][a-z -]+|\s+in\s+[a-z][a-z -]+)?\b",
        r"\bmy\s+(?:building|apartment|flat|residence|house|home)\s+(?:is|called)\s+[a-z][a-z -]{2,50}(?:,\s*[a-z][a-z -]+|\s+in\s+[a-z][a-z -]+)?\b",
        r"^\s*(?:near|behind|beside|opposite|opp\.?)\s+(?:the\s+)?(?:temple|school|government\s+school|govt\s+school|church|mosque|hospital|bus\s+stand|railway\s+station|market|park|post\s+office)\s+(?:in\s+)?[a-z][a-z -]{2,40}\s*$",
        r"^\s*(?:near|behind|beside|opposite|opp\.?|at)\s+[a-z][a-z -]{2,40}\s+(?:apartment|apartments|enclave|heights|residency|residences|villas?|towers?|colony|nagar|layout)\s*(?:,?\s+[a-z][a-z -]+)?\s*$",
        r"^\s*[a-z][a-z -]{2,40}\s+(?:apartment|apartments|enclave|heights|residency|residences|villas?|towers?|colony|nagar|layout)(?:,\s*|\s+in\s+)[a-z][a-z -]+\s*$",
        r"^\s*block\s+[a-z0-9]+\s+[a-z][a-z -]{2,35}\s+(?:heights|enclave|apartment|residency|nagar|colony)\s+[a-z][a-z -]+\s*$",
        r"^\s*(?:first|second|third|fourth|\d+(?:st|nd|rd|th))\s+floor\s+in\s+[a-z][a-z -]{2,40}\s+(?:enclave|heights|apartments?|residency|residences)\s*$",
        r"^\s*#?\d{1,5}(?:[-/]\d{1,4})?\s+[a-z][a-z -]+,\s*[a-z][a-z -]+(?:\s*,\s*[a-z][a-z -]+)?\s*$",
        r"^\s*#?\d{1,5},\s*[a-z][a-z -]+,\s*[a-z][a-z -]+(?:\s*,\s*[a-z][a-z -]+)?\s*$",
        # Hinglish / Roman-Hindi house and locality markers.
        r"\b(?:mera|mere|meri)\s+(?:ghar|makaan|makan|pata|address)\b",
        r"\bghar\s*(?:ka\s*)?(?:pata|no\.?|number)\b",
        r"\b(?:makaan|makan|gali|galli|sadak|marg)\b",
        # Romanized Telugu and Tamil address markers, including code-switching.
        r"\b(?:naa|maa|mana)\s+(?:illu|intiki|address|chirunama)\b",
        r"\b(?:illu|intiki|inti\s+(?:no|number)|veedhi|veethi|veedi|roaddu|theru|theroo|salai|veedu|veetu)\b",
        # Street/locality suffixes catch address-shaped strings without a PIN or phone.
        r"\b(?:street|st\.?|road|rd\.?|lane|ln\.?|nagar|colony|palem|peta|cross|layout)\b",
        # Hindi script.
        r"(?:पता|मकान|घर|सड़क|मार्ग|गली|नगर|कॉलोनी|प्लॉट|फ्लैट|दरवाज़ा|दरवाजा|पिनकोड)",
        # Tamil script.
        r"(?:முகவரி|வீடு|வீட்டு|தெரு|சாலை|நகர்|காலனி|குடியிருப்பு|கதவு)",
        # Telugu script — includes the marker families missing from the prior redactor.
        r"(?:చిరునామా|ఇల్లు|ఇంటి|గృహం|వీధి|రోడ్డు|నగర్|కాలనీ|ప్లాట్|ఫ్లాట్|డోర్|పిన్\s*కోడ్)",
    )
)

_SUPPORTED_SCRIPT_NAMES = ("LATIN", "DEVANAGARI", "TAMIL", "TELUGU")


def contains_address_content(value: object) -> bool:
    """Return True for address-bearing or uncertain customer text.

    PIN/phone/email or numeric patterns are intentionally not sufficient on
    their own. A lexical/address marker or an unsupported alphabetic script is
    required. The function exposes no match, span, token, or source substring.
    """

    if not isinstance(value, str) or not value.strip():
        return True

    normalized = unicodedata.normalize("NFKC", value).casefold()
    if any(pattern.search(normalized) is not None for pattern in _ADDRESS_MARKER_PATTERNS):
        return True

    # The pilot detector explicitly understands Latin, Devanagari, Tamil and
    # Telugu. Unknown scripts are quarantined rather than sent to a model.
    for character in normalized:
        if not character.isalpha():
            continue
        name = unicodedata.name(character, "")
        if not any(script in name for script in _SUPPORTED_SCRIPT_NAMES):
            return True

    return False
