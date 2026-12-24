from __future__ import annotations

from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import socket
import sys
import tempfile
import threading
from typing import Any
import unittest
from unittest import mock

SCRIPTS_ROOT = Path(__file__).resolve().parents[1]
PROXY_ROOT = SCRIPTS_ROOT.parent / "fault-proxy"
for _path in (str(SCRIPTS_ROOT), str(PROXY_ROOT)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from fault_proxy.config import ProxyConfig  # noqa: E402
from fault_proxy.proxy import create_proxy_server  # noqa: E402
from lib.exp_a import _find_correlated_proof, run_experiment_a  # noqa: E402
from lib.exp_b import _responses_equivalent, run_experiment_b  # noqa: E402
from lib.exp_c import run_experiment_c  # noqa: E402
from lib.inspect_shipments import inspect_shipments  # noqa: E402
from lib.ist_dates import pick_default_reattempt_date  # noqa: E402
from lib.prep_shipments import prepare_synthetic_shipments  # noqa: E402
from lib.rate_limiter import SharedRateLimiter  # noqa: E402
from lib.redaction import (  # noqa: E402
    redact_headers,
    redact_shipment_snapshot,
    sha256_hex,
)
from lib.runner_common import verify_synthetic_origin_and_baseline  # noqa: E402
from lib.shipment_store import (  # noqa: E402
    SYNTHETIC_ORIGIN_ENDPOINT,
    ShipmentStore,
    SyntheticShipmentRecord,
)
from lib.tms_client import (  # noqa: E402
    TmsClient,
    TmsClientError,
    TmsResponse,
    WriteNotAuthorizedError,
)


class _MockTmsServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.requests: list[dict[str, Any]] = []
        self.shipments: dict[str, dict[str, Any]] = {}
        self.ndrs: dict[str, dict[str, Any]] = {}
        self.get_failures_remaining: list[tuple[int, dict[str, str]]] = []
        self.post_forced_statuses: list[int] = []
        self.idem_store: dict[tuple[str, str], dict[str, Any]] = {}
        # "replay" | "conflict_409" | "overwrite_second" | "duplicate_both" | "misleading_200_slot2"
        self.conflict_mode: str = "replay"
        # "single" | "duplicate"
        self.concurrent_mode: str = "single"
        self.commit_on_post: bool = True
        self.post_delay_sec: float = 0.0
        self.next_seq: int = 1
        super().__init__(("127.0.0.1", 0), _MockTmsHandler)

    @property
    def base_url(self) -> str:
        host, port = self.server_address
        return f"http://{host}:{port}"

    def seed_shipment(
        self,
        awb: str,
        status: str = "NDR",
        include_pii: bool = True,
    ) -> None:
        with self.lock:
            payload: dict[str, Any] = {
                "awb": awb,
                "brand": "RelayXDemo",
                "status": status,
                "next_attempt": None,
                "opted_out": False,
                "payment_mode": "COD",
                "cod_amount": 499,
                "reason_code": "CUSTOMER_UNAVAILABLE",
                "attempt_no": 1,
                "timeline": [
                    {
                        "at": "2026-12-24T04:00:00Z",
                        "event": "NDR_RAISED",
                        "detail": (
                            f"Call +91 9876543210 or https://pay.example.com/link/{awb} for {awb}"
                            if include_pii
                            else "Customer unavailable"
                        ),
                    }
                ],
            }
            if include_pii:
                payload["customer"] = {
                    "name": "Priya Test",
                    "phone": "+91 9876543210",
                    "email": "priya@example.com",
                }
                payload["address"] = "221B Secret Street, Koramangala, Bengaluru"
                payload["payment_link"] = f"https://pay.example.com/link/{awb}"
            self.shipments[awb] = payload
            self.ndrs[awb] = {
                "ndr_id": f"ndr_{awb[-4:]}",
                "awb": awb,
                "reason_code": "CUSTOMER_UNAVAILABLE",
                "attempt_no": 1,
                "payment_mode": "COD",
                "courier_remark": f"Phone +91 9876543210 for {awb}",
                "customer": payload.get("customer"),
                "address": payload.get("address"),
            }


class _MockTmsHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_json(
        self,
        status: int,
        payload: Any,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)
        self.wfile.flush()
        self.close_connection = True

    def do_GET(self) -> None:
        srv = self.server
        assert isinstance(srv, _MockTmsServer)
        path_only, _, query = self.path.partition("?")
        with srv.lock:
            srv.requests.append({"method": "GET", "path": self.path})
            if srv.get_failures_remaining:
                fail_status, fail_headers = srv.get_failures_remaining.pop(0)
                self._send_json(
                    fail_status,
                    {"error": f"injected_{fail_status}"},
                    extra_headers=fail_headers,
                )
                return

            if path_only.startswith("/v1/shipments/"):
                awb = path_only.split("/v1/shipments/", 1)[1]
                ship = srv.shipments.get(awb)
                if ship is None:
                    self._send_json(404, {"error": "not_found"})
                    return
                self._send_json(200, json.loads(json.dumps(ship)))
                return

            if path_only == "/v1/ndr":
                awb = ""
                for pair in query.split("&"):
                    if pair.startswith("awb="):
                        awb = pair.split("=", 1)[1]
                ndr = srv.ndrs.get(awb)
                self._send_json(200, [ndr] if ndr else [])
                return

        self._send_json(404, {"error": "unknown_route"})

    def do_POST(self) -> None:
        srv = self.server
        assert isinstance(srv, _MockTmsServer)
        length = int(self.headers.get("Content-Length") or "0")
        raw_body = self.rfile.read(length) if length > 0 else b""
        req_json = json.loads(raw_body.decode("utf-8")) if raw_body else {}
        idem_key = self.headers.get("Idempotency-Key", "")

        with srv.lock:
            srv.requests.append(
                {
                    "method": "POST",
                    "path": self.path,
                    "idempotency_key": idem_key,
                    "body": req_json,
                }
            )
            post_delay = srv.post_delay_sec
            if post_delay > 0:
                srv.post_delay_sec = 0.0
        if post_delay > 0:
            import time

            time.sleep(post_delay)

        with srv.lock:
            if srv.post_forced_statuses:
                forced = srv.post_forced_statuses.pop(0)
                self._send_json(forced, {"error": f"forced_{forced}"})
                return

            if self.path == "/v1/sandbox/ndr":
                seq = srv.next_seq
                srv.next_seq += 1
                awb = f"DLV990000{seq:04d}"
                ndr_id = f"ndr_{seq:04d}"
                srv.shipments[awb] = {
                    "awb": awb,
                    "brand": "RelayXDemo",
                    "status": "NDR",
                    "next_attempt": None,
                    "opted_out": False,
                    "payment_mode": "COD",
                    "reason_code": req_json.get("reason_code", "CUSTOMER_UNAVAILABLE"),
                    "attempt_no": 1,
                    "timeline": [
                        {
                            "at": "2026-12-24T04:00:00Z",
                            "event": "NDR_RAISED",
                            "detail": "Initial synthetic NDR",
                        }
                    ],
                }
                srv.ndrs[awb] = {"ndr_id": ndr_id, "awb": awb}
                self._send_json(201, {"awb": awb, "ndr_id": ndr_id})
                return

            if self.path.startswith("/v1/shipments/") and self.path.endswith("/reattempt"):
                awb = self.path[len("/v1/shipments/") : -len("/reattempt")]
                ship = srv.shipments.get(awb)
                if ship is None:
                    self._send_json(404, {"error": "not_found"})
                    return

                if not srv.commit_on_post:
                    self._send_json(500, {"error": "did_not_commit"})
                    return

                date_val = str(req_json.get("date"))
                slot_val = str(req_json.get("slot"))
                cache_key = (awb, idem_key)

                if cache_key in srv.idem_store:
                    existing = srv.idem_store[cache_key]
                    same_payload = (
                        existing["payload"].get("date") == date_val
                        and existing["payload"].get("slot") == slot_val
                    )
                    if same_payload:
                        if srv.concurrent_mode == "duplicate":
                            ship["timeline"].append(
                                {
                                    "at": "2026-12-24T06:10:01Z",
                                    "event": "REATTEMPT_SCHEDULED",
                                    "detail": f"Duplicate slot={slot_val}",
                                }
                            )
                        self._send_json(200, existing["response"])
                        return

                    if srv.conflict_mode == "conflict_409":
                        self._send_json(409, {"error": "idempotency_key_conflict"})
                        return
                    if srv.conflict_mode == "replay":
                        self._send_json(200, existing["response"])
                        return
                    if srv.conflict_mode == "overwrite_second":
                        ship["next_attempt"] = {"date": date_val, "slot": slot_val}
                        resp_obj = {
                            "awb": awb,
                            "status": "REATTEMPT_SCHEDULED",
                            "next_attempt": {"date": date_val, "slot": slot_val},
                        }
                        self._send_json(200, resp_obj)
                        return
                    if srv.conflict_mode == "duplicate_both":
                        ship["next_attempt"] = {"date": date_val, "slot": slot_val}
                        ship["timeline"].append(
                            {
                                "at": "2026-12-24T06:15:00Z",
                                "event": "REATTEMPT_SCHEDULED",
                                "detail": f"Second slot={slot_val}",
                            }
                        )
                        resp_obj = {
                            "awb": awb,
                            "status": "REATTEMPT_SCHEDULED",
                            "next_attempt": {"date": date_val, "slot": slot_val},
                        }
                        self._send_json(200, resp_obj)
                        return
                    if srv.conflict_mode == "misleading_200_slot2":
                        resp_obj = {
                            "awb": awb,
                            "status": "REATTEMPT_SCHEDULED",
                            "next_attempt": {"date": date_val, "slot": slot_val},
                        }
                        self._send_json(200, resp_obj)
                        return

                ship["status"] = "REATTEMPT_SCHEDULED"
                ship["next_attempt"] = {"date": date_val, "slot": slot_val}
                ship["timeline"].append(
                    {
                        "at": "2026-12-24T06:10:00Z",
                        "event": "REATTEMPT_SCHEDULED",
                        "detail": f"Scheduled {date_val} {slot_val} for {awb}",
                    }
                )
                resp_obj = {
                    "awb": awb,
                    "status": "REATTEMPT_SCHEDULED",
                    "next_attempt": {"date": date_val, "slot": slot_val},
                }
                srv.idem_store[cache_key] = {
                    "payload": {"date": date_val, "slot": slot_val},
                    "response": resp_obj,
                }
                self._send_json(200, resp_obj)
                return

        self._send_json(404, {"error": "unknown_route"})


class TestRunnersAndClient(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory(prefix="relayx_runners_test_")
        self.tmp_path = Path(self._tmpdir.name)
        self.store = ShipmentStore(
            store_path=self.tmp_path / "synthetic_shipments.json",
            raw_dir=self.tmp_path / "raw",
        )
        self.limiter = SharedRateLimiter(
            state_path=self.tmp_path / "rate_limit_state.json",
            rpm_limit=30,
        )
        self.tms = _MockTmsServer()
        self.tms_thread = threading.Thread(target=self.tms.serve_forever, daemon=True)
        self.tms_thread.start()
        self.valid_date = pick_default_reattempt_date()
        self.api_key = "test_api_key_relayx_sandbox_mock"

    def tearDown(self) -> None:
        self.tms.shutdown()
        self.tms.server_close()
        self.tms_thread.join(timeout=3.0)
        self._tmpdir.cleanup()

    def _make_client(
        self,
        base_url: str | None = None,
        allow_writes: bool = True,
        get_backoff_base_sec: float = 0.01,
        **kwargs: Any,
    ) -> TmsClient:
        return TmsClient(
            api_key=self.api_key,
            base_url=base_url or self.tms.base_url,
            rate_limiter=self.limiter,
            allow_writes=allow_writes,
            get_backoff_base_sec=get_backoff_base_sec,
            **kwargs,
        )

    def _seed_store_record(
        self,
        label: str,
        awb: str,
        created_via: str = SYNTHETIC_ORIGIN_ENDPOINT,
        seed_server: bool = True,
    ) -> SyntheticShipmentRecord:
        initial_timeline: list[dict[str, Any]] = []
        if seed_server:
            self.tms.seed_shipment(awb, status="NDR", include_pii=True)
            with self.tms.lock:
                seeded = self.tms.shipments[awb]
            initial_timeline = list(
                redact_shipment_snapshot(seeded, known_awbs=[awb]).get("timeline") or []
            )
        records = self.store.load()
        rec = SyntheticShipmentRecord(
            label=label,
            awb=awb,
            created_via=created_via,
            created_at_utc="2026-12-24T04:05:00Z",
            synthetic_ndr_id=f"ndr_{awb[-4:]}",
            initial_status="NDR",
            initial_next_attempt=None,
            initial_timeline=initial_timeline,
        )
        records[label] = rec
        self.store.save(records)
        return rec

    def test_tms_client_gates_retries_and_ticket_handling(self) -> None:
        with self.assertRaises(ValueError):
            TmsClient(api_key=self.api_key, base_url="https://evil.example")

        ro_client = self._make_client(allow_writes=False)
        with self.assertRaises(WriteNotAuthorizedError):
            ro_client.post("/v1/sandbox/ndr", json_body={"reason_code": "R"})

        awb = "DLV1111222233"
        self.tms.seed_shipment(awb, status="NDR")
        with self.tms.lock:
            self.tms.get_failures_remaining = [
                (500, {}),
                (429, {"Retry-After": "0.05"}),
            ]
        resp = ro_client.get_shipment(awb)
        self.assertEqual(resp.status, 200)
        self.assertEqual(resp.attempts, 3)

        rw_client = self._make_client(allow_writes=True)
        with self.tms.lock:
            self.tms.post_forced_statuses = [500]
            before_posts = sum(1 for r in self.tms.requests if r["method"] == "POST")
        post_resp = rw_client.post_reattempt(
            awb,
            {"date": self.valid_date, "slot": "morning", "note": "no retry"},
            "idem-no-retry",
        )
        self.assertEqual(post_resp.status, 500)
        self.assertEqual(post_resp.attempts, 1)
        with self.tms.lock:
            after_posts = sum(1 for r in self.tms.requests if r["method"] == "POST")
        self.assertEqual(after_posts - before_posts, 1)

        before_count = len(self.limiter.snapshot_state()["timestamps"])  # type: ignore[arg-type]
        ticket = rw_client.acquire_ticket()
        ticket_resp = rw_client.post_reattempt_with_ticket(
            ticket,
            awb,
            {"date": self.valid_date, "slot": "morning", "note": "single ticket"},
            "idem-single-ticket",
        )
        self.assertEqual(ticket_resp.status, 200)
        after_count = len(self.limiter.snapshot_state()["timestamps"])  # type: ignore[arg-type]
        self.assertEqual(after_count - before_count, 1)

    def test_verify_synthetic_origin_and_baseline_rejects_non_synthetic_and_non_ndr(self) -> None:
        self._seed_store_record("BAD", "DLV8888777766", created_via="MANUAL_IMPORT")
        client = self._make_client(allow_writes=False)
        with self.assertRaises(RuntimeError):
            verify_synthetic_origin_and_baseline(client, self.store, "BAD")

        self._seed_store_record("DONE", "DLV8888777767", created_via=SYNTHETIC_ORIGIN_ENDPOINT, seed_server=False)
        self.tms.seed_shipment("DLV8888777767", status="REATTEMPT_SCHEDULED")
        with self.assertRaises(RuntimeError):
            verify_synthetic_origin_and_baseline(client, self.store, "DONE")

    def test_prepare_synthetic_shipments_and_inspect_shipments_read_only(self) -> None:
        rw_client = self._make_client(allow_writes=True)
        with self.assertRaises(WriteNotAuthorizedError):
            prepare_synthetic_shipments(rw_client, self.store, confirm_live_writes=False)

        created = prepare_synthetic_shipments(
            rw_client, self.store, labels=("A",), confirm_live_writes=True
        )
        self.assertEqual(created["A"].created_via, SYNTHETIC_ORIGIN_ENDPOINT)
        post_create_reqs = [r for r in self.tms.requests if r["path"] == "/v1/sandbox/ndr"]
        self.assertEqual(len(post_create_reqs), 1)
        self.assertEqual(post_create_reqs[0]["body"]["reason_code"], "FUTURE_DELIVERY_REQUESTED")

        with self.assertRaises(RuntimeError):
            inspect_shipments(rw_client, self.store, labels=("A",))

        ro_client = self._make_client(allow_writes=False)
        with self.tms.lock:
            req_start = len(self.tms.requests)
        report = inspect_shipments(ro_client, self.store, labels=("A",), save_raw=False)
        with self.tms.lock:
            new_reqs = self.tms.requests[req_start:]
        self.assertTrue(all(r["method"] == "GET" for r in new_reqs))
        self.assertTrue(report["read_only"])
        self.assertTrue(report["shipments"]["A"]["present_in_store"])

    def test_exp_a_5_step_rule_without_and_with_authorize_retry(self) -> None:
        self._seed_store_record("A", "DLV1234567890")
        proof_dir_1 = self.tmp_path / "proofs_a1"
        ev_dir_1 = self.tmp_path / "ev_a1"
        proxy_cfg_1 = ProxyConfig(
            listen_host="127.0.0.1",
            listen_port=0,
            upstream_base_url=self.tms.base_url,
            allow_local_mock_upstream=True,
            fault_mode="drop_after_response",
            post_response_fault_style="close_before_status",
            proof_dir=proof_dir_1,
            log_file=self.tmp_path / "proxy_a1.log",
        )
        direct_client = self._make_client(allow_writes=True)
        with create_proxy_server(proxy_cfg_1) as proxy:
            proxy_client = self._make_client(base_url=proxy.base_url, allow_writes=True)
            res_no_retry = run_experiment_a(
                direct_client=direct_client,
                proxy_client=proxy_client,
                store=self.store,
                proof_dir=proof_dir_1,
                evidence_dir=ev_dir_1,
                confirm_live_writes=True,
                authorize_retry=False,
                date_str=self.valid_date,
                slot="morning",
                idempotency_key="exp-a-key-no-retry",
            )
        self.assertEqual(res_no_retry["outcome"], "INCONCLUSIVE")
        self.assertFalse(res_no_retry["step5_executed"])
        self.assertTrue(res_no_retry["step3_reconciled_state"]["reconciled_committed"])

        # Fresh shipment for full 5-step PASS with authorize_retry=True
        self._seed_store_record("A2", "DLV1234567891")
        proof_dir_2 = self.tmp_path / "proofs_a2"
        ev_dir_2 = self.tmp_path / "ev_a2"
        proxy_cfg_2 = ProxyConfig(
            listen_host="127.0.0.1",
            listen_port=0,
            upstream_base_url=self.tms.base_url,
            allow_local_mock_upstream=True,
            fault_mode="drop_after_response",
            post_response_fault_style="partial_headers_then_drop",
            proof_dir=proof_dir_2,
            log_file=self.tmp_path / "proxy_a2.log",
        )
        idem_key_2 = "exp-a-key-pass-002"
        with create_proxy_server(proxy_cfg_2) as proxy:
            proxy_client = self._make_client(base_url=proxy.base_url, allow_writes=True)
            res_pass = run_experiment_a(
                direct_client=direct_client,
                proxy_client=proxy_client,
                store=self.store,
                proof_dir=proof_dir_2,
                evidence_dir=ev_dir_2,
                confirm_live_writes=True,
                authorize_retry=True,
                date_str=self.valid_date,
                slot="morning",
                idempotency_key=idem_key_2,
                label="A2",
            )
        self.assertEqual(res_pass["outcome"], "PASS")
        self.assertTrue(res_pass["step5_executed"])
        self.assertEqual(res_pass["masked_awb"], "****7891")
        self.assertEqual(res_pass["idempotency_key_sha256"], sha256_hex(idem_key_2))
        self.assertFalse(res_pass["post_write_state"]["duplicate_logical_operation_detected"])

        ev_files_a = list(ev_dir_2.glob("*.json"))
        self.assertEqual(len(ev_files_a), 1)
        ev_text_a = ev_files_a[0].read_text(encoding="utf-8")
        for forbidden in (
            "DLV1234567891",
            "dlv1234567891",
            self.api_key,
            idem_key_2,
            "9876543210",
            "https://pay.example.com",
            "221B Secret Street",
        ):
            self.assertNotIn(forbidden, ev_text_a)
        proof_path_in_ev = res_pass["step2_correlated_proof"]["path"]
        self.assertNotIn("DLV1234567891", proof_path_in_ev)
        self.assertNotIn("dlv1234567891", proof_path_in_ev)
        self.assertEqual(proof_path_in_ev, "/v1/shipments/[REDACTED_AWB]/reattempt")

    def test_exp_a_stops_at_step4_when_proof_missing_or_state_uncertain(self) -> None:
        self._seed_store_record("A_MISS", "DLV1234567892")
        empty_proof_dir = self.tmp_path / "empty_proofs"
        empty_proof_dir.mkdir(parents=True, exist_ok=True)
        proxy_cfg = ProxyConfig(
            listen_host="127.0.0.1",
            listen_port=0,
            upstream_base_url=self.tms.base_url,
            allow_local_mock_upstream=True,
            fault_mode="drop_after_response",
            # Write proof into a different folder so proof_dir inspected by runner is missing proof
            proof_dir=self.tmp_path / "other_proofs",
            log_file=self.tmp_path / "proxy_miss.log",
        )
        direct_client = self._make_client(allow_writes=True)
        with create_proxy_server(proxy_cfg) as proxy:
            proxy_client = self._make_client(base_url=proxy.base_url, allow_writes=True)
            res = run_experiment_a(
                direct_client=direct_client,
                proxy_client=proxy_client,
                store=self.store,
                proof_dir=empty_proof_dir,
                evidence_dir=self.tmp_path / "ev_a_miss",
                confirm_live_writes=True,
                authorize_retry=True,
                date_str=self.valid_date,
                slot="morning",
                label="A_MISS",
            )
        self.assertEqual(res["outcome"], "INCONCLUSIVE")
        self.assertFalse(res["step5_executed"])

    def test_exp_b_classifications_and_req1_guard(self) -> None:
        client = self._make_client(allow_writes=True)

        # 1) Request-1 guard: 500 on Req 1 stops without sending Req 2
        self._seed_store_record("B_ERR", "DLV2234567890")
        with self.tms.lock:
            self.tms.post_forced_statuses = [500]
            before_posts = sum(1 for r in self.tms.requests if r["method"] == "POST")
        res_guard = run_experiment_b(
            client=client,
            store=self.store,
            evidence_dir=self.tmp_path / "ev_b_guard",
            confirm_live_writes=True,
            date_str=self.valid_date,
            label="B_ERR",
        )
        with self.tms.lock:
            after_posts = sum(1 for r in self.tms.requests if r["method"] == "POST")
        self.assertEqual(after_posts - before_posts, 1)
        self.assertEqual(res_guard["outcome"], "INCONCLUSIVE")
        self.assertEqual(res_guard["classification"], "INCONCLUSIVE")

        # 2) CONFLICT_REJECTED (409)
        self._seed_store_record("B_409", "DLV2234567891")
        with self.tms.lock:
            self.tms.conflict_mode = "conflict_409"
        res_409 = run_experiment_b(
            client=client,
            store=self.store,
            evidence_dir=self.tmp_path / "ev_b_409",
            confirm_live_writes=True,
            date_str=self.valid_date,
            label="B_409",
        )
        self.assertEqual(res_409["classification"], "CONFLICT_REJECTED")
        self.assertTrue(res_409["external_idempotency_safe"])
        self.assertEqual(res_409["outcome"], "PASS")

        # 3) ORIGINAL_RESPONSE_REPLAYED (200 + morning unchanged)
        self._seed_store_record("B_REP", "DLV2234567892")
        with self.tms.lock:
            self.tms.conflict_mode = "replay"
        res_rep = run_experiment_b(
            client=client,
            store=self.store,
            evidence_dir=self.tmp_path / "ev_b_rep",
            confirm_live_writes=True,
            date_str=self.valid_date,
            label="B_REP",
        )
        self.assertEqual(res_rep["classification"], "ORIGINAL_RESPONSE_REPLAYED")
        self.assertTrue(res_rep["external_idempotency_safe"])
        self.assertEqual(res_rep["outcome"], "PASS")

        # 4) SECOND_PAYLOAD_EXECUTED (evening applied)
        self._seed_store_record("B_SEC", "DLV2234567893")
        with self.tms.lock:
            self.tms.conflict_mode = "overwrite_second"
        res_sec = run_experiment_b(
            client=client,
            store=self.store,
            evidence_dir=self.tmp_path / "ev_b_sec",
            confirm_live_writes=True,
            date_str=self.valid_date,
            label="B_SEC",
        )
        self.assertEqual(res_sec["classification"], "SECOND_PAYLOAD_EXECUTED")
        self.assertFalse(res_sec["external_idempotency_safe"])
        self.assertEqual(res_sec["outcome"], "PASS")

    def test_exp_c_barrier_single_duplicate_and_pre_barrier_abort(self) -> None:
        client = self._make_client(allow_writes=True)

        # 1) Single logical effect
        self._seed_store_record("C1", "DLV3234567890")
        with self.tms.lock:
            self.tms.concurrent_mode = "single"
        res_single = run_experiment_c(
            client=client,
            store=self.store,
            evidence_dir=self.tmp_path / "ev_c1",
            confirm_live_writes=True,
            date_str=self.valid_date,
            label="C1",
        )
        self.assertTrue(res_single["both_barrier_released"])
        self.assertTrue(res_single["two_2xx_responses"])
        self.assertFalse(res_single["duplicate_effects_detected"])
        self.assertEqual(res_single["outcome"], "PASS")

        # 2) Duplicate timeline effects
        self._seed_store_record("C2", "DLV3234567891")
        with self.tms.lock:
            self.tms.concurrent_mode = "duplicate"
        res_dup = run_experiment_c(
            client=client,
            store=self.store,
            evidence_dir=self.tmp_path / "ev_c2",
            confirm_live_writes=True,
            date_str=self.valid_date,
            label="C2",
        )
        self.assertTrue(res_dup["both_barrier_released"])
        self.assertTrue(res_dup["duplicate_effects_detected"])
        self.assertEqual(res_dup["outcome"], "PASS")

        # 3) Pre-barrier failure triggers barrier.abort() cleanly without hanging
        self._seed_store_record("C3", "DLV3234567892")
        orig_open = client.open_connection
        call_lock = threading.Lock()
        calls = [0]

        def _flaky_open() -> Any:
            with call_lock:
                calls[0] += 1
                idx = calls[0]
            # Call 1 is baseline GET; call 2 is first barrier worker pre-barrier connect.
            if idx == 2:
                raise OSError("simulated pre-barrier socket error")
            return orig_open()

        with mock.patch.object(client, "open_connection", side_effect=_flaky_open):
            res_abort = run_experiment_c(
                client=client,
                store=self.store,
                evidence_dir=self.tmp_path / "ev_c3",
                confirm_live_writes=True,
                date_str=self.valid_date,
                label="C3",
                barrier_timeout_sec=5.0,
            )
        self.assertFalse(res_abort["both_barrier_released"])
        self.assertEqual(res_abort["outcome"], "INCONCLUSIVE")

    def test_redaction_allowlist_strips_pii_links_awbs_and_bearer_tokens(self) -> None:
        raw_awb = "DLV9988776655"
        self._seed_store_record("PII", raw_awb)
        client = self._make_client(allow_writes=True)
        ev_dir = self.tmp_path / "ev_pii"
        res = run_experiment_b(
            client=client,
            store=self.store,
            evidence_dir=ev_dir,
            confirm_live_writes=True,
            date_str=self.valid_date,
            idempotency_key="raw-secret-idem-key-pii",
            label="PII",
        )
        ev_files = list(ev_dir.glob("*.json"))
        self.assertEqual(len(ev_files), 1)
        serialized = ev_files[0].read_text(encoding="utf-8")

        for forbidden in (
            raw_awb,
            "9876543210",
            "221B Secret Street",
            "https://pay.example.com",
            "priya@example.com",
            "raw-secret-idem-key-pii",
            self.api_key,
        ):
            self.assertNotIn(forbidden, serialized)

        self.assertEqual(res["masked_awb"], "****6655")

        redacted_hdrs = redact_headers(
            {
                "Authorization": f"Bearer {self.api_key}",
                "Idempotency-Key": "raw-secret-idem-key-pii",
                "Content-Type": "application/json",
            }
        )
        self.assertEqual(redacted_hdrs["Authorization"], "Bearer ***REDACTED***")
        self.assertNotIn(self.api_key, json.dumps(redacted_hdrs))

        snapshot = redact_shipment_snapshot(
            {
                "awb": raw_awb,
                "status": "NDR",
                "customer": {"phone": "+91 9876543210"},
                "address": "221B Secret Street",
                "payment_link": "https://pay.example.com/abc",
                "timeline": [
                    {
                        "at": "2026-12-24T04:00:00Z",
                        "event": "NDR_RAISED",
                        "detail": f"Call +91 9876543210 or https://pay.example.com/abc for {raw_awb}",
                    }
                ],
            }
        )
        snap_text = json.dumps(snapshot)
        self.assertNotIn(raw_awb, snap_text)
        self.assertNotIn("9876543210", snap_text)
        self.assertNotIn("221B Secret Street", snap_text)
        self.assertNotIn("https://pay.example.com", snap_text)

    def test_tms_client_429_malformed_retry_after_performs_bounded_fallback_backoff(self) -> None:
        awb = "DLV1111222244"
        self.tms.seed_shipment(awb, status="NDR")
        for base_sec, expected_delay in ((0.05, 0.05), (0.0, 0.25)):
            with self.subTest(get_backoff_base_sec=base_sec):
                with self.tms.lock:
                    self.tms.get_failures_remaining = [(429, {"Retry-After": "soon"})]
                client = self._make_client(
                    allow_writes=False, get_backoff_base_sec=base_sec
                )
                sleep_calls: list[float] = []
                recorded_delays: list[Any] = []
                orig_record = self.limiter.record_retry_after

                def _spy_record(val: Any) -> float:
                    recorded_delays.append(val)
                    return orig_record(0.0)

                with mock.patch("lib.tms_client.time.sleep", side_effect=sleep_calls.append):
                    with mock.patch.object(
                        self.limiter, "record_retry_after", side_effect=_spy_record
                    ):
                        resp = client.get_shipment(awb)

                self.assertEqual(resp.status, 200)
                self.assertEqual(resp.attempts, 2)
                self.assertEqual(sleep_calls, [expected_delay])
                self.assertEqual(recorded_delays, [expected_delay])

    def test_verify_synthetic_origin_and_baseline_rejects_opted_out_next_attempt_awb_mismatch_and_prior_mutations(self) -> None:
        client = self._make_client(allow_writes=False)

        # 1) opted_out=True
        self._seed_store_record("BASE_OPT", "DLV8888777701")
        with self.tms.lock:
            self.tms.shipments["DLV8888777701"]["opted_out"] = True
        with self.assertRaises(RuntimeError):
            verify_synthetic_origin_and_baseline(client, self.store, "BASE_OPT")

        # 2) Non-null initial_next_attempt in local store
        self._seed_store_record("BASE_LOCAL_NA", "DLV8888777702")
        recs = self.store.load()
        old_rec = recs["BASE_LOCAL_NA"]
        recs["BASE_LOCAL_NA"] = SyntheticShipmentRecord(
            label=old_rec.label,
            awb=old_rec.awb,
            created_via=old_rec.created_via,
            created_at_utc=old_rec.created_at_utc,
            synthetic_ndr_id=old_rec.synthetic_ndr_id,
            initial_status=old_rec.initial_status,
            initial_next_attempt={"date": self.valid_date, "slot": "morning"},
            initial_timeline=old_rec.initial_timeline,
        )
        self.store.save(recs)
        with self.assertRaises(RuntimeError):
            verify_synthetic_origin_and_baseline(client, self.store, "BASE_LOCAL_NA")

        # 3) Non-null next_attempt on server
        self._seed_store_record("BASE_SRV_NA", "DLV8888777703")
        with self.tms.lock:
            self.tms.shipments["DLV8888777703"]["next_attempt"] = {
                "date": self.valid_date,
                "slot": "morning",
            }
        with self.assertRaises(RuntimeError):
            verify_synthetic_origin_and_baseline(client, self.store, "BASE_SRV_NA")

        # 4) Mismatched AWB in server response
        self._seed_store_record("BASE_AWB", "DLV8888777704")
        with self.tms.lock:
            self.tms.shipments["DLV8888777704"]["awb"] = "DLV0000000000"
        with self.assertRaises(RuntimeError):
            verify_synthetic_origin_and_baseline(client, self.store, "BASE_AWB")

        # 5) Prior mutation events in timeline
        for lbl, awb, ev_name in (
            ("BASE_TL_RE", "DLV8888777705", "REATTEMPT_SCHEDULED"),
            ("BASE_TL_OP", "DLV8888777706", "CUSTOMER_OPTED_OUT"),
        ):
            with self.subTest(event=ev_name):
                self._seed_store_record(lbl, awb)
                with self.tms.lock:
                    self.tms.shipments[awb]["timeline"].append(
                        {"at": "2026-12-24T05:00:00Z", "event": ev_name, "detail": "prior"}
                    )
                with self.assertRaises(RuntimeError):
                    verify_synthetic_origin_and_baseline(client, self.store, lbl)

    def test_prep_shipments_incremental_save_duplicate_guards_and_default_reason_code(self) -> None:
        rw_client = self._make_client(allow_writes=True)

        # Reject duplicate labels
        with self.assertRaises(ValueError):
            prepare_synthetic_shipments(
                rw_client, self.store, labels=("A", "A"), confirm_live_writes=True
            )

        # Incremental save on partial failure (A & B preserved if C fails)
        orig_create = rw_client.create_sandbox_ndr
        call_count = [0]

        def _fail_on_third(payload: dict[str, Any]) -> TmsResponse:
            call_count[0] += 1
            if call_count[0] == 3:
                return TmsResponse(
                    status=500,
                    reason="Internal Server Error",
                    headers={},
                    body_bytes=b'{"error":"fail_c"}',
                    json_body={"error": "fail_c"},
                    started_utc="2026-12-24T06:00:00Z",
                    completed_utc="2026-12-24T06:00:01Z",
                    elapsed_ms=1.0,
                    attempts=1,
                    ticket=None,
                )
            return orig_create(payload)

        with mock.patch.object(rw_client, "create_sandbox_ndr", side_effect=_fail_on_third):
            with self.assertRaises(RuntimeError):
                prepare_synthetic_shipments(
                    rw_client,
                    self.store,
                    labels=("A", "B", "C"),
                    confirm_live_writes=True,
                )

        saved = self.store.load()
        self.assertIn("A", saved)
        self.assertIn("B", saved)
        self.assertNotIn("C", saved)
        create_reqs = [r for r in self.tms.requests if r["path"] == "/v1/sandbox/ndr"]
        self.assertEqual(len(create_reqs), 2)
        self.assertTrue(
            all(r["body"]["reason_code"] == "FUTURE_DELIVERY_REQUESTED" for r in create_reqs)
        )

        # Duplicate AWB returned by sandbox is rejected
        dup_store = ShipmentStore(
            store_path=self.tmp_path / "dup_awb_shipments.json",
            raw_dir=self.tmp_path / "raw_dup",
        )
        dup_awb = "DLV9900009999"
        self.tms.seed_shipment(dup_awb, status="NDR")
        with mock.patch.object(
            rw_client,
            "create_sandbox_ndr",
            return_value=TmsResponse(
                status=201,
                reason="Created",
                headers={},
                body_bytes=json.dumps({"awb": dup_awb, "ndr_id": "ndr_dup"}).encode("utf-8"),
                json_body={"awb": dup_awb, "ndr_id": "ndr_dup"},
                started_utc="2026-12-24T06:00:00Z",
                completed_utc="2026-12-24T06:00:01Z",
                elapsed_ms=1.0,
                attempts=1,
                ticket=None,
            ),
        ):
            with self.assertRaises(RuntimeError):
                prepare_synthetic_shipments(
                    rw_client, dup_store, labels=("X", "Y"), confirm_live_writes=True
                )

    def test_exp_a_proxy_502_504_reconcile_get_error_and_proof_correlation_rules(self) -> None:
        direct_client = self._make_client(allow_writes=True)

        # 1) Proxy 502 (dead upstream port) -> INCONCLUSIVE
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            dead_port = int(s.getsockname()[1])
        self._seed_store_record("A_502", "DLV1234567801")
        cfg_502 = ProxyConfig(
            listen_host="127.0.0.1",
            listen_port=0,
            upstream_base_url=f"http://127.0.0.1:{dead_port}",
            allow_local_mock_upstream=True,
            fault_mode="drop_after_response",
            proof_dir=self.tmp_path / "proofs_502",
            log_file=self.tmp_path / "proxy_502.log",
        )
        with create_proxy_server(cfg_502) as proxy:
            proxy_client = self._make_client(base_url=proxy.base_url, allow_writes=True)
            res_502 = run_experiment_a(
                direct_client=direct_client,
                proxy_client=proxy_client,
                store=self.store,
                proof_dir=cfg_502.proof_dir,
                evidence_dir=self.tmp_path / "ev_a_502",
                confirm_live_writes=True,
                authorize_retry=True,
                date_str=self.valid_date,
                label="A_502",
            )
        self.assertEqual(res_502["outcome"], "INCONCLUSIVE")
        self.assertFalse(res_502["step5_executed"])

        # 2) Proxy 504 (upstream timeout) -> INCONCLUSIVE
        self._seed_store_record("A_504", "DLV1234567802")
        cfg_504 = ProxyConfig(
            listen_host="127.0.0.1",
            listen_port=0,
            upstream_base_url=self.tms.base_url,
            allow_local_mock_upstream=True,
            fault_mode="drop_after_response",
            read_timeout_sec=0.08,
            proof_dir=self.tmp_path / "proofs_504",
            log_file=self.tmp_path / "proxy_504.log",
        )
        with self.tms.lock:
            self.tms.post_delay_sec = 0.4
        with create_proxy_server(cfg_504) as proxy:
            proxy_client = self._make_client(base_url=proxy.base_url, allow_writes=True)
            res_504 = run_experiment_a(
                direct_client=direct_client,
                proxy_client=proxy_client,
                store=self.store,
                proof_dir=cfg_504.proof_dir,
                evidence_dir=self.tmp_path / "ev_a_504",
                confirm_live_writes=True,
                authorize_retry=True,
                date_str=self.valid_date,
                label="A_504",
            )
        self.assertEqual(res_504["outcome"], "INCONCLUSIVE")
        self.assertFalse(res_504["step5_executed"])

        # 3) TmsClientError on Step 3 reconciliation GET persists INCONCLUSIVE evidence
        self._seed_store_record("A_GET_ERR", "DLV1234567803")
        cfg_err = ProxyConfig(
            listen_host="127.0.0.1",
            listen_port=0,
            upstream_base_url=self.tms.base_url,
            allow_local_mock_upstream=True,
            fault_mode="drop_after_response",
            proof_dir=self.tmp_path / "proofs_get_err",
            log_file=self.tmp_path / "proxy_get_err.log",
        )
        orig_get = direct_client.get_shipment
        get_calls = [0]

        def _fail_step3_get(awb: str) -> TmsResponse:
            get_calls[0] += 1
            if get_calls[0] == 2:
                raise TmsClientError(
                    "TimeoutError",
                    "simulated step3 reconciliation error",
                    "2026-12-24T06:00:00Z",
                    "2026-12-24T06:00:01Z",
                )
            return orig_get(awb)

        with create_proxy_server(cfg_err) as proxy:
            proxy_client = self._make_client(base_url=proxy.base_url, allow_writes=True)
            with mock.patch.object(direct_client, "get_shipment", side_effect=_fail_step3_get):
                res_err = run_experiment_a(
                    direct_client=direct_client,
                    proxy_client=proxy_client,
                    store=self.store,
                    proof_dir=cfg_err.proof_dir,
                    evidence_dir=self.tmp_path / "ev_a_get_err",
                    confirm_live_writes=True,
                    authorize_retry=True,
                    date_str=self.valid_date,
                    label="A_GET_ERR",
                )
        self.assertEqual(res_err["outcome"], "INCONCLUSIVE")
        self.assertFalse(res_err["step5_executed"])
        ev_path = Path(res_err["evidence_path"])
        self.assertTrue(ev_path.is_file())
        self.assertEqual(json.loads(ev_path.read_text(encoding="utf-8"))["outcome"], "INCONCLUSIVE")

        # 4) _find_correlated_proof filtering, datetime sort (Z vs .999999Z), and skew tolerance
        corr_dir = self.tmp_path / "corr_proofs"
        corr_dir.mkdir(parents=True, exist_ok=True)
        key_sha = sha256_hex("corr-key")
        body_sha = sha256_hex(b'{"date":"2026-12-24","slot":"morning"}')
        started_dt = datetime(2026, 12, 24, 6, 0, 0, tzinfo=timezone.utc)
        started_str = started_dt.isoformat().replace("+00:00", "Z")

        def _write_proof(name: str, overrides: dict[str, Any]) -> None:
            rec = {
                "request_id": name,
                "method": "POST",
                "path": "/v1/shipments/****1234/reattempt",
                "idempotency_key_sha256": key_sha,
                "request_body_sha256": body_sha,
                "upstream_status": 200,
                "upstream_received_at_utc": "2026-12-24T06:00:00Z",
                "fault_mode": "drop_after_response",
                "fault_triggered_after_proof": True,
            }
            rec.update(overrides)
            (corr_dir / name).write_text(json.dumps(rec), encoding="utf-8")

        _write_proof(".tmp_proof_ignored.tmp", {"request_id": "tmp", "upstream_received_at_utc": "2026-12-24T06:00:05Z"})
        _write_proof("proof_ignored.tmp", {"request_id": "tmp2", "upstream_received_at_utc": "2026-12-24T06:00:05Z"})
        _write_proof(".hidden.json", {"request_id": "hidden", "upstream_received_at_utc": "2026-12-24T06:00:05Z"})
        _write_proof("proof_get.json", {"request_id": "get_only", "method": "GET", "upstream_received_at_utc": "2026-12-24T06:00:05Z"})
        _write_proof("proof_bad_body.json", {"request_id": "bad_body", "request_body_sha256": "0" * 64, "upstream_received_at_utc": "2026-12-24T06:00:05Z"})
        _write_proof("proof_no_fault.json", {"request_id": "no_fault", "fault_triggered_after_proof": False, "upstream_received_at_utc": "2026-12-24T06:00:05Z"})
        _write_proof(
            "proof_too_old.json",
            {
                "request_id": "too_old",
                "upstream_received_at_utc": (started_dt - timedelta(seconds=3.0)).isoformat().replace("+00:00", "Z"),
            },
        )
        _write_proof(
            "proof_skew_ok.json",
            {
                "request_id": "skew_ok",
                "upstream_received_at_utc": (started_dt - timedelta(seconds=1.5)).isoformat().replace("+00:00", "Z"),
            },
        )
        _write_proof("proof_z.json", {"request_id": "exact_z", "upstream_received_at_utc": "2026-12-24T06:00:00Z"})
        _write_proof("proof_frac.json", {"request_id": "frac_newer", "upstream_received_at_utc": "2026-12-24T06:00:00.999999Z"})

        best = _find_correlated_proof(corr_dir, key_sha, body_sha, started_str)
        self.assertIsNotNone(best)
        self.assertEqual(best["request_id"], "frac_newer")  # type: ignore[index]

        # Verify skew tolerance alone succeeds when newer proofs are absent
        for p in ("proof_z.json", "proof_frac.json"):
            (corr_dir / p).unlink()
        skew_match = _find_correlated_proof(corr_dir, key_sha, body_sha, started_str)
        self.assertIsNotNone(skew_match)
        self.assertEqual(skew_match["request_id"], "skew_ok")  # type: ignore[index]

    def test_exp_b_noop_req1_other_unsafe_shared_note_non_equiv_and_reconcile_get_error(self) -> None:
        client = self._make_client(allow_writes=True)

        # 1) Req-1 returns 200 no-op without mutating shipment -> stops as INCONCLUSIVE
        self._seed_store_record("B_NOOP", "DLV2234567801")
        with self.tms.lock:
            before_posts = sum(1 for r in self.tms.requests if r["method"] == "POST")
        with mock.patch.object(
            client,
            "post_reattempt",
            return_value=TmsResponse(
                status=200,
                reason="OK",
                headers={},
                body_bytes=b'{"status":"REATTEMPT_SCHEDULED"}',
                json_body={"status": "REATTEMPT_SCHEDULED"},
                started_utc="2026-12-24T06:00:00Z",
                completed_utc="2026-12-24T06:00:01Z",
                elapsed_ms=1.0,
                attempts=1,
                ticket=None,
            ),
        ) as mocked_post:
            res_noop = run_experiment_b(
                client=client,
                store=self.store,
                evidence_dir=self.tmp_path / "ev_b_noop",
                confirm_live_writes=True,
                date_str=self.valid_date,
                label="B_NOOP",
            )
        self.assertEqual(mocked_post.call_count, 1)
        with self.tms.lock:
            after_posts = sum(1 for r in self.tms.requests if r["method"] == "POST")
        self.assertEqual(after_posts, before_posts)
        self.assertEqual(res_noop["outcome"], "INCONCLUSIVE")
        self.assertEqual(res_noop["classification"], "INCONCLUSIVE")

        # 2) OTHER with misleading 200 slot_2 sets external_idempotency_safe = False & shares note
        self._seed_store_record("B_OTHER", "DLV2234567802")
        with self.tms.lock:
            self.tms.conflict_mode = "misleading_200_slot2"
            req_start = len(self.tms.requests)
        res_other = run_experiment_b(
            client=client,
            store=self.store,
            evidence_dir=self.tmp_path / "ev_b_other",
            confirm_live_writes=True,
            date_str=self.valid_date,
            label="B_OTHER",
        )
        with self.tms.lock:
            post_reqs = [
                r for r in self.tms.requests[req_start:] if r["method"] == "POST"
            ]
        self.assertEqual(len(post_reqs), 2)
        self.assertEqual(post_reqs[0]["body"]["note"], post_reqs[1]["body"]["note"])
        self.assertEqual(res_other["classification"], "OTHER")
        self.assertFalse(res_other["external_idempotency_safe"])
        self.assertEqual(res_other["outcome"], "PASS")

        # 3) Missing-field 2xx responses are not equivalent
        self.assertFalse(_responses_equivalent({}, {}, 200, 200))
        self.assertFalse(
            _responses_equivalent(
                {"status": "REATTEMPT_SCHEDULED"},
                {"status": "REATTEMPT_SCHEDULED"},
                200,
                200,
            )
        )

        # 4) TmsClientError on final reconciliation GET persists INCONCLUSIVE evidence
        self._seed_store_record("B_GET_ERR", "DLV2234567803")
        with self.tms.lock:
            self.tms.conflict_mode = "replay"
        orig_get = client.get_shipment
        b_get_calls = [0]

        def _fail_final_get(awb: str) -> TmsResponse:
            b_get_calls[0] += 1
            if b_get_calls[0] == 3:
                raise TmsClientError(
                    "TimeoutError",
                    "simulated final get error",
                    "2026-12-24T06:00:00Z",
                    "2026-12-24T06:00:01Z",
                )
            return orig_get(awb)

        with mock.patch.object(client, "get_shipment", side_effect=_fail_final_get):
            res_b_err = run_experiment_b(
                client=client,
                store=self.store,
                evidence_dir=self.tmp_path / "ev_b_get_err",
                confirm_live_writes=True,
                date_str=self.valid_date,
                label="B_GET_ERR",
            )
        self.assertEqual(res_b_err["outcome"], "INCONCLUSIVE")
        self.assertEqual(res_b_err["classification"], "INCONCLUSIVE")
        ev_path = Path(res_b_err["evidence_path"])
        self.assertTrue(ev_path.is_file())
        self.assertEqual(json.loads(ev_path.read_text(encoding="utf-8"))["outcome"], "INCONCLUSIVE")

    def test_exp_c_sequential_tickets_pass_gates_and_reconcile_get_error(self) -> None:
        client = self._make_client(allow_writes=True)

        # 1) Sequential pre-barrier ticket acquisition + mixed [200, 409] -> PASS
        self._seed_store_record("C_SEQ", "DLV3234567801")
        with self.tms.lock:
            self.tms.concurrent_mode = "single"
            self.tms.post_forced_statuses = [409]

        ticket_events: list[tuple[bool, int]] = []
        open_calls = [0]
        orig_acquire = client.acquire_ticket
        orig_open = client.open_connection
        main_tid = threading.get_ident()

        def _spy_acquire() -> Any:
            ticket_events.append((threading.get_ident() == main_tid, open_calls[0]))
            return orig_acquire()

        def _spy_open() -> Any:
            open_calls[0] += 1
            return orig_open()

        with mock.patch.object(client, "acquire_ticket", side_effect=_spy_acquire):
            with mock.patch.object(client, "open_connection", side_effect=_spy_open):
                res_mixed = run_experiment_c(
                    client=client,
                    store=self.store,
                    evidence_dir=self.tmp_path / "ev_c_seq",
                    confirm_live_writes=True,
                    date_str=self.valid_date,
                    slot="afternoon",
                    label="C_SEQ",
                )
        # Baseline GET acquires 1 ticket (0 opens), then 2 sequential tickets on main thread before worker opens
        self.assertEqual(len(ticket_events), 4)
        self.assertEqual(ticket_events[1:3], [(True, 1), (True, 1)])
        self.assertEqual(ticket_events[3], (True, 3))
        self.assertTrue(res_mixed["both_barrier_released"])
        self.assertFalse(res_mixed["two_2xx_responses"])
        self.assertFalse(res_mixed["duplicate_effects_detected"])
        self.assertEqual(res_mixed["outcome"], "PASS")

        # 2) Non-2xx from both workers (even if state mutated) -> INCONCLUSIVE
        self._seed_store_record("C_NO2XX", "DLV3234567802")
        with self.tms.lock:
            self.tms.post_forced_statuses = [500, 500]
        res_no2xx = run_experiment_c(
            client=client,
            store=self.store,
            evidence_dir=self.tmp_path / "ev_c_no2xx",
            confirm_live_writes=True,
            date_str=self.valid_date,
            slot="afternoon",
            label="C_NO2XX",
        )
        self.assertEqual(res_no2xx["outcome"], "INCONCLUSIVE")

        # 3) Mismatched next_attempt slot on final GET -> INCONCLUSIVE
        self._seed_store_record("C_MISMATCH", "DLV3234567803")
        with self.tms.lock:
            self.tms.concurrent_mode = "single"
        orig_get = client.get_shipment
        mismatch_calls = [0]

        def _mismatch_final_get(awb: str) -> TmsResponse:
            mismatch_calls[0] += 1
            resp = orig_get(awb)
            if mismatch_calls[0] == 2 and isinstance(resp.json_body, dict):
                mutated = dict(resp.json_body)
                mutated["next_attempt"] = {"date": self.valid_date, "slot": "morning"}
                body_b = json.dumps(mutated).encode("utf-8")
                return TmsResponse(
                    status=resp.status,
                    reason=resp.reason,
                    headers=resp.headers,
                    body_bytes=body_b,
                    json_body=mutated,
                    started_utc=resp.started_utc,
                    completed_utc=resp.completed_utc,
                    elapsed_ms=resp.elapsed_ms,
                    attempts=resp.attempts,
                    ticket=resp.ticket,
                )
            return resp

        with mock.patch.object(client, "get_shipment", side_effect=_mismatch_final_get):
            res_mismatch = run_experiment_c(
                client=client,
                store=self.store,
                evidence_dir=self.tmp_path / "ev_c_mismatch",
                confirm_live_writes=True,
                date_str=self.valid_date,
                slot="afternoon",
                label="C_MISMATCH",
            )
        self.assertEqual(res_mismatch["outcome"], "INCONCLUSIVE")

        # 4) TmsClientError on reconciliation GET persists INCONCLUSIVE evidence
        self._seed_store_record("C_GET_ERR", "DLV3234567804")
        err_calls = [0]

        def _fail_c_get(awb: str) -> TmsResponse:
            err_calls[0] += 1
            if err_calls[0] == 2:
                raise TmsClientError(
                    "TimeoutError",
                    "simulated exp_c final get error",
                    "2026-12-24T06:00:00Z",
                    "2026-12-24T06:00:01Z",
                )
            return orig_get(awb)

        with mock.patch.object(client, "get_shipment", side_effect=_fail_c_get):
            res_c_err = run_experiment_c(
                client=client,
                store=self.store,
                evidence_dir=self.tmp_path / "ev_c_get_err",
                confirm_live_writes=True,
                date_str=self.valid_date,
                slot="afternoon",
                label="C_GET_ERR",
            )
        self.assertEqual(res_c_err["outcome"], "INCONCLUSIVE")
        ev_path = Path(res_c_err["evidence_path"])
        self.assertTrue(ev_path.is_file())
        self.assertEqual(json.loads(ev_path.read_text(encoding="utf-8"))["outcome"], "INCONCLUSIVE")


if __name__ == "__main__":
    unittest.main()
