"""Typed adapter from durable Action records to the guarded TMS writer.

Secret resolution, payload decryption, AWB decryption and payment-link storage
are injected boundaries. No secret or raw address is logged or persisted in a
redacted ActionAttemptEvent.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from contextlib import AbstractContextManager
from contextvars import ContextVar
from typing import Protocol
from uuid import UUID

from pydantic import SecretStr

from app.domain.enums import ActionStatus, ActionType
from app.integrations.tms.errors import TmsWriteOutcomeUnknown, TmsWriteRejected
from app.integrations.tms.write_client import (
    AddressCorrectionWriteRequest,
    ReattemptWriteRequest,
    RtoWriteRequest,
    TmsWriteClient,
)
from app.services.actions.dispatcher import (
    ActionDispatchLease,
    ActionExecutionResult,
    ActionPreparationError,
)
from app.services.actions.write_controls import WriteControlSnapshot


class PayloadDecryptor(Protocol):
    def __call__(
        self,
        tenant_id: UUID,
        key_ref: str,
        key_version: int | None,
        ciphertext: bytes,
    ) -> bytes: ...


_CUSTOMER_ACTION_PREFIXES = ("customer-proposal:", "customer-opt-out:")
_CUSTOMER_ACTION_VERSION = re.compile(r"^customer-(?:proposal|opt-out):v([1-9][0-9]*):")


def _validate_payload_key_metadata(lease: ActionDispatchLease) -> None:
    """Reject missing/invalid versions for customer Actions; keep legacy generic Actions readable."""
    if lease.idempotency_key_version is not None and (
        isinstance(lease.idempotency_key_version, bool)
        or not isinstance(lease.idempotency_key_version, int)
        or lease.idempotency_key_version < 1
    ):
        raise ActionPreparationError("action idempotency key version is invalid")

    if lease.payload_key_version is not None and (
        isinstance(lease.payload_key_version, bool)
        or not isinstance(lease.payload_key_version, int)
        or lease.payload_key_version < 1
    ):
        raise ActionPreparationError("action payload key version is invalid")

    is_customer_action = lease.idempotency_key.startswith(_CUSTOMER_ACTION_PREFIXES)
    if not is_customer_action:
        return

    match = _CUSTOMER_ACTION_VERSION.match(lease.idempotency_key)
    if (
        match is None
        or lease.idempotency_key_version != int(match.group(1))
        or lease.payload_key_version is None
    ):
        raise ActionPreparationError("customer Action payload key version is unavailable")


class AwbResolver(Protocol):
    def __call__(
        self,
        tenant_id: UUID,
        shipment_id: UUID,
        awb_ciphertext: bytes,
        lookup_hmac: bytes,
    ) -> str: ...


class WriterFactory(Protocol):
    def __call__(self, tenant_id: UUID) -> AbstractContextManager[TmsWriteClient]: ...


class ControlsResolver(Protocol):
    def __call__(self, tenant_id: UUID, action_type: ActionType) -> WriteControlSnapshot: ...


PaymentLinkSink = Callable[[UUID, UUID, SecretStr], str]


class TmsActionExecutor:
    """Decrypt, validate, and execute one logical action exactly once."""

    def __init__(
        self,
        *,
        payload_decryptor: PayloadDecryptor,
        awb_resolver: AwbResolver,
        writer_factory: WriterFactory,
        controls_resolver: ControlsResolver,
        payment_link_sink: PaymentLinkSink | None = None,
    ) -> None:
        self._decrypt_payload = payload_decryptor
        self._resolve_awb = awb_resolver
        self._writer_factory = writer_factory
        self._resolve_controls = controls_resolver
        self._payment_link_sink = payment_link_sink
        self._trusted_execution_result: ContextVar[
            tuple[UUID, UUID, UUID, int, ActionExecutionResult] | None
        ] = ContextVar(
            "relayx_trusted_tms_execution_result",
            default=None,
        )

    def consume_trusted_tms_result(
        self,
        lease: ActionDispatchLease,
        result: ActionExecutionResult,
    ) -> bool:
        """Consume a one-shot provenance marker bound to this exact lease and result."""
        marker = self._trusted_execution_result.get()
        self._trusted_execution_result.set(None)
        return (
            marker is not None
            and marker[0] == lease.tenant_id
            and marker[1] == lease.action_id
            and marker[2] == lease.attempt_id
            and marker[3] == lease.fencing_token
            and marker[4] is result
        )

    def _mark_trusted_tms_result(
        self,
        lease: ActionDispatchLease,
        result: ActionExecutionResult,
        *,
        trusted_writer_used: bool,
    ) -> ActionExecutionResult:
        self._trusted_execution_result.set(
            (
                lease.tenant_id,
                lease.action_id,
                lease.attempt_id,
                lease.fencing_token,
                result,
            )
            if trusted_writer_used
            else None
        )
        return result

    def __call__(self, lease: ActionDispatchLease) -> ActionExecutionResult:
        self._trusted_execution_result.set(None)
        _validate_payload_key_metadata(lease)
        try:
            raw_payload = self._decrypt_payload(
                lease.tenant_id,
                lease.payload_key_ref,
                lease.payload_key_version,
                lease.payload_ciphertext,
            )
        except Exception:
            raise ActionPreparationError("action payload could not be decrypted") from None

        if not isinstance(raw_payload, bytes):
            raise ActionPreparationError("payload decryptor must return bytes")
        expected_hash = hashlib.sha256(raw_payload).hexdigest().encode("ascii")
        if expected_hash != lease.payload_hash:
            raise ActionPreparationError("decrypted payload hash does not match immutable action")

        try:
            payload = json.loads(raw_payload)
        except (UnicodeDecodeError, ValueError):
            raise ActionPreparationError("decrypted action payload is not valid JSON") from None
        if not isinstance(payload, dict):
            raise ActionPreparationError("decrypted action payload must be a JSON object")

        try:
            awb = self._resolve_awb(
                lease.tenant_id,
                lease.shipment_id,
                lease.awb_ciphertext,
                lease.awb_lookup_hmac,
            )
        except Exception:
            raise ActionPreparationError("shipment identifier could not be resolved") from None
        if not isinstance(awb, str) or not awb.strip():
            raise ActionPreparationError("shipment identifier is unavailable")

        try:
            controls = self._resolve_controls(lease.tenant_id, lease.action_type)
            writer_context = self._writer_factory(lease.tenant_id)
        except Exception:
            raise ActionPreparationError("tenant TMS writer or controls are unavailable") from None
        evidence: dict[str, object] = {
            "provider_acknowledged": True,
            "provider_status": None,
        }
        trusted_writer_used = False
        result_override: ActionExecutionResult | None = None
        try:
            with writer_context as writer:
                # A test double may implement the writer protocol but is not TMS
                # transport evidence. Only the concrete guarded client is trusted.
                trusted_writer_used = (
                    type(writer) is TmsWriteClient and writer.uses_default_transport
                )
                if lease.action_type is ActionType.REATTEMPT:
                    try:
                        request = ReattemptWriteRequest.model_validate(payload)
                    except Exception:
                        raise ActionPreparationError("reattempt payload is invalid") from None
                    ack = writer.schedule_reattempt(
                        awb=awb,
                        request=request,
                        idempotency_key=lease.idempotency_key,
                        controls=controls,
                    )
                    evidence.update(
                        {
                            "provider_status": ack.status,
                            "next_attempt_date": (
                                ack.next_attempt.date.isoformat()
                                if ack.next_attempt and ack.next_attempt.date
                                else None
                            ),
                            "next_attempt_slot": (
                                ack.next_attempt.slot if ack.next_attempt else None
                            ),
                        }
                    )
                elif lease.action_type is ActionType.ADDRESS_CORRECTION:
                    try:
                        request = AddressCorrectionWriteRequest.model_validate(payload)
                    except Exception:
                        raise ActionPreparationError(
                            "address-correction payload is invalid"
                        ) from None
                    ack = writer.correct_address(
                        awb=awb,
                        request=request,
                        idempotency_key=lease.idempotency_key,
                        controls=controls,
                    )
                    evidence["address_update_acknowledged"] = ack.address_update_acknowledged
                elif lease.action_type is ActionType.PREPAID:
                    if payload:
                        raise ActionPreparationError(
                            "prepaid action payload must be an empty object"
                        )
                    if self._payment_link_sink is None:
                        raise ActionPreparationError(
                            "prepaid dispatch requires a protected payment-link sink"
                        )
                    ack = writer.convert_to_prepaid(
                        awb=awb,
                        idempotency_key=lease.idempotency_key,
                        controls=controls,
                    )
                    evidence["payment_mode"] = ack.payment_mode
                    if ack.payment_link is None:
                        raise ActionPreparationError(
                            "prepaid acknowledgement did not contain a payment link"
                        )
                    try:
                        payment_ref = self._payment_link_sink(
                            lease.tenant_id,
                            lease.action_id,
                            ack.payment_link,
                        )
                    except Exception:
                        result_override = ActionExecutionResult(
                            status=ActionStatus.HUMAN_REVIEW,
                            provider_acknowledged=True,
                            response_hash=ack.response_sha256.encode("ascii"),
                            evidence_redacted={
                                "payment_mode": ack.payment_mode,
                                "response_sha256": ack.response_sha256,
                                "reason_code": "PAYMENT_LINK_PERSISTENCE_FAILED",
                            },
                        )
                    if result_override is None:
                        if not payment_ref or len(payment_ref) > 240:
                            result_override = ActionExecutionResult(
                                status=ActionStatus.HUMAN_REVIEW,
                                provider_acknowledged=True,
                                response_hash=ack.response_sha256.encode("ascii"),
                                evidence_redacted={
                                    "payment_mode": ack.payment_mode,
                                    "response_sha256": ack.response_sha256,
                                    "reason_code": "PAYMENT_LINK_REFERENCE_INVALID",
                                },
                            )
                        else:
                            evidence["payment_link_ref"] = payment_ref
                elif lease.action_type is ActionType.RTO:
                    try:
                        request = RtoWriteRequest.model_validate(payload)
                    except Exception:
                        raise ActionPreparationError("RTO payload is invalid") from None
                    ack = writer.confirm_rto(
                        awb=awb,
                        request=request,
                        idempotency_key=lease.idempotency_key,
                        controls=controls,
                    )
                    evidence["provider_status"] = ack.status
                elif lease.action_type is ActionType.OPT_OUT:
                    if payload:
                        raise ActionPreparationError(
                            "opt-out action payload must be an empty object"
                        )
                    ack = writer.record_opt_out(
                        awb=awb,
                        idempotency_key=lease.idempotency_key,
                        controls=controls,
                    )
                    evidence["provider_status"] = ack.status
                    evidence["opted_out"] = ack.opted_out
                else:
                    raise ActionPreparationError("unsupported action type")
        except TmsWriteRejected as exc:
            if not trusted_writer_used:
                raise
            result_override = ActionExecutionResult(
                status=ActionStatus.REJECTED,
                definitive_rejection=True,
                http_status=exc.status_code,
                error_class="TmsWriteRejected",
                evidence_redacted={"reason_code": "PROVIDER_DEFINITIVE_REJECTION"},
            )
        except TmsWriteOutcomeUnknown as exc:
            if not trusted_writer_used:
                raise
            result_override = ActionExecutionResult(
                status=ActionStatus.UNKNOWN_OUTCOME,
                error_class=exc.failure_class,
                evidence_redacted={"reason_code": "PROVIDER_OUTCOME_UNKNOWN"},
            )

        result = result_override or ActionExecutionResult(
            status=ActionStatus.ACCEPTED,
            provider_acknowledged=True,
            response_hash=ack.response_sha256.encode("ascii"),
            evidence_redacted={**evidence, "response_sha256": ack.response_sha256},
        )
        return self._mark_trusted_tms_result(
            lease,
            result,
            trusted_writer_used=trusted_writer_used,
        )
