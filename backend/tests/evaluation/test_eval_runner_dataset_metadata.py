"""Tests for explicit source identity in the offline evaluation runner."""

from __future__ import annotations

import hashlib
import json
import sys
import zipfile
from pathlib import Path
from typing import Any

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from eval import run_eval as evaluator  # noqa: E402


def _write_dataset_inputs(tmp_path: Path) -> tuple[Path, Path, bytes]:
    record = {
        "conversation_id": "SYNTHETIC-CONV-1",
        "reason_code": "CUSTOMER_NOT_REACHABLE",
        "language": "en",
        "city": "Chennai",
        "brand": "Demo",
        "customer_turns": ["Please reattempt tomorrow afternoon."],
        "gold": {"action": "reattempt"},
    }
    member_bytes = (json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8")

    extracted_dir = tmp_path / "extracted"
    extracted_dir.mkdir()
    (extracted_dir / "sample_conversations.jsonl").write_bytes(member_bytes)

    archive_path = tmp_path / "pilot-pack.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("README.md", "Fixture metadata only.")
        archive.writestr("nested/sample_conversations.jsonl", member_bytes)

    return archive_path, extracted_dir, member_bytes


def test_zip_and_directory_inputs_share_member_identity_and_report_actual_mode(
    tmp_path: Path,
) -> None:
    archive_path, extracted_dir, member_bytes = _write_dataset_inputs(tmp_path)

    zip_dataset = evaluator._load_conversations_from_zip(archive_path)
    directory_dataset = evaluator._load_conversations_from_zip(extracted_dir)

    expected_member_sha = hashlib.sha256(member_bytes).hexdigest()
    expected_archive_sha = hashlib.sha256(archive_path.read_bytes()).hexdigest()

    assert zip_dataset.records == directory_dataset.records
    assert zip_dataset.conversation_member_sha256 == expected_member_sha
    assert directory_dataset.conversation_member_sha256 == expected_member_sha
    assert zip_dataset.archive_sha256 == expected_archive_sha
    assert directory_dataset.archive_sha256 is None
    assert zip_dataset.read_mode == "zip_in_memory_no_extraction"
    assert directory_dataset.read_mode == "directory_member_read_no_extraction"


@pytest.mark.parametrize("input_kind", ["zip", "directory"])
def test_main_writes_explicit_hash_scopes_and_selected_read_mode(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    input_kind: str,
) -> None:
    archive_path, extracted_dir, member_bytes = _write_dataset_inputs(tmp_path)
    dataset_path = archive_path if input_kind == "zip" else extracted_dir
    expected_mode = (
        "zip_in_memory_no_extraction"
        if input_kind == "zip"
        else "directory_member_read_no_extraction"
    )
    expected_archive_sha = (
        hashlib.sha256(archive_path.read_bytes()).hexdigest() if input_kind == "zip" else None
    )
    expected_member_sha = hashlib.sha256(member_bytes).hexdigest()
    expected_dataset_sha = expected_archive_sha or expected_member_sha

    def fake_metrics(
        records: list[dict[str, Any]],
        predictions: list[dict[str, Any]],
    ) -> dict[str, Any]:
        assert len(records) == 1
        assert len(predictions) == 1
        return {
            "total_conversations": 1,
            "correct": 1,
            "overall_accuracy": 1.0,
            "macro_f1": 1.0,
            "safety_gates": {
                "overall_pass_rate": 1.0,
                "overall_passed": 1,
                "overall_applicable": 1,
            },
            "cost_estimate": {
                "deterministic_web_chat": {"cost_per_rescued_inr": 3.27},
                "hybrid_llm_whatsapp_reference": {"cost_per_rescued_inr": 6.72},
            },
        }

    def fake_pilot_eval(
        records: list[dict[str, Any]],
        predictions: list[dict[str, Any]],
    ) -> dict[str, Any]:
        return {
            "action_accuracy": 1.0,
            "macro_f1": 1.0,
            "field_accuracy": 1.0,
            "field_values_evaluated": 0,
            "safety": {"pass_rate": 1.0, "checks_applicable": 1, "checks_passed": 1},
        }

    monkeypatch.setattr(evaluator, "compute_metrics", fake_metrics)
    monkeypatch.setattr(evaluator, "pilot_pack_evaluate_predictions", fake_pilot_eval)
    monkeypatch.setattr(
        evaluator,
        "classify_conversation_deterministic",
        lambda record: {
            "conversation_id": record["conversation_id"],
            "action": "reattempt",
            "fields": {},
            "safety": {},
        },
    )
    monkeypatch.setattr(evaluator, "format_markdown_summary", lambda _summary: "# Test summary\n")

    json_out = tmp_path / f"{input_kind}-summary.json"
    md_out = tmp_path / f"{input_kind}-summary.md"
    assert (
        evaluator.main(
            [
                "--dataset",
                str(dataset_path),
                "--json-out",
                str(json_out),
                "--md-out",
                str(md_out),
            ]
        )
        == 0
    )

    metadata = json.loads(json_out.read_text(encoding="utf-8"))["meta"]
    assert metadata["archive_sha256"] == expected_archive_sha
    assert metadata["conversation_member_sha256"] == expected_member_sha
    assert metadata["dataset_sha256"] == expected_dataset_sha
    assert metadata["dataset_read_mode"] == expected_mode
    assert md_out.read_text(encoding="utf-8") == "# Test summary\n"
