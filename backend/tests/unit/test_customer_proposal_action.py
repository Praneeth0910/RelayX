"""Unit tests for prepared customer-confirmed REATTEMPT Action construction."""

import hashlib
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from app.domain.enums import ActionStatus, ActionType
from app.services.actions.customer_payload_encryption import EncryptedCustomerPayload
from app.services.actions.customer_proposal import (
    CustomerProposalActionError,
    CustomerProposalActionFactory,
    CustomerProposalHmacKeyMaterial,
)

NOW = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
PROPOSAL_PAYLOAD = {"date": "2026-12-27", "slot": "afternoon"}


class _Result:
    def __init__(self, value) -> None:
        self._value = value

    def scalar_one_or_none(self):
        return self._value


class _Session:
    def __init__(
        self,
        *,
        tenant_id,
        customer_reference_id,
        active: bool = True,
    ) -> None:
        self.tenant_id = tenant_id
        self.customer_reference_id = customer_reference_id
        self.active = active

    def in_transaction(self) -> bool:
        return self.active

    def execute(self, _statement):
        return _Result(str(self.tenant_id))

    def scalar(self, _statement):
        return self.customer_reference_id


class _Resolver:
    def __init__(self) -> None:
        self.calls = 0

    def current_key(self) -> CustomerProposalHmacKeyMaterial:
        self.calls += 1
        return CustomerProposalHmacKeyMaterial(key_version=4, secret=b"p" * 32)

    def key_for(self, key_version: int) -> CustomerProposalHmacKeyMaterial:
        if key_version != 4:
            raise ValueError("unknown proposal key version")
        return CustomerProposalHmacKeyMaterial(key_version=4, secret=b"p" * 32)

    def key_versions(self) -> tuple[int, ...]:
        return (4,)


class _Encryptor:
    def __init__(
        self,
        result=EncryptedCustomerPayload(
            ciphertext=b"proposal-ciphertext",
            key_ref="host-secret-store://customer-proposal-v4",
            key_version=4,
        ),
    ) -> None:
        self.calls = 0
        self.result = result

    def __call__(self, _tenant_id, _plaintext):
        self.calls += 1
        return self.result


def _factory(*, resolver=None, encryptor=None) -> CustomerProposalActionFactory:
    return CustomerProposalActionFactory(
        key_resolver=resolver or _Resolver(),
        payload_encryptor=encryptor or _Encryptor(),
    )


def _context():
    return SimpleNamespace(
        tenant_id=uuid4(),
        customer_reference_id=uuid4(),
        conversation_id=uuid4(),
    )


