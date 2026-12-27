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
CLEAR_CONTENT_CLASSIFICATION = "CLEAR"

_ADDRESS_MARKER_PATTERNS = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        # Explicit English address/home/delivery language.
        r"\\b(?:address|delivery\\s+address|postal\\s+address|residential\\s+address)\\b",
        r"\\b(?:deliver\\s+to|drop\\s+at|send\\s+to\\s+my|my\\s+(?:home|house)\\s+address)\\b",
        r"\\b(?:house|flat|door|plot|apartment|building)\\s*(?:no\\.?|number|#)\\s*[a-z0-9/-]+\\b",
        # Hinglish / Roman-Hindi house and locality markers.
        r"\\b(?:mera|mere|meri)\\s+(?:ghar|makaan|makan|pata|address)\\b",
        r"\\bghar\\s*(?:ka\\s*)?(?:pata|no\\.?|number)\\b",
        r"\\b(?:makaan|makan|gali|galli|sadak|marg)\\b",
        # Romanized Telugu and Tamil address markers, including code-switching.
        r"\\b(?:naa|maa|mana)\\s+(?:illu|intiki|address|chirunama)\\b",
        r"\\b(?:illu|intiki|inti\\s+(?:no|number)|veedhi|veethi|veedi|roaddu|theru|theroo|salai|veedu|veetu)\\b",
        # Street/locality suffixes catch address-shaped strings without a PIN or phone.
        r"\\b(?:street|st\\.?|road|rd\\.?|lane|ln\\.?|nagar|colony|palem|peta|cross|layout)\\b",
        # Hindi script.
        r"(?:पता|मकान|घर|सड़क|मार्ग|गली|नगर|कॉलोनी|प्लॉट|फ्लैट|दरवाज़ा|दरवाजा|पिनकोड)",
        # Tamil script.
        r"(?:முகவரி|வீடு|வீட்டு|தெரு|சாலை|நகர்|காலனி|குடியிருப்பு|கதவு)",
        # Telugu script — includes the marker families missing from the prior redactor.
        r"(?:చిరునామా|ఇల్లు|ఇంటి|గృహం|వీధి|రోడ్డు|నగర్|కాలనీ|ప్లాట్|ఫ్లాట్|డోర్|పిన్\\s*కోడ్)",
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
