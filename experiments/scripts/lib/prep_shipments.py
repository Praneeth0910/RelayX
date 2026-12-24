"""Create and verify synthetic NDR shipments A, B, and C via POST /v1/sandbox/ndr."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib.redaction import mask_awb, redact_shipment_snapshot, utc_now_iso
from lib.runner_common import (
    build_run_id,
    build_shared_rate_limiter,
    resolve_env_config,
    response_raw_record,
)
from lib.shipment_store import (
    DEFAULT_RAW_DIR,
    DEFAULT_STORE_PATH,
    SYNTHETIC_ORIGIN_ENDPOINT,
    ShipmentStore,
    SyntheticShipmentRecord,
)
from lib.tms_client import TmsClient, WriteNotAuthorizedError


def _extract_awb_and_ndr_id(json_body: Any) -> tuple[str, str | None]:
    if not isinstance(json_body, dict):
        raise RuntimeError("POST /v1/sandbox/ndr returned non-object JSON body.")
    payload = json_body.get("data") if isinstance(json_body.get("data"), dict) else json_body
    awb = payload.get("awb") or json_body.get("awb")
    ndr_id = payload.get("ndr_id") or json_body.get("ndr_id")
    if not awb or not str(awb).strip():
        raise RuntimeError("POST /v1/sandbox/ndr response did not include an 'awb'.")
    return str(awb).strip(), (str(ndr_id).strip() if ndr_id is not None else None)


def prepare_synthetic_shipments(
    client: TmsClient,
    store: ShipmentStore,
    labels: tuple[str, ...] = ("A", "B", "C"),
    confirm_live_writes: bool = False,
    overwrite: bool = False,
    reason_code: str = "FUTURE_DELIVERY_REQUESTED",
    language: str = "en",
    customer_prefix: str = "RelayX Synthetic",
) -> dict[str, SyntheticShipmentRecord]:
    """Provision synthetic NDR shipments only when explicitly authorized."""
    if not confirm_live_writes:
        raise WriteNotAuthorizedError(
            "Refusing to create synthetic shipments without confirm_live_writes=True."
        )
    if not client.allow_writes:
        raise WriteNotAuthorizedError(
            "Refusing to create synthetic shipments: TmsClient.allow_writes is False."
        )
    if not labels:
        raise ValueError("labels must be non-empty.")
    if any(not isinstance(lbl, str) or not lbl.strip() for lbl in labels):
        raise ValueError(f"All labels must be non-empty strings: {list(labels)!r}")
    if len(set(labels)) != len(labels):
        raise ValueError(f"Duplicate labels are not allowed: {list(labels)!r}")

    existing = store.load()
    if not overwrite:
        conflicts = [lbl for lbl in labels if lbl in existing]
        if conflicts:
            raise RuntimeError(
                f"Synthetic shipment(s) {conflicts} already exist in {store.store_path}. "
                "Pass overwrite=True to replace."
            )

    run_id = build_run_id()
    updated = dict(existing)

    for label in labels:
        req_payload = {
            "reason_code": reason_code,
            "language": language,
            "customer_name": f"{customer_prefix} {label}",
        }
        create_resp = client.create_sandbox_ndr(req_payload)
        store.save_raw_artifact("prep", run_id, f"create_{label}", response_raw_record(create_resp))
        if create_resp.status < 200 or create_resp.status >= 300:
            raise RuntimeError(
                f"POST /v1/sandbox/ndr failed for label {label!r} with HTTP {create_resp.status}."
            )

        awb, ndr_id = _extract_awb_and_ndr_id(create_resp.json_body)
        for other_label, other_rec in updated.items():
            if other_label != label and other_rec.awb == awb:
                raise RuntimeError(
                    f"Sandbox returned duplicate AWB {mask_awb(awb)} for label {label!r}, "
                    f"already stored under label {other_label!r}."
                )

        get_resp = client.get_shipment(awb)
        store.save_raw_artifact("prep", run_id, f"verify_{label}", response_raw_record(get_resp))
        if get_resp.status != 200 or not isinstance(get_resp.json_body, dict):
            raise RuntimeError(
                f"GET /v1/shipments/{{awb}} verification failed for {label!r} "
                f"({mask_awb(awb)}): HTTP {get_resp.status}"
            )
        if get_resp.json_body.get("status") != "NDR":
            raise RuntimeError(
                f"Newly created synthetic shipment {label!r} ({mask_awb(awb)}) has "
                f"status={get_resp.json_body.get('status')!r}, expected 'NDR'."
            )

        redacted = redact_shipment_snapshot(get_resp.json_body, known_awbs=[awb])
        record = SyntheticShipmentRecord(
            label=label,
            awb=awb,
            created_via=SYNTHETIC_ORIGIN_ENDPOINT,
            created_at_utc=utc_now_iso(),
            synthetic_ndr_id=ndr_id,
            initial_status=str(redacted.get("status") or "NDR"),
            initial_next_attempt=redacted.get("next_attempt"),
            initial_timeline=list(redacted.get("timeline") or []),
        )
        updated[label] = record
        store.save(updated)

    return {lbl: updated[lbl] for lbl in labels}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Prepare synthetic NDR shipments A, B, C via POST /v1/sandbox/ndr."
    )
    parser.add_argument(
        "--confirm-live-writes",
        action="store_true",
        help="Explicitly authorize live POST /v1/sandbox/ndr writes.",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Overwrite existing shipment records in synthetic_shipments.json.",
    )
    parser.add_argument(
        "--labels",
        nargs="+",
        default=["A", "B", "C"],
        help="Shipment labels to create (default: A B C).",
    )
    parser.add_argument("--reason-code", default="FUTURE_DELIVERY_REQUESTED")
    parser.add_argument("--language", default="en")
    parser.add_argument("--store-path", default=str(DEFAULT_STORE_PATH))
    parser.add_argument("--raw-dir", default=str(DEFAULT_RAW_DIR))
    parser.add_argument("--rate-limit-state", default=None)
    args = parser.parse_args(argv)

    if not args.confirm_live_writes:
        print(
            "ERROR: --confirm-live-writes is required before sending live TMS writes.",
            file=sys.stderr,
        )
        return 2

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
        allow_writes=True,
    )
    try:
        created = prepare_synthetic_shipments(
            client=client,
            store=store,
            labels=tuple(args.labels),
            confirm_live_writes=args.confirm_live_writes,
            overwrite=args.overwrite,
            reason_code=args.reason_code,
            language=args.language,
        )
    finally:
        client.close()

    summary = {
        lbl: {
            "masked_awb": mask_awb(rec.awb),
            "created_via": rec.created_via,
            "initial_status": rec.initial_status,
            "initial_next_attempt": rec.initial_next_attempt,
            "initial_timeline_count": len(rec.initial_timeline),
        }
        for lbl, rec in created.items()
    }
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
