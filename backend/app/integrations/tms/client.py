"""Read-only Delhivery TMS HTTP client.

All provider HTTP is isolated in this module. This first increment intentionally
implements GET operations only; no TMS write can be issued through this client.
"""

from __future__ import annotations

import json
import logging
import random
import time
from collections.abc import Callable, Iterator
from typing import TypeVar
from urllib.parse import quote

import httpx
from app.integrations.tms.errors import (
    TmsAuthenticationError,
    TmsNotFoundError,
    TmsProtocolError,
    TmsRateLimitError,
    TmsRequestError,
    TmsServerError,
    TmsTransportError,
)
from app.integrations.tms.pagination import iter_ndr_records
from app.integrations.tms.rate_limit import DEFAULT_TMS_RATE_LIMITER, SlidingWindowRateLimiter
from app.integrations.tms.retry import RetryPolicy, full_jitter_delay, parse_retry_after
from app.integrations.tms.schemas import (
    TmsNdrPage,
    TmsNdrRecord,
    TmsPincodeResult,
    TmsShipmentSnapshot,
)
from pydantic import BaseModel, SecretStr, ValidationError


class _HttpxRequestTargetFilter(logging.Filter):
    """Prevent HTTPX INFO logs from emitting shipment identifiers in request paths."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:
            return True
        return not message.startswith("HTTP Request:")


def _suppress_httpx_request_target_logs() -> None:
    logger = logging.getLogger("httpx")
    if not any(isinstance(item, _HttpxRequestTargetFilter) for item in logger.filters):
        logger.addFilter(_HttpxRequestTargetFilter())


_ModelT = TypeVar("_ModelT", bound=BaseModel)


class TmsClient:
    """Tenant-credential-scoped TMS reader with bounded GET retries.

    Pass a tenant's API key from a trusted secret resolver at construction time.
    This class never resolves or persists `Tenant.tms_secret_ref` and deliberately
    exposes no POST/PUT/PATCH/DELETE method.
    """

    def __init__(
        self,
        *,
        base_url: str,
        api_key: SecretStr | str,
        timeout_seconds: float = 5.0,
        max_response_bytes: int = 2 * 1024 * 1024,
        retry_policy: RetryPolicy | None = None,
        rate_limiter: SlidingWindowRateLimiter | None = None,
        transport: httpx.BaseTransport | None = None,
        sleeper: Callable[[float], None] = time.sleep,
        random_uniform: Callable[[float, float], float] = random.uniform,
    ) -> None:
        parsed_url = httpx.URL(base_url)
        if (
            parsed_url.scheme != "https"
            or parsed_url.host is None
            or parsed_url.username
            or parsed_url.password
            or parsed_url.query
            or parsed_url.fragment
            or parsed_url.path not in {"", "/"}
        ):
            raise ValueError("TMS base_url must be an HTTPS origin without credentials or path")
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if max_response_bytes < 1:
            raise ValueError("max_response_bytes must be positive")

        raw_key = api_key.get_secret_value() if isinstance(api_key, SecretStr) else api_key
        if not raw_key or not raw_key.strip():
            raise ValueError("TMS API key must not be empty")

        self._api_key = SecretStr(raw_key)
        _suppress_httpx_request_target_logs()
        self._max_response_bytes = max_response_bytes
        self._retry_policy = retry_policy or RetryPolicy()
        self._rate_limiter = rate_limiter or DEFAULT_TMS_RATE_LIMITER
        self._sleep = sleeper
        self._random_uniform = random_uniform
        self._http = httpx.Client(
            base_url=str(parsed_url).rstrip("/"),
            headers={
                "Authorization": f"Bearer {raw_key}",
                "Accept": "application/json",
            },
            timeout=httpx.Timeout(timeout_seconds),
            follow_redirects=False,
            transport=transport,
        )

    def close(self) -> None:
        """Close the underlying HTTP connection pool."""

        self._http.close()

    def __enter__(self) -> TmsClient:
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.close()

    def get_ndr_page(
        self,
        *,
        status: str = "open",
        page: int = 1,
        per_page: int = 50,
    ) -> TmsNdrPage:
        """Fetch one page from the observed open/closed NDR feed."""

        if status not in {"open", "closed"}:
            raise ValueError("status must be 'open' or 'closed'")
        if page < 1:
            raise ValueError("page must be at least 1")
        if per_page < 1 or per_page > 500:
            raise ValueError("per_page must be between 1 and 500")
        payload = self._get_json(
            "/v1/ndr",
            params={"status": status, "page": page, "per_page": per_page},
        )
        return self._validate(TmsNdrPage, payload)

    def iter_ndr_records(
        self,
        *,
        status: str = "open",
        per_page: int = 50,
        max_pages: int = 1000,
    ) -> Iterator[TmsNdrRecord]:
        """Stream NDR records by following the provider's next_page cursor."""

        return iter_ndr_records(
            self.get_ndr_page,
            status=status,
            per_page=per_page,
            max_pages=max_pages,
        )

    def get_shipment(self, awb: str) -> TmsShipmentSnapshot:
        """Fetch a PII-minimized shipment projection by AWB."""

        if not awb or not awb.strip():
            raise ValueError("awb must not be empty")
        requested_awb = awb.strip()
        path = f"/v1/shipments/{quote(requested_awb, safe='')}"
        snapshot = self._validate(TmsShipmentSnapshot, self._get_json(path))
        if snapshot.awb != requested_awb:
            raise TmsProtocolError("TMS shipment response did not match the requested AWB")
        return snapshot

    def get_pincode(self, pincode: str) -> TmsPincodeResult:
        """Fetch pincode validity and serviceability."""

        if not pincode or not pincode.isdigit() or len(pincode) != 6:
            raise ValueError("pincode must contain exactly six digits")
        path = f"/v1/pincodes/{quote(pincode, safe='')}"
        return self._validate(TmsPincodeResult, self._get_json(path))

    def _get_json(
        self,
        path: str,
        *,
        params: dict[str, str | int] | None = None,
    ) -> object:
        policy = self._retry_policy
        for attempt_index in range(policy.max_attempts):
            self._rate_limiter.acquire(self._api_key.get_secret_value())
            try:
                with self._http.stream("GET", path, params=params) as response:
                    status_code = response.status_code
                    if status_code == 429:
                        retry_after = parse_retry_after(response.headers.get("Retry-After"))
                        if attempt_index + 1 < policy.max_attempts:
                            if retry_after is not None:
                                if retry_after > policy.max_retry_after_seconds:
                                    raise TmsRateLimitError(retry_after)
                                self._sleep(retry_after)
                            else:
                                self._sleep(
                                    full_jitter_delay(
                                        attempt_index,
                                        policy,
                                        random_uniform=self._random_uniform,
                                    )
                                )
                            continue
                        raise TmsRateLimitError(retry_after)

                    if 500 <= status_code <= 599:
                        if attempt_index + 1 < policy.max_attempts:
                            self._sleep(
                                full_jitter_delay(
                                    attempt_index,
                                    policy,
                                    random_uniform=self._random_uniform,
                                )
                            )
                            continue
                        raise TmsServerError(status_code)

                    if status_code in {401, 403}:
                        raise TmsAuthenticationError(status_code)
                    if status_code == 404:
                        raise TmsNotFoundError()
                    if not 200 <= status_code < 300:
                        raise TmsRequestError(status_code)

                    content_length = response.headers.get("Content-Length")
                    if content_length is not None:
                        try:
                            declared_length = int(content_length)
                        except ValueError:
                            declared_length = None
                        if (
                            declared_length is not None
                            and declared_length > self._max_response_bytes
                        ):
                            raise TmsProtocolError(
                                "TMS response exceeded the configured size limit"
                            )

                    body = bytearray()
                    for chunk in response.iter_bytes():
                        if len(body) + len(chunk) > self._max_response_bytes:
                            raise TmsProtocolError(
                                "TMS response exceeded the configured size limit"
                            )
                        body.extend(chunk)
            except httpx.RequestError as exc:
                if attempt_index + 1 >= policy.max_attempts:
                    raise TmsTransportError(type(exc).__name__) from None
                self._sleep(
                    full_jitter_delay(
                        attempt_index,
                        policy,
                        random_uniform=self._random_uniform,
                    )
                )
                continue

            try:
                return json.loads(body)
            except ValueError:
                raise TmsProtocolError("TMS returned invalid JSON") from None

        # The loop returns or raises on every path; retain an explicit guard.
        raise TmsTransportError("RetryBudgetExhausted")

    @staticmethod
    def _validate(model_type: type[_ModelT], payload: object) -> _ModelT:
        try:
            return model_type.model_validate(payload)
        except ValidationError:
            # Pydantic errors may echo raw input values, including PII. Do not chain.
            raise TmsProtocolError("TMS response did not match the expected schema") from None
