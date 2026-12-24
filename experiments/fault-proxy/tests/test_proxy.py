from __future__ import annotations

import hashlib
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any
import unittest
from unittest import mock

PROXY_ROOT = Path(__file__).resolve().parents[1]
if str(PROXY_ROOT) not in sys.path:
    sys.path.insert(0, str(PROXY_ROOT))

from fault_proxy.config import ProxyConfig  # noqa: E402
from fault_proxy.proof_store import write_proof_atomically  # noqa: E402
from fault_proxy.proxy import create_proxy_server  # noqa: E402
from fault_proxy.redaction import (  # noqa: E402
    redact_headers,
    redact_path_and_query,
    scrub_text,
)


class _MockUpstreamServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, handler_cls: type[BaseHTTPRequestHandler]) -> None:
        self.received_requests: list[dict[str, Any]] = []
        self.lock = threading.Lock()
        self.delay_sec: float = 0.0
        self.use_chunked_response: bool = False
        self.response_status: int = 200
        self.response_body: bytes = b'{"status":"OK"}'
        self.extra_response_headers: dict[str, str] = {}
        self.raw_response_override: bytes | None = None
        super().__init__(("127.0.0.1", 0), handler_cls)

    @property
    def base_url(self) -> str:
        host, port = self.server_address
        return f"http://{host}:{port}"


class _MockUpstreamHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _handle_any(self) -> None:
        srv = self.server
        assert isinstance(srv, _MockUpstreamServer)
        length = int(self.headers.get("Content-Length") or "0")
        body = self.rfile.read(length) if length > 0 else b""
        headers_dict = {k: v for k, v in self.headers.items()}
        with srv.lock:
            srv.received_requests.append(
                {
                    "method": self.command,
                    "path": self.path,
                    "headers": headers_dict,
                    "headers_lower": {k.lower(): v for k, v in headers_dict.items()},
                    "body": body,
                }
            )
            delay = srv.delay_sec
            chunked = srv.use_chunked_response
            status = srv.response_status
            resp_body = srv.response_body
            extra_headers = dict(srv.extra_response_headers)
            raw_override = srv.raw_response_override

        if delay > 0:
            time.sleep(delay)

        if raw_override is not None:
            self.wfile.write(raw_override)
            self.wfile.flush()
            self.close_connection = True
            return

        if chunked:
            mid = max(1, len(resp_body) // 2)
            part1 = resp_body[:mid]
            part2 = resp_body[mid:]
            raw_head = (
                f"HTTP/1.1 {status} OK\r\n"
                "Content-Type: application/json\r\n"
                "Transfer-Encoding: chunked\r\n"
                "Connection: close\r\n"
                "\r\n"
            ).encode("ascii")
            chunk_payload = (
                f"{len(part1):x}\r\n".encode("ascii")
                + part1
                + b"\r\n"
                + f"{len(part2):x}\r\n".encode("ascii")
                + part2
                + b"\r\n0\r\n\r\n"
            )
            self.wfile.write(raw_head + chunk_payload)
            self.wfile.flush()
            self.close_connection = True
            return

        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(resp_body)))
        self.send_header("Connection", "close")
        for hdr_k, hdr_v in extra_headers.items():
            self.send_header(hdr_k, hdr_v)
        self.end_headers()
        self.wfile.write(resp_body)
        self.wfile.flush()
        self.close_connection = True

    def do_GET(self) -> None:
        self._handle_any()

    def do_POST(self) -> None:
        self._handle_any()

    def do_PUT(self) -> None:
        self._handle_any()

    def do_HEAD(self) -> None:
        self._handle_any()


def _send_raw_http(host: str, port: int, raw_bytes: bytes, family: int = socket.AF_INET) -> bytes:
    with socket.socket(family, socket.SOCK_STREAM) as sock:
        sock.settimeout(5.0)
        sock.connect((host, port))
        sock.sendall(raw_bytes)
        chunks: list[bytes] = []
        while True:
            data = sock.recv(4096)
            if not data:
                break
            chunks.append(data)
    return b"".join(chunks)


def _unused_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class TestProxyConfig(unittest.TestCase):
    def test_rejects_non_loopback_listen_host(self) -> None:
        for bad_host in ("0.0.0.0", "192.168.1.10", "example.com", ""):
            with self.subTest(listen_host=bad_host):
                with self.assertRaises(ValueError):
                    ProxyConfig(listen_host=bad_host)

    def test_rejects_non_sandbox_and_non_https_upstream(self) -> None:
        with self.assertRaises(ValueError):
            ProxyConfig(upstream_base_url="https://evil.example")
        with self.assertRaises(ValueError):
            ProxyConfig(upstream_base_url="http://d2fx6o52qv8n2b.cloudfront.net")
        with self.assertRaises(ValueError):
            ProxyConfig(
                upstream_base_url="http://127.0.0.1:9999",
                allow_local_mock_upstream=False,
            )
        with self.assertRaises(ValueError):
            ProxyConfig(
                upstream_base_url="https://evil.example",
                allow_local_mock_upstream=True,
            )

    def test_enforces_bounded_timeouts(self) -> None:
        for bad_connect in (0, -1, 30.1, float("nan"), True):
            with self.subTest(connect_timeout_sec=bad_connect):
                with self.assertRaises(ValueError):
                    ProxyConfig(connect_timeout_sec=bad_connect)  # type: ignore[arg-type]
        for bad_read in (0, -0.5, 60.1, float("inf"), False):
            with self.subTest(read_timeout_sec=bad_read):
                with self.assertRaises(ValueError):
                    ProxyConfig(read_timeout_sec=bad_read)  # type: ignore[arg-type]

    def test_accepts_valid_sandbox_and_local_mock_configs(self) -> None:
        sandbox_cfg = ProxyConfig(listen_host="127.0.0.1", listen_port=0)
        self.assertEqual(sandbox_cfg.upstream_host, "d2fx6o52qv8n2b.cloudfront.net")

        mock_cfg = ProxyConfig(
            listen_host="::1",
            listen_port=0,
            upstream_base_url="http://127.0.0.1:8080",
            allow_local_mock_upstream=True,
        )
        self.assertEqual(mock_cfg.upstream_port, 8080)


