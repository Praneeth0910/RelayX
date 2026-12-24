"""Strictly read-only inspection utility for synthetic sandbox shipments."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib.redaction import mask_awb, redact_shipment_snapshot, scrub_text, utc_now_iso
from lib.runner_common import (
    build_run_id,
    build_shared_rate_limiter,
    resolve_env_config,
    response_raw_record,
)
from lib.shipment_store import DEFAULT_RAW_DIR, DEFAULT_STORE_PATH, ShipmentStore
from lib.tms_client import TmsClient


def _redact_ndr_lookup(ndr_body: Any, awb: str) -> Any:
    if isinstance(ndr_body, list):
        return [_redact_ndr_lookup(item, awb) for item in ndr_body]
    if isinstance(ndr_body, dict):
        if "data" in ndr_body and isinstance(ndr_body["data"], list):
            return {
                "data": [_redact_ndr_lookup(item, awb) for item in ndr_body["data"]],
                "total": ndr_body.get("total"),
                "page": ndr_body.get("page"),
                "per_page": ndr_body.get("per_page"),
                "next_page": ndr_body.get("next_page"),
            }
        safe: dict[str, Any] = {}
        for key in ("ndr_id", "reason_code", "attempt_no", "attempted_at", "payment_mode"):
            if key in ndr_body:
                val = ndr_body[key]
                safe[key] = scrub_text(str(val), extra_awbs=[awb]) if isinstance(val, str) else val
        if "courier_remark" in ndr_body and ndr_body["courier_remark"] is not None:
            safe["courier_remark"] = scrub_text(str(ndr_body["courier_remark"]), extra_awbs=[awb])
        if "awb" in ndr_body and ndr_body["awb"]:
            safe["masked_awb"] = mask_awb(str(ndr_body["awb"]))
        return safe
    return None


def inspect_shipments(
    client: TmsClient,
    store: ShipmentStore,
    labels: tuple[str, ...] = ("A", "B", "C"),
    save_raw: bool = True,
) -> dict[str, Any]:
    """Read-only GET inspection of synthetic shipments; NEVER performs writes or cleanup."""
    if client.allow_writes:
        raise RuntimeError(
            "inspect_shipments requires a read-only TmsClient (allow_writes=False)."
        )

    records = store.load()
    run_id = build_run_id()
    results: dict[str, Any] = {
        "inspected_at_utc": utc_now_iso(),
        "read_only": True,
        "shipments": {},
    }

    for label in labels:
        if label not in records:
            results["shipments"][label] = {"present_in_store": False}
            continue
        rec = store.get_verified_record(label)
        ship_resp = client.get_shipment(rec.awb)
        ndr_resp = client.get_ndr_by_awb(rec.awb)
        if save_raw:
            store.save_raw_artifact("inspect", run_id, f"shipment_{label}", response_raw_record(ship_resp))
            store.save_raw_artifact("inspect", run_id, f"ndr_{label}", response_raw_record(ndr_resp))

        results["shipments"][label] = {
            "present_in_store": True,
            "masked_awb": mask_awb(rec.awb),
            "created_via": rec.created_via,
            "shipment_http_status": ship_resp.status,
            "shipment": redact_shipment_snapshot(ship_resp.json_body, known_awbs=[rec.awb]),
            "ndr_http_status": ndr_resp.status,
            "ndr_lookup_shape": (
                "list"
                if isinstance(ndr_resp.json_body, list)
                else ("dict" if isinstance(ndr_resp.json_body, dict) else "other")
            ),
            "ndr": _redact_ndr_lookup(ndr_resp.json_body, rec.awb),
        }

    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only inspection of synthetic shipments A, B, C (no mutations)."
    )
    parser.add_argument("--labels", nargs="+", default=["A", "B", "C"])
    parser.add_argument("--store-path", default=str(DEFAULT_STORE_PATH))
    parser.add_argument("--raw-dir", default=str(DEFAULT_RAW_DIR))
    parser.add_argument("--rate-limit-state", default=None)
    args = parser.parse_args(argv)

    cfg = resolve_env_config()
    api_key = cfg.get("TMS_API_KEY", "")
    if not api_key:
        print("ERROR: TMS_API_KEY is not configured.", file=sys.stderr)
        return 2

    limiter = build_shared_rate_limiter(
        state_path=args.rate_limit_state,
        rpm_limit=int(cfg["TMS_RPM_LIMIT"]),
    )
    store = ShipmentStore(store_path=args.store_path, raw_dir=args.raw_dir)
    client = TmsClient(
        api_key=api_key,
        base_url=cfg["TMS_BASE_URL"],
        rate_limiter=limiter,
        allow_writes=False,
    )
    try:
        report = inspect_shipments(client=client, store=store, labels=tuple(args.labels))
    finally:
        client.close()

    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
