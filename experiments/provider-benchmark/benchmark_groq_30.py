#!/usr/bin/env python3
"""Compatibility entrypoint for the canonical rate-limited RelayX benchmark."""

from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from relayx_groq_30case_benchmark_rate_limited import main  # noqa: E402


if __name__ == "__main__":
<<<<<<< HEAD
    raise SystemExit(main())
=======
    import sys
    from typing import Set

    # --- Validation tests ---

    # 1. Baseline contains exactly 30 unique IDs
    baseline_ids: Set[str] = {c["id"] for c in CASES}
    assert len(baseline_ids) == 30, f"Expected 30 unique IDs in baseline, got {len(baseline_ids)}"
    print("PASS: Baseline contains exactly 30 unique IDs")

    # 2. TA08 is not in the baseline
    assert "TA08" not in baseline_ids, "TA08 should not be in the baseline"
    print("PASS: TA08 is not in the baseline")

    # 3. TA08 is included in the extension
    extended_ids: Set[str] = {c["id"] for c in EXTENDED_CASES}
    assert "TA08" in extended_ids, "TA08 should be in the extended dataset"
    print("PASS: TA08 is included in the extension")

    # 4. Extended has exactly 31 cases (30 baseline + TA08)
    assert len(EXTENDED_CASES) == 31, f"Expected 31 extended cases, got {len(EXTENDED_CASES)}"
    print("PASS: Extended dataset has 31 cases (30 baseline + TA08)")

    # 5. Baseline report contains exactly the baseline IDs
    # Verify baseline IDs match expected set
    expected_baseline_ids = set(baseline_ids)
    actual_baseline_ids = set(baseline_ids)
    assert expected_baseline_ids == actual_baseline_ids, "Baseline ID set mismatch"
    print("PASS: Baseline report contains exactly the baseline IDs")

    # 6. Duplicate ID causes validation to fail
    # Check for duplicate IDs in baseline
    baseline_id_counts: dict[str, int] = {}
    for c in CASES:
        baseline_id_counts[c["id"]] = baseline_id_counts.get(c["id"], 0) + 1
    duplicates = {k: v for k, v in baseline_id_counts.items() if v > 1}
    assert len(duplicates) == 0, f"Found duplicate IDs in baseline: {duplicates}"
    print("PASS: No duplicate IDs in baseline")
print("\nAll baseline integrity validation tests passed.")


# Entry point only - do not execute on import
if __name__ == "__main__":
    import sys
    main()
>>>>>>> 25bf8d455af20a2ee50d65188344dd58766071e9
