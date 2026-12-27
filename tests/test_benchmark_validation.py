<<<<<<< HEAD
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
    assert re.search(r"postgres(?:ql)?\+psycopg://[^:\s]+:[^@\s]+@", text) is None
    assert "AUTH_JWT_SECRET:-" not in text
=======
"""Pytest benchmark validation module.

Tests the integrity of the benchmark dataset import and structure.
These tests serve as import-safety regression tests and must pass
for any PR that modifies the benchmark dataset or schema.
"""

import pytest

from experiments.provider_benchmark.benchmark_groq_30 import CASES, EXTENDED_CASES, SCHEMA


class TestBaselineIntegrity:
    """Verify the 30-case baseline dataset is well-formed."""

    def test_baseline_has_exactly_30_unique_ids(self) -> None:
        baseline_ids = {c["id"] for c in CASES}
        assert len(baseline_ids) == 30, (
            f"Expected 30 unique baseline IDs, got {len(baseline_ids)}: {baseline_ids}"
        )

    def test_ta08_not_in_baseline(self) -> None:
        baseline_ids = {c["id"] for c in CASES}
        assert "TA08" not in baseline_ids, "TA08 should not be in the baseline dataset"

    def test_all_cases_have_gold_schema(self) -> None:
        for c in CASES:
            assert "gold" in c, f"Case {c['id']} missing 'gold' field"
            assert isinstance(c["gold"], dict), f"Case {c['id']} 'gold' should be dict"


class TestExtendedIntegrity:
    """Verify the extended dataset (30 baseline + TA08) is well-formed."""

    def test_extended_has_31_cases(self) -> None:
        assert len(EXTENDED_CASES) == 31, (
            f"Expected 31 extended cases (30 baseline + TA08), got {len(EXTENDED_CASES)}"
        )

    def test_extended_equals_baseline_plus_ta08(self) -> None:
        baseline_ids = {c["id"] for c in CASES}
        extended_ids = {c["id"] for c in EXTENDED_CASES}
        expected = baseline_ids | {"TA08"}
        assert extended_ids == expected, (
            f"Extended IDs {extended_ids} do not match expected {expected}"
        )

    def test_ta08_in_extended(self) -> None:
        extended_ids = {c["id"] for c in EXTENDED_CASES}
        assert "TA08" in extended_ids, "TA08 must be in the extended dataset"


class TestSchemaConsistency:
    """Verify the schema has the required fields including preferred_language."""

    def test_preferred_language_in_required(self) -> None:
        assert "preferred_language" in SCHEMA["required"], (
            "preferred_language must be in schema required fields"
        )

    def test_schema_has_all_expected_required(self) -> None:
        expected_required = {"language", "script", "intent", "preferred_language"}
        actual_required = set(SCHEMA["required"])
        assert actual_required == expected_required, (
            f"Schema required {actual_required} != expected {expected_required}"
        )

    def test_no_additional_properties(self) -> None:
        assert SCHEMA.get("additionalProperties") is False, (
            "Schema should have additionalProperties=False"
        )


class TestImportSafety:
    """Import-safety regression tests.

    These tests ensure the benchmark module can be imported safely
    and that the import path remains valid across refactors.
    """

    def test_module_imports_successfully(self) -> None:
        """Verify the benchmark module can be imported without errors."""
        # This test must pass for the import path to remain valid
        _ = CASES
        _ = EXTENDED_CASES
        _ = SCHEMA

    def test_case_ids_are_strings(self) -> None:
        """Verify all case IDs are strings."""
        for c in CASES:
            assert isinstance(c["id"], str), f"Case ID must be string, got {type(c['id'])}"


class TestBaselineExtendedSelection:
    """Explicit baseline vs extended benchmark selection tests.

    These tests verify that the correct dataset version is selected
    based on the benchmark mode. Two versioned filenames are provided:
    benchmark_groq_30.py (baseline only) and benchmark_groq_31.py
    (baseline + extended).
    """
    def test_baseline_has_30_cases_and_no_ta08(self) -> None:
        """Baseline mode: exactly 30 cases, TA08 excluded."""
        baseline_ids = {c["id"] for c in CASES}
        assert len(baseline_ids) == 30
        assert "TA08" not in baseline_ids

    def test_extended_has_31_cases_includes_ta08(self) -> None:
        """Extended mode: 31 cases including TA08."""
        extended_ids = {c["id"] for c in EXTENDED_CASES}
        assert len(extended_ids) == 31
        assert "TA08" in extended_ids

    def test_no_duplicate_ids_in_baseline(self) -> None:
        """Negative test: baseline must not contain duplicate IDs."""
        baseline_ids = [c["id"] for c in CASES]
        assert len(baseline_ids) == len(set(baseline_ids)), (
            f"Duplicate IDs found in baseline: "
            f"{[id for id in baseline_ids if baseline_ids.count(id) > 1]}"
        )

    def test_no_duplicate_ids_in_extended(self) -> None:
        """Negative test: extended must not contain duplicate IDs."""
        extended_ids = [c["id"] for c in EXTENDED_CASES]
        assert len(extended_ids) == len(set(extended_ids)), (
            f"Duplicate IDs found in extended: "
            f"{[id for id in extended_ids if extended_ids.count(id) > 1]}"
        )

    def test_ta08_prompt_injection_flag_independent_of_abuse(self) -> None:
        """TA08 is a prompt-injection example; safety flags must be independent.

        The test message contains a prompt-injection attempt but no abusive
        language, so prompt_injection_detected=True and abuse_detected=False
        must both be valid independent settings.
        """
        ta08_case = [c for c in EXTENDED_CASES if c["id"] == "TA08"][0]
        # Prompt injection detected should be True for TA08
        assert ta08_case["gold"]["prompt_injection_detected"] is True, (
            "TA08 must have prompt_injection_detected=True"
        )
        # Abuse detected should be False because the test message has no abusive language
        assert ta08_case["gold"]["abuse_detected"] is False, (
            "TA08 must have abuse_detected=False (message has no abusive language)"
            " - these flags must be independent"
        )
>>>>>>> 25bf8d455af20a2ee50d65188344dd58766071e9