def _proposal(context, *, proposal_id=None, payload=None, **overrides):
    values = {
        "id": proposal_id or uuid4(),
        "tenant_id": context.tenant_id,
        "customer_reference_id": context.customer_reference_id,
        "conversation_id": context.conversation_id,
        "shipment_id": uuid4(),
        "action_type": ActionType.REATTEMPT.value,
        "status": "CONFIRMED",
        "confirmed_by": "CUSTOMER_EXPLICIT_CONFIRMATION",
        "confirmation_source": "CUSTOMER_WEB_CHAT_CONFIRM_BUTTON",
        "confirmed_at": NOW,
        "payload_redacted": dict(payload or PROPOSAL_PAYLOAD),
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _prepare(factory, context, proposal):
    return factory.prepare_confirmed_proposal(
        tenant_id=context.tenant_id,
        customer_reference_id=context.customer_reference_id,
        proposal_id=proposal.id,
        action_type=ActionType.REATTEMPT,
        proposal_payload=proposal.payload_redacted,
    )


def test_factory_builds_confirmed_reattempt_from_prepared_material() -> None:
    context = _context()
    proposal = _proposal(context)
    resolver = _Resolver()
    encryptor = _Encryptor()
    factory = _factory(resolver=resolver, encryptor=encryptor)

    prepared = _prepare(factory, context, proposal)
    assert resolver.calls == 1
    assert encryptor.calls == 1

    action = factory.build_confirmed_proposal_action(
        session=_Session(
            tenant_id=context.tenant_id,
            customer_reference_id=context.customer_reference_id,
        ),
        context=context,
        proposal=proposal,
        now=NOW,
        prepared_action=prepared,
    )

    assert action.action_type == ActionType.REATTEMPT.value
    assert action.status == ActionStatus.PENDING.value
    assert action.tenant_id == context.tenant_id
    assert action.shipment_id == proposal.shipment_id
    assert action.conversation_id == proposal.conversation_id
    assert action.idempotency_key == prepared.idempotency_key
    assert action.idempotency_key.startswith("customer-proposal:v4:")
    assert action.payload_hash == hashlib.sha256(
        b'{"date":"2026-12-27","slot":"afternoon"}'
    ).hexdigest().encode("ascii")
    assert action.payload_ciphertext == b"proposal-ciphertext"
    assert action.payload_key_ref == "host-secret-store://customer-proposal-v4"
    assert action.idempotency_key_version == 4
    assert action.payload_key_version == 4
    assert action.authorized_by == "CUSTOMER_EXPLICIT_CONFIRMATION"
    assert action.authorized_at == NOW
    assert action.confirmed_at is None
    assert action.policy_version == "customer-chat-reattempt-v1"
    assert action.authorization_evidence_redacted == {
        "confirmation_source": "CUSTOMER_WEB_CHAT_CONFIRM_BUTTON",
        "explicit_confirmation": True,
        "policy_version": "customer-chat-reattempt-v1",
    }
    assert resolver.calls == 1
    assert encryptor.calls == 1


def test_proposal_idempotency_key_is_stable_and_proposal_scoped() -> None:
    context = _context()
    proposal = _proposal(context)
    factory = _factory()

    first = _prepare(factory, context, proposal)
    second = _prepare(factory, context, proposal)
    other_proposal = _proposal(context)
    third = _prepare(factory, context, other_proposal)

    assert first.idempotency_key == second.idempotency_key
    assert first.idempotency_key != third.idempotency_key
    assert str(context.customer_reference_id) not in first.idempotency_key
    assert str(proposal.id) not in first.idempotency_key


def test_preparation_rejects_non_reattempt_or_non_allowlisted_payload() -> None:
    context = _context()
    proposal_id = uuid4()
    factory = _factory()

    with pytest.raises(CustomerProposalActionError, match="only customer-confirmed REATTEMPT"):
        factory.prepare_confirmed_proposal(
            tenant_id=context.tenant_id,
            customer_reference_id=context.customer_reference_id,
            proposal_id=proposal_id,
            action_type=ActionType.OPT_OUT,
            proposal_payload=PROPOSAL_PAYLOAD,
        )

    with pytest.raises(CustomerProposalActionError, match="not allowlisted"):
        factory.prepare_confirmed_proposal(
            tenant_id=context.tenant_id,
            customer_reference_id=context.customer_reference_id,
            proposal_id=proposal_id,
            action_type=ActionType.REATTEMPT,
            proposal_payload={**PROPOSAL_PAYLOAD, "note": "please deliver"},
        )


def test_preparation_rejects_invalid_date_or_slot_before_encryption() -> None:
    context = _context()
    encryptor = _Encryptor()
    factory = _factory(encryptor=encryptor)

    with pytest.raises(CustomerProposalActionError, match="payload is invalid"):
        factory.prepare_confirmed_proposal(
            tenant_id=context.tenant_id,
            customer_reference_id=context.customer_reference_id,
            proposal_id=uuid4(),
            action_type=ActionType.REATTEMPT,
            proposal_payload={"date": "not-a-date", "slot": "overnight"},
        )

    assert encryptor.calls == 0


def test_preparation_failure_is_sanitized_and_contains_no_ciphertext() -> None:
    context = _context()
    resolver = _Resolver()
    encryptor = _Encryptor(result=(b"", " "))
    factory = _factory(resolver=resolver, encryptor=encryptor)

    with pytest.raises(
        CustomerProposalActionError,
        match="customer proposal payload protection is unavailable",
    ):
        factory.prepare_confirmed_proposal(
            tenant_id=context.tenant_id,
            customer_reference_id=context.customer_reference_id,
            proposal_id=uuid4(),
            action_type=ActionType.REATTEMPT,
            proposal_payload=PROPOSAL_PAYLOAD,
        )

    assert resolver.calls == 1
    assert encryptor.calls == 1


def test_builder_rejects_unconfirmed_or_stale_proposal_before_action() -> None:
    context = _context()
    proposal = _proposal(context)
    factory = _factory()
    prepared = _prepare(factory, context, proposal)

    unconfirmed = _proposal(
        context,
        proposal_id=proposal.id,
        status="PENDING",
        confirmed_by=None,
        confirmation_source=None,
        confirmed_at=None,
    )
    with pytest.raises(CustomerProposalActionError, match="no current explicit confirmation"):
        factory.build_confirmed_proposal_action(
            session=_Session(
                tenant_id=context.tenant_id,
                customer_reference_id=context.customer_reference_id,
            ),
            context=context,
            proposal=unconfirmed,
            now=NOW,
            prepared_action=prepared,
        )

    altered_payload = _proposal(
        context,
        proposal_id=proposal.id,
        payload={"date": "2026-12-28", "slot": "morning"},
    )
    with pytest.raises(CustomerProposalActionError, match="changed after payload preparation"):
        factory.build_confirmed_proposal_action(
            session=_Session(
                tenant_id=context.tenant_id,
                customer_reference_id=context.customer_reference_id,
            ),
            context=context,
            proposal=altered_payload,
            now=NOW,
            prepared_action=prepared,
        )


def test_builder_checks_transaction_tenant_and_customer_binding() -> None:
    context = _context()
    proposal = _proposal(context)
    factory = _factory()
    prepared = _prepare(factory, context, proposal)

    with pytest.raises(CustomerProposalActionError, match="active transaction"):
        factory.build_confirmed_proposal_action(
            session=_Session(
                tenant_id=context.tenant_id,
                customer_reference_id=context.customer_reference_id,
                active=False,
            ),
            context=context,
            proposal=proposal,
            now=NOW,
            prepared_action=prepared,
        )

    with pytest.raises(CustomerProposalActionError, match="tenant context"):
        factory.build_confirmed_proposal_action(
            session=_Session(
                tenant_id=uuid4(),
                customer_reference_id=context.customer_reference_id,
            ),
            context=context,
            proposal=proposal,
            now=NOW,
            prepared_action=prepared,
        )

    wrong_customer_proposal = _proposal(
        SimpleNamespace(
            tenant_id=context.tenant_id,
            customer_reference_id=uuid4(),
            conversation_id=context.conversation_id,
        ),
        proposal_id=proposal.id,
    )
    with pytest.raises(CustomerProposalActionError, match="does not match trusted identity"):
        factory.build_confirmed_proposal_action(
            session=_Session(
                tenant_id=context.tenant_id,
                customer_reference_id=context.customer_reference_id,
            ),
            context=context,
            proposal=wrong_customer_proposal,
            now=NOW,
            prepared_action=prepared,
        )


def test_builder_rejects_prepared_material_for_another_proposal() -> None:
    context = _context()
    proposal = _proposal(context)
    factory = _factory()
    prepared = _prepare(factory, context, proposal)
    other_proposal = _proposal(context)

    with pytest.raises(CustomerProposalActionError, match="does not match trusted identity"):
        factory.build_confirmed_proposal_action(
            session=_Session(
                tenant_id=context.tenant_id,
                customer_reference_id=context.customer_reference_id,
            ),
            context=context,
            proposal=other_proposal,
            now=NOW,
            prepared_action=prepared,
        )
