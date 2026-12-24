from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import http.client
from pathlib import Path
import re
import socket
import socketserver
import ssl
import struct
import sys
import threading
from typing import Any
import uuid

from fault_proxy.config import LOOPBACK_HOSTS, ProxyConfig
from fault_proxy.proof_store import append_redacted_log, write_proof_atomically
from fault_proxy.redaction import (
    redact_body_summary,
    redact_headers,
    redact_path_and_query,
    scrub_text,
)

MAX_HEADER_BYTES: int = 65536
MAX_REQUEST_BODY_BYTES: int = 10 * 1024 * 1024

_HTTP_TOKEN_RE = re.compile(r"[!#$%&'*+\-.^_`|~0-9A-Za-z]+")
_CONTENT_LENGTH_RE = re.compile(r"[0-9]+")
_CHUNK_SIZE_RE = re.compile(r"[0-9A-Fa-f]+")

HOP_BY_HOP_HEADERS: frozenset[str] = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailer",
        "trailers",
        "transfer-encoding",
        "upgrade",
    }
)

STEERING_HEADERS: frozenset[str] = frozenset({"x-forwarded-host", "forwarded"})


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _extract_host_without_port(host_header_value: str) -> str | None:
    raw = host_header_value.strip()
    if not raw or any(ch.isspace() for ch in raw) or "/" in raw or "@" in raw:
        return None
    if raw.startswith("["):
        end_bracket = raw.find("]")
        if end_bracket <= 1:
            return None
        ipv6_host = raw[1:end_bracket].lower()
        remainder = raw[end_bracket + 1 :]
        if remainder:
            if not remainder.startswith(":"):
                return None
            port_str = remainder[1:]
            if not port_str or not port_str.isascii() or not port_str.isdigit():
                return None
            port = int(port_str)
            if port < 1 or port > 65535:
                return None
        return ipv6_host

    if ":" in raw:
        if raw.count(":") > 1:
            return None
        host_part, port_str = raw.split(":", 1)
        if not host_part or not port_str or not port_str.isascii() or not port_str.isdigit():
            return None
        port = int(port_str)
        if port < 1 or port > 65535:
            return None
        return host_part.lower()

    return raw.lower()


def _parse_connection_header_tokens(headers: list[tuple[str, str]]) -> set[str]:
    tokens: set[str] = set()
    for name, value in headers:
        if name.lower() == "connection":
            for part in value.split(","):
                token = part.strip().lower()
                if token:
                    tokens.add(token)
    return tokens


