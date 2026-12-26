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
    raise SystemExit(main())
