"""Unit contract for REATTEMPT-only evaluation dispatch wiring."""

from __future__ import annotations

from uuid import uuid4

import pytest
from app.db.evaluation_persistence import (
    EvaluationConfirmationReceipt,
    EvaluationStopReceipt,
    TrustedEvaluationIdentity,
)
from app.domain.enums import ActionType
from app.services.actions.dispatcher import ActionIntentError
from app.services.actions.evaluation_dispatcher import DurableEvaluationActionDispatcher
from app.services.actions.write_controls import WriteControlSnapshot


class _Persistence:
    def __init__(self) -> None:
        self.confirm_calls = 0
        self.stop_calls = 0
        self.proposal_calls = 0

    def record_reattempt_proposal(self, **kwargs):
        self.proposal_calls += 1
        return kwargs

    def record_stop(self, **kwargs):
        self.stop_calls += 1
        return EvaluationStopReceipt(suppressed=True, replayed=False)

    def confirm_reattempt_proposal(self, **kwargs):
        self.confirm_calls += 1
        return EvaluationConfirmationReceipt(
            proposal_id=kwargs["proposal_id"],
            action_id=uuid4(),
            outbox_id=uuid4(),
            status="PENDING",
            replayed=False,
        )


def _identity(*, tenant_writes_enabled: bool = False) -> TrustedEvaluationIdentity:
    return TrustedEvaluationIdentity(
        tenant_id=uuid4(),
        customer_reference_id=uuid4(),
        brand_id=uuid4(),
        shipment_id=uuid4(),
        conversation_id=uuid4(),
        allowed_action_types=frozenset({ActionType.REATTEMPT}),
        tenant_writes_enabled=tenant_writes_enabled,
    )


def _dispatcher(
    *,
    persistence=None,
    fake_executor=None,
    dry_run: bool = True,
    global_writes_enabled: bool = False,
    worker_id: str = "evaluation-api",
    controls=None,
):
    def controls_resolver(_tenant_id, _action_type):
        return controls or WriteControlSnapshot(
            global_enabled=global_writes_enabled,
            dry_run=dry_run,
            tenant_enabled=False,
            allowed_action_types=frozenset(),
        )

    return DurableEvaluationActionDispatcher(
        persistence=persistence or _Persistence(),
        session_factory=lambda: None,
        payload_decryptor=lambda *_: b"",
        awb_resolver=lambda *_: "never-used",
        writer_factory=lambda *_: (_ for _ in ()).throw(
            AssertionError("TMS writer must not be opened")
        ),
        controls_resolver=controls_resolver,
        global_writes_enabled=global_writes_enabled,
        dry_run=dry_run,
        worker_id=worker_id,
        executor_factory=fake_executor,
    )


def test_live_write_gate_fails_before_proposal_confirmation_mutation() -> None:
    persistence = _Persistence()
    dispatcher = _dispatcher(persistence=persistence)
    with pytest.raises(ActionIntentError, match="TMS writes are disabled"):
        dispatcher.confirm_reattempt_proposal(
            trusted_context=_identity(),
            proposal_id=uuid4(),
            request_id="req-1",
        )
    assert persistence.confirm_calls == 0


def test_fake_executor_is_bound_to_test_only_worker_identity() -> None:
    with pytest.raises(ValueError, match="test-only evaluation worker"):
        _dispatcher(
            fake_executor=lambda: lambda _lease: None,
            worker_id="evaluation-api",
        )


def test_fake_executor_does_not_accept_live_write_settings() -> None:
    with pytest.raises(ActionIntentError, match="cannot run with live write settings"):
        _dispatcher(
            fake_executor=lambda: lambda _lease: None,
            worker_id="evaluation-api-test",
            dry_run=False,
            global_writes_enabled=True,
        )._controls_resolver_for_reattempt(_identity())


def test_fake_executor_uses_test_only_synthetic_policy_snapshot() -> None:
    dispatcher = _dispatcher(
        fake_executor=lambda: lambda _lease: None,
        worker_id="evaluation-api-test",
        dry_run=True,
        global_writes_enabled=False,
    )
    snapshot = dispatcher._controls_resolver_for_reattempt(_identity())
    assert snapshot.global_enabled is True
    assert snapshot.dry_run is False
    assert snapshot.tenant_enabled is True
    assert snapshot.allowed_action_types == frozenset({ActionType.REATTEMPT})


