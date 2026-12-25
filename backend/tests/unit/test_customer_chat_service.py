"""Unit tests for FORGE's deterministic customer-chat application boundary."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.domain.conversation import SupportedLanguage
from app.schemas.customer_chat import CustomerMessageQueuedResponse, CustomerRenderAckResponse
from app.services.customer_chat import (
    CustomerChatRequestError,
    CustomerChatService,
    CustomerMessageCommand,
    CustomerSessionContext,
)


class FakePersistence:
    def __init__(self) -> None:
        self.accepted: list[tuple[CustomerSessionContext, CustomerMessageCommand]] = []
        self.stops: list[tuple[CustomerSessionContext, CustomerMessageCommand]] = []
        self.render_acks: list[tuple[CustomerSessionContext, object, str, str, datetime]] = []

    def accept_customer_message(
        self,
        *,
        context: CustomerSessionContext,
        command: CustomerMessageCommand,
    ) -> CustomerMessageQueuedResponse:
        self.accepted.append((context, command))
        return CustomerMessageQueuedResponse(
            message_id=uuid4(),
            status="QUEUED",
            request_id=command.request_id,
        )

    def record_customer_stop(
        self,
        *,
        context: CustomerSessionContext,
        command: CustomerMessageCommand,
    ) -> CustomerMessageQueuedResponse:
        self.stops.append((context, command))
        return CustomerMessageQueuedResponse(
            message_id=uuid4(),
            status="QUEUED",
            request_id=command.request_id,
        )

    def record_render_ack(
        self,
        *,
        context: CustomerSessionContext,
        message_id,
        idempotency_key: str,
        request_id: str,
        now: datetime,
    ) -> CustomerRenderAckResponse:
        self.render_acks.append((context, message_id, idempotency_key, request_id, now))
        return CustomerRenderAckResponse(
            message_id=message_id,
            status="DISPLAYED",
            displayed_at=now,
            request_id=request_id,
        )


@pytest.fixture
def identity() -> CustomerSessionContext:
    return CustomerSessionContext(
        tenant_id=uuid4(),
        customer_reference_id=uuid4(),
        conversation_id=uuid4(),
        session_id=uuid4(),
        expires_at=datetime(2026, 12, 26, tzinfo=UTC),
    )


@pytest.mark.parametrize(
    "text",
    [
        "STOP",
        "Unsubscribe",
        "Please stop messaging me.",
        "mujhe message mat bhejo",
        "मैसेज मत करो",
        "செய்தி அனுப்பாதே",
    ],
)
def test_multilingual_stop_uses_suppression_boundary_without_normal_message_processing(
    identity: CustomerSessionContext,
    text: str,
) -> None:
    persistence = FakePersistence()
    service = CustomerChatService(persistence)

    result = service.submit_message(
        context=identity,
        text=text,
        language_hint=SupportedLanguage.ENGLISH,
        idempotency_key="opaque-stop-key",
        request_id="request-stop-1",
    )

    assert result.status == "QUEUED"
    assert result.request_id == "request-stop-1"
    assert persistence.stops and len(persistence.stops) == 1
    assert persistence.accepted == []
    assert persistence.stops[0][0] == identity
    assert persistence.stops[0][1].text == text


def test_non_stop_message_uses_atomic_message_acceptance_boundary(
    identity: CustomerSessionContext,
) -> None:
    persistence = FakePersistence()
    service = CustomerChatService(persistence)

    result = service.submit_message(
        context=identity,
        text="Please try tomorrow afternoon.",
        language_hint=SupportedLanguage.ENGLISH,
        idempotency_key="opaque-message-key",
        request_id="request-message-1",
    )

    assert result.status == "QUEUED"
    assert len(persistence.accepted) == 1
    assert persistence.stops == []


def test_message_request_requires_idempotency_key(identity: CustomerSessionContext) -> None:
    service = CustomerChatService(FakePersistence())

    with pytest.raises(CustomerChatRequestError) as exc:
        service.submit_message(
            context=identity,
            text="Hello",
            language_hint=None,
            idempotency_key=None,
            request_id="request-message-2",
        )

    assert exc.value.code == "IDEMPOTENCY_KEY_REQUIRED"
    assert exc.value.status_code == 400


def test_render_ack_is_session_bound_and_uses_distinct_displayed_projection(
    identity: CustomerSessionContext,
) -> None:
    persistence = FakePersistence()
    service = CustomerChatService(persistence)
    message_id = uuid4()
    now = datetime(2026, 12, 25, 9, 0, tzinfo=UTC)

    result = service.acknowledge_rendered_message(
        context=identity,
        message_id=message_id,
        idempotency_key="opaque-render-key",
        request_id="request-render-1",
        now=now,
    )

    assert result.message_id == message_id
    assert result.status == "DISPLAYED"
    assert result.displayed_at == now
    assert persistence.render_acks == [
        (identity, message_id, "opaque-render-key", "request-render-1", now)
    ]


def test_render_ack_rejects_missing_idempotency_key(identity: CustomerSessionContext) -> None:
    service = CustomerChatService(FakePersistence())

    with pytest.raises(CustomerChatRequestError) as exc:
        service.acknowledge_rendered_message(
            context=identity,
            message_id=uuid4(),
            idempotency_key=" ",
            request_id="request-render-2",
        )

    assert exc.value.code == "IDEMPOTENCY_KEY_REQUIRED"
