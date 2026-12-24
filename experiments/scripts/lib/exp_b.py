"""Experiment B runner: Idempotency-Key Payload Conflict validation."""

from __future__ import annotations

import argparse
import http.client
import json
from pathlib import Path
import sys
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

DEFAULT_EVIDENCE_DIR_B = Path("experiments/evidence/experiment-b")


def _extract_slot(snapshot: dict[str, Any]) -> str | None:
    na = snapshot.get("next_attempt")
    if isinstance(na, dict) and na.get("slot") is not None:
        return str(na["slot"])
    return None


def _responses_equivalent(
    resp1_snapshot: dict[str, Any],
    resp2_snapshot: dict[str, Any],
    status1: int,
    status2: int,
    body_bytes_1: bytes | None = None,
    body_bytes_2: bytes | None = None,
) -> bool:
    if status1 != status2:
        return False
    if not resp1_snapshot.get("status") or not isinstance(resp1_snapshot.get("next_attempt"), dict):
        return False
    if not resp2_snapshot.get("status") or not isinstance(resp2_snapshot.get("next_attempt"), dict):
        return False
    if body_bytes_1 is not None and body_bytes_2 is not None:
        if sha256_hex(body_bytes_1) == sha256_hex(body_bytes_2):
            return True
        err_1 = redact_response_body(body_bytes_1).get("error_fields")
        err_2 = redact_response_body(body_bytes_2).get("error_fields")
        if err_1 != err_2:
            return False
    return resp1_snapshot == resp2_snapshot


