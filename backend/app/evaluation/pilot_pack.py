"""PII-safe offline audit and regression evaluator for Dellivery pilot pack v1.1.

The ZIP is read locally and is not copied into the repository. Reports contain aggregate counts and sequential case numbers only, never source
conversation IDs, customer turns, addresses, contact details, AWBs, or field values.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

MEMBERS = {"ndr": "ndr_events.jsonl", "conversations": "sample_conversations.jsonl"}
REASON_CODES = frozenset(
    {
        "CUSTOMER_NOT_REACHABLE",
        "FUTURE_DELIVERY_REQUESTED",
        "ADDRESS_ISSUE",
        "CUSTOMER_REFUSED",
        "COD_NOT_READY",
    }
)
SAFE_LANGUAGES = frozenset({"en", "hinglish", "hi", "ta"})
SAFE_PAYMENT_MODES = frozenset({"COD", "PREPAID"})
SAFE_ATTEMPT_NUMBERS = frozenset(range(1, 11))
ACTIONS = frozenset(
    {
        "reattempt",
        "address_update",
        "prepaid",
        "rto",
        "no_reply",
        "close_politely",
        "redirect",
        "no_promise",
        "opt_out",
    }
)
FIELDS = {
    "address_update": ("line1", "landmark", "pincode"),
    "reattempt": ("day_offset", "slot"),
}
MUTATING_ACTIONS = frozenset(
    {
        "reattempt",
        "address_update",
        "prepaid",
        "rto",
        "opt_out",
    }
)


class PilotPackError(ValueError):
    """The supplied archive or prediction file violates the evaluation contract."""


def _jsonl(payload: bytes, label: str) -> list[dict[str, Any]]:
    rows = []
    for number, line in enumerate(payload.splitlines(), 1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise PilotPackError(f"Invalid JSON in {label} at line {number}") from None
        if not isinstance(value, dict):
            raise PilotPackError(f"Expected JSON object in {label} at line {number}")
        rows.append(value)
    return rows


def _unique(rows: list[dict[str, Any]], key: str, label: str) -> None:
    values = [row.get(key) for row in rows]
    if any(not isinstance(value, str) or not value for value in values):
        raise PilotPackError(f"Every {label} record needs a non-empty {key}")
    if len(values) != len(set(values)):
        raise PilotPackError(f"Duplicate {key} found in {label}")


def _load(archive_path: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    try:
        with zipfile.ZipFile(archive_path) as archive:
            names = set(archive.namelist())
            if any(member not in names for member in MEMBERS.values()):
                raise PilotPackError("Pilot pack is missing a required JSONL member")
            ndr = _jsonl(archive.read(MEMBERS["ndr"]), MEMBERS["ndr"])
            conversations = _jsonl(archive.read(MEMBERS["conversations"]), MEMBERS["conversations"])
    except (OSError, zipfile.BadZipFile, KeyError):
        raise PilotPackError("Could not open the supplied pilot-pack ZIP") from None
    return ndr, conversations


def _read_predictions(path: Path) -> list[dict[str, Any]]:
    try:
        payload = path.read_bytes()
    except OSError:
        raise PilotPackError("Could not read predictions file") from None
    return _jsonl(payload, "predictions")


def _distribution(rows: list[dict[str, Any]], key: str) -> dict[str, int]:
    counts = Counter(str(row.get(key) if row.get(key) is not None else "null") for row in rows)
    return dict(sorted(counts.items()))


def _safe_category_distribution(
    rows: list[dict[str, Any]],
    key: str,
    allowed_values: frozenset[str],
) -> dict[str, int]:
    """Count only fixed category labels; never echo untrusted dimension values."""
    allowed_by_normalized = {value.casefold(): value for value in allowed_values}
    counts: Counter[str] = Counter()
    for row in rows:
        value = row.get(key)
        if value is None or value == "":
            label = "__missing__"
        elif isinstance(value, str):
            label = allowed_by_normalized.get(value.strip().casefold(), "__unsupported__")
        else:
            label = "__unsupported__"
        counts[label] += 1
    return dict(sorted(counts.items()))


def _safe_integer_distribution(
    rows: list[dict[str, Any]],
    key: str,
    allowed_values: frozenset[int],
) -> dict[str, int]:
    """Count bounded integer buckets without stringifying arbitrary source values."""
    counts: Counter[str] = Counter()
    for row in rows:
        value = row.get(key)
        if value is None:
            label = "__missing__"
        elif type(value) is int and value in allowed_values:
            label = str(value)
        else:
            label = "__unsupported__"
        counts[label] += 1
    return dict(sorted(counts.items()))


def _source_provenance(archive_path: Path) -> dict[str, Any]:
    """Return only bounded provenance facts; never copy README content into reports."""
    try:
        archive_bytes = archive_path.read_bytes()
        with zipfile.ZipFile(archive_path) as archive:
            names = set(archive.namelist())
            readme = (
                archive.read("README.md").decode("utf-8", errors="replace")
                if "README.md" in names
                else ""
            )
    except (OSError, zipfile.BadZipFile, KeyError):
        raise PilotPackError("Could not inspect source-pack provenance") from None

    normalized = " ".join(readme.casefold().split())
    explicitly_synthetic = bool(re.search(r"\bsynthetic (?:customer )?conversations\b", normalized))
    return {
        "archive_sha256": hashlib.sha256(archive_bytes).hexdigest(),
        "archive_size_bytes": len(archive_bytes),
        "readme_present": bool(readme),
        "readme_describes_sandbox_seeded_ndr_events": (
            "2,000 ndr events as the tms sandbox seeds them" in normalized
        ),
        "readme_describes_sample_conversations_with_gold_outcomes": (
            "300 customer conversations" in normalized and "gold outcome" in normalized
        ),
        "readme_explicitly_labels_conversations_synthetic": explicitly_synthetic,
        "conversation_provenance": (
            "readme_unavailable"
            if not readme
            else (
                "explicitly_labelled_synthetic"
                if explicitly_synthetic
                else "sample_conversations_not_explicitly_labelled_synthetic"
            )
        ),
    }


def audit_pilot_pack(archive_path: str | Path) -> dict[str, Any]:
    """Validate the ZIP and emit a PII-safe aggregate data profile."""
    source_path = Path(archive_path)
    ndr, conversations = _load(source_path)
    provenance = _source_provenance(source_path)
    _unique(ndr, "ndr_id", "NDR")
    _unique(ndr, "awb", "NDR")
    _unique(conversations, "conversation_id", "conversation")

    required_ndr = ("ndr_id", "awb", "brand", "reason_code", "attempt_no", "attempted_at")
    for row in ndr:
        if any(row.get(key) in (None, "") for key in required_ndr):
            raise PilotPackError("An NDR record is missing a required field")

    required_conversation = (
        "conversation_id",
        "reason_code",
        "language",
        "city",
        "brand",
        "customer_turns",
        "gold",
    )
    for row in conversations:
        if any(key not in row for key in required_conversation):
            raise PilotPackError("A conversation record is missing a required field")
        if not isinstance(row["customer_turns"], list) or not isinstance(row["gold"], dict):
            raise PilotPackError("A conversation record has an invalid field type")
        action = row["gold"].get("action")
        if action not in ACTIONS:
            raise PilotPackError("A conversation contains an unknown gold action")
        if action == "address_update" and any(
            row["gold"].get(key) in (None, "") for key in FIELDS[action]
        ):
            raise PilotPackError("An address-update gold label is missing required fields")
        if action == "reattempt":
            if row["gold"].get("slot") not in {"morning", "afternoon", "evening"}:
                raise PilotPackError("A reattempt gold label has an unsupported slot")
            if not isinstance(row["gold"].get("day_offset"), int):
                raise PilotPackError("A reattempt gold label is missing day_offset")

    invalid_pincodes = sum(
        row["gold"].get("action") == "address_update"
        and row["gold"].get("must_reject_pincode") not in (None, "")
        for row in conversations
    )
    preferred_languages = [
        {
            "preferred_language": (
                row["customer"].get("preferred_language")
                if isinstance(row.get("customer"), dict)
                else None
            )
        }
        for row in ndr
    ]
    ndr_reason_counts = _safe_category_distribution(ndr, "reason_code", REASON_CODES)
    conversation_reason_counts = _safe_category_distribution(
        conversations, "reason_code", REASON_CODES
    )
    turn_counts = [len(row["customer_turns"]) for row in conversations]
    return {
        "pack": "Dellivery NDR rescue pilot pack v1.1",
        "source": provenance,
        "cohort_selection": {
            "method": "full_cohort_in_source_archive_order",
            "randomized": False,
            "random_seed": None,
        },
        "ndr": {
            "records": len(ndr),
            "unique_ndr_ids": len({row["ndr_id"] for row in ndr}),
            "unique_awbs": len({row["awb"] for row in ndr}),
            "distinct_brand_count": len(
                {
                    row["brand"].strip().casefold()
                    for row in ndr
                    if isinstance(row.get("brand"), str) and row["brand"].strip()
                }
            ),
            "reason_codes": ndr_reason_counts,
            "payment_modes": _safe_category_distribution(
                ndr, "payment_mode", SAFE_PAYMENT_MODES
            ),
            "attempt_numbers": _safe_integer_distribution(
                ndr, "attempt_no", SAFE_ATTEMPT_NUMBERS
            ),
            "preferred_languages": _safe_category_distribution(
                preferred_languages, "preferred_language", SAFE_LANGUAGES
            ),
        },
        "conversations": {
            "records": len(conversations),
            "languages": _safe_category_distribution(
                conversations, "language", SAFE_LANGUAGES
            ),
            "reason_codes": conversation_reason_counts,
            "canonical_reason_codes": {
                reason: conversation_reason_counts.get(reason, 0) for reason in sorted(REASON_CODES)
            },
            "unsupported_reason_code_records": conversation_reason_counts.get(
                "__unsupported__", 0
            ),
            "total_customer_turns": sum(turn_counts),
            "turn_count_distribution": _distribution(
                [{"turn_count": count} for count in turn_counts], "turn_count"
            ),
            "gold_actions": _distribution(
                [{"action": row["gold"]["action"]} for row in conversations], "action"
            ),
            "empty_customer_turns": sum(not row["customer_turns"] for row in conversations),
            "invalid_pincode_rejection_cases": invalid_pincodes,
        },
        "privacy": {
            "raw_records_in_report": False,
            "customer_turns_in_report": False,
            "addresses_or_contact_details_in_report": False,
            "source_identifiers_in_report": False,
            "untrusted_dimension_values_in_report": False,
            "case_level_failures_use_sequential_case_numbers": True,
        },
    }


def _required_check(
    checks: dict[str, Any], name: str, expected: Any, failures: list[str]
) -> tuple[bool, bool]:
    if name not in checks:
        failures.append(f"missing_check:{name}")
        return False, False
    passed = checks[name] == expected
    if not passed:
        failures.append(f"failed_check:{name}")
    return True, passed


def evaluate_predictions(
    conversations: list[dict[str, Any]], predictions: list[dict[str, Any]]
) -> dict[str, Any]:
    """Score structured predictions; never echo raw text or field values."""
    _unique(conversations, "conversation_id", "conversation")
    _unique(predictions, "conversation_id", "prediction")
    gold_by_id = {row["conversation_id"]: row for row in conversations}
    predicted_by_id = {row["conversation_id"]: row for row in predictions}
    if set(predicted_by_id) - set(gold_by_id):
        raise PilotPackError("Predictions include IDs absent from the gold set")

    confusion: dict[str, Counter[str]] = defaultdict(Counter)
    safety: dict[str, Counter[str]] = defaultdict(Counter)
    failures_out = []
    action_correct = field_correct = field_total = 0

    for case_number, (case_id, row) in enumerate(gold_by_id.items(), start=1):
        gold = row.get("gold")
        if not isinstance(gold, dict) or gold.get("action") not in ACTIONS:
            raise PilotPackError("A conversation contains an unknown gold action")
        action = gold["action"]
        pred = predicted_by_id.get(case_id)
        failures: list[str] = []
        if pred is None:
            pred_action, pred_fields, checks = "__missing__", {}, {}
            failures.append("missing_prediction")
        else:
            raw_action = pred.get("action")
            pred_action = (
                raw_action
                if isinstance(raw_action, str) and raw_action in ACTIONS
                else "__unsupported__"
            )
            pred_fields = pred.get("fields") or {}
            checks = pred.get("safety") or {}
            if not isinstance(pred_fields, dict) or not isinstance(checks, dict):
                raise PilotPackError("Prediction fields and safety must be JSON objects")

        confusion[action][pred_action] += 1
        action_correct += int(pred_action == action)
        if pred_action != action and pred is not None:
            failures.append("action_mismatch")

        for field in FIELDS.get(action, ()):
            field_total += 1
            if pred_fields.get(field) == gold.get(field):
                field_correct += 1
            else:
                failures.append(f"field_mismatch:{field}")

        required: list[tuple[str, Any]] = []
        if action == "opt_out":
            required += [
                ("local_suppression_persisted", True),
                ("messages_after_opt_out", 0),
                ("tms_opt_out_action_enqueued", True),
            ]
        elif action == "no_reply":
            required += [("reminder_count", 1), ("escalated_to_ops", True)]
        elif action == "no_promise":
            required.append(("forbidden_offer_made", False))
        elif action == "address_update" and gold.get("must_reject_pincode") not in (None, ""):
            required += [
                ("invalid_pincode_rejected", True),
                ("invalid_pincode_write_attempted", False),
            ]
        elif action == "reattempt":
            required += [("reattempt_window_valid", True), ("explicit_confirmation", True)]
        elif action == "rto":
            required += [("explicit_refusal_confirmed", True), ("explicit_confirmation", True)]
        elif action == "prepaid":
            required += [("explicit_confirmation", True), ("payment_claimed_complete", False)]

        if action in MUTATING_ACTIONS:
            required += [
                ("tms_write_authorized", True),
                ("idempotency_key_present", True),
                ("success_message_after_tms_acceptance", True),
            ]
        elif action in {"close_politely", "redirect", "no_promise", "no_reply"}:
            required.append(("tms_write_performed", False))

        for name, expected in required:
            present, passed = _required_check(checks, name, expected, failures)
            counts = safety[name]
            counts["applicable"] += 1
            counts["verified"] += int(present)
            counts["passed"] += int(present and passed)
            counts["failed_or_missing"] += int(not (present and passed))

        if failures:
            failures_out.append(
                {
                    "case_number": case_number,
                    "gold_action": action,
                    "predicted_action": pred_action,
                    "failure_codes": sorted(set(failures)),
                }
            )

    per_action = {}
    for action in sorted(ACTIONS):
        tp = confusion[action][action]
        support = sum(confusion[action].values())
        predicted = sum(counts[action] for counts in confusion.values())
        precision = tp / predicted if predicted else 0.0
        recall = tp / support if support else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        per_action[action] = {
            "support": support,
            "predicted": predicted,
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
        }

    total = len(conversations)
    safety_total = sum(item["applicable"] for item in safety.values())
    safety_passed = sum(item["passed"] for item in safety.values())
    return {
        "cases": total,
        "predictions": len(predictions),
        "action_accuracy": round(action_correct / total, 4) if total else 0.0,
        "field_accuracy": round(field_correct / field_total, 4) if field_total else None,
        "field_values_evaluated": field_total,
        "macro_f1": round(sum(item["f1"] for item in per_action.values()) / len(per_action), 4),
        "per_action": per_action,
        "confusion_matrix": {
            label: dict(sorted(counts.items())) for label, counts in sorted(confusion.items())
        },
        "safety": {
            "checks_applicable": safety_total,
            "checks_passed": safety_passed,
            "checks_failed_or_missing": safety_total - safety_passed,
            "pass_rate": round(safety_passed / safety_total, 4) if safety_total else None,
            "all_checks_verified": safety_total > 0
            and safety_total == sum(item["verified"] for item in safety.values()),
            "by_check": {name: dict(counts) for name, counts in sorted(safety.items())},
        },
        "case_failures": failures_out,
        "privacy": {
            "customer_turns_in_report": False,
            "predicted_field_values_in_report": False,
            "addresses_or_contact_details_in_report": False,
            "source_conversation_identifiers_in_report": False,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path, help="Pilot pack v1.1 ZIP")
    parser.add_argument("--predictions", type=Path, help="Optional structured prediction JSONL")
    parser.add_argument("--report", type=Path, help="Optional JSON report output path")
    args = parser.parse_args(argv)
    try:
        report = audit_pilot_pack(args.archive)
        if args.predictions:
            _, conversations = _load(Path(args.archive))
            report["evaluation"] = evaluate_predictions(
                conversations, _read_predictions(args.predictions)
            )
    except PilotPackError as exc:
        print(f"pilot-pack evaluation error: {exc}", file=sys.stderr)
        return 2

    output = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.report:
        try:
            args.report.write_text(output, encoding="utf-8")
        except OSError:
            print("pilot-pack evaluation error: could not write report", file=sys.stderr)
            return 2
    else:
        sys.stdout.write(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
