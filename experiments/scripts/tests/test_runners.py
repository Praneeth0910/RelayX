from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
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
from lib.exp_a import run_experiment_a  # noqa: E402
from lib.exp_b import run_experiment_b  # noqa: E402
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
from lib.tms_client import TmsClient, WriteNotAuthorizedError  # noqa: E402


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
        # "replay" | "conflict_409" | "overwrite_second" | "duplicate_both"
        self.conflict_mode: str = "replay"
        # "single" | "duplicate"
        self.concurrent_mode: str = "single"
        self.commit_on_post: bool = True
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
        **kwargs: Any,
    ) -> TmsClient:
        return TmsClient(
            api_key=self.api_key,
            base_url=base_url or self.tms.base_url,
            rate_limiter=self.limiter,
            allow_writes=allow_writes,
            get_backoff_base_sec=0.01,
            **kwargs,
        )

    def _seed_store_record(
        self,
        label: str,
        awb: str,
        created_via: str = SYNTHETIC_ORIGIN_ENDPOINT,
        seed_server: bool = True,
    ) -> SyntheticShipmentRecord:
        if seed_server:
            self.tms.seed_shipment(awb, status="NDR", include_pii=True)
        records = self.store.load()
        rec = SyntheticShipmentRecord(
            label=label,
            awb=awb,
            created_via=created_via,
            created_at_utc="2026-12-24T04:05:00Z",
            synthetic_ndr_id=f"ndr_{awb[-4:]}",
            initial_status="NDR",
            initial_next_attempt=None,
            initial_timeline=[],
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
        self.assertEqual(post_create_reqs[0]["body"]["reason_code"], "CUSTOMER_NOT_REACHABLE")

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


if __name__ == "__main__":
    unittest.main()