class _HttpParseError(Exception):
    def __init__(self, status: int, reason: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.reason = reason
        self.message = message


class _HeaderTerminationCheckingFp:
    def __init__(self, fp: Any) -> None:
        self._fp = fp
        self.saw_eof = False
        self.saw_blank_line = False

    def readline(self, limit: int = -1) -> bytes:
        line = self._fp.readline(limit)
        if line == b"":
            self.saw_eof = True
        elif line in (b"\r\n", b"\n"):
            self.saw_blank_line = True
        else:
            self.saw_blank_line = False
        return line

    def __getattr__(self, name: str) -> Any:
        return getattr(self._fp, name)


class _StrictHTTPResponse(http.client.HTTPResponse):
    def begin(self) -> None:
        if self.headers is not None or self.fp is None:
            super().begin()
            return
        orig_fp = self.fp
        checked_fp = _HeaderTerminationCheckingFp(orig_fp)
        self.fp = checked_fp
        try:
            super().begin()
        finally:
            self.fp = orig_fp
        if checked_fp.saw_eof or not checked_fp.saw_blank_line:
            raise http.client.BadStatusLine(
                "Truncated upstream headers before header terminator"
            )


class _StrictHTTPConnection(http.client.HTTPConnection):
    response_class = _StrictHTTPResponse


class _StrictHTTPSConnection(http.client.HTTPSConnection):
    response_class = _StrictHTTPResponse


def _recv_until(sock: socket.socket, delimiter: bytes, max_bytes: int) -> tuple[bytes, bytes]:
    buf = bytearray()
    while True:
        idx = buf.find(delimiter)
        if idx != -1:
            end_pos = idx + len(delimiter)
            return bytes(buf[:end_pos]), bytes(buf[end_pos:])
        if len(buf) >= max_bytes:
            raise _HttpParseError(431, "Request Header Fields Too Large", "Header block too large")
        chunk = sock.recv(4096)
        if not chunk:
            if not buf:
                raise EOFError("Client closed before sending request")
            raise _HttpParseError(400, "Bad Request", "Incomplete HTTP request headers")
        buf.extend(chunk)


def _recv_exact(sock: socket.socket, initial: bytes, length: int) -> bytes:
    if length == 0:
        return b""
    if len(initial) >= length:
        return initial[:length]
    buf = bytearray(initial)
    while len(buf) < length:
        chunk = sock.recv(min(65536, length - len(buf)))
        if not chunk:
            raise _HttpParseError(400, "Bad Request", "Incomplete HTTP request body")
        buf.extend(chunk)
    return bytes(buf)


def _recv_chunked_body(sock: socket.socket, initial: bytes) -> bytes:
    buf = bytearray(initial)
    out = bytearray()

    def _read_line() -> bytes:
        nonlocal buf
        while True:
            idx = buf.find(b"\r\n")
            if idx != -1:
                line = bytes(buf[:idx])
                del buf[: idx + 2]
                return line
            if len(buf) > MAX_HEADER_BYTES:
                raise _HttpParseError(400, "Bad Request", "Chunk line too long")
            chunk = sock.recv(4096)
            if not chunk:
                raise _HttpParseError(400, "Bad Request", "Unexpected EOF in chunked body")
            buf.extend(chunk)

    def _read_bytes(n: int) -> bytes:
        nonlocal buf
        while len(buf) < n:
            chunk = sock.recv(min(65536, n - len(buf)))
            if not chunk:
                raise _HttpParseError(400, "Bad Request", "Unexpected EOF in chunk data")
            buf.extend(chunk)
        data = bytes(buf[:n])
        del buf[:n]
        return data

    while True:
        raw_chunk_line = _read_line()
        if b";" in raw_chunk_line:
            size_bytes = raw_chunk_line.split(b";", 1)[0].rstrip(b" \t")
        else:
            size_bytes = raw_chunk_line
        try:
            size_token = size_bytes.decode("ascii")
        except UnicodeDecodeError as exc:
            raise _HttpParseError(400, "Bad Request", "Invalid chunk size") from exc
        if not _CHUNK_SIZE_RE.fullmatch(size_token):
            raise _HttpParseError(400, "Bad Request", "Invalid chunk size")
        chunk_size = int(size_token, 16)
        if len(out) + chunk_size > MAX_REQUEST_BODY_BYTES:
            raise _HttpParseError(413, "Payload Too Large", "Request body exceeds limit")
        if chunk_size == 0:
            while True:
                trailer = _read_line()
                if not trailer:
                    break
            return bytes(out)
        out.extend(_read_bytes(chunk_size))
        crlf = _read_bytes(2)
        if crlf != b"\r\n":
            raise _HttpParseError(400, "Bad Request", "Missing CRLF after chunk")


def _read_http_request(
    sock: socket.socket,
) -> tuple[str, str, list[tuple[str, str]], bytes]:
    head_bytes, leftover = _recv_until(sock, b"\r\n\r\n", MAX_HEADER_BYTES)
    try:
        head_text = head_bytes[:-4].decode("iso-8859-1")
    except UnicodeDecodeError as exc:
        raise _HttpParseError(400, "Bad Request", "Invalid header encoding") from exc

    lines = head_text.split("\r\n")
    if not lines or not lines[0]:
        raise _HttpParseError(400, "Bad Request", "Empty request line")

    parts = lines[0].split(" ")
    if len(parts) != 3:
        raise _HttpParseError(400, "Bad Request", "Malformed HTTP request line")
    method, target, version = parts
    if not method or not _HTTP_TOKEN_RE.fullmatch(method):
        raise _HttpParseError(400, "Bad Request", "Invalid HTTP method")
    if version not in ("HTTP/1.0", "HTTP/1.1"):
        if version.startswith("HTTP/"):
            raise _HttpParseError(505, "HTTP Version Not Supported", "Unsupported HTTP version")
        raise _HttpParseError(400, "Bad Request", "Malformed HTTP version")

    headers: list[tuple[str, str]] = []
    for raw_line in lines[1:]:
        if ":" not in raw_line:
            raise _HttpParseError(400, "Bad Request", "Malformed HTTP header")
        name, val = raw_line.split(":", 1)
        if not _HTTP_TOKEN_RE.fullmatch(name):
            raise _HttpParseError(400, "Bad Request", "Invalid HTTP header name")
        headers.append((name, val.strip()))

    content_lengths = [v for k, v in headers if k.lower() == "content-length"]
    transfer_encodings = [v.lower() for k, v in headers if k.lower() == "transfer-encoding"]

    if content_lengths and transfer_encodings:
        raise _HttpParseError(400, "Bad Request", "Conflicting Content-Length and Transfer-Encoding")

    if transfer_encodings:
        if len(transfer_encodings) != 1 or transfer_encodings[0] != "chunked":
            raise _HttpParseError(501, "Not Implemented", "Unsupported Transfer-Encoding")
        body = _recv_chunked_body(sock, leftover)
    elif content_lengths:
        for cl_val in content_lengths:
            if not _CONTENT_LENGTH_RE.fullmatch(cl_val):
                raise _HttpParseError(400, "Bad Request", "Invalid Content-Length")
        if len(set(content_lengths)) > 1:
            raise _HttpParseError(400, "Bad Request", "Multiple conflicting Content-Length headers")
        length = int(content_lengths[0])
        if length > MAX_REQUEST_BODY_BYTES:
            raise _HttpParseError(413, "Payload Too Large", "Request body exceeds limit")
        body = _recv_exact(sock, leftover, length)
    else:
        body = b""

    return method.upper(), target, headers, body


def _validate_origin_request(
    method: str,
    target: str,
    headers: list[tuple[str, str]],
) -> None:
    if method == "CONNECT":
        raise _HttpParseError(405, "Method Not Allowed", "CONNECT tunnel requests are rejected")

    # Reject absolute-URI (http://..., https://...), authority-form, or asterisk-form targets.
    if not target.startswith("/") or target.startswith("//"):
        raise _HttpParseError(400, "Bad Request", "Only origin-form request targets are permitted")
    if "#" in target:
        raise _HttpParseError(400, "Bad Request", "Fragments are not permitted in HTTP request targets")
    if "://" in target.split("?", 1)[0]:
        raise _HttpParseError(400, "Bad Request", "Absolute-URI request targets are rejected")
    if any(ord(ch) < 32 or ord(ch) == 127 or ch.isspace() for ch in target):
        raise _HttpParseError(400, "Bad Request", "Invalid characters in request target")

    for name, _ in headers:
        if name.lower() in STEERING_HEADERS:
            raise _HttpParseError(
                403, "Forbidden", f"Upstream steering header {name!r} is forbidden"
            )

    host_values = [val for name, val in headers if name.lower() == "host"]
    if len(host_values) != 1:
        raise _HttpParseError(400, "Bad Request", "Exactly one Host header is required")

    extracted_host = _extract_host_without_port(host_values[0])
    if extracted_host is None:
        raise _HttpParseError(400, "Bad Request", "Malformed Host header")
    if extracted_host not in LOOPBACK_HOSTS:
        raise _HttpParseError(403, "Forbidden", "Non-loopback Host header rejected")

    idem_values = [val for name, val in headers if name.lower() == "idempotency-key"]
    if len(set(idem_values)) > 1:
        raise _HttpParseError(400, "Bad Request", "Conflicting Idempotency-Key headers")


def _safe_append_redacted_log(
    log_file: Path | None,
    entry: dict[str, Any],
    *,
    context: str,
) -> None:
    try:
        append_redacted_log(log_file, entry)
    except Exception as exc:
        print(
            f"fault_proxy: warning: failed to append redacted log ({context}): "
            f"{type(exc).__name__}: {scrub_text(str(exc))}",
            file=sys.stderr,
        )


def _send_proof_persistence_failed_response(sock: socket.socket) -> None:
    body = b'{"error":"proof_persistence_failed"}\n'
    response = (
        "HTTP/1.1 500 Internal Server Error\r\n"
        "Content-Type: application/json\r\n"
        f"Content-Length: {len(body)}\r\n"
        "Connection: close\r\n"
        "\r\n"
    ).encode("ascii") + body
    try:
        sock.sendall(response)
    except OSError:
        pass


def _send_simple_error_response(
    sock: socket.socket,
    status: int,
    reason: str,
    message: str,
) -> None:
    body = f'{{"error":"{reason}","detail":"{message}"}}\n'.encode("utf-8")
    response = (
        f"HTTP/1.1 {status} {reason}\r\n"
        "Content-Type: application/json\r\n"
        f"Content-Length: {len(body)}\r\n"
        "Connection: close\r\n"
        "\r\n"
    ).encode("ascii") + body
    try:
        sock.sendall(response)
    except OSError:
        pass


def _close_socket_abruptly(sock: socket.socket) -> None:
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
    except OSError:
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
    try:
        sock.close()
    except OSError:
        pass


def _build_upstream_headers(
    client_headers: list[tuple[str, str]],
    config: ProxyConfig,
) -> dict[str, str]:
    conn_tokens = _parse_connection_header_tokens(client_headers)
    strip_set = HOP_BY_HOP_HEADERS | conn_tokens | {"host", "accept-encoding", "content-length"}

    forwarded: dict[str, str] = {}
    for name, value in client_headers:
        name_lower = name.lower()
        if name_lower in strip_set:
            continue
        existing = next((k for k in forwarded if k.lower() == name_lower), None)
        if existing is None:
            forwarded[name] = value
        else:
            forwarded[existing] = f"{forwarded[existing]}, {value}"

    forwarded["Host"] = config.upstream_netloc
    forwarded["Accept-Encoding"] = "identity"
    return forwarded


def _build_client_response_bytes(
    method: str,
    status: int,
    reason: str,
    upstream_headers: list[tuple[str, str]],
    body_bytes: bytes,
) -> bytes:
    conn_tokens = _parse_connection_header_tokens(upstream_headers)
    strip_set = HOP_BY_HOP_HEADERS | conn_tokens | {"content-length", "connection"}

    lines: list[str] = [f"HTTP/1.1 {status} {reason}"]
    for name, value in upstream_headers:
        if name.lower() in strip_set:
            continue
        lines.append(f"{name}: {value}")

    suppress_body = method == "HEAD" or status in (204, 304) or (100 <= status < 200)
    if method == "HEAD" and status != 204 and not (100 <= status < 200):
        cl_values = [
            value.strip()
            for name, value in upstream_headers
            if name.lower() == "content-length"
        ]
        if (
            cl_values
            and all(_CONTENT_LENGTH_RE.fullmatch(v) for v in cl_values)
            and len(set(cl_values)) == 1
        ):
            lines.append(f"Content-Length: {cl_values[0]}")
    elif not suppress_body:
        lines.append(f"Content-Length: {len(body_bytes)}")
    lines.append("Connection: close")

    head = ("\r\n".join(lines) + "\r\n\r\n").encode("iso-8859-1", errors="replace")
    if suppress_body:
        return head
    return head + body_bytes


class _ProxyRequestHandler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        server = self.server
        if not isinstance(server, FaultInjectionProxyServer):
            return
        config = server.config
        sock: socket.socket = self.request
        sock.settimeout(config.read_timeout_sec)

        request_id = uuid.uuid4().hex[:12]
        utc_timestamp = _utc_now_iso()

        try:
            method, target, client_headers, request_body = _read_http_request(sock)
        except EOFError:
            return
        except TimeoutError:
            _send_simple_error_response(sock, 408, "Request Timeout", "Client read timed out")
            return
        except OSError:
            return
        except _HttpParseError as exc:
            _send_simple_error_response(sock, exc.status, exc.reason, exc.message)
            return

        try:
            _validate_origin_request(method, target, client_headers)
        except _HttpParseError as exc:
            _safe_append_redacted_log(
                config.log_file,
                {
                    "event": "request_rejected",
                    "request_id": request_id,
                    "utc_timestamp": utc_timestamp,
                    "method": method,
                    "path": redact_path_and_query(target),
                    "status": exc.status,
                    "reason": exc.reason,
                },
                context="request_rejected",
            )
            _send_simple_error_response(sock, exc.status, exc.reason, exc.message)
            return

        forwarded_headers = _build_upstream_headers(client_headers, config)
        upstream_path = f"{config.upstream_base_path}{target}" if config.upstream_base_path else target
        log_path = redact_path_and_query(target)

        idempotency_key_raw = next(
            (v for k, v in forwarded_headers.items() if k.lower() == "idempotency-key"),
            None,
        )
        idempotency_key_sha256 = (
            hashlib.sha256(idempotency_key_raw.encode("utf-8")).hexdigest()
            if idempotency_key_raw is not None
            else None
        )
        request_body_sha256 = hashlib.sha256(request_body).hexdigest()
        request_headers_redacted = redact_headers(client_headers)

        upstream_conn: http.client.HTTPConnection | None = None
        try:
            if config.upstream_scheme == "https":
                upstream_conn = _StrictHTTPSConnection(
                    config.upstream_host,
                    config.upstream_port,
                    timeout=config.connect_timeout_sec,
                    context=ssl.create_default_context(),
                )
            else:
                upstream_conn = _StrictHTTPConnection(
                    config.upstream_host,
                    config.upstream_port,
                    timeout=config.connect_timeout_sec,
                )

            upstream_conn.connect()
            if upstream_conn.sock is not None:
                upstream_conn.sock.settimeout(config.read_timeout_sec)

            send_body: bytes | None
            if request_body:
                send_body = request_body
            elif method in {"POST", "PUT", "PATCH"}:
                send_body = b""
            else:
                send_body = None

            upstream_conn.request(
                method,
                upstream_path,
                body=send_body,
                headers=forwarded_headers,
            )
            upstream_resp = upstream_conn.getresponse()
            upstream_status = upstream_resp.status
            upstream_reason = upstream_resp.reason or ""
            upstream_headers_raw = upstream_resp.getheaders()
            upstream_body = upstream_resp.read()
            upstream_received_at_utc = _utc_now_iso()
        except TimeoutError:
            _safe_append_redacted_log(
                config.log_file,
                {
                    "event": "upstream_timeout",
                    "request_id": request_id,
                    "utc_timestamp": utc_timestamp,
                    "method": method,
                    "path": log_path,
                    "idempotency_key_sha256": idempotency_key_sha256,
                    "proxy_status": 504,
                },
                context="upstream_timeout",
            )
            _send_simple_error_response(
                sock, 504, "Gateway Timeout", "Upstream timed out before returning a response"
            )
            return
        except (OSError, http.client.HTTPException) as exc:
            _safe_append_redacted_log(
                config.log_file,
                {
                    "event": "upstream_error",
                    "request_id": request_id,
                    "utc_timestamp": utc_timestamp,
                    "method": method,
                    "path": log_path,
                    "idempotency_key_sha256": idempotency_key_sha256,
                    "error_type": type(exc).__name__,
                    "proxy_status": 502,
                },
                context="upstream_error",
            )
            _send_simple_error_response(
                sock, 502, "Bad Gateway", "Upstream connection or protocol failure"
            )
            return
        finally:
            if upstream_conn is not None:
                try:
                    upstream_conn.close()
                except OSError:
                    pass

        fault_triggered = config.fault_mode == "drop_after_response"
        proof_record: dict[str, Any] = {
            "request_id": request_id,
            "utc_timestamp": utc_timestamp,
            "method": method,
            "path": log_path,
            "idempotency_key_sha256": idempotency_key_sha256,
            "request_body_sha256": request_body_sha256,
            "request_headers_redacted": request_headers_redacted,
            "upstream_host": config.upstream_host,
            "upstream_status": upstream_status,
            "upstream_reason": scrub_text(upstream_reason),
            "upstream_headers_redacted": redact_headers(upstream_headers_raw),
            "upstream_body_sha256": hashlib.sha256(upstream_body).hexdigest(),
            "upstream_body_bytes": len(upstream_body),
            "upstream_body_summary_redacted": redact_body_summary(upstream_body),
            "upstream_received_at_utc": upstream_received_at_utc,
            "fault_mode": config.fault_mode,
            "post_response_fault_style": (
                config.post_response_fault_style if fault_triggered else None
            ),
            "fault_triggered_after_proof": fault_triggered,
        }

        try:
            proof_path: Path = write_proof_atomically(config.proof_dir, proof_record)
        except Exception as exc:
            print(
                f"fault_proxy: error: proof persistence failed for request_id={request_id}: "
                f"{type(exc).__name__}: {scrub_text(str(exc))}",
                file=sys.stderr,
            )
            _safe_append_redacted_log(
                config.log_file,
                {
                    "event": "proof_persistence_failed",
                    "request_id": request_id,
                    "utc_timestamp": utc_timestamp,
                    "method": method,
                    "path": log_path,
                    "idempotency_key_sha256": idempotency_key_sha256,
                    "upstream_status": upstream_status,
                    "error_type": type(exc).__name__,
                    "fault_mode": config.fault_mode,
                    "fault_triggered_after_proof": False,
                    "proxy_status": 500,
                },
                context="proof_persistence_failed",
            )
            _send_proof_persistence_failed_response(sock)
            return

        _safe_append_redacted_log(
            config.log_file,
            {
                "event": "upstream_response_captured",
                "request_id": request_id,
                "utc_timestamp": utc_timestamp,
                "method": method,
                "path": log_path,
                "idempotency_key_sha256": idempotency_key_sha256,
                "upstream_status": upstream_status,
                "upstream_body_bytes": len(upstream_body),
                "upstream_received_at_utc": upstream_received_at_utc,
                "fault_mode": config.fault_mode,
                "fault_triggered_after_proof": fault_triggered,
                "proof_file": str(proof_path),
            },
            context="upstream_response_captured",
        )

        if fault_triggered:
            if config.post_response_fault_style == "partial_headers_then_drop":
                partial_head = (
                    f"HTTP/1.1 {upstream_status} {upstream_reason}\r\n"
                    "X-RelayX-Fault-Injected: partial_headers_then_drop\r\n"
                ).encode("iso-8859-1", errors="replace")
                try:
                    sock.sendall(partial_head)
                except OSError:
                    pass
            _close_socket_abruptly(sock)
            return

        response_bytes = _build_client_response_bytes(
            method=method,
            status=upstream_status,
            reason=upstream_reason,
            upstream_headers=upstream_headers_raw,
            body_bytes=upstream_body,
        )
        try:
            sock.sendall(response_bytes)
        except OSError:
            pass


class FaultInjectionProxyServer(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, config: ProxyConfig) -> None:
        self.config = config
        self.address_family = (
            socket.AF_INET6 if config.listen_host == "::1" else socket.AF_INET
        )
        self._ready_event = threading.Event()
        self._stopped_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._lifecycle_lock = threading.Lock()
        self._closed = False
        super().__init__((config.listen_host, config.listen_port), _ProxyRequestHandler)

    @property
    def server_port(self) -> int:
        return int(self.server_address[1])

    @property
    def base_url(self) -> str:
        host = self.config.listen_host
        if host == "::1":
            return f"http://[::1]:{self.server_port}"
        return f"http://{host}:{self.server_port}"

    def serve_forever(self, poll_interval: float = 0.2) -> None:
        self._ready_event.set()
        try:
            super().serve_forever(poll_interval=poll_interval)
        finally:
            self._stopped_event.set()

    def start(self) -> None:
        with self._lifecycle_lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._closed = False
            self._ready_event.clear()
            self._stopped_event.clear()
            self._thread = threading.Thread(
                target=self.serve_forever,
                name=f"fault-proxy-{self.server_port}",
                daemon=True,
            )
            self._thread.start()

    def wait_ready(self, timeout: float = 5.0) -> bool:
        return self._ready_event.wait(timeout=timeout)

    def shutdown(self) -> None:
        with self._lifecycle_lock:
            if self._closed:
                return
            self._closed = True
            thread = self._thread
        if thread is not None:
            self._ready_event.wait(timeout=1.0)
            if thread.is_alive() and not self._stopped_event.is_set():
                super().shutdown()
            thread.join(timeout=5.0)
        super().server_close()

    def __enter__(self) -> FaultInjectionProxyServer:
        self.start()
        if not self.wait_ready(timeout=5.0):
            self.shutdown()
            raise RuntimeError("FaultInjectionProxyServer failed to become ready in time")
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.shutdown()


def create_proxy_server(config: ProxyConfig) -> FaultInjectionProxyServer:
    return FaultInjectionProxyServer(config)
