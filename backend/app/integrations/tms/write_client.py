"""Separate, one-shot Delhivery TMS write adapter.

Every public operation requires a fail-closed write-control snapshot and an
immutable idempotency key. This adapter never retries writes. Ambiguous outcomes
are surfaced for reconciliation by the action service.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Literal
from urllib.parse import quote

import httpx
from app.domain.enums import ActionType
from app.integrations.tms.errors import TmsWriteOutcomeUnknown, TmsWriteRejected
from app.integrations.tms.rate_limit import (
    DEFAULT_TMS_RATE_LIMITER,
    SlidingWindowRateLimiter,
)
from app.integrations.tms.schemas import TmsNextAttempt
from app.services.actions.write_controls import (
    WriteControlSnapshot,
    evaluate_write_controls,
    require_live_write,
)
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError


class _HttpxRequestTargetFilter(logging.Filter):
    """Prevent HTTPX INFO logs from exposing AWBs in request paths."""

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


class _WriteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ReattemptWriteRequest(_WriteRequest):
    date: date
    slot: Literal["morning", "afternoon", "evening"]
    note: str | None = Field(default=None, max_length=500)


class AddressCorrectionWriteRequest(_WriteRequest):
    line1: str = Field(min_length=1, max_length=240)
    landmark: str = Field(min_length=1, max_length=240)
    city: str = Field(min_length=1, max_length=120)
    pincode: str = Field(pattern=r"^\d{6}$")


class RtoWriteRequest(_WriteRequest):
    reason: str = Field(min_length=1, max_length=500)


@dataclass(frozen=True, slots=True)
class TmsWriteAcknowledgement:
    """PII-minimal, action-specific provider acknowledgement.

    payment_link is secret-wrapped and must never be logged. Address response
    fields are deliberately discarded; only the presence of an address object
    is retained as an acknowledgement signal.
    """

    action_type: ActionType
    status: str | None
    next_attempt: TmsNextAttempt | None
    payment_mode: str | None
    payment_link: SecretStr | None
    opted_out: bool | None
    address_update_acknowledged: bool
    response_sha256: str


class TmsWriteClient:
    """Tenant-credential-scoped writer with no automatic retry behavior.

    The caller supplies tenant/action controls derived from trusted server-side
    state. Runtime-level TMS write enablement and dry-run settings are enforced
    as an outer gate and cannot be overridden by the per-call snapshot.

    This client is separate from the read-only TmsClient. It performs exactly
    one HTTP attempt per invocation; transport errors, 3xx, 408/409/425/429,
    5xx, oversized bodies, and malformed success responses become
    TmsWriteOutcomeUnknown and require action reconciliation.
    """

    _DEFINITIVE_REJECTION_STATUSES = frozenset({400, 401, 403, 404, 405, 410, 413, 415, 422})

    def __init__(
        self,
        *,
        base_url: str,
        api_key: SecretStr | str,
        tms_writes_enabled: bool = False,
        tms_dry_run: bool = True,
        timeout_seconds: float = 5.0,
        max_response_bytes: int = 2 * 1024 * 1024,
        rate_limiter: SlidingWindowRateLimiter | None = None,
        transport: httpx.BaseTransport | None = None,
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
        self._writes_enabled = tms_writes_enabled
        self._dry_run = tms_dry_run
        self._max_response_bytes = max_response_bytes
        self._uses_injected_transport = transport is not None
        self._rate_limiter = rate_limiter or DEFAULT_TMS_RATE_LIMITER
        _suppress_httpx_request_target_logs()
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

    @property
    def uses_default_transport(self) -> bool:
        """True only when HTTPX created its normal network transport."""
        return not self._uses_injected_transport

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> TmsWriteClient:
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.close()

    def schedule_reattempt(
        self,
        *,
        awb: str,
        request: ReattemptWriteRequest,
        idempotency_key: str,
        controls: WriteControlSnapshot,
    ) -> TmsWriteAcknowledgement:
        action = ActionType.REATTEMPT
        self._authorize(action, controls)
        payload = request.model_dump(mode="json", exclude_none=True)
        path = self._shipment_path(awb, "reattempt")
        body = self._post_json(path, payload, idempotency_key=idempotency_key)
        return self._validate_ack(
            action,
            body,
            expected={"date": request.date.isoformat(), "slot": request.slot},
        )

    def correct_address(
        self,
        *,
        awb: str,
        request: AddressCorrectionWriteRequest,
        idempotency_key: str,
        controls: WriteControlSnapshot,
    ) -> TmsWriteAcknowledgement:
        action = ActionType.ADDRESS_CORRECTION
        self._authorize(action, controls)
        path = self._shipment_path(awb, "address")
        payload = request.model_dump(mode="json", exclude_none=True)
        body = self._post_json(path, payload, idempotency_key=idempotency_key)
        return self._validate_ack(action, body, expected=payload)

    def convert_to_prepaid(
        self,
        *,
        awb: str,
        idempotency_key: str,
        controls: WriteControlSnapshot,
    ) -> TmsWriteAcknowledgement:
        action = ActionType.PREPAID
        self._authorize(action, controls)
        path = self._shipment_path(awb, "payment-mode")
        body = self._post_json(path, {"mode": "prepaid"}, idempotency_key=idempotency_key)
        return self._validate_ack(action, body)

    def confirm_rto(
        self,
        *,
        awb: str,
        request: RtoWriteRequest,
        idempotency_key: str,
        controls: WriteControlSnapshot,
    ) -> TmsWriteAcknowledgement:
        action = ActionType.RTO
        self._authorize(action, controls)
        path = self._shipment_path(awb, "rto")
        payload = request.model_dump(mode="json", exclude_none=True)
        body = self._post_json(path, payload, idempotency_key=idempotency_key)
        return self._validate_ack(action, body)

    def record_opt_out(
        self,
        *,
        awb: str,
        idempotency_key: str,
        controls: WriteControlSnapshot,
    ) -> TmsWriteAcknowledgement:
        action = ActionType.OPT_OUT
        self._authorize(action, controls)
        path = self._shipment_path(awb, "opt-out")
        body = self._post_json(path, {}, idempotency_key=idempotency_key)
        return self._validate_ack(action, body)

    def _authorize(self, action_type: ActionType, controls: WriteControlSnapshot) -> None:
        effective_controls = WriteControlSnapshot(
            global_enabled=self._writes_enabled and controls.global_enabled,
            dry_run=self._dry_run or controls.dry_run,
            tenant_enabled=controls.tenant_enabled,
            allowed_action_types=controls.allowed_action_types,
        )
        decision = evaluate_write_controls(action_type, effective_controls)
        require_live_write(decision)

    @staticmethod
    def _shipment_path(awb: str, operation: str) -> str:
        if not awb or not awb.strip():
            raise ValueError("awb must not be empty")
        return f"/v1/shipments/{quote(awb.strip(), safe='')}/{operation}"

    @staticmethod
    def _validate_idempotency_key(value: str) -> str:
        if (
            not value
            or value != value.strip()
            or len(value) > 200
            or "\r" in value
            or "\n" in value
        ):
            raise ValueError("idempotency_key must be a non-empty, single-line value")
        return value

    def _post_json(
        self,
        path: str,
        payload: Mapping[str, object],
        *,
        idempotency_key: str,
    ) -> Mapping[str, object]:
        key = self._validate_idempotency_key(idempotency_key)
        self._rate_limiter.acquire(self._api_key.get_secret_value())

        try:
            with self._http.stream(
                "POST",
                path,
                json=dict(payload),
                headers={"Idempotency-Key": key},
            ) as response:
                status_code = response.status_code
                content_length = response.headers.get("Content-Length")
                if content_length is not None:
                    try:
                        declared_length = int(content_length)
                    except ValueError:
                        declared_length = None
                    if declared_length is not None and declared_length > self._max_response_bytes:
                        raise TmsWriteOutcomeUnknown("ResponseTooLarge")

                raw_body = bytearray()
                for chunk in response.iter_bytes():
                    if len(raw_body) + len(chunk) > self._max_response_bytes:
                        raise TmsWriteOutcomeUnknown("ResponseTooLarge")
                    raw_body.extend(chunk)
        except TmsWriteOutcomeUnknown:
            raise
        except httpx.RequestError as exc:
            raise TmsWriteOutcomeUnknown(type(exc).__name__) from None

        if status_code in self._DEFINITIVE_REJECTION_STATUSES:
            raise TmsWriteRejected(status_code)
        if status_code < 200 or status_code >= 300:
            raise TmsWriteOutcomeUnknown(f"HTTP{status_code}")

        try:
            decoded = json.loads(raw_body)
        except (UnicodeDecodeError, ValueError):
            raise TmsWriteOutcomeUnknown("MalformedJSON") from None
        if not isinstance(decoded, dict):
            raise TmsWriteOutcomeUnknown("UnexpectedResponseShape")
        return decoded

    @staticmethod
    def _validate_ack(
        action_type: ActionType,
        body: Mapping[str, object],
        *,
        expected: Mapping[str, str] | None = None,
    ) -> TmsWriteAcknowledgement:
        """Validate only observed non-PII acknowledgement fields."""
        try:
            status_value = body.get("status")
            status = status_value if isinstance(status_value, str) else None
            next_attempt: TmsNextAttempt | None = None
            payment_mode_value = body.get("payment_mode")
            payment_mode = payment_mode_value if isinstance(payment_mode_value, str) else None
            payment_link: SecretStr | None = None
            opted_out_value = body.get("opted_out")
            opted_out = opted_out_value if isinstance(opted_out_value, bool) else None
            address_acknowledged = False

            if action_type == ActionType.REATTEMPT:
                if status != "REATTEMPT_SCHEDULED":
                    raise ValueError("unexpected reattempt status")
                next_attempt = TmsNextAttempt.model_validate(body.get("next_attempt"))
                if (
                    next_attempt.date is None
                    or next_attempt.slot is None
                    or expected is None
                    or next_attempt.date.isoformat() != expected["date"]
                    or next_attempt.slot != expected["slot"]
                ):
                    raise ValueError("reattempt acknowledgement does not match request")

            elif action_type == ActionType.ADDRESS_CORRECTION:
                address_value = body.get("address")
                required_fields = ("line1", "landmark", "city", "pincode")
                if (
                    not isinstance(address_value, dict)
                    or expected is None
                    or any(
                        address_value.get(field) != expected.get(field) for field in required_fields
                    )
                ):
                    raise ValueError("address acknowledgement does not match request")
                address_acknowledged = True

            elif action_type == ActionType.PREPAID:
                if payment_mode != "PREPAID_PENDING":
                    raise ValueError("prepaid acknowledgement missing")
                link_value = body.get("payment_link")
                if not isinstance(link_value, str) or not link_value.strip():
                    raise ValueError("payment link acknowledgement missing")
                payment_link = SecretStr(link_value)

            elif action_type == ActionType.RTO:
                if status != "RTO_CONFIRMED":
                    raise ValueError("RTO acknowledgement missing")

            elif action_type == ActionType.OPT_OUT:
                if opted_out is not True:
                    raise ValueError("opt-out acknowledgement missing")

            else:
                raise ValueError("unsupported action type")

            digest = hashlib.sha256(
                json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
            ).hexdigest()
            return TmsWriteAcknowledgement(
                action_type=action_type,
                status=status,
                next_attempt=next_attempt,
                payment_mode=payment_mode,
                payment_link=payment_link,
                opted_out=opted_out,
                address_update_acknowledged=address_acknowledged,
                response_sha256=digest,
            )
        except (TypeError, ValueError, ValidationError):
            raise TmsWriteOutcomeUnknown("UnverifiedSuccessResponse") from None
