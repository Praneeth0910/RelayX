#!/usr/bin/env python3
"""Fail-closed path classifier for the required RelayX pull-request gate.

The classifier intentionally maps only known repository paths. An unrecognized
path fails the gate so new top-level areas cannot bypass relevant validation.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import PurePosixPath
import subprocess
import sys
from typing import Iterable

SUITES = ("p0", "p1", "p2", "frontend", "platform")
FULL_MATRIX_PATHS = frozenset(
    {
        ".github/workflows/pr-required-gate.yml",
        "scripts/ci/pr_gate.py",
        "scripts/tests/test_pr_gate.py",
    }
)
KNOWN_ROOT_P0_FILES = frozenset(
    {
        "AGENTS.md",
        "ARCHITECTURE.md",
        "CONTRIBUTING.md",
        "LICENSE",
        "README.md",
        ".gitignore",
    }
)
KNOWN_ROOT_PLATFORM_FILES = frozenset({".dockerignore", ".env.example", "Makefile"})


class UnknownPathError(ValueError):
    """Raised when a changed path has no explicit validation mapping."""


def classify_paths(paths: Iterable[str]) -> dict[str, bool]:
    """Map changed repository-relative paths to the validation suites they need.

    The rules are conservative:
    - backend changes run both backend/PostgreSQL and TMS contract suites;
    - execution/database/TMS docs trigger the matching detailed suite as well
      as the general offline/docs suite;
    - workflow or gate-logic changes force the complete matrix;
    - unknown and empty diffs fail closed.
    """
    normalized: list[str] = []
    for raw_path in paths:
        path = raw_path.strip()
        if not path:
            continue
        if path.startswith("/") or "\\" in path:
            raise UnknownPathError(f"unsupported changed path format: {raw_path!r}")
        if any(part in {"", ".", ".."} for part in path.split("/")):
            raise UnknownPathError(f"unsafe changed path: {raw_path!r}")
        pure_path = PurePosixPath(path)
        normalized.append(pure_path.as_posix())

    if not normalized:
        raise UnknownPathError("the pull-request diff is empty; refusing to skip validation")

    flags = {suite: False for suite in SUITES}

    for path in normalized:
        if path in FULL_MATRIX_PATHS or path.startswith(".github/"):
            flags = {suite: True for suite in SUITES}
            continue

        if path.startswith("backend/"):
            flags["p1"] = True
            flags["p2"] = True
            if path == "backend/Dockerfile":
                flags["platform"] = True
            continue

        if path.startswith("frontend/"):
            flags["frontend"] = True
            continue

        if path.startswith("docs/"):
            flags["p0"] = True
            if path.startswith("docs/execution/") or path == "docs/database-schema.md":
                flags["p1"] = True
            if path.startswith("docs/execution/") or path in {
                "docs/tms-integration-spec.md",
                "docs/evidence-and-assumptions.md",
            }:
                flags["p2"] = True
            continue

        if path.startswith("scripts/"):
            flags["p0"] = True
            if path.startswith("scripts/ci/") or path.startswith("scripts/tests/"):
                flags = {suite: True for suite in SUITES}
            continue

        if path.startswith("experiments/provider_benchmark/") or path.startswith("experiments/provider-benchmark/"):
            flags["p0"] = True
            continue

        if path in {
            "relayx_groq_30case_benchmark_rate_limited.py",
            "tests/test_benchmark_validation.py",
        }:
            flags["p0"] = True
            continue

        if path == "docker-compose.neon.yml":
            flags["p1"] = True
            flags["platform"] = True
            continue

        if path.startswith("experiments/fault-proxy/"):
            flags["p0"] = True
            continue

        if path.startswith("eval/"):
            flags["p0"] = True
            flags["p1"] = True
            continue

        if path.startswith("infra/"):
            flags["p1"] = True
            flags["platform"] = True
            continue

        if path.startswith(".agents/"):
            flags["platform"] = True
            continue

        if path in KNOWN_ROOT_P0_FILES:
            flags["p0"] = True
            continue

        if path in KNOWN_ROOT_PLATFORM_FILES:
            flags["platform"] = True
            flags["p1"] = True
            continue

        if path == "docker-compose.yml":
            flags["p1"] = True
            flags["platform"] = True
            continue

        raise UnknownPathError(
            f"no validation mapping exists for {path!r}; add an explicit rule and test"
        )

    return flags


def changed_paths(base_sha: str, head_sha: str) -> list[str]:
    """Read the changed file list for an exact base/head pair."""
    if not base_sha or not head_sha:
        raise ValueError("both base and head commit SHAs are required")
    result = subprocess.run(
        [
            "git",
            "diff",
            "--name-only",
            "--no-renames",
            "--diff-filter=ACDMRT",
            base_sha,
            head_sha,
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return [line for line in result.stdout.splitlines() if line.strip()]


def evaluate_gate(
    detection_result: str,
    required_suites: dict[str, bool | None],
    suite_results: dict[str, str | None],
) -> list[str]:
    """Return fail-closed aggregate errors for the final required PR check.

    Required suites must be successful. Non-required suites may only be
    explicitly skipped (or succeed harmlessly); missing, failed, cancelled or
    otherwise ambiguous results always fail the stable gate.
    """
    errors: list[str] = []
    if detection_result != "success":
        errors.append(f"path detection result is {detection_result!r}, not 'success'")

    for suite in SUITES:
        if suite not in required_suites or required_suites[suite] not in {True, False}:
            errors.append(f"{suite}: required/not-required decision is missing or invalid")
            continue
        result = suite_results.get(suite)
        if required_suites[suite] is True:
            if result != "success":
                errors.append(f"{suite}: required suite result is {result!r}, expected 'success'")
        elif result not in {"skipped", "success"}:
            errors.append(
                f"{suite}: non-required suite result is {result!r}; "
                "only 'skipped' or 'success' is acceptable"
            )
    return errors


def evaluate_from_environment() -> int:
    """Evaluate the needs.* results exposed to the final GitHub Actions job."""
    detection_result = os.environ.get("DETECT_RESULT", "")
    required: dict[str, bool | None] = {}
    results: dict[str, str | None] = {}
    for suite in SUITES:
        raw_required = os.environ.get(f"{suite.upper()}_REQUIRED")
        required[suite] = True if raw_required == "true" else False if raw_required == "false" else None
        results[suite] = os.environ.get(f"{suite.upper()}_RESULT")
    errors = evaluate_gate(detection_result, required, results)
    if errors:
        for error in errors:
            print(f"::error::{error}", file=sys.stderr)
        print(f"RelayX required PR gate: FAIL ({len(errors)} issue(s))", file=sys.stderr)
        return 1
    for suite in SUITES:
        state = "required" if required[suite] else "not required"
        print(f"{suite}: {state}; result={results[suite]}")
    print("RelayX required PR gate: PASS")
    return 0


def write_github_outputs(flags: dict[str, bool], paths: list[str]) -> None:
    """Write classifier results to GitHub Actions outputs when available."""
    output_path = os.environ.get("GITHUB_OUTPUT")
    if not output_path:
        return
    with open(output_path, "a", encoding="utf-8") as output:
        for suite, required in flags.items():
            output.write(f"{suite}={'true' if required else 'false'}\n")
        output.write(f"changed_count={len(paths)}\n")
        output.write(f"full_matrix={'true' if all(flags.values()) else 'false'}\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", help="Exact pull-request base commit SHA")
    parser.add_argument("--head", help="Exact pull-request head commit SHA")
    parser.add_argument(
        "--evaluate",
        action="store_true",
        help="Evaluate suite results from the needs.* environment in the final gate job",
    )
    args = parser.parse_args(argv)

    if args.evaluate:
        return evaluate_from_environment()
    if not args.base or not args.head:
        parser.error("--base and --head are required unless --evaluate is selected")

    try:
        paths = changed_paths(args.base, args.head)
        flags = classify_paths(paths)
        write_github_outputs(flags, paths)
    except (OSError, subprocess.CalledProcessError, ValueError) as exc:
        print(f"PR gate path classification failed closed: {exc}", file=sys.stderr)
        return 2

    print(
        json.dumps(
            {
                "base": args.base,
                "head": args.head,
                "changed_paths": paths,
                "required_suites": flags,
                "full_matrix": all(flags.values()),
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
