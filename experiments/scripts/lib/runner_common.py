"""Shared experiment orchestration helpers: baseline verification, env loading, evidence IO."""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
from typing import Any, Mapping
import uuid

from .rate_limiter import SharedRateLimiter
from .redaction import mask_awb, redact_shipment_snapshot, scrub_text, utc_now_iso
from .shipment_store import (
    SYNTHETIC_ORIGIN_ENDPOINT,
    ShipmentStore,
    SyntheticShipmentRecord,
    atomic_write_json,
)
from .tms_client import SANDBOX_BASE_URL, TmsClient, TmsResponse

UNEXPECTED_BASELINE_EVENTS: frozenset[str] = frozenset(
    {
        "REATTEMPT_SCHEDULED",
        "RTO_CONFIRMED",
        "CUSTOMER_OPTED_OUT",
        "ADDRESS_UPDATED",
    }
)

REQUIRED_EVIDENCE_FIELDS: frozenset[str] = frozenset(
    {
        "experiment_id",
        "utc_timestamp",
        "masked_awb",
        "idempotency_key_sha256",
        "payload_sha256",
        "pre_write_state",
        "observed_requests",
        "post_write_state",
        "observed_facts",
        "inferences",
        "assumptions",
        "unsupported_conclusions",
        "limitations",
        "outcome",
    }
)
VALID_OUTCOMES: frozenset[str] = frozenset({"PASS", "FAIL", "INCONCLUSIVE"})


@dataclass(frozen=True)
class BaselineSnapshot:
    """Verified pre-write synthetic origin and live TMS baseline state."""

    label: str
    record: SyntheticShipmentRecord
    masked_awb: str
    synthetic_verified: bool
    initial_status: str
    initial_next_attempt: Any
    initial_timeline: list[dict[str, Any]]
    captured_at_utc: str


def find_repo_root(start: Path | None = None) -> Path:
    """Locate repository root containing experiments/ or .git."""
    cur = (start or Path(__file__).resolve()).resolve()
    for parent in (cur, *cur.parents):
        if (parent / "experiments").is_dir() or (parent / ".git").exists():
            return parent
    return Path.cwd()


def resolve_env_config(repo_root: Path | None = None) -> dict[str, str]:
    """Load non-overriding config from process env -> experiments/.env -> repo .env."""
    root = repo_root or find_repo_root()
    env_values: dict[str, str] = {}
    for key in ("TMS_API_KEY", "TMS_BASE_URL", "TMS_RPM_LIMIT"):
        existing = os.environ.get(key)
        if existing is not None and existing.strip():
            env_values[key] = existing.strip()

    candidate_files = [
        root / "experiments" / ".env",
        root / ".env",
    ]
    for env_file in candidate_files:
        if not env_file.is_file():
            continue
        for raw_line in env_file.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[len("export ") :].strip()
            if "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in {"'", '"'}:
                v = v[1:-1]
            if k in {"TMS_API_KEY", "TMS_BASE_URL", "TMS_RPM_LIMIT"} and k not in env_values:
                if v:
                    env_values[k] = v

    env_values.setdefault("TMS_BASE_URL", SANDBOX_BASE_URL)
    env_values.setdefault("TMS_RPM_LIMIT", "24")
    return env_values


def build_shared_rate_limiter(
    state_path: str | Path | None = None,
    rpm_limit: int = 24,
    repo_root: Path | None = None,
) -> SharedRateLimiter:
    root = repo_root or find_repo_root()
    resolved_state = (
        Path(state_path)
        if state_path is not None
        else root / "experiments" / "local" / "rate_limit_state.json"
    )
    return SharedRateLimiter(state_path=resolved_state, rpm_limit=rpm_limit)


def build_run_id() -> str:
    ts = utc_now_iso().replace(":", "").replace("-", "").replace(".", "")
    return f"{ts}_{uuid.uuid4().hex[:8]}"


def canonical_payload_bytes(payload: Mapping[str, Any]) -> bytes:
    """Deterministic canonical UTF-8 JSON bytes for payload hashing."""
    return json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")


