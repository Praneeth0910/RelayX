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
        pure_path = PurePosixPath(path)
        if ".." in pure_path.parts or "." in pure_path.parts:
            raise UnknownPathError(f"unsafe changed path: {raw_path!r}")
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
            if path.startswith("scripts/ci/") or path.startswith("scripts/tests/test_pr_gate"):
                flags = {suite: True for suite in SUITES}
            continue

        if path.startswith("experiments/fault-proxy/"):
            flags["p0"] = True
            continue

        if path.startswith("infra/") or path.startswith(".agents/"):
            flags["platform"] = True
            continue

        if path in KNOWN_ROOT_P0_FILES:
            flags["p0"] = True
            continue

        if path in KNOWN_ROOT_PLATFORM_FILES:
            flags["platform"] = True
            if path in {".env.example", "Makefile"}:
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
    parser.add_argument("--base", required=True, help="Exact pull-request base commit SHA")
    parser.add_argument("--head", required=True, help="Exact pull-request head commit SHA")
    args = parser.parse_args(argv)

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
