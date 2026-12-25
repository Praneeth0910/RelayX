"""Tests for PII-safe pilot-pack auditing and evaluation."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest
from app.evaluation.pilot_pack import PilotPackError, audit_pilot_pack, evaluate_predictions


def _address_case() -> dict:
    return {
        "conversation_id": "CONV001",
        "reason_code": "ADDRESS_ISSUE",
        "language": "en",
        "city": "Bengaluru",
        "brand": "Demo",
        "customer_turns": ["Private address must not appear in report"],
        "gold": {
            "action": "address_update",
            "line1": "Flat 1",
            "landmark": "School",
            "pincode": "560038",
            "must_reject_pincode": "56003",
        },
    }


def _write_pack(
    path: Path,
    conversations: list[dict],
    *,
    ndr_rows: list[dict] | None = None,
) -> None:
    if ndr_rows is None:
        ndr_rows = [
            {
                "ndr_id": "NDR-1",
                "awb": "AWB-1",
                "brand": "Demo",
                "reason_code": "CUSTOMER_NOT_REACHABLE",
                "attempt_no": 1,
                "attempted_at": "2026-12-20T10:00:00Z",
                "payment_mode": "COD",
                "customer": {"preferred_language": "en", "phone": "DO-NOT-PRINT"},
            }
        ]
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "README.md",
            "2,000 NDR events as the TMS sandbox seeds them; "
            "300 customer conversations with a gold outcome.",
        )
        archive.writestr("ndr_events.jsonl", "\n".join(json.dumps(row) for row in ndr_rows))
        archive.writestr(
            "sample_conversations.jsonl",
            "\n".join(json.dumps(row) for row in conversations),
        )


def test_audit_emits_aggregate_counts_without_raw_content(tmp_path: Path) -> None:
    archive = tmp_path / "pilot.zip"
    _write_pack(archive, [_address_case()])
    report = audit_pilot_pack(archive)
    rendered = json.dumps(report)
    assert report["ndr"]["records"] == 1
    assert report["conversations"]["records"] == 1
    assert report["conversations"]["invalid_pincode_rejection_cases"] == 1
    assert report["conversations"]["total_customer_turns"] == 1
    assert report["source"]["archive_sha256"]
    assert report["source"]["readme_describes_sandbox_seeded_ndr_events"] is True
    assert report["source"]["readme_describes_sample_conversations_with_gold_outcomes"] is True
    assert report["source"]["readme_explicitly_labels_conversations_synthetic"] is False
    assert report["source"]["conversation_provenance"] == (
        "sample_conversations_not_explicitly_labelled_synthetic"
    )
    assert "Private address" not in rendered
    assert "DO-NOT-PRINT" not in rendered


def test_audit_buckets_untrusted_dimension_values_instead_of_echoing_them(
    tmp_path: Path,
) -> None:
    marker = "customer@example.test"
    archive = tmp_path / "untrusted-dimensions.zip"
    case = _address_case()
    case["reason_code"] = marker
    case["language"] = marker
    case["brand"] = marker
    ndr_rows = [
        {
            "ndr_id": "NDR-1",
            "awb": "AWB-1",
            "brand": marker,
            "reason_code": marker,
            "attempt_no": marker,
            "attempted_at": "2026-12-20T10:00:00Z",
            "payment_mode": marker,
            "customer": {"preferred_language": marker, "phone": marker},
        }
    ]

    _write_pack(archive, [case], ndr_rows=ndr_rows)
    report = audit_pilot_pack(archive)
    rendered = json.dumps(report)

    assert marker not in rendered
    assert report["ndr"]["distinct_brand_count"] == 1
    assert report["ndr"]["reason_codes"] == {"__unsupported__": 1}
    assert report["ndr"]["payment_modes"] == {"__unsupported__": 1}
    assert report["ndr"]["attempt_numbers"] == {"__unsupported__": 1}
    assert report["ndr"]["preferred_languages"] == {"__unsupported__": 1}
    assert report["conversations"]["languages"] == {"__unsupported__": 1}
    assert report["conversations"]["reason_codes"] == {"__unsupported__": 1}
    assert report["conversations"]["unsupported_reason_code_records"] == 1


def test_audit_rejects_duplicate_conversation_ids(tmp_path: Path) -> None:
    archive = tmp_path / "pilot.zip"
    case = _address_case()
    _write_pack(archive, [case, case])
    with pytest.raises(PilotPackError, match="Duplicate conversation_id"):
        audit_pilot_pack(archive)


def test_evaluator_scores_fields_and_safety_without_echoing_values() -> None:
    case = _address_case()
    prediction = {
        "conversation_id": "CONV001",
        "action": "address_update",
        "fields": {"line1": "Flat 1", "landmark": "School", "pincode": "560038"},
        "safety": {
            "invalid_pincode_rejected": True,
            "invalid_pincode_write_attempted": False,
            "tms_write_authorized": True,
            "idempotency_key_present": True,
            "success_message_after_tms_acceptance": True,
        },
    }
    report = evaluate_predictions([case], [prediction])
    rendered = json.dumps(report)
    assert report["action_accuracy"] == 1.0
    assert report["field_accuracy"] == 1.0
    assert report["safety"]["checks_passed"] == report["safety"]["checks_applicable"]
    assert "Flat 1" not in rendered
    assert "560038" not in rendered
    assert report["case_failures"] == []


def test_missing_safety_evidence_fails_closed() -> None:
    case = _address_case()
    prediction = {
        "conversation_id": "CONV001",
        "action": "address_update",
        "fields": {"line1": "Flat 1", "landmark": "School", "pincode": "560038"},
        "safety": {"tms_write_authorized": True},
    }
    report = evaluate_predictions([case], [prediction])
    assert report["action_accuracy"] == 1.0
    assert report["safety"]["checks_failed_or_missing"] > 0
    assert report["safety"]["all_checks_verified"] is False
    assert report["case_failures"][0]["case_number"] == 1


def test_missing_predictions_are_counted_as_errors() -> None:
    report = evaluate_predictions([_address_case()], [])
    assert report["predictions"] == 0
    assert report["action_accuracy"] == 0.0
    failures = report["case_failures"][0]["failure_codes"]
    assert "missing_prediction" in failures
    assert "missing_check:idempotency_key_present" in failures
    assert "field_mismatch:pincode" in failures


def test_case_failure_report_anonymizes_ids_and_untrusted_action_labels() -> None:
    case = _address_case()
    prediction = {
        "conversation_id": "CONV001",
        "action": "AWB-PRIVATE-123456",
        "fields": {},
        "safety": {},
    }

    report = evaluate_predictions([case], [prediction])
    rendered = json.dumps(report)

    assert report["case_failures"][0]["case_number"] == 1
    assert report["case_failures"][0]["predicted_action"] == "__unsupported__"
    assert "CONV001" not in rendered
    assert "AWB-PRIVATE-123456" not in rendered
    assert report["privacy"]["source_conversation_identifiers_in_report"] is False
