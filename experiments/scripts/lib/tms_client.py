"""Pure-stdlib HTTP/HTTPS client for Delhivery TMS sandbox and localhost fault proxy."""

from __future__ import annotations

from dataclasses import dataclass
import http.client
import json
import random
import ssl
import tempfile
import time
from typing import Any, Mapping
from urllib.parse import urlencode, urlparse, ParseResult

from .rate_limiter import RateLimitTicket, SharedRateLimiter, parse_retry_after
from .redaction import redact_error_message, utc_now_iso

SANDBOX_HOST = "d2fx6o52qv8n2b.cloudfront.net"
SANDBOX_BASE_URL = f"https://{SANDBOX_HOST}"
ALLOWED_LOOPBACK_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "localhost", "::1"})


class WriteNotAuthorizedError(RuntimeError):
    """Raised when a mutating POST is attempted without allow_writes=True."""


class TmsClientError(RuntimeError):
    """Raised when a TMS HTTP request fails at the transport or protocol layer."""

    def __init__(
        self,
        error_type: str,
        message: str,
        started_utc: str,
        completed_utc: str,
    ) -> None:
        super().__init__(f"{error_type}: {message}")
        self.error_type = error_type
        self.message = message
        self.started_utc = started_utc
        self.completed_utc = completed_utc


@dataclass(frozen=True)
class TmsResponse:
    """Structured HTTP response from TMS or local proxy."""

    status: int
    reason: str
    headers: dict[str, str]
    body_bytes: bytes
    json_body: Any
    started_utc: str
    completed_utc: str
    elapsed_ms: float
    attempts: int
    ticket: RateLimitTicket | None


def validate_base_url(base_url: str, allow_loopback: bool = True) -> ParseResult:
    """Validate that base_url targets the TMS sandbox or an allowed loopback proxy."""
    if not isinstance(base_url, str) or not base_url.strip():
        raise ValueError("base_url must be a non-empty URL string.")
    parsed = urlparse(base_url.strip())
    scheme = (parsed.scheme or "").lower()
    hostname = (parsed.hostname or "").lower()

    if not hostname or parsed.query or parsed.fragment or parsed.username or parsed.password:
        raise ValueError(f"Invalid TMS base_url {base_url!r}.")

    if hostname == SANDBOX_HOST:
        if scheme != "https":
            raise ValueError(f"Sandbox host {SANDBOX_HOST} requires https scheme.")
        return parsed

    if allow_loopback and hostname in ALLOWED_LOOPBACK_HOSTS:
        if scheme not in {"http", "https"}:
            raise ValueError(f"Loopback base_url must use http or https: {base_url!r}")
        return parsed

    raise ValueError(
        f"Blocked non-sandbox base_url {base_url!r}; only {SANDBOX_BASE_URL} "
        "or loopback proxy/mock URLs are permitted."
    )


def _get_header_ci(headers: Mapping[str, str], target_name: str) -> str | None:
    target_lower = target_name.lower()
    for key, value in headers.items():
        if key.lower() == target_lower:
            return value
    return None


