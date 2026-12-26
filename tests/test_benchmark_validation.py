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