class TestProxyBehavior(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory(prefix="relayx_proxy_test_")
        self.tmp_path = Path(self._tmpdir.name)
        self.proof_dir = self.tmp_path / "proofs"
        self.log_file = self.tmp_path / "proxy.log"
        self.upstream = _MockUpstreamServer(_MockUpstreamHandler)
        self.upstream_thread = threading.Thread(
            target=self.upstream.serve_forever, daemon=True
        )
        self.upstream_thread.start()

    def tearDown(self) -> None:
        self.upstream.shutdown()
        self.upstream.server_close()
        self.upstream_thread.join(timeout=3.0)
        self._tmpdir.cleanup()

    def _make_config(self, **overrides: Any) -> ProxyConfig:
        params: dict[str, Any] = {
            "listen_host": "127.0.0.1",
            "listen_port": 0,
            "upstream_base_url": self.upstream.base_url,
            "allow_local_mock_upstream": True,
            "fault_mode": "none",
            "connect_timeout_sec": 2.0,
            "read_timeout_sec": 3.0,
            "proof_dir": self.proof_dir,
            "log_file": self.log_file,
        }
        params.update(overrides)
        return ProxyConfig(**params)

    def test_rejects_connect_absolute_uri_steering_and_non_loopback_host(self) -> None:
        cfg = self._make_config()
        with create_proxy_server(cfg) as proxy:
            cases = [
                (
                    "connect",
                    b"CONNECT evil.example:443 HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n",
                    (b"405 ",),
                ),
                (
                    "absolute_uri",
                    b"GET https://evil.example/v1/ndr HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n",
                    (b"400 ",),
                ),
                (
                    "x_forwarded_host",
                    b"GET /v1/ndr HTTP/1.1\r\nHost: 127.0.0.1\r\nX-Forwarded-Host: evil.example\r\n\r\n",
                    (b"403 ",),
                ),
                (
                    "forwarded",
                    b"GET /v1/ndr HTTP/1.1\r\nHost: 127.0.0.1\r\nForwarded: host=evil.example\r\n\r\n",
                    (b"403 ",),
                ),
                (
                    "non_loopback_host",
                    b"GET /v1/ndr HTTP/1.1\r\nHost: evil.example\r\n\r\n",
                    (b"403 ",),
                ),
            ]
            for name, raw_req, expected_prefixes in cases:
                with self.subTest(case=name):
                    raw_resp = _send_raw_http("127.0.0.1", proxy.server_port, raw_req)
                    status_line = raw_resp.split(b"\r\n", 1)[0]
                    self.assertTrue(
                        any(prefix in status_line for prefix in expected_prefixes),
                        f"Expected {expected_prefixes} in {status_line!r}",
                    )
            self.assertEqual(len(self.upstream.received_requests), 0)
            self.assertFalse(self.proof_dir.exists() and any(self.proof_dir.iterdir()))

    def test_strips_hop_by_hop_preserves_app_headers_and_forwards_body(self) -> None:
        cfg = self._make_config(fault_mode="none")
        payload = b'{"date":"2026-12-24","slot":"morning"}'
        auth_val = "Bearer test_secret_token_alpha_1234567890"
        idem_val = "idem-key-forward-001"
        raw_req = (
            "POST /v1/shipments/SYN1234567/reattempt?dry=0 HTTP/1.1\r\n"
            "Host: localhost\r\n"
            "Connection: keep-alive, X-Hop-Custom\r\n"
            "X-Hop-Custom: should-be-stripped\r\n"
            "Keep-Alive: timeout=5\r\n"
            "TE: trailers\r\n"
            "Upgrade: websocket\r\n"
            "Proxy-Authorization: Basic dGVzdDp0ZXN0\r\n"
            f"Authorization: {auth_val}\r\n"
            f"Idempotency-Key: {idem_val}\r\n"
            "Content-Type: application/json\r\n"
            f"Content-Length: {len(payload)}\r\n"
            "\r\n"
        ).encode("ascii") + payload

        with create_proxy_server(cfg) as proxy:
            raw_resp = _send_raw_http("127.0.0.1", proxy.server_port, raw_req)

        self.assertIn(b"HTTP/1.1 200 OK\r\n", raw_resp)
        self.assertEqual(len(self.upstream.received_requests), 1)
        seen = self.upstream.received_requests[0]
        self.assertEqual(seen["method"], "POST")
        self.assertEqual(seen["path"], "/v1/shipments/SYN1234567/reattempt?dry=0")
        self.assertEqual(seen["body"], payload)

        h_lower = seen["headers_lower"]
        for stripped in (
            "connection",
            "x-hop-custom",
            "keep-alive",
            "te",
            "upgrade",
            "proxy-authorization",
        ):
            self.assertNotIn(stripped, h_lower)
        self.assertEqual(h_lower.get("authorization"), auth_val)
        self.assertEqual(h_lower.get("idempotency-key"), idem_val)
        self.assertEqual(h_lower.get("content-type"), "application/json")
        self.assertEqual(h_lower.get("host"), self.upstream.base_url.split("://", 1)[1])

        proofs = list(self.proof_dir.glob("*.json"))
        self.assertEqual(len(proofs), 1)
        proof_text = proofs[0].read_text(encoding="utf-8")
        self.assertNotIn("test_secret_token_alpha_1234567890", proof_text)
        self.assertNotIn(idem_val, proof_text)
        proof_data = json.loads(proof_text)
        self.assertFalse(proof_data["fault_triggered_after_proof"])
        self.assertEqual(
            proof_data["idempotency_key_sha256"],
            hashlib.sha256(idem_val.encode("utf-8")).hexdigest(),
        )

    def test_handles_chunked_upstream_response_and_sets_content_length(self) -> None:
        expected_body = b'{"status":"REATTEMPT_SCHEDULED","next_attempt":{"date":"2026-12-24","slot":"morning"}}'
        with self.upstream.lock:
            self.upstream.use_chunked_response = True
            self.upstream.response_body = expected_body

        cfg = self._make_config(fault_mode="none")
        with create_proxy_server(cfg) as proxy:
            conn = http.client.HTTPConnection("127.0.0.1", proxy.server_port, timeout=5.0)
            try:
                conn.request("GET", "/v1/shipments/SYN0001")
                resp = conn.getresponse()
                body = resp.read()
                resp_headers = {k.lower(): v for k, v in resp.getheaders()}
            finally:
                conn.close()

        self.assertEqual(resp.status, 200)
        self.assertEqual(body, expected_body)
        self.assertNotIn("transfer-encoding", resp_headers)
        self.assertEqual(resp_headers.get("content-length"), str(len(expected_body)))

    def test_ipv6_loopback_listener_when_supported(self) -> None:
        try:
            probe = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
        except OSError:
            self.skipTest("IPv6 sockets not available on this host")
        try:
            probe.bind(("::1", 0))
        except OSError:
            self.skipTest("::1 loopback bind not available on this host")
        finally:
            probe.close()

        cfg = self._make_config(listen_host="::1", fault_mode="none")
        with create_proxy_server(cfg) as proxy:
            conn = http.client.HTTPConnection("::1", proxy.server_port, timeout=5.0)
            try:
                conn.request("GET", "/v1/ndr")
                resp = conn.getresponse()
                body = resp.read()
            finally:
                conn.close()
        self.assertEqual(resp.status, 200)
        self.assertEqual(body, b'{"status":"OK"}')

    def test_pre_response_timeout_504_and_refused_502_write_no_proof(self) -> None:
        with self.upstream.lock:
            self.upstream.delay_sec = 0.8

        timeout_cfg = self._make_config(
            fault_mode="drop_after_response",
            read_timeout_sec=0.15,
        )
        with create_proxy_server(timeout_cfg) as proxy:
            conn = http.client.HTTPConnection("127.0.0.1", proxy.server_port, timeout=5.0)
            try:
                conn.request("POST", "/v1/shipments/SYN1/reattempt", body=b"{}")
                resp_504 = conn.getresponse()
                resp_504.read()
            finally:
                conn.close()
        self.assertEqual(resp_504.status, 504)
        self.assertFalse(self.proof_dir.exists() and any(self.proof_dir.iterdir()))

        dead_port = _unused_loopback_port()
        refused_cfg = self._make_config(
            upstream_base_url=f"http://127.0.0.1:{dead_port}",
            fault_mode="drop_after_response",
            connect_timeout_sec=5.0,
            read_timeout_sec=5.0,
        )
        with create_proxy_server(refused_cfg) as proxy:
            conn = http.client.HTTPConnection("127.0.0.1", proxy.server_port, timeout=10.0)
            try:
                conn.request("POST", "/v1/shipments/SYN1/reattempt", body=b"{}")
                resp_502 = conn.getresponse()
                resp_502.read()
            finally:
                conn.close()
        self.assertEqual(resp_502.status, 502)
        self.assertFalse(self.proof_dir.exists() and any(self.proof_dir.iterdir()))

    def test_drop_after_response_styles_persist_redacted_proof_first(self) -> None:
        sensitive_payload = {
            "awb": "DLV5544332211",
            "status": "REATTEMPT_SCHEDULED",
            "next_attempt": {"date": "2026-12-24", "slot": "morning"},
            "customer": {"name": "Alice", "phone": "+91 9123456789", "email": "alice@example.com"},
            "address": "42 Secret Lane, Bengaluru",
            "payment_link": "https://pay.example.com/secret-link-999",
            "timeline": [
                {
                    "at": "2026-12-24T06:00:00Z",
                    "event": "REATTEMPT_SCHEDULED",
                    "detail": "Call +91 9123456789 or https://pay.example.com/secret-link-999 for DLV5544332211",
                }
            ],
        }
        body_bytes = json.dumps(sensitive_payload).encode("utf-8")
        with self.upstream.lock:
            self.upstream.response_status = 200
            self.upstream.response_body = body_bytes

        bearer_token = "Bearer test_sensitive_token_xyz_99887766"
        for style in ("close_before_status", "partial_headers_then_drop"):
            sub_proof_dir = self.proof_dir / style
            sub_log = self.tmp_path / f"{style}.log"
            idem_key = f"drop-key-{style}"
            cfg = self._make_config(
                fault_mode="drop_after_response",
                post_response_fault_style=style,
                proof_dir=sub_proof_dir,
                log_file=sub_log,
            )
            with self.subTest(fault_style=style):
                with create_proxy_server(cfg) as proxy:
                    conn = http.client.HTTPConnection("127.0.0.1", proxy.server_port, timeout=5.0)
                    observed_err: Exception | None = None
                    try:
                        conn.request(
                            "POST",
                            "/v1/shipments/DLV5544332211/reattempt",
                            body=b'{"date":"2026-12-24","slot":"morning"}',
                            headers={
                                "Authorization": bearer_token,
                                "Idempotency-Key": idem_key,
                                "Content-Type": "application/json",
                            },
                        )
                        resp = conn.getresponse()
                        resp.read()
                    except (OSError, http.client.HTTPException) as exc:
                        observed_err = exc
                    finally:
                        conn.close()

                self.assertIsNotNone(observed_err)
                proofs = list(sub_proof_dir.glob("*.json"))
                self.assertEqual(len(proofs), 1)
                proof_raw = proofs[0].read_text(encoding="utf-8")
                proof_json = json.loads(proof_raw)

                self.assertEqual(proof_json["upstream_status"], 200)
                self.assertTrue(proof_json["upstream_received_at_utc"].endswith("Z"))
                self.assertEqual(
                    proof_json["upstream_body_sha256"],
                    hashlib.sha256(body_bytes).hexdigest(),
                )
                self.assertTrue(proof_json["fault_triggered_after_proof"])
                self.assertEqual(proof_json["post_response_fault_style"], style)

                # Redaction invariants across both proof and log files
                log_raw = sub_log.read_text(encoding="utf-8")
                for combined in (proof_raw, log_raw):
                    self.assertNotIn("test_sensitive_token_xyz_99887766", combined)
                    self.assertNotIn(idem_key, combined)
                    self.assertNotIn("9123456789", combined)
                    self.assertNotIn("42 Secret Lane", combined)
                    self.assertNotIn("https://pay.example.com", combined)
                    self.assertNotIn("alice@example.com", combined)

                summary = proof_json["upstream_body_summary_redacted"]
                summary_text = json.dumps(summary)
                self.assertNotIn("DLV5544332211", summary_text)
                self.assertEqual(summary["status"], "REATTEMPT_SCHEDULED")
                self.assertEqual(
                    summary["next_attempt"],
                    {"date": "2026-12-24", "slot": "morning"},
                )
                self.assertNotIn("customer", summary)
                self.assertNotIn("address", summary)
                self.assertNotIn("payment_link", summary)

    def test_masks_awbs_in_paths_and_scrubs_sensitive_headers(self) -> None:
        with self.upstream.lock:
            self.upstream.response_status = 200
            self.upstream.response_body = b'{"status":"OK"}'
            self.upstream.extra_response_headers = {
                "Location": "https://pay.example.com/secret/123",
                "X-Leak-Website": "www.pay.example.com/abc",
                "X-Leak-Phone": "+91 9876543210",
            }

        cases = [
            (
                "upper_path_awb",
                "POST",
                "/v1/shipments/DLV9876543210/reattempt",
                "DLV9876543210",
                "/v1/shipments/****3210/reattempt",
            ),
            (
                "lower_query_awb",
                "GET",
                "/v1/ndr?awb=dlv5544332211",
                "dlv5544332211",
                "/v1/ndr?awb=****2211",
            ),
        ]

        for idx, (name, method, raw_path, raw_awb, expected_masked_path) in enumerate(cases):
            sub_proof_dir = self.proof_dir / f"mask_{name}"
            sub_log = self.tmp_path / f"mask_{name}.log"
            cfg = self._make_config(
                fault_mode="none",
                proof_dir=sub_proof_dir,
                log_file=sub_log,
            )
            with self.subTest(case=name):
                with create_proxy_server(cfg) as proxy:
                    conn = http.client.HTTPConnection("127.0.0.1", proxy.server_port, timeout=5.0)
                    try:
                        conn.request(
                            method,
                            raw_path,
                            body=(b"{}" if method == "POST" else None),
                            headers={
                                "Authorization": "Bearer test_mask_token_1234567890",
                                "X-Leak-Website": "www.pay.example.com/abc",
                                "X-Leak-Phone": "+91 9876543210",
                            },
                        )
                        resp = conn.getresponse()
                        resp.read()
                    finally:
                        conn.close()

                self.assertEqual(resp.status, 200)
                self.assertEqual(self.upstream.received_requests[idx]["path"], raw_path)

                proofs = list(sub_proof_dir.glob("*.json"))
                self.assertEqual(len(proofs), 1)
                proof_raw = proofs[0].read_text(encoding="utf-8")
                log_raw = sub_log.read_text(encoding="utf-8")
                proof_json = json.loads(proof_raw)

                self.assertEqual(proof_json["path"], expected_masked_path)
                for text in (proof_raw, log_raw):
                    self.assertNotIn(raw_awb, text)
                    self.assertNotIn(raw_awb.upper(), text)
                    self.assertNotIn(raw_awb.lower(), text)
                    self.assertNotIn("https://pay.example.com/secret/123", text)
                    self.assertNotIn("www.pay.example.com/abc", text)
                    self.assertNotIn("9876543210", text)
                    self.assertNotIn("test_mask_token_1234567890", text)

    def test_redacts_sensitive_query_parameters_and_arbitrary_credential_headers(self) -> None:
        access_token = "synthetic_access_secret_ABC123"
        client_secret = "synthetic_client_secret_DEF456"
        signed_url_signature = "synthetic_url_signature_GHI789"
        private_key = "synthetic_private_key_JKL012"
        refresh_token = "synthetic_refresh_secret_XYZ789"
        partner_credential = "synthetic_partner_credential_456"
        proof_dir = self.proof_dir / "credential_redaction"
        log_file = self.tmp_path / "credential_redaction.log"
        cfg = self._make_config(
            fault_mode="none",
            proof_dir=proof_dir,
            log_file=log_file,
        )

        with create_proxy_server(cfg) as proxy:
            conn = http.client.HTTPConnection("127.0.0.1", proxy.server_port, timeout=5.0)
            try:
                conn.request(
                    "GET",
                    (
                        f"/v1/ndr?access_token={access_token}"
                        f"&client_secret={client_secret}"
                        f"&X-Amz-Signature={signed_url_signature}"
                        f"&page=1;X-Refresh-Key={private_key}"
                    ),
                    headers={
                        "X-Refresh-Token": refresh_token,
                        "X-Partner-Credential": partner_credential,
                    },
                )
                response = conn.getresponse()
                response.read()
            finally:
                conn.close()

        self.assertEqual(response.status, 200)
        proof_files = list(proof_dir.glob("*.json"))
        self.assertEqual(len(proof_files), 1)
        proof_raw = proof_files[0].read_text(encoding="utf-8")
        log_raw = log_file.read_text(encoding="utf-8")
        proof = json.loads(proof_raw)
        all_evidence = proof_raw + log_raw

        for secret in (
            access_token,
            client_secret,
            signed_url_signature,
            private_key,
            refresh_token,
            partner_credential,
        ):
            self.assertNotIn(secret, all_evidence)
        self.assertIn("access_token=***REDACTED***", proof["path"])
        self.assertIn("client_secret=***REDACTED***", proof["path"])
        self.assertIn("X-Amz-Signature=***REDACTED***", proof["path"])
        self.assertIn(";X-Refresh-Key=***REDACTED***", proof["path"])
        self.assertIn("page=1", proof["path"])
        self.assertEqual(
            proof["request_headers_redacted"]["X-Refresh-Token"],
            "***REDACTED***",
        )
        self.assertEqual(
            proof["request_headers_redacted"]["X-Partner-Credential"],
            "***REDACTED***",
        )

    def test_rejects_and_redacts_fragment_credentials_in_request_target(self) -> None:
        secret = "synthetic_fragment_access_token_SECRET987"
        proof_dir = self.proof_dir / "fragment_credential"
        log_file = self.tmp_path / "fragment_credential.log"
        cfg = self._make_config(
            fault_mode="none",
            proof_dir=proof_dir,
            log_file=log_file,
        )

        raw_target = f"/v1/ndr#access_token={secret}"
        self.assertEqual(
            redact_path_and_query(raw_target),
            "/v1/ndr#***REDACTED***",
        )

        with create_proxy_server(cfg) as proxy:
            conn = http.client.HTTPConnection("127.0.0.1", proxy.server_port, timeout=5.0)
            try:
                conn.request("GET", raw_target)
                response = conn.getresponse()
                response.read()
            finally:
                conn.close()

        self.assertEqual(response.status, 400)
        self.assertEqual(len(self.upstream.received_requests), 0)
        self.assertFalse(proof_dir.exists() and any(proof_dir.iterdir()))
        log_raw = log_file.read_text(encoding="utf-8")
        self.assertNotIn(secret, log_raw)
        self.assertIn("/v1/ndr#***REDACTED***", log_raw)

    def test_proof_persistence_failure_returns_500_and_log_failure_still_completes(self) -> None:
        unwritable_dir = self.tmp_path / "not_a_directory"
        unwritable_dir.write_text("occupied", encoding="utf-8")

        for fault_mode in ("drop_after_response", "none"):
            for mode_label, proof_target, patch_write in (
                ("unwritable_proof_dir", unwritable_dir, False),
                ("mocked_write_oserror", self.proof_dir / f"mock_{fault_mode}", True),
            ):
                log_path = self.tmp_path / f"fail_{fault_mode}_{mode_label}.log"
                cfg = self._make_config(
                    fault_mode=fault_mode,
                    proof_dir=proof_target,
                    log_file=log_path,
                )
                with self.subTest(fault_mode=fault_mode, cause=mode_label):
                    with create_proxy_server(cfg) as proxy:
                        if patch_write:
                            ctx = mock.patch(
                                "fault_proxy.proxy.write_proof_atomically",
                                side_effect=OSError("simulated disk full"),
                            )
                        else:
                            ctx = mock.patch.object(
                                self.upstream, "response_status", 200
                            )
                        with ctx:
                            conn = http.client.HTTPConnection(
                                "127.0.0.1", proxy.server_port, timeout=5.0
                            )
                            try:
                                conn.request(
                                    "POST",
                                    "/v1/shipments/SYN1/reattempt",
                                    body=b"{}",
                                    headers={"Idempotency-Key": f"idem-{fault_mode}-{mode_label}"},
                                )
                                resp = conn.getresponse()
                                body = resp.read()
                            finally:
                                conn.close()
                    self.assertEqual(resp.status, 500)
                    self.assertEqual(json.loads(body), {"error": "proof_persistence_failed"})
                    log_entries = [
                        json.loads(line)
                        for line in log_path.read_text(encoding="utf-8").splitlines()
                        if line.strip()
                    ]
                    persist_err_logs = [
                        e for e in log_entries if e.get("event") == "proof_persistence_failed"
                    ]
                    self.assertEqual(len(persist_err_logs), 1)
                    self.assertFalse(persist_err_logs[0]["fault_triggered_after_proof"])
                    self.assertEqual(persist_err_logs[0]["proxy_status"], 500)

        # append_redacted_log failure after durable proof still completes both modes
        for fault_mode in ("none", "drop_after_response"):
            sub_proof_dir = self.proof_dir / f"log_fail_{fault_mode}"
            cfg = self._make_config(
                fault_mode=fault_mode,
                proof_dir=sub_proof_dir,
                log_file=self.tmp_path / f"log_fail_{fault_mode}.log",
            )
            with self.subTest(log_failure_in_mode=fault_mode):
                with create_proxy_server(cfg) as proxy:
                    with mock.patch(
                        "fault_proxy.proxy.append_redacted_log",
                        side_effect=OSError("simulated log write failure"),
                    ):
                        conn = http.client.HTTPConnection(
                            "127.0.0.1", proxy.server_port, timeout=5.0
                        )
                        observed_err: Exception | None = None
                        resp_status: int | None = None
                        try:
                            conn.request(
                                "POST",
                                "/v1/shipments/SYN1/reattempt",
                                body=b"{}",
                                headers={"Idempotency-Key": f"idem-log-fail-{fault_mode}"},
                            )
                            resp = conn.getresponse()
                            resp.read()
                            resp_status = resp.status
                        except (OSError, http.client.HTTPException) as exc:
                            observed_err = exc
                        finally:
                            conn.close()
                proofs = list(sub_proof_dir.glob("*.json"))
                self.assertEqual(len(proofs), 1)
                proof_json = json.loads(proofs[0].read_text(encoding="utf-8"))
                if fault_mode == "none":
                    self.assertIsNone(observed_err)
                    self.assertEqual(resp_status, 200)
                    self.assertFalse(proof_json["fault_triggered_after_proof"])
                else:
                    self.assertIsNotNone(observed_err)
                    self.assertTrue(proof_json["fault_triggered_after_proof"])

    def test_truncated_upstream_headers_return_502_without_proof_while_empty_200_and_204_succeed(self) -> None:
        with self.upstream.lock:
            self.upstream.raw_response_override = (
                b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
            )
        trunc_proof_dir = self.proof_dir / "truncated"
        trunc_cfg = self._make_config(
            fault_mode="drop_after_response",
            proof_dir=trunc_proof_dir,
            log_file=self.tmp_path / "truncated.log",
        )
        with create_proxy_server(trunc_cfg) as proxy:
            conn = http.client.HTTPConnection("127.0.0.1", proxy.server_port, timeout=5.0)
            try:
                conn.request("POST", "/v1/shipments/SYN1/reattempt", body=b"{}")
                resp = conn.getresponse()
                resp.read()
            finally:
                conn.close()
        self.assertEqual(resp.status, 502)
        self.assertFalse(trunc_proof_dir.exists() and any(trunc_proof_dir.iterdir()))

        for label, raw_resp, expected_status in (
            (
                "empty_200_cl0",
                b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\nConnection: close\r\n\r\n",
                200,
            ),
            (
                "no_content_204",
                b"HTTP/1.1 204 No Content\r\nConnection: close\r\n\r\n",
                204,
            ),
        ):
            with self.subTest(case=label):
                with self.upstream.lock:
                    self.upstream.raw_response_override = raw_resp
                ok_proof_dir = self.proof_dir / label
                ok_cfg = self._make_config(
                    fault_mode="none",
                    proof_dir=ok_proof_dir,
                    log_file=self.tmp_path / f"{label}.log",
                )
                with create_proxy_server(ok_cfg) as proxy:
                    conn = http.client.HTTPConnection(
                        "127.0.0.1", proxy.server_port, timeout=5.0
                    )
                    try:
                        conn.request("GET", "/v1/ndr")
                        ok_resp = conn.getresponse()
                        ok_body = ok_resp.read()
                    finally:
                        conn.close()
                self.assertEqual(ok_resp.status, expected_status)
                self.assertEqual(ok_body, b"")
                self.assertEqual(len(list(ok_proof_dir.glob("*.json"))), 1)

    def test_non_ascii_port_in_host_returns_400(self) -> None:
        cfg = self._make_config()
        with create_proxy_server(cfg) as proxy:
            for label, host_hdr in (
                ("ipv4_superscript_2", b"127.0.0.1:\xb2"),
                ("ipv6_superscript_2", b"[::1]:\xb2"),
            ):
                with self.subTest(case=label):
                    raw_req = (
                        b"GET /v1/ndr HTTP/1.1\r\nHost: "
                        + host_hdr
                        + b"\r\n\r\n"
                    )
                    raw_resp = _send_raw_http("127.0.0.1", proxy.server_port, raw_req)
                    status_line = raw_resp.split(b"\r\n", 1)[0]
                    self.assertTrue(status_line.startswith(b"HTTP/1.1 400 "), status_line)
        self.assertEqual(len(self.upstream.received_requests), 0)

    def test_proof_temp_file_uses_tmp_suffix_and_never_matches_json_glob(self) -> None:
        proof_dir = self.proof_dir / "tmp_suffix_check"
        proof_record = {
            "request_id": "req-tmp-1",
            "utc_timestamp": "2026-12-24T07:00:00Z",
            "method": "POST",
            "path": "/v1/shipments/****1234/reattempt",
            "idempotency_key_sha256": "a" * 64,
            "request_body_sha256": "b" * 64,
            "upstream_host": "127.0.0.1",
            "upstream_status": 200,
            "upstream_reason": "OK",
            "upstream_headers_redacted": {},
            "upstream_body_sha256": "c" * 64,
            "upstream_body_bytes": 2,
            "upstream_body_summary_redacted": {},
            "upstream_received_at_utc": "2026-12-24T07:00:00Z",
            "fault_mode": "drop_after_response",
            "fault_triggered_after_proof": True,
        }
        observed_tmp_paths: list[Path] = []
        observed_json_during_write: list[list[Path]] = []
        orig_replace = os.replace

        def _spy_replace(src: str | os.PathLike[str], dst: str | os.PathLike[str]) -> None:
            src_path = Path(src)
            observed_tmp_paths.append(src_path)
            observed_json_during_write.append(list(proof_dir.glob("*.json")))
            orig_replace(src, dst)

        with mock.patch("fault_proxy.proof_store.os.replace", side_effect=_spy_replace):
            final_path = write_proof_atomically(proof_dir, proof_record)

        self.assertEqual(len(observed_tmp_paths), 1)
        self.assertEqual(observed_tmp_paths[0].suffix, ".tmp")
        self.assertTrue(observed_tmp_paths[0].name.startswith(".tmp_proof_"))
        self.assertEqual(observed_json_during_write, [[]])
        self.assertEqual(list(proof_dir.glob("*.json")), [final_path])
        self.assertEqual(list(proof_dir.glob("*.tmp")), [])

        fail_dir = self.proof_dir / "tmp_cleanup_on_replace_err"
        with mock.patch("fault_proxy.proof_store.os.replace", side_effect=OSError("replace failed")):
            with self.assertRaises(OSError):
                write_proof_atomically(fail_dir, proof_record)
        self.assertEqual(list(fail_dir.glob("*.json")), [])
        self.assertEqual(list(fail_dir.iterdir()), [])

    def test_strict_http_1x_version_header_syntax_and_duplicate_idempotency_key(self) -> None:
        cfg = self._make_config()
        cases = [
            (
                "http_1_9",
                b"GET /v1/ndr HTTP/1.9\r\nHost: 127.0.0.1\r\n\r\n",
                b"HTTP/1.1 505 ",
            ),
            (
                "space_before_colon_host",
                b"GET /v1/ndr HTTP/1.1\r\nHost : 127.0.0.1\r\n\r\n",
                b"HTTP/1.1 400 ",
            ),
            (
                "space_before_colon_content_length",
                b"POST /v1/ndr HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length : 2\r\n\r\n{}",
                b"HTTP/1.1 400 ",
            ),
            (
                "underscore_content_length",
                b"POST /v1/ndr HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: 1_0\r\n\r\n0123456789",
                b"HTTP/1.1 400 ",
            ),
            (
                "underscore_chunk_size",
                b"POST /v1/ndr HTTP/1.1\r\nHost: 127.0.0.1\r\nTransfer-Encoding: chunked\r\n\r\n1_a\r\nabc\r\n0\r\n\r\n",
                b"HTTP/1.1 400 ",
            ),
            (
                "duplicate_conflicting_idempotency_key",
                (
                    b"POST /v1/shipments/SYN1/reattempt HTTP/1.1\r\n"
                    b"Host: 127.0.0.1\r\n"
                    b"Idempotency-Key: key-alpha\r\n"
                    b"Idempotency-Key: key-beta\r\n"
                    b"Content-Length: 2\r\n\r\n{}"
                ),
                b"HTTP/1.1 400 ",
            ),
        ]
        with create_proxy_server(cfg) as proxy:
            for name, raw_req, expected_prefix in cases:
                with self.subTest(case=name):
                    raw_resp = _send_raw_http("127.0.0.1", proxy.server_port, raw_req)
                    status_line = raw_resp.split(b"\r\n", 1)[0]
                    self.assertTrue(status_line.startswith(expected_prefix), status_line)
        self.assertEqual(len(self.upstream.received_requests), 0)

    def test_redaction_extended_headers_protocol_relative_paths_links_phones_reason_trailer_and_head(self) -> None:
        redacted = redact_headers(
            {
                "X-Auth-Token": "tok-secret-auth-1",
                "Api-Key": "tok-secret-apikey-2",
                "X-Amz-Security-Token": "tok-secret-amz-3",
                "X-Access-Token": "tok-secret-access-4",
                "X-Safe": "plain-value",
            }
        )
        for hdr in ("X-Auth-Token", "Api-Key", "X-Amz-Security-Token", "X-Access-Token"):
            with self.subTest(header=hdr):
                self.assertEqual(redacted[hdr], "***REDACTED***", f"{hdr} was not redacted")
        self.assertEqual(redacted["X-Safe"], "plain-value")

        self.assertEqual(
            redact_path_and_query("//evil.example/v1/shipments/12345678"),
            "//evil.example/v1/shipments/****5678",
        )
        scrubbed = scrub_text("Pay at rzp.io/i/secret99 or call 555-123-4567")
        self.assertNotIn("rzp.io", scrubbed)
        self.assertNotIn("555-123-4567", scrubbed)
        self.assertIn("[REDACTED_URL]", scrubbed)
        self.assertIn("[REDACTED_PHONE]", scrubbed)

        # Proxy scrubs upstream_reason, strips Trailer, and preserves HEAD Content-Length
        with self.upstream.lock:
            self.upstream.raw_response_override = (
                b"HTTP/1.1 200 OK Call 555-123-4567 rzp.io/i/secret99\r\n"
                b"Content-Type: application/json\r\n"
                b"Content-Length: 123\r\n"
                b"Trailer: X-Checksum\r\n"
                b"Connection: close\r\n"
                b"\r\n"
            )
        head_proof_dir = self.proof_dir / "head_and_reason"
        cfg = self._make_config(
            fault_mode="none",
            proof_dir=head_proof_dir,
            log_file=self.tmp_path / "head_and_reason.log",
        )
        with create_proxy_server(cfg) as proxy:
            raw_req = (
                b"HEAD /v1/shipments/DLV12345678 HTTP/1.1\r\n"
                b"Host: 127.0.0.1\r\n"
                b"Trailer: X-Req-Checksum\r\n"
                b"X-Auth-Token: secret-head-auth\r\n"
                b"\r\n"
            )
            raw_resp = _send_raw_http("127.0.0.1", proxy.server_port, raw_req)

        self.assertEqual(len(self.upstream.received_requests), 1)
        seen_headers = self.upstream.received_requests[0]["headers_lower"]
        self.assertNotIn("trailer", seen_headers)

        head_block, _, body_block = raw_resp.partition(b"\r\n\r\n")
        head_lower = head_block.decode("iso-8859-1").lower()
        self.assertIn("content-length: 123", head_lower)
        self.assertNotIn("trailer:", head_lower)
        self.assertEqual(body_block, b"")

        proofs = list(head_proof_dir.glob("*.json"))
        self.assertEqual(len(proofs), 1)
        proof_raw = proofs[0].read_text(encoding="utf-8")
        proof_json = json.loads(proof_raw)
        self.assertNotIn("555-123-4567", proof_json["upstream_reason"])
        self.assertNotIn("rzp.io", proof_json["upstream_reason"])
        self.assertNotIn("secret-head-auth", proof_raw)


class TestProxyCliEntrypoints(unittest.TestCase):
    def test_both_cli_entrypoints_help(self) -> None:
        proc_dir = subprocess.run(
            [sys.executable, str(PROXY_ROOT), "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc_dir.returncode, 0, proc_dir.stderr)
        self.assertIn("--fault-mode", proc_dir.stdout)

        env = dict(os.environ)
        existing_pp = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = (
            f"{PROXY_ROOT}{os.pathsep}{existing_pp}" if existing_pp else str(PROXY_ROOT)
        )
        proc_mod = subprocess.run(
            [sys.executable, "-m", "fault_proxy", "--help"],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc_mod.returncode, 0, proc_mod.stderr)
        self.assertIn("--post-response-fault-style", proc_mod.stdout)


if __name__ == "__main__":
    unittest.main()