def _try_parse_json(body_bytes: bytes) -> Any:
    if not body_bytes:
        return None
    try:
        return json.loads(body_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None


class TmsClient:
    """Stdlib http.client TMS client with shared rate limiting and write safety gates."""

    def __init__(
        self,
        api_key: str,
        base_url: str = SANDBOX_BASE_URL,
        rate_limiter: SharedRateLimiter | None = None,
        allow_writes: bool = False,
        connect_timeout_sec: float = 10.0,
        read_timeout_sec: float = 20.0,
        get_max_attempts: int = 3,
        get_backoff_base_sec: float = 0.5,
        allow_loopback: bool = True,
        ssl_context: ssl.SSLContext | None = None,
    ) -> None:
        if not isinstance(api_key, str) or not api_key.strip():
            raise ValueError("api_key must be a non-empty string.")
        if connect_timeout_sec <= 0 or connect_timeout_sec > 30.0:
            raise ValueError("connect_timeout_sec must be in (0, 30].")
        if read_timeout_sec <= 0 or read_timeout_sec > 60.0:
            raise ValueError("read_timeout_sec must be in (0, 60].")
        if get_max_attempts < 1 or get_max_attempts > 10:
            raise ValueError("get_max_attempts must be in 1..10.")
        if get_backoff_base_sec < 0:
            raise ValueError("get_backoff_base_sec must be >= 0.")

        self._parsed_base = validate_base_url(base_url, allow_loopback=allow_loopback)
        self.base_url = base_url.strip().rstrip("/")
        self._base_prefix = self._parsed_base.path.rstrip("/")
        self._api_key = api_key.strip()
        self.allow_writes = bool(allow_writes)
        self.connect_timeout_sec = float(connect_timeout_sec)
        self.read_timeout_sec = float(read_timeout_sec)
        self.get_max_attempts = int(get_max_attempts)
        self.get_backoff_base_sec = float(get_backoff_base_sec)
        self.ssl_context = ssl_context

        self._temp_dir: tempfile.TemporaryDirectory[str] | None = None
        if rate_limiter is None:
            self._temp_dir = tempfile.TemporaryDirectory(prefix="relayx_rl_")
            state_file = f"{self._temp_dir.name}/rate_limit_state.json"
            self.rate_limiter = SharedRateLimiter(state_path=state_file)
        else:
            self.rate_limiter = rate_limiter

    def close(self) -> None:
        if self._temp_dir is not None:
            self._temp_dir.cleanup()
            self._temp_dir = None

    def is_loopback(self) -> bool:
        return (self._parsed_base.hostname or "").lower() in ALLOWED_LOOPBACK_HOSTS

    def acquire_ticket(self) -> RateLimitTicket:
        """Reserve a shared rate-limit slot prior to dispatching a request."""
        return self.rate_limiter.acquire()

    def open_connection(self) -> http.client.HTTPConnection:
        """Create an unconnected HTTP/HTTPS connection configured with bounded timeouts."""
        host = self._parsed_base.hostname or ""
        port = self._parsed_base.port
        scheme = (self._parsed_base.scheme or "").lower()
        if scheme == "https":
            return http.client.HTTPSConnection(
                host,
                port=port or 443,
                timeout=self.connect_timeout_sec,
                context=self.ssl_context,
            )
        return http.client.HTTPConnection(
            host,
            port=port or 80,
            timeout=self.connect_timeout_sec,
        )

    def _build_target(self, path: str, query: Mapping[str, Any] | None = None) -> str:
        clean_path = path if path.startswith("/") else f"/{path}"
        full_path = f"{self._base_prefix}{clean_path}" if self._base_prefix else clean_path
        if query:
            qs = urlencode({k: v for k, v in query.items() if v is not None})
            if qs:
                return f"{full_path}?{qs}"
        return full_path

    def _build_headers(
        self,
        extra_headers: Mapping[str, str] | None = None,
        has_json_body: bool = False,
        idempotency_key: str | None = None,
    ) -> dict[str, str]:
        headers: dict[str, str] = {
            "Authorization": f"Bearer {self._api_key}",
            "Accept": "application/json",
            "Accept-Encoding": "identity",
            "Connection": "close",
            "User-Agent": "RelayX-Sandbox-Harness/1.0",
        }
        if has_json_body:
            headers["Content-Type"] = "application/json"
        if idempotency_key is not None:
            headers["Idempotency-Key"] = idempotency_key
        if extra_headers:
            for k, v in extra_headers.items():
                headers[k] = v
        return headers

    def _execute_once(
        self,
        method: str,
        target: str,
        headers: Mapping[str, str],
        body_bytes: bytes | None,
        ticket: RateLimitTicket | None,
        attempts: int,
        connection: http.client.HTTPConnection | None = None,
    ) -> TmsResponse:
        own_conn = connection is None
        conn = connection if connection is not None else self.open_connection()
        started_utc = utc_now_iso()
        start_mono = time.monotonic()
        try:
            if conn.sock is None:
                conn.connect()
            if conn.sock is not None:
                conn.sock.settimeout(self.read_timeout_sec)
            conn.timeout = self.read_timeout_sec
            conn.request(method, target, body=body_bytes, headers=dict(headers))
            resp = conn.getresponse()
            resp_body = resp.read()
            completed_utc = utc_now_iso()
            elapsed_ms = (time.monotonic() - start_mono) * 1000.0
            resp_headers = {k: v for k, v in resp.getheaders()}
            return TmsResponse(
                status=int(resp.status),
                reason=str(resp.reason),
                headers=resp_headers,
                body_bytes=resp_body,
                json_body=_try_parse_json(resp_body),
                started_utc=started_utc,
                completed_utc=completed_utc,
                elapsed_ms=elapsed_ms,
                attempts=attempts,
                ticket=ticket,
            )
        except (OSError, TimeoutError, http.client.HTTPException) as exc:
            completed_utc = utc_now_iso()
            scrubbed = redact_error_message(str(exc))
            raise TmsClientError(
                error_type=type(exc).__name__,
                message=scrubbed,
                started_utc=started_utc,
                completed_utc=completed_utc,
            ) from exc
        finally:
            if own_conn or connection is not None:
                try:
                    conn.close()
                except OSError:
                    pass

    def get(
        self,
        path: str,
        query: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> TmsResponse:
        """Send GET request with bounded automatic retries on 429/5xx/network errors."""
        target = self._build_target(path, query=query)
        req_headers = self._build_headers(extra_headers=headers, has_json_body=False)

        last_response: TmsResponse | None = None
        last_error: TmsClientError | None = None

        for attempt_idx in range(self.get_max_attempts):
            attempt_num = attempt_idx + 1
            ticket = self.acquire_ticket()
            try:
                response = self._execute_once(
                    method="GET",
                    target=target,
                    headers=req_headers,
                    body_bytes=None,
                    ticket=ticket,
                    attempts=attempt_num,
                )
            except TmsClientError as exc:
                last_error = exc
                if attempt_num < self.get_max_attempts:
                    delay = random.uniform(
                        0.0, self.get_backoff_base_sec * (2**attempt_idx)
                    )
                    if delay > 0:
                        time.sleep(delay)
                    continue
                raise

            last_response = response
            if response.status == 429:
                retry_after_raw = _get_header_ci(response.headers, "Retry-After")
                parsed_delay = (
                    parse_retry_after(retry_after_raw)
                    if retry_after_raw is not None
                    else None
                )
                if parsed_delay is not None:
                    self.rate_limiter.record_retry_after(parsed_delay)
                    if attempt_num < self.get_max_attempts:
                        continue
                    return response

                base = self.get_backoff_base_sec if self.get_backoff_base_sec > 0 else 0.25
                fallback_delay = min(5.0, base * (2**attempt_idx))
                self.rate_limiter.record_retry_after(fallback_delay)
                if attempt_num < self.get_max_attempts:
                    time.sleep(fallback_delay)
                    continue
                return response

            if 500 <= response.status < 600:
                if attempt_num < self.get_max_attempts:
                    delay = random.uniform(
                        0.0, self.get_backoff_base_sec * (2**attempt_idx)
                    )
                    if delay > 0:
                        time.sleep(delay)
                    continue
                return response

            return response

        if last_response is not None:
            return last_response
        assert last_error is not None
        raise last_error

    def post_with_ticket(
        self,
        ticket: RateLimitTicket,
        path: str,
        json_body: Mapping[str, Any] | None = None,
        idempotency_key: str | None = None,
        headers: Mapping[str, str] | None = None,
        connection: http.client.HTTPConnection | None = None,
    ) -> TmsResponse:
        """Send a single POST attempt using a pre-reserved RateLimitTicket (ZERO retries)."""
        if not self.allow_writes:
            raise WriteNotAuthorizedError(
                "POST blocked: TmsClient.allow_writes is False."
            )
        if not isinstance(ticket, RateLimitTicket):
            raise TypeError("ticket must be a RateLimitTicket from acquire_ticket().")

        target = self._build_target(path)
        body_bytes = (
            json.dumps(json_body, separators=(",", ":"), sort_keys=True).encode("utf-8")
            if json_body is not None
            else b""
        )
        req_headers = self._build_headers(
            extra_headers=headers,
            has_json_body=(json_body is not None),
            idempotency_key=idempotency_key,
        )
        response = self._execute_once(
            method="POST",
            target=target,
            headers=req_headers,
            body_bytes=body_bytes,
            ticket=ticket,
            attempts=1,
            connection=connection,
        )
        if response.status == 429:
            retry_after_raw = _get_header_ci(response.headers, "Retry-After")
            parsed_delay = (
                parse_retry_after(retry_after_raw)
                if retry_after_raw is not None
                else None
            )
            self.rate_limiter.record_retry_after(
                parsed_delay if parsed_delay is not None else 1.0
            )
        return response

    def post(
        self,
        path: str,
        json_body: Mapping[str, Any] | None = None,
        idempotency_key: str | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> TmsResponse:
        """Reserve one rate-limit ticket and send a single POST attempt (ZERO retries)."""
        if not self.allow_writes:
            raise WriteNotAuthorizedError(
                "POST blocked: TmsClient.allow_writes is False."
            )
        ticket = self.acquire_ticket()
        return self.post_with_ticket(
            ticket=ticket,
            path=path,
            json_body=json_body,
            idempotency_key=idempotency_key,
            headers=headers,
        )

    def get_shipment(self, awb: str) -> TmsResponse:
        if not awb or not str(awb).strip():
            raise ValueError("awb must be non-empty.")
        return self.get(f"/v1/shipments/{str(awb).strip()}")

    def get_ndr_by_awb(self, awb: str) -> TmsResponse:
        if not awb or not str(awb).strip():
            raise ValueError("awb must be non-empty.")
        return self.get("/v1/ndr", query={"awb": str(awb).strip()})

    def create_sandbox_ndr(self, payload: Mapping[str, Any]) -> TmsResponse:
        return self.post("/v1/sandbox/ndr", json_body=payload)

    def post_reattempt(
        self,
        awb: str,
        payload: Mapping[str, Any],
        idempotency_key: str,
    ) -> TmsResponse:
        if not awb or not str(awb).strip():
            raise ValueError("awb must be non-empty.")
        if not idempotency_key or not str(idempotency_key).strip():
            raise ValueError("idempotency_key must be non-empty.")
        return self.post(
            f"/v1/shipments/{str(awb).strip()}/reattempt",
            json_body=payload,
            idempotency_key=idempotency_key,
        )

    def post_reattempt_with_ticket(
        self,
        ticket: RateLimitTicket,
        awb: str,
        payload: Mapping[str, Any],
        idempotency_key: str,
        connection: http.client.HTTPConnection | None = None,
    ) -> TmsResponse:
        if not awb or not str(awb).strip():
            raise ValueError("awb must be non-empty.")
        if not idempotency_key or not str(idempotency_key).strip():
            raise ValueError("idempotency_key must be non-empty.")
        return self.post_with_ticket(
            ticket=ticket,
            path=f"/v1/shipments/{str(awb).strip()}/reattempt",
            json_body=payload,
            idempotency_key=idempotency_key,
            connection=connection,
        )
