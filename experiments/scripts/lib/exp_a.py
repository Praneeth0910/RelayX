"""Experiment A runner: Lost Response After TMS Commit (5-step decision rule)."""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import http.client
import json
from pathlib import Path
import re
import sys
from typing import Any, Iterable
import uuid

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib.ist_dates import pick_default_reattempt_date, validate_reattempt_request
from lib.redaction import (
    redact_error_message,
    redact_headers,
    redact_response_body,
    redact_shipment_snapshot,
    scrub_text,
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

DEFAULT_EVIDENCE_DIR_A = Path("experiments/evidence/experiment-a")
DEFAULT_PROOF_DIR = Path("experiments/evidence/raw/proxy-proofs")


def _parse_iso_utc(value: str | None) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


_SHIPMENT_PATH_SEG_RE = re.compile(r"(/shipments/)([^/?#\s]+)")
_AWB_QUERY_RE = re.compile(r"([?&]awb=)([^&\s]+)", re.IGNORECASE)


def _scrub_proof_path(path_val: Any, extra_awbs: Iterable[str]) -> Any:
    if path_val is None:
        return None
    scrubbed = scrub_text(str(path_val), extra_awbs=extra_awbs)
    scrubbed = _SHIPMENT_PATH_SEG_RE.sub(r"\1[REDACTED_AWB]", scrubbed)
    scrubbed = _AWB_QUERY_RE.sub(r"\1[REDACTED_AWB]", scrubbed)
    return scrubbed


def _scrub_proof_headers(headers_val: Any, extra_awbs: Iterable[str]) -> Any:
    if not isinstance(headers_val, dict):
        return headers_val
    return {
        str(k): (scrub_text(str(v), extra_awbs=extra_awbs) if v is not None else v)
        for k, v in headers_val.items()
    }


def _find_correlated_proof(
    proof_dir: Path,
    key_sha256: str,
    payload_sha256: str,
    step1_started_utc: str,
    extra_awbs: Iterable[str] = (),
) -> dict[str, Any] | None:
    if not proof_dir.is_dir():
        return None
    started_dt = _parse_iso_utc(step1_started_utc)
    skew_tolerance = timedelta(seconds=2.0)
    candidates: list[tuple[datetime, dict[str, Any], Path]] = []

    for proof_file in sorted(proof_dir.iterdir()):
        if proof_file.name.startswith(".") or proof_file.suffix != ".json" or not proof_file.is_file():
            continue
        try:
            data = json.loads(proof_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict):
            continue
        if data.get("method") != "POST":
            continue
        if data.get("idempotency_key_sha256") != key_sha256:
            continue
        if data.get("request_body_sha256") != payload_sha256:
            continue
        if data.get("fault_triggered_after_proof") is not True:
            continue
        recv_str = data.get("upstream_received_at_utc")
        recv_dt = _parse_iso_utc(recv_str)
        if recv_dt is None:
            continue
        if started_dt is not None and recv_dt < (started_dt - skew_tolerance):
            continue
        candidates.append((recv_dt, data, proof_file))

    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    _, best, best_path = candidates[0]
    return {
        "proof_filename": best_path.name,
        "request_id": best.get("request_id"),
        "method": best.get("method"),
        "path": _scrub_proof_path(best.get("path"), extra_awbs),
        "idempotency_key_sha256": best.get("idempotency_key_sha256"),
        "request_body_sha256": best.get("request_body_sha256"),
        "upstream_host": best.get("upstream_host"),
        "upstream_status": best.get("upstream_status"),
        "upstream_reason": best.get("upstream_reason"),
        "upstream_headers_redacted": _scrub_proof_headers(
            best.get("upstream_headers_redacted"), extra_awbs
        ),
        "upstream_body_sha256": best.get("upstream_body_sha256"),
        "upstream_body_bytes": best.get("upstream_body_bytes"),
        "upstream_body_summary_redacted": best.get("upstream_body_summary_redacted"),
        "upstream_received_at_utc": best.get("upstream_received_at_utc"),
        "fault_mode": best.get("fault_mode"),
        "post_response_fault_style": best.get("post_response_fault_style"),
        "fault_triggered_after_proof": best.get("fault_triggered_after_proof"),
    }


def _reconcile_matches_payload(
    snapshot: dict[str, Any],
    initial_timeline: list[dict[str, Any]],
    date_str: str,
    slot: str,
) -> tuple[bool, list[dict[str, Any]], list[dict[str, Any]]]:
    timeline = list(snapshot.get("timeline") or [])
    new_entries = compute_new_timeline_entries(initial_timeline, timeline)
    reattempt_entries = find_reattempt_timeline_entries(timeline)
    initial_reattempt = find_reattempt_timeline_entries(initial_timeline)
    next_attempt = snapshot.get("next_attempt")
    matches = (
        snapshot.get("status") == "REATTEMPT_SCHEDULED"
        and isinstance(next_attempt, dict)
        and next_attempt.get("date") == date_str
        and next_attempt.get("slot") == slot
        and len(reattempt_entries) > len(initial_reattempt)
    )
    return matches, new_entries, reattempt_entries


def run_experiment_a(
    direct_client: TmsClient,
    proxy_client: TmsClient,
    store: ShipmentStore,
    proof_dir: str | Path,
    evidence_dir: str | Path = DEFAULT_EVIDENCE_DIR_A,
    confirm_live_writes: bool = False,
    authorize_retry: bool = False,
    date_str: str | None = None,
    slot: str = "morning",
    note: str = "RelayX Experiment A lost-response validation",
    idempotency_key: str | None = None,
    label: str = "A",
) -> dict[str, Any]:
    """Execute Experiment A following the strict 5-step decision rule."""
    if not confirm_live_writes:
        raise WriteNotAuthorizedError(
            "Experiment A requires confirm_live_writes=True."
        )
    if not direct_client.allow_writes or not proxy_client.allow_writes:
        raise WriteNotAuthorizedError(
            "Experiment A requires allow_writes=True on both direct_client and proxy_client."
        )
    if not proxy_client.is_loopback():
        raise ValueError(
            f"Experiment A Step 1 proxy_client must target loopback proxy, got {proxy_client.base_url!r}."
        )

    chosen_date = date_str or pick_default_reattempt_date()
    validate_reattempt_request(chosen_date, slot)
    idem_key = idempotency_key or f"relayx-exp-a-{uuid.uuid4().hex}"
    payload = {"date": chosen_date, "slot": slot, "note": note}
    key_sha = sha256_hex(idem_key)
    payload_sha = sha256_hex(canonical_payload_bytes(payload))
    run_id = build_run_id()
    proof_path = Path(proof_dir)

    baseline = verify_synthetic_origin_and_baseline(
        direct_client, store, label, run_id=run_id, experiment_id="experiment-a"
    )
    awb = baseline.record.awb
    baseline_reattempt_entries = find_reattempt_timeline_entries(baseline.initial_timeline)

    observed_requests: list[dict[str, Any]] = []
    observed_facts: list[str] = [
        f"Verified synthetic shipment {label} ({baseline.masked_awb}) created_via={baseline.record.created_via} with initial status={baseline.initial_status}."
    ]
    inferences: list[str] = []
    assumptions: list[str] = [
        "Local fault proxy proof_dir contains only authentic proof files produced atomically before response drop.",
        "GET /v1/shipments/{awb} reflects committed reattempt state and timeline entries synchronously after TMS 2xx commit.",
    ]
    unsupported_conclusions: list[str] = [
        "A client-side transport failure does not by itself indicate whether TMS committed or aborted the write.",
    ]
    limitations: list[str] = []

    # Step 1: Initial write strictly through fault proxy
    step1_started_utc = utc_now_iso()
    step1_error: dict[str, str] | None = None
    step1_response_summary: dict[str, Any] | None = None
    try:
        step1_resp = proxy_client.post_reattempt(awb, payload, idem_key)
        store.save_raw_artifact("experiment-a", run_id, "step1_unexpected_response", response_raw_record(step1_resp))
        step1_response_summary = {
            "http_status": step1_resp.status,
            "reason": step1_resp.reason,
            "headers_redacted": redact_headers(step1_resp.headers, extra_awbs=[awb]),
            "body_summary": redact_response_body(step1_resp.body_bytes, known_awbs=[awb]),
            "started_utc": step1_resp.started_utc,
            "completed_utc": step1_resp.completed_utc,
        }
        observed_requests.append({"step": 1, "via": "fault_proxy", "result": "http_response", **step1_response_summary})
        observed_facts.append(
            f"Step 1 POST via fault proxy unexpectedly returned HTTP {step1_resp.status} instead of dropping the response."
        )
    except (TmsClientError, OSError, TimeoutError, http.client.HTTPException) as exc:
        err_type = exc.error_type if isinstance(exc, TmsClientError) else type(exc).__name__
        err_msg = exc.message if isinstance(exc, TmsClientError) else redact_error_message(str(exc), extra_awbs=[awb])
        completed_at = exc.completed_utc if isinstance(exc, TmsClientError) else utc_now_iso()
        started_at = exc.started_utc if isinstance(exc, TmsClientError) else step1_started_utc
        step1_error = {
            "error_type": err_type,
            "message": err_msg,
            "started_utc": started_at,
            "completed_utc": completed_at,
        }
        observed_requests.append({"step": 1, "via": "fault_proxy", "result": "transport_error", **step1_error})
        observed_facts.append(
            f"Step 1 POST via fault proxy raised client-side fault {err_type}: {err_msg}."
        )

    # Step 2: Inspect correlated pre-drop upstream receipt proof
    correlated_proof = _find_correlated_proof(
        proof_path,
        key_sha256=key_sha,
        payload_sha256=payload_sha,
        step1_started_utc=step1_started_utc,
        extra_awbs=(awb,),
    )
    if correlated_proof is not None:
        observed_facts.append(
            f"Step 2 correlated durable proof {correlated_proof['proof_filename']} showing "
            f"upstream_status={correlated_proof['upstream_status']} at "
            f"upstream_received_at_utc={correlated_proof['upstream_received_at_utc']} with "
            f"fault_mode={correlated_proof['fault_mode']} and "
            f"fault_triggered_after_proof={correlated_proof['fault_triggered_after_proof']}."
        )
    else:
        observed_facts.append(
            "Step 2 found no correlated pre-drop upstream receipt proof matching Idempotency-Key hash and timestamp."
        )

    # Step 3: Post-fault reconciliation via direct GET
    step3_resp = None
    step3_snapshot: dict[str, Any] = {}
    reconciled_committed = False
    step3_new_entries: list[dict[str, Any]] = []
    step3_reattempt_entries: list[dict[str, Any]] = []
    try:
        step3_resp = direct_client.get_shipment(awb)
        store.save_raw_artifact("experiment-a", run_id, "step3_reconcile_get", response_raw_record(step3_resp))
        if step3_resp.status == 200 and isinstance(step3_resp.json_body, dict):
            step3_snapshot = redact_shipment_snapshot(step3_resp.json_body, known_awbs=[awb])
        reconciled_committed, step3_new_entries, step3_reattempt_entries = _reconcile_matches_payload(
            step3_snapshot, baseline.initial_timeline, chosen_date, slot
        )
        observed_requests.append(
            {
                "step": 3,
                "via": "direct_tms",
                "method": "GET",
                "http_status": step3_resp.status,
                "started_utc": step3_resp.started_utc,
                "completed_utc": step3_resp.completed_utc,
                "reconciled_committed": reconciled_committed,
            }
        )
        observed_facts.append(
            f"Step 3 direct GET returned HTTP {step3_resp.status}; status={step3_snapshot.get('status')}, "
            f"next_attempt={step3_snapshot.get('next_attempt')}, new_timeline_entries={len(step3_new_entries)}."
        )
    except TmsClientError as exc:
        err_msg = redact_error_message(exc.message, extra_awbs=[awb])
        observed_requests.append(
            {
                "step": 3,
                "via": "direct_tms",
                "method": "GET",
                "result": "transport_error",
                "error_type": exc.error_type,
                "message": err_msg,
                "started_utc": exc.started_utc,
                "completed_utc": exc.completed_utc,
                "reconciled_committed": False,
            }
        )
        observed_facts.append(
            f"Step 3 direct GET failed with transport error {exc.error_type}: {err_msg}."
        )
        limitations.append(
            f"Step 3 reconciliation GET failed with {exc.error_type}: {err_msg}."
        )

    # Step 4: Uncertainty / pre-retry gate
    proof_valid_2xx = (
        correlated_proof is not None
        and isinstance(correlated_proof.get("upstream_status"), int)
        and 200 <= int(correlated_proof["upstream_status"]) < 300
        and correlated_proof.get("fault_mode") == "drop_after_response"
        and correlated_proof.get("fault_triggered_after_proof") is True
    )

    step5_result: dict[str, Any] | None = None
    final_snapshot = step3_snapshot
    final_new_entries = step3_new_entries
    final_reattempt_entries = step3_reattempt_entries
    outcome = "INCONCLUSIVE"

    if step1_error is None:
        step1_http_status = (step1_response_summary or {}).get("http_status")
        if step1_http_status in {502, 504}:
            limitations.append(
                f"Step 1 fault proxy returned HTTP {step1_http_status} (pre-response upstream/proxy error without dropped-response proof)."
            )
            outcome = "INCONCLUSIVE"
        else:
            limitations.append(
                f"Step 1 did not observe a client-side response fault; fault proxy returned HTTP {step1_http_status} instead of dropping the response."
            )
            outcome = "FAIL"
    elif not proof_valid_2xx or not reconciled_committed:
        limitations.append(
            "Step 4 halted before retry: upstream pre-drop 2xx receipt proof or post-fault TMS reconciliation was not confirmed."
        )
        outcome = "INCONCLUSIVE"
    elif not authorize_retry:
        limitations.append(
            "Step 4 confirmed post-commit response loss and TMS reconciliation, but Step 5 was not executed because authorize_retry=False."
        )
        inferences.append(
            "TMS committed the initial reattempt prior to proxy response drop; human authorization is required to run Step 5 retry."
        )
        outcome = "INCONCLUSIVE"
    else:
        # Step 5: Authorized identical-key, identical-payload retry via direct TMS
        try:
            step5_resp = direct_client.post_reattempt(awb, payload, idem_key)
            store.save_raw_artifact("experiment-a", run_id, "step5_retry_post", response_raw_record(step5_resp))
            step5_result = {
                "step": 5,
                "via": "direct_tms",
                "method": "POST",
                "result": "http_response",
                "http_status": step5_resp.status,
                "reason": step5_resp.reason,
                "headers_redacted": redact_headers(step5_resp.headers, extra_awbs=[awb]),
                "body_summary": redact_response_body(step5_resp.body_bytes, known_awbs=[awb]),
                "started_utc": step5_resp.started_utc,
                "completed_utc": step5_resp.completed_utc,
            }
            observed_requests.append(step5_result)
            observed_facts.append(
                f"Step 5 authorized identical-key retry returned HTTP {step5_resp.status}."
            )

            final_resp = None
            try:
                final_resp = direct_client.get_shipment(awb)
                store.save_raw_artifact("experiment-a", run_id, "step5_final_get", response_raw_record(final_resp))
                if final_resp.status == 200 and isinstance(final_resp.json_body, dict):
                    final_snapshot = redact_shipment_snapshot(final_resp.json_body, known_awbs=[awb])
                final_matched, final_new_entries, final_reattempt_entries = _reconcile_matches_payload(
                    final_snapshot, baseline.initial_timeline, chosen_date, slot
                )
                observed_requests.append(
                    {
                        "step": "5_verify",
                        "via": "direct_tms",
                        "method": "GET",
                        "http_status": final_resp.status,
                        "started_utc": final_resp.started_utc,
                        "completed_utc": final_resp.completed_utc,
                    }
                )
            except TmsClientError as exc:
                err_msg = redact_error_message(exc.message, extra_awbs=[awb])
                observed_requests.append(
                    {
                        "step": "5_verify",
                        "via": "direct_tms",
                        "method": "GET",
                        "result": "transport_error",
                        "error_type": exc.error_type,
                        "message": err_msg,
                        "started_utc": exc.started_utc,
                        "completed_utc": exc.completed_utc,
                    }
                )
                observed_facts.append(
                    f"Step 5 final GET failed with transport error {exc.error_type}: {err_msg}."
                )
                limitations.append(
                    f"Step 5 final reconciliation GET failed with {exc.error_type}: {err_msg}."
                )
                outcome = "INCONCLUSIVE"
                final_matched = False

            if final_resp is not None:
                delta_from_baseline = len(final_reattempt_entries) - len(baseline_reattempt_entries)
                delta_from_step3 = len(final_reattempt_entries) - len(step3_reattempt_entries)
                observed_facts.append(
                    f"Step 5 final GET returned HTTP {final_resp.status}; status={final_snapshot.get('status')}, "
                    f"next_attempt={final_snapshot.get('next_attempt')}, "
                    f"reattempt_delta_from_baseline={delta_from_baseline}, "
                    f"reattempt_delta_from_step3={delta_from_step3}."
                )

                if step5_resp.status >= 500 or step5_resp.status == 429:
                    limitations.append(
                        f"Step 5 retry returned transient HTTP {step5_resp.status}; cannot confirm idempotent replay."
                    )
                    outcome = "INCONCLUSIVE"
                elif delta_from_baseline > 1 or delta_from_step3 > 0:
                    inferences.append(
                        "Identical-key retry produced duplicate logical REATTEMPT_SCHEDULED execution."
                    )
                    outcome = "FAIL"
                elif (
                    200 <= step5_resp.status < 300
                    and final_matched
                    and delta_from_baseline == 1
                    and delta_from_step3 == 0
                    and final_resp.status == 200
                ):
                    inferences.append(
                        "Post-commit response loss occurred after TMS 2xx commit, was reconciled via GET, "
                        "and identical-key retry produced zero duplicate logical operations."
                    )
                    outcome = "PASS"
                else:
                    limitations.append(
                        f"Step 5 returned HTTP {step5_resp.status} with non-matching final state or timeline delta."
                    )
                    outcome = "FAIL"
        except (TmsClientError, OSError, TimeoutError, http.client.HTTPException) as exc:
            err_type = exc.error_type if isinstance(exc, TmsClientError) else type(exc).__name__
            err_msg = exc.message if isinstance(exc, TmsClientError) else redact_error_message(str(exc), extra_awbs=[awb])
            step5_result = {
                "step": 5,
                "via": "direct_tms",
                "method": "POST",
                "result": "transport_error",
                "error_type": err_type,
                "message": err_msg,
                "completed_utc": utc_now_iso(),
            }
            observed_requests.append(step5_result)
            limitations.append(f"Step 5 retry failed with transport error {err_type}: {err_msg}.")
            outcome = "INCONCLUSIVE"

    evidence = {
        "experiment_id": "experiment-a",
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
        "step1_client_result": (
            {"status": "transport_error", **step1_error}
            if step1_error is not None
            else {"status": "http_response", **(step1_response_summary or {})}
        ),
        "step2_correlated_proof": correlated_proof,
        "step3_reconciled_state": {
            "snapshot": step3_snapshot,
            "reconciled_committed": reconciled_committed,
            "new_timeline_entries": step3_new_entries,
        },
        "step5_authorized": bool(authorize_retry),
        "step5_executed": step5_result is not None,
        "observed_requests": observed_requests,
        "post_write_state": {
            "snapshot": final_snapshot,
            "complete_timeline": list(final_snapshot.get("timeline") or []),
            "new_timeline_entries_since_baseline": final_new_entries,
            "reattempt_timeline_entries": final_reattempt_entries,
            "duplicate_logical_operation_detected": (
                len(final_reattempt_entries) - len(baseline_reattempt_entries) > 1
            ),
        },
        "observed_facts": observed_facts,
        "inferences": inferences,
        "assumptions": assumptions,
        "unsupported_conclusions": unsupported_conclusions,
        "limitations": limitations,
        "outcome": outcome,
    }
    evidence_file = write_redacted_evidence(evidence_dir, "experiment-a", evidence)
    evidence["evidence_path"] = str(evidence_file)
    return evidence


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run Experiment A: Lost Response After TMS Commit."
    )
    parser.add_argument("--confirm-live-writes", action="store_true")
    parser.add_argument("--authorize-retry", action="store_true")
    parser.add_argument("--proxy-url", default="http://127.0.0.1:18080")
    parser.add_argument("--proof-dir", default=str(DEFAULT_PROOF_DIR))
    parser.add_argument("--evidence-dir", default=str(DEFAULT_EVIDENCE_DIR_A))
    parser.add_argument("--store-path", default=str(DEFAULT_STORE_PATH))
    parser.add_argument("--raw-dir", default=str(DEFAULT_RAW_DIR))
    parser.add_argument("--rate-limit-state", default=None)
    parser.add_argument("--date", default=None)
    parser.add_argument("--slot", default="morning", choices=["morning", "afternoon", "evening"])
    parser.add_argument("--idempotency-key", default=None)
    parser.add_argument("--label", default="A")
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
    direct_client = TmsClient(
        api_key=api_key,
        base_url=cfg["TMS_BASE_URL"],
        rate_limiter=limiter,
        allow_writes=True,
    )
    proxy_client = TmsClient(
        api_key=api_key,
        base_url=args.proxy_url,
        rate_limiter=limiter,
        allow_writes=True,
    )
    try:
        result = run_experiment_a(
            direct_client=direct_client,
            proxy_client=proxy_client,
            store=store,
            proof_dir=args.proof_dir,
            evidence_dir=args.evidence_dir,
            confirm_live_writes=args.confirm_live_writes,
            authorize_retry=args.authorize_retry,
            date_str=args.date,
            slot=args.slot,
            idempotency_key=args.idempotency_key,
            label=args.label,
        )
    finally:
        direct_client.close()
        proxy_client.close()

    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["outcome"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