def test_non_fake_dispatch_requires_tenant_and_brand_controls() -> None:
    dispatcher = _dispatcher(
        dry_run=False,
        global_writes_enabled=True,
        controls=WriteControlSnapshot(
            global_enabled=True,
            dry_run=False,
            tenant_enabled=False,
            allowed_action_types=frozenset({ActionType.REATTEMPT}),
        ),
    )
    with pytest.raises(ActionIntentError, match="disabled for this tenant"):
        dispatcher._controls_resolver_for_reattempt(_identity(tenant_writes_enabled=False))


def test_fake_executor_factory_must_return_callable() -> None:
    dispatcher = _dispatcher(
        fake_executor=lambda: None,
        worker_id="evaluation-api-test",
    )
    with pytest.raises(ActionIntentError, match="fake executor is invalid"):
        dispatcher._executor()


def test_address_correction_confirmation_is_blocked_before_persistence_mutation() -> None:
    persistence = _Persistence()
    identity = TrustedEvaluationIdentity(
        tenant_id=uuid4(),
        customer_reference_id=uuid4(),
        brand_id=uuid4(),
        shipment_id=uuid4(),
        conversation_id=uuid4(),
        allowed_action_types=frozenset({ActionType.ADDRESS_CORRECTION}),
        tenant_writes_enabled=True,
    )
    dispatcher = _dispatcher(persistence=persistence)
    with pytest.raises(ActionIntentError, match="TMS writes are disabled"):
        dispatcher.confirm_proposal(
            action_type=ActionType.ADDRESS_CORRECTION,
            trusted_context=identity,
            proposal_id=uuid4(),
            request_id="address-confirm-1",
        )
    assert persistence.confirm_calls == 0


def test_record_proposal_preserves_action_type_and_delegates_to_persistence() -> None:
    class GenericPersistence(_Persistence):
        def __init__(self):
            super().__init__()
            self.recorded = None

        def record_proposal(self, **kwargs):
            self.recorded = kwargs
            return kwargs

    persistence = GenericPersistence()
    dispatcher = _dispatcher(persistence=persistence)
    identity = TrustedEvaluationIdentity(
        tenant_id=uuid4(),
        customer_reference_id=uuid4(),
        brand_id=uuid4(),
        shipment_id=uuid4(),
        conversation_id=uuid4(),
        allowed_action_types=frozenset({ActionType.ADDRESS_CORRECTION}),
        tenant_writes_enabled=True,
    )
    dispatcher.record_proposal(
        action_type=ActionType.ADDRESS_CORRECTION,
        trusted_context=identity,
        proposal_id=uuid4(),
        source_message_id=uuid4(),
        proposal_payload={
            "line1": "29 Green Road",
            "landmark": "Near main road",
            "city": "Chennai",
            "pincode": "600001",
        },
        redacted_message="Please update my address.",
    )
    assert persistence.recorded is not None
    assert persistence.recorded["action_type"] is ActionType.ADDRESS_CORRECTION


def test_read_only_simulation_rejects_address_correction_before_database_access() -> None:
    identity = TrustedEvaluationIdentity(
        tenant_id=uuid4(),
        customer_reference_id=uuid4(),
        brand_id=uuid4(),
        shipment_id=uuid4(),
        conversation_id=uuid4(),
        allowed_action_types=frozenset({ActionType.ADDRESS_CORRECTION}),
        tenant_writes_enabled=True,
    )
    dispatcher = _dispatcher()
    with pytest.raises(ActionIntentError, match="currently supports REATTEMPT only"):
        dispatcher.simulate_pending_confirmation(
            action_type=ActionType.ADDRESS_CORRECTION,
            trusted_context=identity,
            proposal_id=uuid4(),
        )


def test_read_only_simulation_cannot_share_the_test_fake_executor_path() -> None:
    dispatcher = _dispatcher(
        fake_executor=lambda: lambda _lease: None,
        worker_id="evaluation-api-test",
    )
    with pytest.raises(ActionIntentError, match="cannot use the test fake executor"):
        dispatcher.simulate_pending_confirmation(
            action_type=ActionType.REATTEMPT,
            trusted_context=_identity(),
            proposal_id=uuid4(),
        )
