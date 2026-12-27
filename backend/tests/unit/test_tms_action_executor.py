"""Offline unit tests for the durable Action-to-TMS executor boundary."""

import hashlib
from contextlib import nullcontext
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from app.domain.enums import ActionStatus, ActionType
from app.integrations.tms.errors import TmsWriteRejected
from app.integrations.tms.rate_limit import SlidingWindowRateLimiter
from app.integrations.tms.write_client import TmsWriteAcknowledgement, TmsWriteClient
from app.services.actions.dispatcher import (
    ActionDispatchLease,
    ActionExecutionResult,
    ActionPreparationError,
    _is_trusted_tms_adapter_execution,
)
from app.services.actions.executor import TmsActionExecutor
from app.services.actions.write_controls import WriteControlSnapshot
from pydantic import SecretStr


def make_lease(
    action_type: ActionType,
    raw_payload: bytes,
    *,
    idempotency_key: str = "stable-action-key-1",
    idempotency_key_version: int | None = None,
    payload_key_version: int | None = None,
) -> ActionDispatchLease:
    now = datetime.now(UTC)
    return ActionDispatchLease(
        tenant_id=uuid4(),
        outbox_id=uuid4(),
        action_id=uuid4(),
        shipment_id=uuid4(),
        action_type=action_type,
        idempotency_key=idempotency_key,
        idempotency_key_version=idempotency_key_version,
        payload_hash=hashlib.sha256(raw_payload).hexdigest().encode("ascii"),
        payload_ciphertext=b"encrypted-payload",
        payload_key_ref="kms://tenant-key",
        payload_key_version=payload_key_version,
        awb_ciphertext=b"encrypted-awb",
        awb_lookup_hmac=b"h" * 64,
        authorization_evidence_redacted={"policy_version": "test"},
        attempt_id=uuid4(),
        permit_id=uuid4(),
        attempt_no=1,
        worker_id="unit-test-worker",
        fencing_token=1,
        action_version=2,
        action_updated_at=now,
        lease_expires_at=now + timedelta(seconds=30),
    )


PAYLOAD = b'{"date":"2026-12-26","slot":"afternoon"}'


def make_executor(
    writer,
    raw_payload: bytes = PAYLOAD,
    payload_sink=None,
    payload_decryptor=None,
) -> TmsActionExecutor:
    decrypt_payload = payload_decryptor or (
        lambda tenant_id, key_ref, key_version, ciphertext: raw_payload
    )
    return TmsActionExecutor(
        payload_decryptor=decrypt_payload,
        awb_resolver=lambda tenant_id, shipment_id, ciphertext, lookup_hmac: "AWB-TEST-1",
        writer_factory=lambda tenant_id: nullcontext(writer),
        controls_resolver=lambda tenant_id, action_type: WriteControlSnapshot(
            global_enabled=True,
            dry_run=False,
            tenant_enabled=True,
            allowed_action_types=frozenset({action_type}),
        ),
        payment_link_sink=payload_sink,
    )


def test_reattempt_executor_verifies_hash_and_sends_typed_request() -> None:
    captured: dict[str, object] = {}

    def schedule_reattempt(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            status="REATTEMPT_SCHEDULED",
            next_attempt=SimpleNamespace(
                date=date(2026, 12, 26),
                slot="afternoon",
            ),
            response_sha256="a" * 64,
        )

    writer = SimpleNamespace(schedule_reattempt=schedule_reattempt)
    executor = make_executor(writer)
    result = executor(make_lease(ActionType.REATTEMPT, PAYLOAD))

    assert result.status is ActionStatus.ACCEPTED
    assert result.provider_acknowledged is True
    assert result.response_hash == b"a" * 64
    assert captured["awb"] == "AWB-TEST-1"
    assert captured["idempotency_key"] == "stable-action-key-1"
    assert captured["request"].date == date(2026, 12, 26)
    assert captured["request"].slot == "afternoon"


