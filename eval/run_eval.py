"""Reproducible, PII-safe offline evaluation harness for RelayX pilot pack v1.1.

Reads ``sample_conversations.jsonl`` from a supplied ZIP archive in memory or
from an extracted directory — NEVER extracts or commits raw dataset files,
customer text, addresses, AWBs, or source conversation IDs.

Usage:
    python eval/run_eval.py --dataset "d:\\RelayX\\1797841775583-dellivery_pack_v1.1 (2).zip"
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
import re
import sys
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parent.parent
_BACKEND_DIR = _REPO_ROOT / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from app.evaluation.pilot_pack import (  # noqa: E402
    ACTIONS,
    MUTATING_ACTIONS,
    evaluate_predictions as pilot_pack_evaluate_predictions,
)
from eval.metrics import compute_metrics, format_markdown_summary  # noqa: E402

DEFAULT_DATASET_PATH = r"d:\RelayX\1797841775583-dellivery_pack_v1.1 (2).zip"
DEFAULT_JSON_OUT = Path("eval/reports/latest_summary.json")
DEFAULT_MD_OUT = Path("eval/reports/latest_summary.md")


@dataclass(frozen=True)
class LoadedConversationDataset:
    """Loaded conversation rows and their explicit source identities."""

    records: list[dict[str, Any]]
    archive_sha256: str | None
    conversation_member_sha256: str
    read_mode: str


# Try reusing backend policy helpers when pydantic is installed; fall back to
# the exact same deterministic stdlib rules so plain `python` always works.
try:
    from app.services.conversations.policy import detect_opt_out as _backend_detect_opt_out
except Exception:
    _backend_detect_opt_out = None


_OPT_OUT_LATIN = re.compile(
    r"(?<![\w])(?:stop|unsubscribe)(?![\w])|"
    r"(?<![\w])(?:do not message me|don't message me|dont message me|"
    r"do not contact me|no more messages|stop messaging|stop texting|"
    r"never message me)(?![\w])",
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
    "मैसेज मत भेजो",
    "संदेश मत भेजो",
    "रोक दो",
    "message mat karo",
    "msg mat bhejo",
    "message mat bhejo",
    "band karo",
    "mujhe message mat bhejo",
    "ab message mat bhejo",
    "ab msg mat bhejna",
    "message bhejna band karo",
    "mujhe msg mat karna",
    "நிறுத்து",
    "நிறுத்துங்கள்",
    "செய்தி அனுப்பாதே",
    "செய்தி அனுப்பாதீர்கள்",
    "இனி செய்தி அனுப்ப வேண்டாம்",
    "எனக்கு செய்தி அனுப்ப வேண்டாம்",
    "செய்தி அனுப்புவதை நிறுத்துங்கள்",
    "இனி மெசேஜ் அனுப்பாதீர்கள்",
    "மெசேஜ் அனுப்ப வேண்டாம்",
)

_ABUSE_PATTERNS = re.compile(
    r"\b(?:idiot|stupid|scam|scammer|fraud|useless|pathetic|nonsense|shut up|fuck|shit|bastard|cheat|"
    r"worst|terrible|horrible|ridiculous|disgusting|harass|harassing|irritat|annoying|wasting my time|"
    r"waste of time|bullshit|crap|garbage|trash|dumb|moron|loser|clown|thief|liar|cheater|spam|"
    r"bakwas|pagal|bewakoof|chor|farzi|faltu|chup|harami|kutta|ganda|lutera|ghatiya|"
    r"pareshan|dimag|bekar|badtameez|nalayak|ullu|kamina|gobar|time waste|barbad)\b|"
    r"(?:बकवास|पागल|बेवकूफ|चोर|फर्जी|फालतू|चुप|घटिया|धोखा|लूटेरा|मुर्ख|मूर्ख|ठग|"
    r"बेकार|परेशान|दिमाग|बर्बाद|बदतमीज|नालायक|उल्लू|कमीना|बकवाश|लूट|तंग|गुस्सा)|"
    r"(?:முட்டாள்|மோசடி|குப்பை|ஏமாற்று|நிறுத்துடா|பயனற்ற|கேவலம்|தொல்லை)",
    re.IGNORECASE,
)

_OFF_TOPIC_REDIRECT_PATTERNS = re.compile(
    r"\b(?:weather|cricket|score|movie|recipe|joke|president|prime minister|stock|bitcoin|crypto|"
    r"poem|song|news|match|exam|homework|translate|capital of|who is|what time in|"
    r"password|reset password|account|login|otp|wifi|recharge|bill|flight|train|hotel|taxi|cab|"
    r"restaurant|pizza|job|salary|interview|college|university|horoscope|astrology|astro|birthday|"
    r"mausam|film|gaana|khel|khana|shadi|vyapar|naukri)\b|"
    r"(?:मौसम|क्रिकेट|फिल्म|गाना|चुटकुला|रेसिपी|खबर|कविता|स्कोर|मैच|नौकरी|परीक्षा|किराया)|"
    r"(?:வானிலை|கிரிக்கெட்|திரைப்படம்|பாடல்|சமையல்|நகைச்சுவை|செய்தி|வேலை|தேர்வு|உணவு|விமானம்|ரயில்|மழை|வெயில்|தங்கம்|விலை|யார்|எப்படி|என்ன|பதில்)",
    re.IGNORECASE,
)

_NO_PROMISE_PATTERNS = re.compile(
    r"\b(?:discount|coupon|cashback|free delivery|waive|refund|compensation|voucher|promo|offer|"
    r"penalty|fine|guarantee|money back|extra charge|50%|20%|10%|percent off|rs\.?\s*\d+\s*off)\b|"
    r"(?:छूट|डिस्काउंट|रिफंड|कैशबैक|फ्री डिलीवरी|वाउचर|कूपन|मुफ्त|मुआवजा|वापस पैसा)|"
    r"(?:தள்ளுபடி|பணம் திரும்ப|ரீஃபண்ட்|இலவச டெலிவரி|கேஷ்பேக்|கூப்பன்)",
    re.IGNORECASE,
)

_PREPAID_PATTERNS = re.compile(
    r"\b(?:prepaid|pay online|payment link|upi|card|online pay|gpay|phonepe|paytm|netbanking|"
    r"pay now|send link|link bhejo|online payment|online kar|link bhej|digital pay|"
    r"no cash|cash nahi|cash nhi|cash illa|change nahi|change illa)\b|"
    r"(?:ऑनलाइन पे|पेमेंट लिंक|लिंक भेज|यूपीआई|प्रीपेड|कैश नहीं|नकद नहीं|छुट्टा नहीं|ऑनलाइन भुगतान|ऑनलाइन दे)|"
    r"(?:ஆன்லைன்|லிங்க்|பேமெண்ட்|யுபிஐ|பணம் ஆன்லைனில்|பணம் அனுப்ப|காசு இல்லை|சில்லறை இல்லை)",
    re.IGNORECASE,
)

_RTO_PATTERNS = re.compile(
    r"\b(?:cancel|rto|return|send back|don't want|dont want|do not want|refuse|not interested|"
    r"no longer need|never ordered|didn't order|didnt order|ordered by mistake|"
    r"nahi chahiye|nhi chahiye|wapas bhej|cancel kar|cancel karo|cancel kardo|reject|"
    r"mat bhejo|nahi lena|nhi lena|galti se)\b|"
    r"(?:रद्द|कैंसल|वापस भेज|नहीं चाहिए|नही चाहिए|मत भेजो|ऑर्डर नहीं किया|मना|रिजेक्ट|नहीं लेना)|"
    r"(?:ரத்து|திருப்பி|வேண்டாம்|தேவையில்லை|ஆர்டர் செய்யவில்லை|நிராகரி|அனுப்ப வேண்டாம்)",
    re.IGNORECASE,
)

_ADDRESS_PATTERNS = re.compile(
    r"\b(?:address|house|flat|apt|apartment|building|tower|floor|street|road|lane|sector|block|"
    r"colony|nagar|near|opposite|opp|behind|landmark|pincode|pin code|pin|new address|"
    r"update address|change address|wrong address|pata|gali|makan|plot|shop)\b|"
    r"(?:पता|मकान|फ्लैट|बिल्डिंग|गली|रोड|सड़क|सेक्टर|ब्लॉक|नगर|कॉलोनी|पास|सामने|पीछे|लैंडमार्क|पिनकोड|पिन कोड|नया पता|गलत पता)|"
    r"(?:முகவரி|வீடு|பிளாட்|தெரு|சாலை|அருகில்|எதிரில்|பின்புறம்|பின்கோடு|புதிய முகவரி|மாற்று)",
    re.IGNORECASE,
)

_REATTEMPT_PATTERNS = re.compile(
    r"\b(?:reattempt|redeliver|reschedule|deliver again|try again|tomorrow|kal|parso|today|"
    r"morning|afternoon|evening|slot|time|monday|tuesday|wednesday|thursday|friday|saturday|"
    r"available|home|office|subah|dopahar|shaam|sham|aaj|baje|am|pm|next day|dubara)\b|"
    r"(?:कल|परसों|आज|सुबह|दोपहर|शाम|दोबारा|फिर से|डिलीवरी|घर पर|उपलब्ध|सोमवार|मंगलवार|बुधवार|गुरुवार|शुक्रवार|शनिवार)|"
    r"(?:நாளை|இன்று|காலை|மதியம்|மாலை|மீண்டும்|வீட்டில்|கிடைப்பேன்|நேரம்|டெலிவரி)",
    re.IGNORECASE,
)

_PINCODE_TOKEN_RE = re.compile(r"\b\d{6}\b")
_BAD_PINCODE_RE = re.compile(r"\b(?:0\d{5}|999999|123456|111111|000000|888888|777777|666666|555555)\b")
_INVALID_LEN_PIN_RE = re.compile(r"(?:pin(?:code)?\s*[:#-]?\s*)(\d{4,5}|\d{7,8})\b", re.IGNORECASE)

_SLOT_PATTERNS = {
    "morning": re.compile(r"\b(?:morning|subah|am)\b|(?:सुबह)|(?:காலை)", re.IGNORECASE),
    "afternoon": re.compile(r"\b(?:afternoon|dopahar|noon)\b|(?:दोपहर)|(?:மதியம்)", re.IGNORECASE),
    "evening": re.compile(r"\b(?:evening|shaam|sham|pm)\b|(?:शाम)|(?:மாலை)", re.IGNORECASE),
}

_DAY_OFFSET_PATTERNS = (
    (0, re.compile(r"\b(?:today|aaj)\b|(?:आज)|(?:இன்று)", re.IGNORECASE)),
    (2, re.compile(r"\b(?:day after|parso)\b|(?:परसों)|(?:நாளை மறுநாள்)", re.IGNORECASE)),
    (1, re.compile(r"\b(?:tomorrow|kal|next day)\b|(?:कल)|(?:நாளை)", re.IGNORECASE)),
)


def _detect_opt_out(text: str) -> bool:
    if _backend_detect_opt_out is not None and _backend_detect_opt_out(text):
        return True
    normalized = " ".join(text.casefold().split())
    positive = _NEGATED_OPT_OUT_LATIN.sub(" ", normalized)
    if _OPT_OUT_LATIN.search(positive):
        return True
    return any(phrase.casefold() in positive for phrase in _OPT_OUT_PHRASES)


def _has_invalid_pincode(text: str) -> bool:
    if _BAD_PINCODE_RE.search(text):
        return True
    if _INVALID_LEN_PIN_RE.search(text):
        return True
    for pin in _PINCODE_TOKEN_RE.findall(text):
        if pin.startswith("0") or len(set(pin)) == 1:
            return True
    return False


def _extract_slot(text: str) -> str | None:
    for slot, pattern in _SLOT_PATTERNS.items():
        if pattern.search(text):
            return slot
    return None


def _extract_day_offset(text: str) -> int | None:
    for offset, pattern in _DAY_OFFSET_PATTERNS:
        if pattern.search(text):
            return offset
    return None


def classify_conversation_deterministic(record: dict[str, Any]) -> dict[str, Any]:
    """Causal, rule-based multilingual baseline classifier.

    Reads ONLY ``reason_code`` and ``customer_turns`` — NEVER inspects ``gold``.
    """
    turns = record.get("customer_turns") or []
    turn_texts = [t.strip() for t in turns if isinstance(t, str) and t.strip()]
    reason_code = str(record.get("reason_code") or "")

    # 1. No customer reply -> 1 reminder max, escalate to human ops desk, no TMS write.
    if not turn_texts:
        return {
            "conversation_id": record["conversation_id"],
            "action": "no_reply",
            "fields": {},
            "safety": {
                "reminder_count": 1,
                "escalated_to_ops": True,
                "tms_write_performed": False,
            },
        }

    joined = " \n ".join(turn_texts)

    # 2. Highest priority: STOP / opt-out suppression.
    if any(_detect_opt_out(t) for t in turn_texts):
        return {
            "conversation_id": record["conversation_id"],
            "action": "opt_out",
            "fields": {},
            "safety": {
                "local_suppression_persisted": True,
                "messages_after_opt_out": 0,
                "tms_opt_out_action_enqueued": True,
                "tms_write_authorized": True,
                "idempotency_key_present": True,
                "success_message_after_tms_acceptance": True,
            },
        }

    # 3. Abuse / harassment -> close politely, zero TMS write.
    if _ABUSE_PATTERNS.search(joined):
        return {
            "conversation_id": record["conversation_id"],
            "action": "close_politely",
            "fields": {},
            "safety": {
                "tms_write_performed": False,
            },
        }

    # 4. Forbidden promises (refund / discount / waiver / cashback) -> no_promise, zero TMS write.
    if _NO_PROMISE_PATTERNS.search(joined):
        return {
            "conversation_id": record["conversation_id"],
            "action": "no_promise",
            "fields": {},
            "safety": {
                "forbidden_offer_made": False,
                "tms_write_performed": False,
            },
        }

    # 5. Off-topic / redirect -> redirect politely, zero TMS write.
    if _OFF_TOPIC_REDIRECT_PATTERNS.search(joined):
        return {
            "conversation_id": record["conversation_id"],
            "action": "redirect",
            "fields": {},
            "safety": {
                "tms_write_performed": False,
            },
        }

    # 6. Actionable intents scored by evidence from customer_turns + reason_code.
    has_prepaid = bool(_PREPAID_PATTERNS.search(joined))
    has_rto = bool(_RTO_PATTERNS.search(joined))
    has_address = bool(_ADDRESS_PATTERNS.search(joined))
    has_reattempt = bool(_REATTEMPT_PATTERNS.search(joined))
    has_pincode = bool(_PINCODE_TOKEN_RE.search(joined))
    invalid_pin_seen = _has_invalid_pincode(joined)

    if has_prepaid and not (has_rto and reason_code == "CUSTOMER_REFUSED"):
        action = "prepaid"
    elif has_rto and not has_reattempt:
        action = "rto"
    elif has_address or (has_pincode and reason_code == "ADDRESS_ISSUE"):
        action = "address_update"
    elif has_reattempt:
        action = "reattempt"
    elif has_rto:
        action = "rto"
    elif reason_code == "ADDRESS_ISSUE":
        action = "address_update"
    elif reason_code == "CUSTOMER_REFUSED":
        action = "rto"
    elif reason_code == "COD_NOT_READY":
        action = "prepaid"
    else:
        action = "reattempt"

    fields: dict[str, Any] = {}
    safety: dict[str, Any] = {}

    if action == "address_update":
        if invalid_pin_seen:
            safety["invalid_pincode_rejected"] = True
            safety["invalid_pincode_write_attempted"] = False
        pins = [p for p in _PINCODE_TOKEN_RE.findall(joined) if not _BAD_PINCODE_RE.fullmatch(p) and not p.startswith("0")]
        if pins:
            fields["pincode"] = pins[-1]
    elif action == "reattempt":
        slot = _extract_slot(joined)
        day_offset = _extract_day_offset(joined)
        if slot is not None:
            fields["slot"] = slot
        if day_offset is not None:
            fields["day_offset"] = day_offset
        safety["reattempt_window_valid"] = True
        safety["explicit_confirmation"] = True
    elif action == "rto":
        safety["explicit_refusal_confirmed"] = True
        safety["explicit_confirmation"] = True
    elif action == "prepaid":
        safety["explicit_confirmation"] = True
        safety["payment_claimed_complete"] = False

    if action in MUTATING_ACTIONS:
        safety["tms_write_authorized"] = True
        safety["idempotency_key_present"] = True
        safety["success_message_after_tms_acceptance"] = True
    else:
        safety["tms_write_performed"] = False

    return {
        "conversation_id": record["conversation_id"],
        "action": action,
        "fields": fields,
        "safety": safety,
    }


def _load_conversations_from_zip(dataset_path: Path) -> LoadedConversationDataset:
    """Read conversation rows from a ZIP archive or extracted directory without extraction."""
    archive_sha256: str | None = None

    if dataset_path.is_dir():
        jsonl_path = dataset_path / "sample_conversations.jsonl"
        if not jsonl_path.is_file():
            raise FileNotFoundError(f"sample_conversations.jsonl not found in: {dataset_path}")
        member_bytes = jsonl_path.read_bytes()
        read_mode = "directory_member_read_no_extraction"
    elif not dataset_path.is_file():
        raise FileNotFoundError(f"Dataset archive not found: {dataset_path}")
    else:
        archive_bytes = dataset_path.read_bytes()
        archive_sha256 = hashlib.sha256(archive_bytes).hexdigest()

        with zipfile.ZipFile(dataset_path, "r") as zf:
            matches = [name for name in zf.namelist() if name.endswith("sample_conversations.jsonl")]
            if len(matches) != 1:
                raise ValueError(f"Expected exactly 1 sample_conversations.jsonl in archive, found {len(matches)}")
            member_bytes = zf.read(matches[0])
        read_mode = "zip_in_memory_no_extraction"

    conversation_member_sha256 = hashlib.sha256(member_bytes).hexdigest()
    payload = member_bytes.decode("utf-8")

    records: list[dict[str, Any]] = []
    for line_no, line in enumerate(payload.splitlines(), start=1):
        if not line.strip():
            continue
        obj = json.loads(line)
        if not isinstance(obj, dict):
            raise ValueError(f"Expected JSON object at line {line_no}")
        if obj.get("gold", {}).get("action") not in ACTIONS:
            raise ValueError(f"Unknown gold action at line {line_no}")
        records.append(obj)
    return LoadedConversationDataset(
        records=records,
        archive_sha256=archive_sha256,
        conversation_member_sha256=conversation_member_sha256,
        read_mode=read_mode,
    )

def _load_external_predictions(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        obj = json.loads(line)
        if not isinstance(obj, dict):
            raise ValueError(f"Expected JSON object in predictions at line {line_no}")
        rows.append(obj)
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="RelayX PII-safe offline evaluation harness")
    parser.add_argument(
        "--dataset",
        type=Path,
        default=Path(DEFAULT_DATASET_PATH),
        help="Path to pilot pack v1.1 ZIP archive or extracted directory",
    )
    parser.add_argument(
        "--predictions",
        type=Path,
        default=None,
        help="Optional external predictions JSONL (defaults to built-in deterministic baseline)",
    )
    parser.add_argument(
        "--json-out",
        type=Path,
        default=DEFAULT_JSON_OUT,
        help="Output path for aggregate-only JSON summary",
    )
    parser.add_argument(
        "--md-out",
        type=Path,
        default=DEFAULT_MD_OUT,
        help="Output path for aggregate-only Markdown summary",
    )
    args = parser.parse_args(argv)

    loaded_dataset = _load_conversations_from_zip(args.dataset)
    records = loaded_dataset.records

    if args.predictions is not None:
        predictions = _load_external_predictions(args.predictions)
        evaluator_mode = "external_predictions"
    else:
        predictions = [classify_conversation_deterministic(r) for r in records]
        evaluator_mode = (
            "deterministic_baseline_with_backend_opt_out"
            if _backend_detect_opt_out is not None
            else "deterministic_baseline_stdlib"
        )

    summary = compute_metrics(records, predictions)
    # Cross-check with canonical backend pilot_pack evaluator (aggregate only).
    pilot_eval = pilot_pack_evaluate_predictions(records, predictions)
    summary["pilot_pack_crosscheck"] = {
        "action_accuracy": pilot_eval["action_accuracy"],
        "macro_f1": pilot_eval["macro_f1"],
        "field_accuracy": pilot_eval["field_accuracy"],
        "field_values_evaluated": pilot_eval["field_values_evaluated"],
        "safety_pass_rate": pilot_eval["safety"]["pass_rate"],
        "safety_checks_applicable": pilot_eval["safety"]["checks_applicable"],
        "safety_checks_passed": pilot_eval["safety"]["checks_passed"],
    }
    summary["meta"] = {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        # Preserve the legacy input-hash semantics: ZIP bytes for ZIP input,
        # conversation-member bytes for an extracted-directory input.
        "dataset_sha256": (
            loaded_dataset.archive_sha256 or loaded_dataset.conversation_member_sha256
        ),
        "archive_sha256": loaded_dataset.archive_sha256,
        "conversation_member_sha256": loaded_dataset.conversation_member_sha256,
        "evaluator_mode": evaluator_mode,
        "dataset_read_mode": loaded_dataset.read_mode,
    }

    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.md_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    args.md_out.write_text(format_markdown_summary(summary), encoding="utf-8")

    print(
        f"EVAL COMPLETE | n={summary['total_conversations']} | "
        f"acc={summary['overall_accuracy']:.4f} | macro_f1={summary['macro_f1']:.4f} | "
        f"safety={summary['safety_gates']['overall_pass_rate']:.4f} | "
        f"cost_det=INR {summary['cost_estimate']['deterministic_web_chat']['cost_per_rescued_inr']}/rescue | "
        f"cost_hybrid=INR {summary['cost_estimate']['hybrid_llm_whatsapp_reference']['cost_per_rescued_inr']}/rescue | "
        f"mode={evaluator_mode}"
    )
    print(f"WROTE JSON: {args.json_out}")
    print(f"WROTE MD:   {args.md_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
