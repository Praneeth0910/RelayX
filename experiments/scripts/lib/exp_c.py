"""Experiment C runner: Concurrent Duplicate Dispatch via synchronization barrier."""

from __future__ import annotations

import argparse
import http.client
import json
from pathlib import Path
import sys
import threading
import time
from typing import Any
import uuid

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib.ist_dates import pick_default_reattempt_date, validate_reattempt_request
from lib.redaction import (
    redact_error_message,
    redact_headers,
    redact_response_body,
    redact_shipment_snapshot,
    sha256_hex,
    utc_now_iso,
)
from lib.runner_common import (
    build_run_id,
    build_shared_rate_limiter,
    canonical_payload_bytes,
    compute_new_timeline_entries,
    find_reattempt_timeline_entries,
    resolve_env_config,
    response_raw_record,
    verify_synthetic_origin_and_baseline,
    write_redacted_evidence,
)
from lib.shipment_store import DEFAULT_RAW_DIR, DEFAULT_STORE_PATH, ShipmentStore
from lib.tms_client import TmsClient, TmsClientError, WriteNotAuthorizedError

DEFAULT_EVIDENCE_DIR_C = Path("experiments/evidence/experiment-c")


def run_experiment_c(
    client: TmsClient,
    store: ShipmentStore,
    evidence_dir: str | Path = DEFAULT_EVIDENCE_DIR_C,
    confirm_live_writes: bool = False,
    date_str: str | None = None,
    slot: str = "afternoon",
    note: str = "RelayX Experiment C concurrent dispatch",
    idempotency_key: str | None = None,
    label: str = "C",
    barrier_timeout_sec: float = 30.0,
) -> dict[str, Any]:
    """Execute Experiment C: two independent HTTP clients coordinated with a Barrier."""
    if not confirm_live_writes:
        raise WriteNotAuthorizedError("Experiment C requires confirm_live_writes=True.")
    if not client.allow_writes:
        raise WriteNotAuthorizedError("Experiment C requires TmsClient.allow_writes=True.")

    chosen_date = date_str or pick_default_reattempt_date()
    validate_reattempt_request(chosen_date, slot)
    idem_key = idempotency_key or f"relayx-exp-c-{uuid.uuid4().hex}"
    payload = {"date": chosen_date, "slot": slot, "note": note}
    key_sha = sha256_hex(idem_key)
    payload_sha = sha256_hex(canonical_payload_bytes(payload))
    run_id = build_run_id()

    baseline = verify_synthetic_origin_and_baseline(
        client, store, label, run_id=run_id, experiment_id="experiment-c"
    )
    awb = baseline.record.awb
    baseline_reattempt = find_reattempt_timeline_entries(baseline.initial_timeline)

    ticket_1 = client.acquire_ticket()
    ticket_2 = client.acquire_ticket()
    tickets = [ticket_1, ticket_2]

    barrier = threading.Barrier(2, timeout=barrier_timeout_sec)
    worker_results: list[dict[str, Any]] = [{} for _ in range(2)]
    raw_responses: list[dict[str, Any] | None] = [None, None]

    def _worker(idx: int) -> None:
        client_name = f"Client-{idx + 1}"
        ticket = tickets[idx]
        conn: http.client.HTTPConnection | None = None
        record: dict[str, Any] = {
            "client_id": client_name,
            "barrier_released": False,
            "ticket_acquired_utc": ticket.acquired_at_utc,
        }
        try:
            try:
                conn = client.open_connection()
                conn.connect()
                record["socket_connected_utc"] = utc_now_iso()
            except Exception as exc:
                barrier.abort()
                if conn is not None:
                    try:
                        conn.close()
                    except OSError:
                        pass
                record["pre_barrier_error"] = redact_error_message(str(exc), extra_awbs=[awb])
                record["error_type"] = type(exc).__name__
                worker_results[idx] = record
                return

            try:
                barrier_idx = barrier.wait(timeout=barrier_timeout_sec)
                record["barrier_released"] = True
                record["barrier_index"] = barrier_idx
                record["barrier_released_utc"] = utc_now_iso()
            except threading.BrokenBarrierError as exc:
                if conn is not None:
                    try:
                        conn.close()
                    except OSError:
                        pass
                record["error_type"] = type(exc).__name__
                record["error_message"] = "Synchronization barrier aborted or timed out."
                worker_results[idx] = record
                return

            dispatch_mono = time.monotonic()
            record["dispatch_started_utc"] = utc_now_iso()
            try:
                resp = client.post_reattempt_with_ticket(
                    ticket=ticket,
                    awb=awb,
                    payload=payload,
                    idempotency_key=idem_key,
                    connection=conn,
                )
                raw_responses[idx] = response_raw_record(resp)
                record["http_status"] = resp.status
                record["reason"] = resp.reason
                record["headers_redacted"] = redact_headers(resp.headers, extra_awbs=[awb])
                record["body_summary"] = redact_response_body(resp.body_bytes, known_awbs=[awb])
                record["started_utc"] = resp.started_utc
                record["completed_utc"] = resp.completed_utc
                record["elapsed_ms"] = (time.monotonic() - dispatch_mono) * 1000.0
            except (TmsClientError, OSError, TimeoutError, http.client.HTTPException) as exc:
                err_type = exc.error_type if isinstance(exc, TmsClientError) else type(exc).__name__
                err_msg = (
                    redact_error_message(exc.message, extra_awbs=[awb])
                    if isinstance(exc, TmsClientError)
                    else redact_error_message(str(exc), extra_awbs=[awb])
                )
                record["error_type"] = err_type
                record["error_message"] = err_msg
                record["completed_utc"] = utc_now_iso()
                record["elapsed_ms"] = (time.monotonic() - dispatch_mono) * 1000.0
        finally:
            if conn is not None:
                try:
                    conn.close()
                except OSError:
                    pass
            worker_results[idx] = record

    threads = [
        threading.Thread(target=_worker, args=(0,), name="exp-c-client-1", daemon=True),
        threading.Thread(target=_worker, args=(1,), name="exp-c-client-2", daemon=True),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=barrier_timeout_sec + client.connect_timeout_sec + client.read_timeout_sec + 10.0)

    for idx, raw_rec in enumerate(raw_responses):
        if raw_rec is not None:
            store.save_raw_artifact("experiment-c", run_id, f"client_{idx + 1}_post", raw_rec)

    final_get = None
    final_snapshot: dict[str, Any] = {}
    reconcile_obs: dict[str, Any]
    reconcile_error: str | None = None
    try:
        final_get = client.get_shipment(awb)
        store.save_raw_artifact("experiment-c", run_id, "final_get", response_raw_record(final_get))
        if final_get.status == 200 and isinstance(final_get.json_body, dict):
            final_snapshot = redact_shipment_snapshot(final_get.json_body, known_awbs=[awb])
        reconcile_obs = {
            "client_id": "reconcile_get",
            "method": "GET",
            "http_status": final_get.status,
            "started_utc": final_get.started_utc,
            "completed_utc": final_get.completed_utc,
        }
    except TmsClientError as exc:
        err_msg = redact_error_message(exc.message, extra_awbs=[awb])
        reconcile_error = f"{exc.error_type}: {err_msg}"
        reconcile_obs = {
            "client_id": "reconcile_get",
            "method": "GET",
            "result": "transport_error",
            "error_type": exc.error_type,
            "message": err_msg,
            "started_utc": exc.started_utc,
            "completed_utc": exc.completed_utc,
        }

    final_timeline = list(final_snapshot.get("timeline") or [])
    new_entries = compute_new_timeline_entries(baseline.initial_timeline, final_timeline)
    final_reattempt = find_reattempt_timeline_entries(final_timeline)
    reattempt_delta = len(final_reattempt) - len(baseline_reattempt)

    both_barrier_released = all(bool(r.get("barrier_released")) for r in worker_results)
    http_statuses = [r.get("http_status") for r in worker_results]
    two_2xx_responses = all(isinstance(s, int) and 200 <= s < 300 for s in http_statuses)
    any_2xx_response = any(isinstance(s, int) and 200 <= s < 300 for s in http_statuses)

    observed_facts: list[str] = [
        f"Verified synthetic shipment {label} ({baseline.masked_awb}) created_via={baseline.record.created_via} with initial status={baseline.initial_status}.",
        f"Worker barrier_released={[r.get('barrier_released') for r in worker_results]}, http_statuses={http_statuses}.",
    ]
    if final_get is not None:
        observed_facts.append(
            f"Final GET returned HTTP {final_get.status}; status={final_snapshot.get('status')}, "
            f"next_attempt={final_snapshot.get('next_attempt')}, reattempt_timeline_delta={reattempt_delta}."
        )
    else:
        observed_facts.append(f"Final GET failed with transport error {reconcile_error}.")

    inferences: list[str] = []
    assumptions: list[str] = [
        "Pre-connecting two independent HTTP/HTTPS sockets and synchronizing via threading.Barrier dispatches both POST writes concurrently.",
    ]
    unsupported_conclusions: list[str] = [
        "Two concurrent HTTP 200 responses do not by themselves prove two logical operations occurred.",
    ]
    limitations: list[str] = []

    duplicate_effects_detected: bool | None = None
    if not both_barrier_released:
        outcome = "INCONCLUSIVE"
        limitations.append("At least one client failed before or at the synchronization barrier.")
    elif final_get is None:
        outcome = "INCONCLUSIVE"
        limitations.append(f"Final reconciliation GET failed with {reconcile_error}.")
    elif final_get.status != 200:
        outcome = "INCONCLUSIVE"
        limitations.append(f"Final reconciliation GET returned HTTP {final_get.status}.")
    elif reattempt_delta > 1:
        duplicate_effects_detected = True
        outcome = "PASS"
        inferences.append(
            f"Concurrent duplicate dispatch produced {reattempt_delta} REATTEMPT_SCHEDULED timeline entries (duplicate logical effects detected)."
        )
    elif (
        any_2xx_response
        and reattempt_delta == 1
        and final_snapshot.get("status") == "REATTEMPT_SCHEDULED"
        and final_snapshot.get("next_attempt") == {"date": chosen_date, "slot": slot}
    ):
        duplicate_effects_detected = False
        outcome = "PASS"
        if two_2xx_responses:
            inferences.append(
                "Both concurrent clients received 2xx responses, and reconciled final state/timeline confirmed exactly ONE logical REATTEMPT_SCHEDULED operation."
            )
        else:
            inferences.append(
                f"Concurrent dispatch yielded statuses {http_statuses} with exactly ONE logical REATTEMPT_SCHEDULED operation committed."
            )
    else:
        outcome = "INCONCLUSIVE"
        limitations.append(
            f"Cannot disambiguate single vs duplicate execution (http_statuses={http_statuses}, "
            f"reattempt_delta={reattempt_delta}, status={final_snapshot.get('status')!r}, "
            f"next_attempt={final_snapshot.get('next_attempt')!r})."
        )

    evidence = {
        "experiment_id": "experiment-c",
        "run_id": run_id,
        "utc_timestamp": utc_now_iso(),
        "masked_awb": baseline.masked_awb,
        "idempotency_key_sha256": key_sha,
        "payload_sha256": payload_sha,
        "requested_reattempt": {"date": chosen_date, "slot": slot},
        "pre_write_state": {
            "synthetic_verified": baseline.synthetic_verified,
            "created_via": baseline.record.created_via,
            "initial_status": baseline.initial_status,
            "initial_next_attempt": baseline.initial_next_attempt,
            "initial_timeline": baseline.initial_timeline,
            "captured_at_utc": baseline.captured_at_utc,
        },
        "both_barrier_released": both_barrier_released,
        "two_2xx_responses": two_2xx_responses,
        "duplicate_effects_detected": duplicate_effects_detected,
        "observed_requests": [
            *worker_results,
            reconcile_obs,
        ],
        "post_write_state": {
            "snapshot": final_snapshot,
            "complete_timeline": final_timeline,
            "new_timeline_entries_since_baseline": new_entries,
            "reattempt_timeline_entries": final_reattempt,
            "reattempt_timeline_delta": reattempt_delta,
        },
        "observed_facts": observed_facts,
        "inferences": inferences,
        "assumptions": assumptions,
        "unsupported_conclusions": unsupported_conclusions,
        "limitations": limitations,
        "outcome": outcome,
    }
    evidence_file = write_redacted_evidence(evidence_dir, "experiment-c", evidence)
    evidence["evidence_path"] = str(evidence_file)
    return evidence


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run Experiment C: Concurrent Duplicate Dispatch."
    )
    parser.add_argument("--confirm-live-writes", action="store_true")
    parser.add_argument("--evidence-dir", default=str(DEFAULT_EVIDENCE_DIR_C))
    parser.add_argument("--store-path", default=str(DEFAULT_STORE_PATH))
    parser.add_argument("--raw-dir", default=str(DEFAULT_RAW_DIR))
    parser.add_argument("--rate-limit-state", default=None)
    parser.add_argument("--date", default=None)
    parser.add_argument("--slot", default="afternoon", choices=["morning", "afternoon", "evening"])
    parser.add_argument("--idempotency-key", default=None)
    parser.add_argument("--label", default="C")
    parser.add_argument("--barrier-timeout-sec", type=float, default=30.0)
    args = parser.parse_args(argv)

    if not args.confirm_live_writes:
        print("ERROR: --confirm-live-writes is required.", file=sys.stderr)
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
        result = run_experiment_c(
            client=client,
            store=store,
            evidence_dir=args.evidence_dir,
            confirm_live_writes=args.confirm_live_writes,
            date_str=args.date,
            slot=args.slot,
            idempotency_key=args.idempotency_key,
            label=args.label,
            barrier_timeout_sec=args.barrier_timeout_sec,
        )
    finally:
        client.close()

    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["outcome"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