def test_retained_payload_version_is_used_after_active_key_rotates_to_v2() -> None:
    selected_versions: list[int | None] = []
    current_key_version = 2
    retained_keys = {1: "retained-v1", 2: "active-v2"}

    def decrypt_payload(tenant_id, key_ref, key_version, ciphertext):
        del tenant_id, key_ref, ciphertext
        selected_versions.append(key_version)
        if key_version not in retained_keys:
            raise KeyError("payload encryption key version is not retained")
        return PAYLOAD

    def schedule_reattempt(**kwargs):
        return SimpleNamespace(
            status="REATTEMPT_SCHEDULED",
            next_attempt=SimpleNamespace(date=date(2026, 12, 26), slot="afternoon"),
            response_sha256="d" * 64,
        )

    executor = make_executor(
        SimpleNamespace(schedule_reattempt=schedule_reattempt),
        payload_decryptor=decrypt_payload,
    )
    retained_v1_action = make_lease(
        ActionType.REATTEMPT,
        PAYLOAD,
        idempotency_key="customer-proposal:v1:legacy-digest",
        idempotency_key_version=1,
        payload_key_version=1,
    )
    active_v2_action = make_lease(
        ActionType.REATTEMPT,
        PAYLOAD,
        idempotency_key="customer-proposal:v2:new-digest",
        idempotency_key_version=current_key_version,
        payload_key_version=current_key_version,
    )

    assert current_key_version == 2
    assert retained_v1_action.payload_key_version == 1
    assert active_v2_action.payload_key_version == current_key_version
    assert executor(retained_v1_action).status is ActionStatus.ACCEPTED
    assert executor(active_v2_action).status is ActionStatus.ACCEPTED
    assert selected_versions == [1, current_key_version]


def test_new_customer_action_without_payload_key_version_fails_closed() -> None:
    decrypt_calls = 0

    def decrypt_payload(tenant_id, key_ref, key_version, ciphertext):
        nonlocal decrypt_calls
        del tenant_id, key_ref, key_version, ciphertext
        decrypt_calls += 1
        return PAYLOAD

    lease = make_lease(
        ActionType.REATTEMPT,
        PAYLOAD,
        idempotency_key="customer-proposal:v2:new-digest",
        idempotency_key_version=2,
        payload_key_version=None,
    )
    executor = make_executor(
        SimpleNamespace(schedule_reattempt=lambda **kwargs: None),
        payload_decryptor=decrypt_payload,
    )

    with pytest.raises(ActionPreparationError, match="payload key version"):
        executor(lease)
    assert decrypt_calls == 0


def test_payload_hash_mismatch_fails_before_writer_method() -> None:
    calls = 0

    def schedule_reattempt(**kwargs):
        nonlocal calls
        calls += 1
        return SimpleNamespace()

    writer = SimpleNamespace(schedule_reattempt=schedule_reattempt)
    executor = make_executor(writer)
    lease = make_lease(ActionType.REATTEMPT, PAYLOAD)
    bad_lease = replace(lease, payload_hash=b"x" * 64)

    with pytest.raises(ActionPreparationError, match="payload hash"):
        executor(bad_lease)
    assert calls == 0


def test_prepaid_requires_protected_payment_link_sink_before_provider_call() -> None:
    calls = 0

    def convert_to_prepaid(**kwargs):
        nonlocal calls
        calls += 1
        return TmsWriteAcknowledgement(
            action_type=ActionType.PREPAID,
            status=None,
            next_attempt=None,
            payment_mode="PREPAID_PENDING",
            payment_link=SecretStr("https://pay.example.test/private-token"),
            opted_out=None,
            address_update_acknowledged=False,
            response_sha256="b" * 64,
        )

    writer = SimpleNamespace(convert_to_prepaid=convert_to_prepaid)
    executor = make_executor(writer, raw_payload=b"{}", payload_sink=None)
    lease = make_lease(ActionType.PREPAID, b"{}")

    with pytest.raises(ActionPreparationError, match="protected payment-link sink"):
        executor(lease)
    assert calls == 0


def test_prepaid_ack_with_failed_link_storage_is_human_review_not_unknown() -> None:
    payment_link = SecretStr("https://pay.example.test/private-token")

    def convert_to_prepaid(**kwargs):
        return TmsWriteAcknowledgement(
            action_type=ActionType.PREPAID,
            status=None,
            next_attempt=None,
            payment_mode="PREPAID_PENDING",
            payment_link=payment_link,
            opted_out=None,
            address_update_acknowledged=False,
            response_sha256="c" * 64,
        )

    def failing_sink(tenant_id, action_id, secret_link):
        assert secret_link.get_secret_value() == payment_link.get_secret_value()
        raise RuntimeError("protected store unavailable")

    writer = SimpleNamespace(convert_to_prepaid=convert_to_prepaid)
    executor = make_executor(writer, raw_payload=b"{}", payload_sink=failing_sink)
    result = executor(make_lease(ActionType.PREPAID, b"{}"))

    assert result.status is ActionStatus.HUMAN_REVIEW
    assert result.provider_acknowledged is True
    assert result.response_hash == b"c" * 64
    assert result.evidence_redacted["reason_code"] == "PAYMENT_LINK_PERSISTENCE_FAILED"
    assert payment_link.get_secret_value() not in repr(result)