def find_reattempt_timeline_entries(
    timeline: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Return all timeline entries related to reattempt scheduling."""
    matches: list[dict[str, Any]] = []
    for entry in timeline:
        event_name = str(entry.get("event") or "").upper()
        if event_name == "REATTEMPT_SCHEDULED" or "REATTEMPT" in event_name:
            matches.append(entry)
    return matches


def compute_new_timeline_entries(
    initial_timeline: list[dict[str, Any]],
    final_timeline: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Return timeline entries in final_timeline not accounted for by initial_timeline."""
    remaining = list(initial_timeline)
    new_entries: list[dict[str, Any]] = []
    for entry in final_timeline:
        if entry in remaining:
            remaining.remove(entry)
        else:
            new_entries.append(entry)
    return new_entries


def response_raw_record(response: TmsResponse) -> dict[str, Any]:
    """Build raw unredacted HTTP record for git-ignored experiments/evidence/raw/."""
    return {
        "status": response.status,
        "reason": response.reason,
        "headers": dict(response.headers),
        "json_body": response.json_body,
        "body_utf8": (
            response.body_bytes.decode("utf-8", errors="replace")
            if response.json_body is None
            else None
        ),
        "started_utc": response.started_utc,
        "completed_utc": response.completed_utc,
        "elapsed_ms": response.elapsed_ms,
        "attempts": response.attempts,
    }


def verify_synthetic_origin_and_baseline(
    client: TmsClient,
    store: ShipmentStore,
    label: str,
    run_id: str | None = None,
    experiment_id: str = "baseline",
) -> BaselineSnapshot:
    """Verify local synthetic provenance AND live GET /v1/shipments/{awb} NDR baseline."""
    record = store.get_verified_record(label)
    if record.created_via != SYNTHETIC_ORIGIN_ENDPOINT:
        raise RuntimeError(
            f"Shipment {label!r} failed local provenance check: {record.created_via!r}."
        )

    response = client.get_shipment(record.awb)
    if run_id:
        store.save_raw_artifact(
            experiment_id,
            run_id,
            f"baseline_{label}",
            response_raw_record(response),
        )

    if response.status != 200 or not isinstance(response.json_body, dict):
        raise RuntimeError(
            f"Failed baseline GET /v1/shipments/{{awb}} for {label!r} "
            f"({mask_awb(record.awb)}): HTTP {response.status}"
        )

    body = response.json_body
    body_awb = body.get("awb")
    if body_awb is not None and str(body_awb).strip() != record.awb:
        raise RuntimeError(
            f"Shipment {label!r} AWB mismatch: expected {mask_awb(record.awb)}, "
            f"got {mask_awb(str(body_awb))}."
        )

    status = body.get("status")
    if status != "NDR":
        raise RuntimeError(
            f"Shipment {label!r} ({mask_awb(record.awb)}) has status={status!r}, "
            "expected 'NDR' before experiment write."
        )

    opted_out = body.get("opted_out")
    if opted_out is not None and opted_out is not False:
        raise RuntimeError(
            f"Shipment {label!r} ({mask_awb(record.awb)}) has opted_out={opted_out!r}, "
            "expected False or None before experiment write."
        )

    if record.initial_next_attempt is not None:
        raise RuntimeError(
            f"Shipment {label!r} ({mask_awb(record.awb)}) local store already has "
            "initial_next_attempt scheduled before experiment write."
        )
    if body.get("next_attempt") != record.initial_next_attempt:
        raise RuntimeError(
            f"Shipment {label!r} ({mask_awb(record.awb)}) has next_attempt="
            f"{scrub_text(repr(body.get('next_attempt')), extra_awbs=[record.awb])}, "
            "expected None matching initial baseline."
        )

    raw_timeline = body.get("timeline")
    if raw_timeline is not None and not isinstance(raw_timeline, list):
        raise RuntimeError(
            f"Shipment {label!r} ({mask_awb(record.awb)}) returned non-list timeline."
        )
    for entry in raw_timeline or []:
        if not isinstance(entry, dict):
            continue
        event_name = str(entry.get("event") or "").upper()
        if event_name in UNEXPECTED_BASELINE_EVENTS or "REATTEMPT" in event_name:
            raise RuntimeError(
                f"Shipment {label!r} ({mask_awb(record.awb)}) has unexpected prior "
                f"mutation event {event_name!r} in timeline."
            )

    redacted = redact_shipment_snapshot(body, known_awbs=[record.awb])
    live_timeline = list(redacted.get("timeline") or [])
    if live_timeline != list(record.initial_timeline or []):
        raise RuntimeError(
            f"Shipment {label!r} ({mask_awb(record.awb)}) live timeline does not match "
            "stored initial_timeline baseline."
        )

    return BaselineSnapshot(
        label=label,
        record=record,
        masked_awb=mask_awb(record.awb),
        synthetic_verified=True,
        initial_status=str(redacted.get("status") or ""),
        initial_next_attempt=redacted.get("next_attempt"),
        initial_timeline=live_timeline,
        captured_at_utc=response.completed_utc,
    )


def write_redacted_evidence(
    evidence_dir: str | Path,
    experiment_id: str,
    evidence: Mapping[str, Any],
    filename: str | None = None,
) -> Path:
    """Validate required fields and outcome, then atomically write redacted evidence JSON."""
    missing = sorted(REQUIRED_EVIDENCE_FIELDS - set(evidence.keys()))
    if missing:
        raise ValueError(
            f"Evidence for {experiment_id} missing required fields: {missing}"
        )
    outcome = evidence.get("outcome")
    if outcome not in VALID_OUTCOMES:
        raise ValueError(
            f"Invalid outcome {outcome!r}; expected one of {sorted(VALID_OUTCOMES)}."
        )

    out_dir = Path(evidence_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if filename is None:
        ts_slug = (
            str(evidence["utc_timestamp"])
            .replace(":", "")
            .replace("-", "")
            .replace(".", "")
        )
        filename = f"{experiment_id}_{ts_slug}.json"
    return atomic_write_json(out_dir / filename, dict(evidence))
