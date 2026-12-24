"""Local git-ignored synthetic shipment provenance and raw artifact storage."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import tempfile
from typing import Any

from .redaction import mask_awb

SYNTHETIC_ORIGIN_ENDPOINT = "POST /v1/sandbox/ndr"
DEFAULT_STORE_PATH = Path("experiments/local/synthetic_shipments.json")
DEFAULT_RAW_DIR = Path("experiments/evidence/raw")


@dataclass(frozen=True)
class SyntheticShipmentRecord:
    """Provenance and initial baseline record for a synthetic sandbox shipment."""

    label: str
    awb: str
    created_via: str
    created_at_utc: str
    synthetic_ndr_id: str | None
    initial_status: str
    initial_next_attempt: Any
    initial_timeline: list[dict[str, Any]]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SyntheticShipmentRecord:
        return cls(
            label=str(data["label"]),
            awb=str(data["awb"]),
            created_via=str(data["created_via"]),
            created_at_utc=str(data["created_at_utc"]),
            synthetic_ndr_id=(
                str(data["synthetic_ndr_id"])
                if data.get("synthetic_ndr_id") is not None
                else None
            ),
            initial_status=str(data["initial_status"]),
            initial_next_attempt=data.get("initial_next_attempt"),
            initial_timeline=list(data.get("initial_timeline") or []),
        )


def atomic_write_json(target_path: Path, payload: Any) -> Path:
    """Atomically write JSON via temp file + fsync + os.replace."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    tmp_fd, tmp_name = tempfile.mkstemp(
        prefix=".tmp_",
        suffix=".json",
        dir=str(target_path.parent),
    )
    try:
        with os.fdopen(tmp_fd, "w", encoding="utf-8") as handle:
            handle.write(serialized)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, target_path)
    except BaseException:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise
    return target_path


class ShipmentStore:
    """Manages local synthetic AWB provenance and git-ignored raw HTTP artifacts."""

    def __init__(
        self,
        store_path: str | Path = DEFAULT_STORE_PATH,
        raw_dir: str | Path = DEFAULT_RAW_DIR,
    ) -> None:
        self.store_path = Path(store_path)
        self.raw_dir = Path(raw_dir)

    def load(self) -> dict[str, SyntheticShipmentRecord]:
        if not self.store_path.exists():
            return {}
        raw = self.store_path.read_text(encoding="utf-8").strip()
        if not raw:
            return {}
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError(f"Expected JSON object in {self.store_path}")
        shipments_obj = data.get("shipments", data)
        if not isinstance(shipments_obj, dict):
            raise ValueError(f"Invalid shipments map in {self.store_path}")
        records: dict[str, SyntheticShipmentRecord] = {}
        for label, item in shipments_obj.items():
            if isinstance(item, dict):
                records[label] = SyntheticShipmentRecord.from_dict(item)
        return records

    def save(self, records: dict[str, SyntheticShipmentRecord]) -> Path:
        envelope = {
            "schema_version": 1,
            "shipments": {label: rec.to_dict() for label, rec in sorted(records.items())},
        }
        return atomic_write_json(self.store_path, envelope)

    def get_verified_record(self, label: str) -> SyntheticShipmentRecord:
        records = self.load()
        if label not in records:
            raise RuntimeError(
                f"Synthetic shipment {label!r} not found in {self.store_path}. "
                "Run prepare-shipments first."
            )
        rec = records[label]
        if not rec.awb or not rec.awb.strip():
            raise RuntimeError(f"Synthetic shipment {label!r} has an empty AWB.")
        if rec.created_via != SYNTHETIC_ORIGIN_ENDPOINT:
            raise RuntimeError(
                f"Refusing shipment {label!r} ({mask_awb(rec.awb)}): "
                f"created_via={rec.created_via!r} != {SYNTHETIC_ORIGIN_ENDPOINT!r}."
            )
        return rec

    def save_raw_artifact(
        self,
        experiment_id: str,
        run_id: str,
        artifact_name: str,
        payload: Any,
    ) -> Path:
        safe_exp = experiment_id.replace("/", "_").replace("\\", "_")
        safe_name = artifact_name.replace("/", "_").replace("\\", "_")
        target = self.raw_dir / safe_exp / f"{run_id}_{safe_name}.json"
        return atomic_write_json(target, payload)