def test_only_concrete_tms_action_executor_can_emit_provider_provenance() -> None:
    """Arbitrary fake callables cannot promote their result to TMS evidence."""
    fake_writer_adapter = make_executor(SimpleNamespace())

    def fake_executor(_lease):
        return None

    fake_lease = make_lease(ActionType.REATTEMPT, PAYLOAD)
    fake_result = ActionExecutionResult(status=ActionStatus.ACCEPTED)
    assert (
        _is_trusted_tms_adapter_execution(fake_writer_adapter, fake_lease, fake_result)
        is False
    )
    assert (
        _is_trusted_tms_adapter_execution(fake_executor, fake_lease, fake_result) is False
    )


def test_concrete_tms_client_with_mock_transport_is_not_trusted() -> None:
    """A concrete client cannot claim TMS provenance when its transport is injected."""
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            200,
            json={
                "status": "REATTEMPT_SCHEDULED",
                "next_attempt": {"date": "2026-12-26", "slot": "afternoon"},
            },
        )

    writer = TmsWriteClient(
        base_url="https://tms.example.test",
        api_key=SecretStr("test-tenant-api-key"),
        tms_writes_enabled=True,
        tms_dry_run=False,
        rate_limiter=SlidingWindowRateLimiter(100, 60, sleeper=lambda _: None),
        transport=httpx.MockTransport(handler),
    )
    lease = make_lease(ActionType.REATTEMPT, PAYLOAD)
    try:
        executor = make_executor(writer)
        result = executor(lease)
    finally:
        writer.close()

    assert calls == 1
    assert result.status is ActionStatus.ACCEPTED
    assert _is_trusted_tms_adapter_execution(executor, lease, result) is False
    # The provenance marker is one-shot and cannot be replayed for this result.
    assert _is_trusted_tms_adapter_execution(executor, lease, result) is False


def test_provenance_capability_is_lease_result_bound_and_one_shot() -> None:
    executor = make_executor(SimpleNamespace())
    lease = make_lease(ActionType.REATTEMPT, PAYLOAD)
    result = ActionExecutionResult(
        status=ActionStatus.ACCEPTED,
        provider_acknowledged=True,
        response_hash=b"r" * 64,
    )

    executor._mark_trusted_tms_result(lease, result, trusted_writer_used=True)

    assert _is_trusted_tms_adapter_execution(executor, lease, result) is True
    assert _is_trusted_tms_adapter_execution(executor, lease, result) is False

    wrong_lease_executor = make_executor(SimpleNamespace())
    wrong_lease_executor._mark_trusted_tms_result(
        lease,
        result,
        trusted_writer_used=True,
    )
    wrong_lease = replace(lease, fencing_token=lease.fencing_token + 1)
    assert (
        _is_trusted_tms_adapter_execution(wrong_lease_executor, wrong_lease, result) is False
    )
    assert (
        _is_trusted_tms_adapter_execution(wrong_lease_executor, lease, result) is False
    )

    copied_result_executor = make_executor(SimpleNamespace())
    copied_result_executor._mark_trusted_tms_result(
        lease,
        result,
        trusted_writer_used=True,
    )
    copied_result = replace(result)
    assert copied_result == result and copied_result is not result
    assert (
        _is_trusted_tms_adapter_execution(copied_result_executor, lease, copied_result) is False
    )
    assert (
        _is_trusted_tms_adapter_execution(copied_result_executor, lease, result) is False
    )


def test_fake_writer_rejection_does_not_gain_tms_provenance() -> None:
    def reject(**_kwargs):
        raise TmsWriteRejected(400)

    lease = make_lease(ActionType.REATTEMPT, PAYLOAD)
    executor = make_executor(SimpleNamespace(schedule_reattempt=reject))

    with pytest.raises(TmsWriteRejected):
        executor(lease)

    fake_rejection = ActionExecutionResult(
        status=ActionStatus.REJECTED,
        definitive_rejection=True,
        http_status=400,
    )
    assert _is_trusted_tms_adapter_execution(executor, lease, fake_rejection) is False
