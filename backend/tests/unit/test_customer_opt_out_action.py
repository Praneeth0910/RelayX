"""Unit tests for durable customer-wide STOP Action construction."""

import hashlib
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from app.db.models import Conversation
from app.domain.enums import ActionStatus, ActionType
from app.services.actions.customer_opt_out import (
    CustomerOptOutActionError,
    CustomerOptOutActionFactory,
    CustomerOptOutHmacKeyMaterial,
)
from app.services.customer_chat import CustomerSessionContext

NOW = datetime(2026, 12, 25, 10, 0, tzinfo=UTC)


class _Result:
    def __init__(self, value: str | None) -> None:
        self._value = value

    def scalar_one_or_none(self) -> str | None:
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


class _KeyResolver:
    def __init__(self, secret: bytes = b"k" * 32) -> None:
        self.material = CustomerOptOutHmacKeyMaterial(key_version=3, secret=secret)

    def current_key(self) -> CustomerOptOutHmacKeyMaterial:
        return self.material


def _context(*, tenant_id=None, customer_reference_id=None, conversation_id=None):
    tenant_id = tenant_id or uuid4()
    customer_reference_id = customer_reference_id or uuid4()
    conversation_id = conversation_id or uuid4()
    return CustomerSessionContext(
        tenant_id=tenant_id,
        customer_reference_id=customer_reference_id,
        conversation_id=conversation_id,
        session_id=uuid4(),
        session_token_digest=b"s" * 32,
        idle_expires_at=NOW + timedelta(minutes=30),
        absolute_expires_at=NOW + timedelta(hours=8),
        csrf_version=1,
        csrf_key_version=1,
    )


def _conversation(context: CustomerSessionContext) -> Conversation:
    return Conversation(
        id=context.conversation_id,
        tenant_id=context.tenant_id,
        shipment_id=uuid4(),
        ndr_event_id=uuid4(),
        status="ACTIVE",
    )


def _default_encryptor(_tenant, plaintext):
    return b"ciphertext", "kms://optout-v3"


def _factory(*, encryptor=None) -> CustomerOptOutActionFactory:
    return CustomerOptOutActionFactory(
        key_resolver=_KeyResolver(),
        payload_encryptor=encryptor or _default_encryptor,
    )


def test_factory_builds_customer_scoped_encrypted_opt_out_action() -> None:
    context = _context()
    conversation = _conversation(context)
    session = _Session(
        tenant_id=context.tenant_id,
        customer_reference_id=context.customer_reference_id,
    )
    action = _factory().build_opt_out_action(
        session=session,
        context=context,
        conversation=conversation,
        now=NOW,
    )

    assert action.action_type == ActionType.OPT_OUT.value
    assert action.status == ActionStatus.PENDING.value
    assert action.tenant_id == context.tenant_id
    assert action.shipment_id == conversation.shipment_id
    assert action.conversation_id == context.conversation_id
    assert action.payload_hash == hashlib.sha256(b"{}").hexdigest().encode("ascii")
    assert action.payload_ciphertext == b"ciphertext"
    assert action.payload_key_ref == "kms://optout-v3"
    assert action.authorized_by == "CUSTOMER_EXPLICIT_STOP"
    assert action.authorized_at == NOW
    assert action.confirmed_at == NOW
    assert action.policy_version == "customer-chat-stop-v1"
    assert action.authorization_evidence_redacted == {
        "confirmation_source": "CUSTOMER_WEB_CHAT_STOP",
        "explicit_stop": True,
        "policy_version": "customer-chat-stop-v1",
    }
    assert str(context.customer_reference_id) not in action.idempotency_key
    assert action.idempotency_key.startswith("customer-opt-out:v3:")


def test_factory_idempotency_key_is_stable_for_customer_across_sessions() -> None:
    tenant_id = uuid4()
    customer_reference_id = uuid4()
    conversation_ids = [uuid4(), uuid4()]
    factory = _factory()

    keys = []
    for conversation_id in conversation_ids:
        context = _context(
            tenant_id=tenant_id,
            customer_reference_id=customer_reference_id,
            conversation_id=conversation_id,
        )
        action = factory.build_opt_out_action(
            session=_Session(
                tenant_id=tenant_id,
                customer_reference_id=customer_reference_id,
            ),
            context=context,
            conversation=_conversation(context),
            now=NOW,
        )
        keys.append(action.idempotency_key)

    assert keys[0] == keys[1]


def test_factory_rejects_missing_transaction_or_wrong_tenant_context() -> None:
    context = _context()
    conversation = _conversation(context)
    factory = _factory()

    with pytest.raises(CustomerOptOutActionError, match="active transaction"):
        factory.build_opt_out_action(
            session=_Session(
                tenant_id=context.tenant_id,
                customer_reference_id=context.customer_reference_id,
                active=False,
            ),
            context=context,
            conversation=conversation,
            now=NOW,
        )

    wrong_tenant = _Session(
        tenant_id=uuid4(),
        customer_reference_id=context.customer_reference_id,
    )
    with pytest.raises(CustomerOptOutActionError, match="tenant context"):
        factory.build_opt_out_action(
            session=wrong_tenant,
            context=context,
            conversation=conversation,
            now=NOW,
        )


def test_factory_rejects_shipment_outside_trusted_customer_reference() -> None:
    context = _context()
    factory = _factory()
    with pytest.raises(CustomerOptOutActionError, match="does not match trusted identity"):
        factory.build_opt_out_action(
            session=_Session(
                tenant_id=context.tenant_id,
                customer_reference_id=uuid4(),
            ),
            context=context,
            conversation=_conversation(context),
            now=NOW,
        )


def test_factory_rejects_invalid_payload_encryption_output() -> None:
    context = _context()
    with pytest.raises(CustomerOptOutActionError, match="invalid data"):
        _factory(encryptor=lambda _tenant, _payload: (b"", " ")).build_opt_out_action(
            session=_Session(
                tenant_id=context.tenant_id,
                customer_reference_id=context.customer_reference_id,
            ),
            context=context,
            conversation=_conversation(context),
            now=NOW,
        )
