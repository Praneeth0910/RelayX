"""Offline contract and fault tests for the read-only TMS adapter."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import httpx
import pytest
from app.integrations.tms.client import TmsClient
from app.integrations.tms.errors import (
    TmsAuthenticationError,
    TmsNotFoundError,
    TmsPaginationError,
    TmsProtocolError,
    TmsRateLimitError,
    TmsRequestError,
    TmsServerError,
)
from app.integrations.tms.rate_limit import SlidingWindowRateLimiter
from app.integrations.tms.retry import RetryPolicy, parse_retry_after
from pydantic import SecretStr

API_KEY = "contract-test-tenant-api-key-not-for-production"


def _client(
    handler,
    *,
    retry_policy: RetryPolicy | None = None,
    sleeps: list[float] | None = None,
    rate_limiter: SlidingWindowRateLimiter | None = None,
    max_response_bytes: int = 2 * 1024 * 1024,
) -> TmsClient:
    sleep_log = sleeps if sleeps is not None else []
    return TmsClient(
        base_url="https://tms.contract.test",
        api_key=SecretStr(API_KEY),
        max_response_bytes=max_response_bytes,
        transport=httpx.MockTransport(handler),
        retry_policy=retry_policy or RetryPolicy(),
        rate_limiter=rate_limiter or SlidingWindowRateLimiter(100, 60),
        sleeper=sleep_log.append,
        random_uniform=lambda _low, high: high,
    )


def _ndr(identifier: str, *, awb: str | None = None) -> dict:
    return {
        "ndr_id": identifier,
        "awb": awb or f"AWB-{identifier}",
        "brand": "Test Brand",
        "reason_code": "CUSTOMER_NOT_REACHABLE",
        "attempt_no": 1,
        "attempted_at": "2026-12-24T10:00:00Z",
        "payment_mode": "COD",
        "cod_amount": "799.00",
        # These fields are deliberately outside the minimal read DTO.
        "customer": {"name": "Private Customer", "phone": "+919999999999"},
        "address": {"line1": "Private Address", "pincode": "600001"},
        "courier_remark": "Call +919999999999 at 12 Secret Street",
        "items": [{"name": "Private Item"}],
    }


def _page(
    number: int,
    records: list[dict],
    next_page: int | None,
) -> dict:
    return {
        "data": records,
        "next_page": next_page,
        "page": number,
        "per_page": 50,
        "total": len(records),
    }


def test_ndr_page_uses_bearer_header_and_drops_unapproved_pii_fields() -> None:
    observed: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        observed["authorization"] = request.headers.get("Authorization")
        observed["url"] = str(request.url)
        return httpx.Response(200, json=_page(1, [_ndr("NDR-1")], None))

    with _client(handler) as client:
        result = client.get_ndr_page(status="open", page=1, per_page=50)

    assert observed["authorization"] == f"Bearer {API_KEY}"
    assert observed["url"].endswith("/v1/ndr?status=open&page=1&per_page=50")
    assert len(result.data) == 1
    assert result.data[0].ndr_id == "NDR-1"
    assert result.data[0].awb == "AWB-NDR-1"
    assert "customer" not in result.data[0].model_dump()
    assert "address" not in result.data[0].model_dump()
    assert "courier_remark" not in result.data[0].model_dump()
    assert API_KEY not in repr(result)


def test_pagination_follows_next_page_without_omission_or_duplication() -> None:
    requested_pages: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        page = int(request.url.params["page"])
        requested_pages.append(page)
        if page == 1:
            return httpx.Response(200, json=_page(1, [_ndr("NDR-1")], 2))
        return httpx.Response(200, json=_page(2, [_ndr("NDR-2")], None))

    with _client(handler) as client:
        records = list(client.iter_ndr_records(status="open", per_page=50))

    assert requested_pages == [1, 2]
    assert [record.ndr_id for record in records] == ["NDR-1", "NDR-2"]


def test_pagination_rejects_repeated_or_backward_page_cursor() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        page = int(request.url.params["page"])
        return httpx.Response(
            200,
            json=_page(page, [_ndr(f"NDR-{page}")], 1 if page == 1 else 2),
        )

    with _client(handler) as client:
        with pytest.raises(TmsPaginationError):
            list(client.iter_ndr_records(max_pages=5))


def test_pagination_stops_at_configured_page_limit() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        page = int(request.url.params["page"])
        return httpx.Response(200, json=_page(page, [], page + 1))

    with _client(handler) as client:
        with pytest.raises(TmsPaginationError, match="page limit"):
            list(client.iter_ndr_records(max_pages=2))


def test_transient_get_500_retries_with_bounded_jitter_then_succeeds() -> None:
    attempts = 0
    sleeps: list[float] = []

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(500, json={"detail": "temporary"})
        return httpx.Response(200, json=_page(1, [_ndr("NDR-1")], None))

    policy = RetryPolicy(max_attempts=3, initial_backoff_seconds=0.2, max_backoff_seconds=1)
    with _client(handler, retry_policy=policy, sleeps=sleeps) as client:
        result = client.get_ndr_page()

    assert attempts == 2
    assert sleeps == [0.2]
    assert result.data[0].ndr_id == "NDR-1"


def test_429_retry_respects_retry_after_header_exactly() -> None:
    attempts = 0
    sleeps: list[float] = []

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(429, headers={"Retry-After": "2"})
        return httpx.Response(200, json=_page(1, [], None))

    policy = RetryPolicy(max_attempts=2, max_retry_after_seconds=5)
    with _client(handler, retry_policy=policy, sleeps=sleeps) as client:
        result = client.get_ndr_page()

    assert attempts == 2
    assert sleeps == [2.0]
    assert result.data == []


def test_429_with_retry_after_beyond_budget_fails_without_early_retry() -> None:
    attempts = 0
    sleeps: list[float] = []

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(429, headers={"Retry-After": "90"})

    policy = RetryPolicy(max_attempts=3, max_retry_after_seconds=10)
    with _client(handler, retry_policy=policy, sleeps=sleeps) as client:
        with pytest.raises(TmsRateLimitError) as exc:
            client.get_ndr_page()

    assert attempts == 1
    assert sleeps == []
    assert exc.value.retry_after_seconds == 90


def test_429_without_retry_after_uses_bounded_backoff() -> None:
    attempts = 0
    sleeps: list[float] = []

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(429)
        return httpx.Response(200, json=_page(1, [], None))

    policy = RetryPolicy(max_attempts=2, initial_backoff_seconds=0.1, max_backoff_seconds=1)
    with _client(handler, retry_policy=policy, sleeps=sleeps) as client:
        client.get_ndr_page()

    assert attempts == 2
    assert sleeps == [0.1]


def test_retry_after_parser_supports_delta_seconds_and_http_date() -> None:
    now = datetime(2026, 12, 24, 10, 0, tzinfo=UTC)
    http_date = format_datetime(now + timedelta(seconds=7), usegmt=True)

    assert parse_retry_after("3") == 3.0
    assert parse_retry_after(http_date, now=now) == 7.0
    assert parse_retry_after("-1") is None
    assert parse_retry_after("not-a-date") is None
    assert parse_retry_after(None) is None


def test_transport_timeout_retries_within_read_budget() -> None:
    attempts = 0
    sleeps: list[float] = []

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise httpx.ConnectTimeout("synthetic timeout")
        return httpx.Response(200, json=_page(1, [], None))

    policy = RetryPolicy(max_attempts=2, initial_backoff_seconds=0.15)
    with _client(handler, retry_policy=policy, sleeps=sleeps) as client:
        result = client.get_ndr_page()

    assert attempts == 2
    assert sleeps == [0.15]
    assert result.data == []


@pytest.mark.parametrize(
    ("status_code", "error_type"),
    [
        (400, TmsRequestError),
        (401, TmsAuthenticationError),
        (403, TmsAuthenticationError),
        (404, TmsNotFoundError),
        (422, TmsRequestError),
    ],
)
def test_non_retryable_http_errors_are_classified(status_code: int, error_type: type) -> None:
    attempts = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(status_code, json={"detail": "provider response"})

    with _client(handler) as client:
        with pytest.raises(error_type):
            client.get_ndr_page()

    assert attempts == 1


def test_server_error_after_retry_budget_is_classified_without_body_leak() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"detail": f"do not expose {API_KEY}"})

    policy = RetryPolicy(max_attempts=2, initial_backoff_seconds=0)
    with _client(handler, retry_policy=policy) as client:
        with pytest.raises(TmsServerError) as exc:
            client.get_ndr_page()

    assert API_KEY not in str(exc.value)
    assert "do not expose" not in str(exc.value)


class _OversizedChunkStream(httpx.SyncByteStream):
    def __iter__(self):
        yield b"x" * 8
        yield b"x" * 8

    def close(self) -> None:
        pass


def test_oversized_streamed_response_is_rejected_without_parsing() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, stream=_OversizedChunkStream())

    with _client(handler, max_response_bytes=12) as client:
        with pytest.raises(TmsProtocolError, match="size limit"):
            client.get_ndr_page()


def test_response_size_limit_must_be_positive() -> None:
    with pytest.raises(ValueError, match="max_response_bytes must be positive"):
        TmsClient(
            base_url="https://tms.contract.test",
            api_key=SecretStr(API_KEY),
            max_response_bytes=0,
        )


def test_invalid_json_and_schema_errors_are_sanitized() -> None:
    responses = [
        httpx.Response(200, content=b"not-json"),
        httpx.Response(200, json={"data": [{"customer": {"phone": "+919999999999"}}]}),
    ]

    def handler(_request: httpx.Request) -> httpx.Response:
        return responses.pop(0)

    with _client(handler) as client:
        with pytest.raises(TmsProtocolError, match="invalid JSON"):
            client.get_ndr_page()
        with pytest.raises(TmsProtocolError) as exc:
            client.get_ndr_page()

    assert "+919999999999" not in str(exc.value)


def test_shipment_path_encodes_awb_and_omits_address_timeline_pii() -> None:
    observed_path: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        observed_path.append(request.url.raw_path.decode("ascii").split("?", maxsplit=1)[0])
        return httpx.Response(
            200,
            json={
                "awb": "AWB/123",
                "brand": "Test Brand",
                "status": "NDR",
                "next_attempt": {"date": "2026-12-26", "slot": "morning"},
                "opted_out": False,
                "payment_mode": "COD",
                "cod_amount": "500.00",
                "address": {"line1": "Do not retain"},
                "timeline": [{"event": "NDR", "detail": "Do not retain"}],
            },
        )

    with _client(handler) as client:
        result = client.get_shipment("AWB/123")

    assert observed_path == ["/v1/shipments/AWB%2F123"]
    assert result.awb == "AWB/123"
    assert result.next_attempt is not None
    assert result.next_attempt.slot == "morning"
    assert "address" not in result.model_dump()
    assert "timeline" not in result.model_dump()


def test_shipment_response_awb_must_match_requested_awb() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "awb": "AWB-OTHER-999",
                "brand": "Test Brand",
                "status": "NDR",
            },
        )

    with _client(handler) as client:
        with pytest.raises(TmsProtocolError, match="did not match the requested AWB"):
            client.get_shipment("AWB-REQUESTED-123")


def test_pincode_contract_is_typed() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/pincodes/600001"
        return httpx.Response(
            200,
            json={"pincode": "600001", "valid": True, "serviceable": False},
        )

    with _client(handler) as client:
        result = client.get_pincode("600001")

    assert result.valid is True
    assert result.serviceable is False


@pytest.mark.parametrize(
    "base_url",
    [
        "http://tms.example",
        "https://user:password@tms.example",
        "https://tms.example/v1",
        "https://tms.example?tenant=other",
        "https://tms.example/#fragment",
    ],
)
def test_client_rejects_non_origin_or_non_https_base_urls(base_url: str) -> None:
    with pytest.raises(ValueError, match="HTTPS origin"):
        TmsClient(base_url=base_url, api_key=API_KEY)


def test_client_rejects_empty_api_key() -> None:
    with pytest.raises(ValueError, match="must not be empty"):
        TmsClient(base_url="https://tms.example", api_key=" ")


def test_redirect_is_not_followed_or_forwarded_to_another_host() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            302,
            headers={"Location": "https://redirect.contract.test/collect"},
        )

    with _client(handler) as client:
        with pytest.raises(TmsRequestError) as exc:
            client.get_ndr_page()

    assert exc.value.status_code == 302
    assert len(requests) == 1
    assert requests[0].url.host == "tms.contract.test"
    assert requests[0].headers["Authorization"] == f"Bearer {API_KEY}"


def test_sliding_window_limiter_is_per_key_and_waits_for_oldest_slot() -> None:
    now = [0.0]
    sleeps: list[float] = []

    def clock() -> float:
        return now[0]

    def sleeper(seconds: float) -> None:
        sleeps.append(seconds)
        now[0] += seconds

    limiter = SlidingWindowRateLimiter(2, 10, clock=clock, sleeper=sleeper)
    limiter.acquire("tenant-a-key")
    limiter.acquire("tenant-a-key")
    limiter.acquire("tenant-b-key")
    assert sleeps == []
    limiter.acquire("tenant-a-key")
    assert sleeps == [10.0]


def test_sliding_window_limiter_releases_slots_at_window_boundary() -> None:
    now = [0.0]
    limiter = SlidingWindowRateLimiter(
        1,
        5,
        clock=lambda: now[0],
        sleeper=lambda seconds: now.__setitem__(0, now[0] + seconds),
    )
    limiter.acquire("tenant-key")
    limiter.acquire("tenant-key")
    assert now[0] == 5.0


def test_httpx_request_logs_do_not_emit_awb_or_tms_credential(caplog) -> None:
    caplog.set_level(logging.INFO, logger="httpx")

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "awb": "AWB-PRIVATE-123",
                "status": "NDR",
                "brand": "Test Brand",
            },
        )

    with _client(handler) as client:
        client.get_shipment("AWB-PRIVATE-123")

    assert "AWB-PRIVATE-123" not in caplog.text
    assert API_KEY not in caplog.text
    assert "HTTP Request:" not in caplog.text


def test_read_and_write_clients_share_the_default_per_key_rate_limiter() -> None:
    from app.integrations.tms.rate_limit import DEFAULT_TMS_RATE_LIMITER
    from app.integrations.tms.write_client import TmsWriteClient

    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={}))
    with TmsClient(
        base_url="https://tms.example.test",
        api_key="shared-test-key",
        transport=transport,
    ) as reader:
        with TmsWriteClient(
            base_url="https://tms.example.test",
            api_key="shared-test-key",
            transport=transport,
        ) as writer:
            assert reader._rate_limiter is DEFAULT_TMS_RATE_LIMITER
            assert writer._rate_limiter is DEFAULT_TMS_RATE_LIMITER
