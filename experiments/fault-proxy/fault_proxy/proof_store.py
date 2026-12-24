from __future__ import annotations

import json
import os
from pathlib import Path
import re
import tempfile
import threading
from typing import Any

REQUIRED_PROOF_FIELDS: frozenset[str] = frozenset(
    {
        "request_id",
        "utc_timestamp",
        "method",
        "path",
        "idempotency_key_sha256",
        "request_body_sha256",
        "upstream_host",
        "upstream_status",
        "upstream_reason",
        "upstream_headers_redacted",
        "upstream_body_sha256",
        "upstream_body_bytes",
        "upstream_body_summary_redacted",
        "upstream_received_at_utc",
        "fault_mode",
        "fault_triggered_after_proof",
    }
)

_FILENAME_UNSAFE_CHARS = re.compile(r"[^A-Za-z0-9._-]+")
_LOG_WRITE_LOCK = threading.Lock()


def _sanitize_filename_part(value: str) -> str:
    sanitized = _FILENAME_UNSAFE_CHARS.sub("-", value.strip())
    return sanitized.strip("-") or "unknown"


def write_proof_atomically(proof_dir: Path | str, proof_record: dict[str, Any]) -> Path:
    missing = sorted(REQUIRED_PROOF_FIELDS - set(proof_record.keys()))
    if missing:
        raise ValueError(f"proof_record missing required fields: {missing}")

    target_dir = Path(proof_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    ts_part = _sanitize_filename_part(str(proof_record["utc_timestamp"]))
    req_part = _sanitize_filename_part(str(proof_record["request_id"]))
    final_path = target_dir / f"proof_{ts_part}_{req_part}.json"

    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=target_dir,
            prefix=".tmp_proof_",
            suffix=".json",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            json.dump(proof_record, handle, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())

        os.replace(tmp_path, final_path)
        tmp_path = None
    finally:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass

    return final_path


def append_redacted_log(log_file: Path | None, entry: dict[str, Any]) -> None:
    if log_file is None:
        return
    target = Path(log_file)
    line = json.dumps(entry, sort_keys=True, separators=(",", ":")) + "\n"
    with _LOG_WRITE_LOCK:
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as handle:
            handle.write(line)
            handle.flush()
            os.fsync(handle.fileno())