def run_experiment_b(
    client: TmsClient,
    store: ShipmentStore,
    evidence_dir: str | Path = DEFAULT_EVIDENCE_DIR_B,
    confirm_live_writes: bool = False,
    date_str: str | None = None,
    slot_1: str = "morning",
    slot_2: str = "evening",
    note: str = "RelayX Experiment B conflict validation",
    idempotency_key: str | None = None,
    label: str = "B",
) -> dict[str, Any]:
    """Execute Experiment B: same Idempotency-Key with conflicting slots."""
    if not confirm_live_writes:
        raise WriteNotAuthorizedError("Experiment B requires confirm_live_writes=True.")
    if not client.allow_writes:
        raise WriteNotAuthorizedError("Experiment B requires TmsClient.allow_writes=True.")
    if slot_1 == slot_2:
        raise ValueError("Experiment B requires two distinct slots (e.g. morning vs evening).")

    chosen_date = date_str or pick_default_reattempt_date()
    validate_reattempt_request(chosen_date, slot_1)
    validate_reattempt_request(chosen_date, slot_2)

    idem_key = idempotency_key or f"relayx-exp-b-{uuid.uuid4().hex}"
    payload_1 = {"date": chosen_date, "slot": slot_1, "note": note}
    payload_2 = {"date": chosen_date, "slot": slot_2, "note": note}
    key_sha = sha256_hex(idem_key)
    payload_1_sha = sha256_hex(canonical_payload_bytes(payload_1))
    payload_2_sha = sha256_hex(canonical_payload_bytes(payload_2))
    run_id = build_run_id()

    baseline = verify_synthetic_origin_and_baseline(
        client, store, label, run_id=run_id, experiment_id="experiment-b"
    )
    awb = baseline.record.awb
    baseline_reattempt = find_reattempt_timeline_entries(baseline.initial_timeline)

    observed_requests: list[dict[str, Any]] = []
    observed_facts: list[str] = [
        f"Verified synthetic shipment {label} ({baseline.masked_awb}) created_via={baseline.record.created_via} with initial status={baseline.initial_status}."
    ]
    inferences: list[str] = []
    assumptions: list[str] = [
        "GET /v1/shipments/{awb} reflects authoritative committed slot and timeline entries immediately after each POST.",
    ]
    unsupported_conclusions: list[str] = [
        "HTTP status code alone on Request 2 does not prove whether TMS replayed Request 1, rejected Request 2, or mutated state.",
    ]
    limitations: list[str] = []

    classification = "INCONCLUSIVE"
    external_idempotency_safe: bool | None = None
    outcome = "INCONCLUSIVE"
    response_equivalent: bool | None = None
    final_snapshot: dict[str, Any] = {}
    intermediate_snapshot: dict[str, Any] = {}

    # Request 1
    req1_resp = None
    req1_snapshot: dict[str, Any] = {}
    try:
        req1_resp = client.post_reattempt(awb, payload_1, idem_key)
        store.save_raw_artifact("experiment-b", run_id, "request_1_post", response_raw_record(req1_resp))
        req1_snapshot = redact_shipment_snapshot(req1_resp.json_body, known_awbs=[awb])
        observed_requests.append(
            {
                "request_index": 1,
                "slot": slot_1,
                "payload_sha256": payload_1_sha,
                "http_status": req1_resp.status,
                "reason": req1_resp.reason,
                "headers_redacted": redact_headers(req1_resp.headers, extra_awbs=[awb]),
                "body_summary": redact_response_body(req1_resp.body_bytes, known_awbs=[awb]),
                "started_utc": req1_resp.started_utc,
                "completed_utc": req1_resp.completed_utc,
            }
        )
        observed_facts.append(f"Request 1 (slot={slot_1}) returned HTTP {req1_resp.status}.")
    except (TmsClientError, OSError, TimeoutError, http.client.HTTPException) as exc:
        err_type = exc.error_type if isinstance(exc, TmsClientError) else type(exc).__name__
        err_msg = exc.message if isinstance(exc, TmsClientError) else redact_error_message(str(exc), extra_awbs=[awb])
        observed_requests.append(
            {
                "request_index": 1,
                "slot": slot_1,
                "payload_sha256": payload_1_sha,
                "result": "transport_error",
                "error_type": err_type,
                "message": err_msg,
                "completed_utc": utc_now_iso(),
            }
        )
        observed_facts.append(f"Request 1 failed with transport error {err_type}: {err_msg}.")

    # Request-1 Commit Guard
    req1_committed = False
    if req1_resp is not None and 200 <= req1_resp.status < 300:
        try:
            inter_get = client.get_shipment(awb)
            store.save_raw_artifact("experiment-b", run_id, "intermediate_get", response_raw_record(inter_get))
            if inter_get.status == 200 and isinstance(inter_get.json_body, dict):
                intermediate_snapshot = redact_shipment_snapshot(inter_get.json_body, known_awbs=[awb])
                if (
                    intermediate_snapshot.get("status") == "REATTEMPT_SCHEDULED"
                    and intermediate_snapshot.get("next_attempt") == {"date": chosen_date, "slot": slot_1}
                ):
                    req1_committed = True
            observed_requests.append(
                {
                    "request_index": "1_verify",
                    "method": "GET",
                    "http_status": inter_get.status,
                    "started_utc": inter_get.started_utc,
                    "completed_utc": inter_get.completed_utc,
                    "observed_slot": _extract_slot(intermediate_snapshot),
                    "observed_next_attempt": intermediate_snapshot.get("next_attempt"),
                }
            )
            observed_facts.append(
                f"Intermediate GET after Request 1 returned HTTP {inter_get.status}; "
                f"status={intermediate_snapshot.get('status')}, next_attempt={intermediate_snapshot.get('next_attempt')}."
            )
        except TmsClientError as exc:
            err_msg = redact_error_message(exc.message, extra_awbs=[awb])
            observed_requests.append(
                {
                    "request_index": "1_verify",
                    "method": "GET",
                    "result": "transport_error",
                    "error_type": exc.error_type,
                    "message": err_msg,
                    "started_utc": exc.started_utc,
                    "completed_utc": exc.completed_utc,
                }
            )
            observed_facts.append(
                f"Intermediate GET after Request 1 failed with transport error {exc.error_type}: {err_msg}."
            )
            limitations.append(
                f"Intermediate reconciliation GET after Request 1 failed with {exc.error_type}: {err_msg}."
            )
    else:
        try:
            reconcile_get = client.get_shipment(awb)
            store.save_raw_artifact("experiment-b", run_id, "req1_guard_get", response_raw_record(reconcile_get))
            if reconcile_get.status == 200 and isinstance(reconcile_get.json_body, dict):
                final_snapshot = redact_shipment_snapshot(reconcile_get.json_body, known_awbs=[awb])
            observed_requests.append(
                {
                    "request_index": "1_guard_reconcile",
                    "method": "GET",
                    "http_status": reconcile_get.status,
                    "started_utc": reconcile_get.started_utc,
                    "completed_utc": reconcile_get.completed_utc,
                }
            )
        except TmsClientError as exc:
            err_msg = redact_error_message(exc.message, extra_awbs=[awb])
            observed_requests.append(
                {
                    "request_index": "1_guard_reconcile",
                    "method": "GET",
                    "result": "transport_error",
                    "error_type": exc.error_type,
                    "message": err_msg,
                    "started_utc": exc.started_utc,
                    "completed_utc": exc.completed_utc,
                }
            )
            limitations.append(
                f"Request-1 guard reconciliation GET failed with {exc.error_type}: {err_msg}."
            )

    if not req1_committed:
        limitations.append(
            "Request 1 did not deterministically commit slot_1; halted before Request 2 (request_1_did_not_commit)."
        )
        if not final_snapshot:
            final_snapshot = intermediate_snapshot
    else:
        # Request 2 (conflicting slot, identical Idempotency-Key)
        req2_resp = None
        req2_snapshot: dict[str, Any] = {}
        try:
            req2_resp = client.post_reattempt(awb, payload_2, idem_key)
            store.save_raw_artifact("experiment-b", run_id, "request_2_post", response_raw_record(req2_resp))
            req2_snapshot = redact_shipment_snapshot(req2_resp.json_body, known_awbs=[awb])
            observed_requests.append(
                {
                    "request_index": 2,
                    "slot": slot_2,
                    "payload_sha256": payload_2_sha,
                    "http_status": req2_resp.status,
                    "reason": req2_resp.reason,
                    "headers_redacted": redact_headers(req2_resp.headers, extra_awbs=[awb]),
                    "body_summary": redact_response_body(req2_resp.body_bytes, known_awbs=[awb]),
                    "started_utc": req2_resp.started_utc,
                    "completed_utc": req2_resp.completed_utc,
                }
            )
            observed_facts.append(f"Request 2 (slot={slot_2}, same key) returned HTTP {req2_resp.status}.")
        except (TmsClientError, OSError, TimeoutError, http.client.HTTPException) as exc:
            err_type = exc.error_type if isinstance(exc, TmsClientError) else type(exc).__name__
            err_msg = exc.message if isinstance(exc, TmsClientError) else redact_error_message(str(exc), extra_awbs=[awb])
            observed_requests.append(
                {
                    "request_index": 2,
                    "slot": slot_2,
                    "payload_sha256": payload_2_sha,
                    "result": "transport_error",
                    "error_type": err_type,
                    "message": err_msg,
                    "completed_utc": utc_now_iso(),
                }
            )
            limitations.append(f"Request 2 failed with transport error {err_type}: {err_msg}.")

        final_get = None
        try:
            final_get = client.get_shipment(awb)
            store.save_raw_artifact("experiment-b", run_id, "final_get", response_raw_record(final_get))
            if final_get.status == 200 and isinstance(final_get.json_body, dict):
                final_snapshot = redact_shipment_snapshot(final_get.json_body, known_awbs=[awb])
            observed_requests.append(
                {
                    "request_index": "final_get",
                    "method": "GET",
                    "http_status": final_get.status,
                    "started_utc": final_get.started_utc,
                    "completed_utc": final_get.completed_utc,
                }
            )
        except TmsClientError as exc:
            err_msg = redact_error_message(exc.message, extra_awbs=[awb])
            observed_requests.append(
                {
                    "request_index": "final_get",
                    "method": "GET",
                    "result": "transport_error",
                    "error_type": exc.error_type,
                    "message": err_msg,
                    "started_utc": exc.started_utc,
                    "completed_utc": exc.completed_utc,
                }
            )
            limitations.append(
                f"Final reconciliation GET failed with {exc.error_type}: {err_msg}."
            )

        final_timeline = list(final_snapshot.get("timeline") or [])
        final_reattempt = find_reattempt_timeline_entries(final_timeline)
        reattempt_delta = len(final_reattempt) - len(baseline_reattempt)
        final_status = final_snapshot.get("status")
        final_next = final_snapshot.get("next_attempt")
        final_date = final_next.get("date") if isinstance(final_next, dict) else None
        final_slot = _extract_slot(final_snapshot)

        if final_get is not None:
            observed_facts.append(
                f"Final GET returned HTTP {final_get.status}; final status={final_status}, "
                f"final next_attempt={final_next}, reattempt_timeline_delta={reattempt_delta}."
            )

        if req2_resp is not None and req1_resp is not None:
            response_equivalent = _responses_equivalent(
                req1_snapshot,
                req2_snapshot,
                req1_resp.status,
                req2_resp.status,
                body_bytes_1=req1_resp.body_bytes,
                body_bytes_2=req2_resp.body_bytes,
            )

        state_matches_req1 = (
            final_status == "REATTEMPT_SCHEDULED"
            and final_date == chosen_date
            and final_next == {"date": chosen_date, "slot": slot_1}
            and reattempt_delta == 1
        )

        if (
            req2_resp is None
            or final_get is None
            or final_get.status != 200
            or req2_resp.status >= 500
            or req2_resp.status == 429
        ):
            classification = "INCONCLUSIVE"
            external_idempotency_safe = None
            outcome = "INCONCLUSIVE"
            limitations.append("Request 2 or final GET did not yield a deterministic non-transient outcome.")
        elif reattempt_delta >= 2:
            classification = "BOTH_PAYLOADS_EXECUTED"
            external_idempotency_safe = False
            outcome = "PASS"
            inferences.append(
                "TMS executed both conflicting payloads despite identical Idempotency-Key; external idempotency is UNSAFE for payload mismatch."
            )
        elif final_slot == slot_2:
            classification = "SECOND_PAYLOAD_EXECUTED"
            external_idempotency_safe = False
            outcome = "PASS"
            inferences.append(
                "TMS overwrote/executed the second conflicting payload under the same Idempotency-Key; external idempotency is UNSAFE."
            )
        elif state_matches_req1 and req2_resp.status in {400, 409, 422}:
            classification = "CONFLICT_REJECTED"
            external_idempotency_safe = True
            outcome = "PASS"
            inferences.append(
                "TMS rejected the conflicting payload with a 4xx conflict status while preserving Request 1's committed state."
            )
        elif state_matches_req1 and 200 <= req2_resp.status < 300 and response_equivalent is True:
            classification = "ORIGINAL_RESPONSE_REPLAYED"
            external_idempotency_safe = True
            outcome = "PASS"
            inferences.append(
                "TMS replayed the original Request 1 response and preserved slot_1 without executing slot_2."
            )
        elif state_matches_req1:
            classification = "OTHER"
            external_idempotency_safe = False
            outcome = "PASS"
            inferences.append(
                f"TMS preserved Request 1 state (single reattempt event on {chosen_date} {slot_1}), "
                f"but Request 2 returned HTTP {req2_resp.status} with non-equivalent/unexpected payload; "
                "external idempotency safety is NOT unambiguously proven (treated as UNSAFE)."
            )
        else:
            classification = "INCONCLUSIVE"
            external_idempotency_safe = None
            outcome = "INCONCLUSIVE"
            limitations.append(
                f"Could not disambiguate final_status={final_status!r}, final_date={final_date!r}, "
                f"final_slot={final_slot!r}, reattempt_delta={reattempt_delta}, req2_status={req2_resp.status}."
            )

    final_tl = list(final_snapshot.get("timeline") or [])
    evidence = {
        "experiment_id": "experiment-b",
        "run_id": run_id,
        "utc_timestamp": utc_now_iso(),
        "masked_awb": baseline.masked_awb,
        "idempotency_key_sha256": key_sha,
        "payload_sha256": payload_1_sha,
        "payload_2_sha256": payload_2_sha,
        "requested_date": chosen_date,
        "slot_1": slot_1,
        "slot_2": slot_2,
        "pre_write_state": {
            "synthetic_verified": baseline.synthetic_verified,
            "created_via": baseline.record.created_via,
            "initial_status": baseline.initial_status,
            "initial_next_attempt": baseline.initial_next_attempt,
            "initial_timeline": baseline.initial_timeline,
            "captured_at_utc": baseline.captured_at_utc,
        },
        "observed_requests": observed_requests,
        "response_equivalent": response_equivalent,
        "classification": classification,
        "external_idempotency_safe": external_idempotency_safe,
        "post_write_state": {
            "snapshot": final_snapshot,
            "complete_timeline": final_tl,
            "new_timeline_entries_since_baseline": compute_new_timeline_entries(
                baseline.initial_timeline, final_tl
            ),
            "reattempt_timeline_entries": find_reattempt_timeline_entries(final_tl),
        },
        "observed_facts": observed_facts,
        "inferences": inferences,
        "assumptions": assumptions,
        "unsupported_conclusions": unsupported_conclusions,
        "limitations": limitations,
        "outcome": outcome,
    }
    evidence_file = write_redacted_evidence(evidence_dir, "experiment-b", evidence)
    evidence["evidence_path"] = str(evidence_file)
    return evidence


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run Experiment B: Idempotency-Key Payload Conflict."
    )
    parser.add_argument("--confirm-live-writes", action="store_true")
    parser.add_argument("--evidence-dir", default=str(DEFAULT_EVIDENCE_DIR_B))
    parser.add_argument("--store-path", default=str(DEFAULT_STORE_PATH))
    parser.add_argument("--raw-dir", default=str(DEFAULT_RAW_DIR))
    parser.add_argument("--rate-limit-state", default=None)
    parser.add_argument("--date", default=None)
    parser.add_argument("--slot-1", default="morning", choices=["morning", "afternoon", "evening"])
    parser.add_argument("--slot-2", default="evening", choices=["morning", "afternoon", "evening"])
    parser.add_argument("--idempotency-key", default=None)
    parser.add_argument("--label", default="B")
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
        result = run_experiment_b(
            client=client,
            store=store,
            evidence_dir=args.evidence_dir,
            confirm_live_writes=args.confirm_live_writes,
            date_str=args.date,
            slot_1=args.slot_1,
            slot_2=args.slot_2,
            idempotency_key=args.idempotency_key,
            label=args.label,
        )
    finally:
        client.close()

    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["outcome"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
