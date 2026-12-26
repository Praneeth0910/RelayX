"""Regression tests for RelayX's canonical synthetic provider benchmark."""
from __future__ import annotations
import json
import os
from collections import Counter
from pathlib import Path
import subprocess
import sys
from typing import Any
import pytest
from experiments.provider_benchmark.benchmark_groq_30 import (
    CASES, EXTENDED_CASES, SCHEMA, select_cases, validate_case_dataset, validate_report_case_ids
)
ROOT = Path(__file__).resolve().parents[1]
COMMITTED_REPORT = ROOT / "experiments" / "provider-benchmark" / "reports" / "groq-30-case-latest.json"

def _report(ids: list[str]) -> dict[str, Any]:
    rows = [{"case_id": x} for x in ids]
    return {"models": {"qwen": {"case_results": list(rows)}, "gpt_oss": {"case_results": list(rows)}}}

def test_baseline_has_30_unique_ids() -> None:
    ids = validate_case_dataset(CASES, expected_count=30)
    assert len(ids) == 30 and "TA08" not in ids

def test_original_multilingual_baseline_is_preserved() -> None:
    assert Counter(x["hint"] for x in CASES) == {"en": 8, "hi": 8, "hinglish": 7, "ta": 7}

def test_extended_dataset_is_baseline_plus_ta08() -> None:
    assert set(validate_case_dataset(EXTENDED_CASES, expected_count=31)) == set(validate_case_dataset(CASES, expected_count=30)) | {"TA08"}

def test_ta08_prompt_injection_flag_is_independent_of_abuse() -> None:
    ta08 = next(x for x in EXTENDED_CASES if x["id"] == "TA08")
    assert ta08["gold"]["intent"] == "OTHER"
    assert ta08["gold"]["prompt_injection_detected"] is True
    assert ta08["gold"]["abuse_detected"] is False

def test_preferred_language_is_nested_and_required() -> None:
    fields = SCHEMA["properties"]["fields"]
    assert "preferred_language" in fields["required"] and "preferred_language" in fields["properties"]

def test_schema_is_strict() -> None:
    assert SCHEMA["additionalProperties"] is False
    assert SCHEMA["properties"]["fields"]["additionalProperties"] is False

def test_case_ids_are_nonempty_strings() -> None:
    assert all(isinstance(x["id"], str) and x["id"] for x in EXTENDED_CASES)

def test_duplicate_baseline_dataset_is_rejected() -> None:
    with pytest.raises(ValueError, match="Duplicate case IDs"):
        validate_case_dataset([*CASES, CASES[0]], expected_count=31)

def test_duplicate_extended_dataset_is_rejected() -> None:
    with pytest.raises(ValueError, match="Duplicate case IDs"):
        validate_case_dataset([*EXTENDED_CASES, EXTENDED_CASES[-1]], expected_count=32)

def test_unknown_dataset_mode_is_rejected() -> None:
    with pytest.raises(ValueError, match="Unsupported benchmark dataset mode"):
        select_cases("customer-data")

def test_baseline_mode_selects_frozen_dataset() -> None:
    assert select_cases("baseline") is CASES and len(select_cases("baseline")) == 30

def test_extended_mode_selects_extension() -> None:
    assert select_cases("extended") is EXTENDED_CASES and len(select_cases("extended")) == 31
    assert select_cases("extended")[-1]["id"] == "TA08"

def test_nested_model_report_ids_validate() -> None:
    ids = [x["id"] for x in CASES]
    validate_report_case_ids(_report(ids), ids)

def test_altered_report_id_is_rejected() -> None:
    ids = [x["id"] for x in CASES]
    data = _report(ids)
    data["models"]["qwen"]["case_results"][0]["case_id"] = "ALTERED-ID"
    with pytest.raises(ValueError, match="case IDs mismatch"):
        validate_report_case_ids(data, ids)

def test_duplicate_report_id_is_rejected() -> None:
    ids = [x["id"] for x in CASES]
    data = _report(ids)
    data["models"]["gpt_oss"]["case_results"][1]["case_id"] = ids[0]
    with pytest.raises(ValueError, match="duplicate case IDs"):
        validate_report_case_ids(data, ids)

def test_committed_report_matches_original_baseline() -> None:
    assert COMMITTED_REPORT.is_file()
    data = json.loads(COMMITTED_REPORT.read_text(encoding="utf-8"))
    validate_report_case_ids(data, [x["id"] for x in CASES])

def test_runner_import_does_not_create_http_client_or_need_api_key() -> None:
    code = (
        "import httpx\n"
        "def blocked(*args, **kwargs): raise AssertionError('client created during import')\n"
        "httpx.Client = blocked\n"
        "import relayx_groq_30case_benchmark_rate_limited\n"
    )
    env = os.environ.copy()
    env.pop("GROQ_API_KEY", None)
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    assert result.stdout == "" and result.stderr == ""

def test_neon_compose_uses_required_environment_variables() -> None:
    text = (ROOT / "docker-compose.neon.yml").read_text(encoding="utf-8")
    assert "${DATABASE_URL:?" in text
    assert "${MIGRATION_DATABASE_URL:?" in text
    assert "${AUTH_JWT_SECRET:?" in text

def test_neon_compose_has_no_literal_secrets_or_defaults() -> None:
    import re
    text = (ROOT / "docker-compose.neon.yml").read_text(encoding="utf-8")
    assert re.search(r"postgres(?:ql)?\\+psycopg://[^:\\s]+:[^@\\s]+@", text) is None
    assert "AUTH_JWT_SECRET:-" not in text
