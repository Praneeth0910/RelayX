"""Unit tests for FORGE's deterministic customer-chat application boundary."""

import hashlib
import hmac
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from app.db.customer_runtime import MappingCustomerHmacKeyResolver
from app.domain.conversation import SupportedLanguage
from app.domain.customer_chat_contracts import CustomerProposalConfirmation
from app.schemas.customer_chat import (
    CustomerConversationResponse,
    CustomerMessageQueuedResponse,
    CustomerMessageView,
    CustomerRenderAckResponse,
)
from app.services.customer_chat import (
    CustomerChatPersistenceError,
    CustomerChatRequestError,
    CustomerChatService,
    CustomerHmacKeyMaterial,
    CustomerIdempotencyKey,
    CustomerMessageCommand,
    CustomerSessionContext,
    VersionedCustomerMessageKeyDigester,
)


class StaticCustomerKeyResolver:
    def __init__(self, material: CustomerHmacKeyMaterial) -> None:
        self.material = material

    def current_key(self) -> CustomerHmacKeyMaterial:
        return self.material

    def key_for(self, key_version: int) -> CustomerHmacKeyMaterial:
        if key_version != self.material.key_version:
            raise ValueError("unknown test message HMAC version")
        return self.material

    def key_versions(self) -> tuple[int, ...]:
        return (self.material.key_version,)


def test_versioned_customer_hmac_digest_is_stable_and_scoped_without_session_id():
    secret = b"customer-message-hmac-key-for-tests-only-32"
    resolver = StaticCustomerKeyResolver(CustomerHmacKeyMaterial(3, secret))
    digester = VersionedCustomerMessageKeyDigester(resolver)
    tenant_id = uuid4()
    customer_id = uuid4()
    kwargs = {
        "tenant_id": tenant_id,
        "customer_reference_id": customer_id,
        "operation_namespace": "customer-message",
        "raw_key": "logical-submit-key-000000000000000000",
    }

    first = digester.digest(**kwargs)
    replay = digester.digest(**kwargs)

    assert first == replay
    assert first.key_version == 3
    assert len(first.key_digest) == 32


def test_versioned_customer_hmac_digest_separates_tenant_customer_and_operation():
    digester = VersionedCustomerMessageKeyDigester(
        StaticCustomerKeyResolver(
            CustomerHmacKeyMaterial(3, b"customer-message-hmac-key-for-tests-only-32")
        )
    )
    tenant_id = uuid4()
    customer_id = uuid4()
    base = {
        "tenant_id": tenant_id,
        "customer_reference_id": customer_id,
        "operation_namespace": "customer-message",
        "raw_key": "logical-submit-key-000000000000000000",
    }
    baseline = digester.digest(**base)
    variants = [
        {**base, "tenant_id": uuid4()},
        {**base, "customer_reference_id": uuid4()},
        {**base, "operation_namespace": "customer-render-ack"},
        {**base, "raw_key": "different-logical-submit-key-000000000000"},
    ]

    assert all(digester.digest(**variant).key_digest != baseline.key_digest for variant in variants)


def test_hmac_key_secret_is_hidden_and_requires_256_bit_material():
    material = CustomerHmacKeyMaterial(
        1,
        b"customer-message-hmac-key-for-tests-only-32",
    )

    assert "customer-message-hmac-key" not in repr(material)
    with pytest.raises(ValueError):
        CustomerHmacKeyMaterial(1, b"too-short")
    with pytest.raises(ValueError):
        CustomerHmacKeyMaterial(0, b"x" * 32)


class FakeKeyDigester:
    def digest(
        self,
        *,
        tenant_id,
        customer_reference_id,
        operation_namespace: str,
        raw_key: str,
    ) -> CustomerIdempotencyKey:
        scope = f"{tenant_id}:{customer_reference_id}:{operation_namespace}".encode()
        digest = hmac.new(
            b"fake-test-key-never-used-in-production",
            scope + b":" + raw_key.encode(),
            hashlib.sha256,
        ).digest()
        return CustomerIdempotencyKey(key_version=1, key_digest=digest)


class FakePersistence:
    def __init__(self) -> None:
        self.accepted: list[tuple[CustomerSessionContext, CustomerMessageCommand]] = []
        self.stops: list[tuple[CustomerSessionContext, CustomerMessageCommand]] = []
        self.render_acks: list[
            tuple[
                CustomerSessionContext,
                object,
                str,
                int,
                bytes,
                str,
                datetime,
                tuple[tuple[int, bytes], ...],
            ]
        ] = []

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
        operation_namespace: str,
        key_version: int,
        key_digest: bytes,
        request_id: str,
        now: datetime,
        key_candidates: tuple[tuple[int, bytes], ...] = (),
    ) -> CustomerRenderAckResponse:
        self.render_acks.append(
            (
                context,
                message_id,
                operation_namespace,
                key_version,
                key_digest,
                request_id,
                now,
                key_candidates,
            )
        )
        return CustomerRenderAckResponse(
            message_id=message_id,
            status="DISPLAYED",
            displayed_at=now,
            request_id=request_id,
        )

    def get_customer_conversation(
        self,
        *,
        context: CustomerSessionContext,
        request_id: str,
    ) -> CustomerConversationResponse:
        del context
        return CustomerConversationResponse(
            conversation={
                "id": uuid4(),
                "status": "ACTIVE",
                "language": "en",
                "script": "LATIN",
                "started_at": datetime(2026, 12, 25, tzinfo=UTC),
                "last_message_at": None,
                "opted_out": False,
                "pending_prompt": None,
            },
            messages=[],
            request_id=request_id,
        )


@pytest.fixture
def identity() -> CustomerSessionContext:
    absolute = datetime(2026, 12, 26, tzinfo=UTC)
    return CustomerSessionContext(
        tenant_id=uuid4(),
        customer_reference_id=uuid4(),
        conversation_id=uuid4(),
        session_id=uuid4(),
        session_token_digest=hashlib.sha256(b"fake-session-cookie").digest(),
        idle_expires_at=absolute - timedelta(minutes=10),
        absolute_expires_at=absolute,
        csrf_version=1,
        csrf_key_version=1,
    )


@pytest.fixture
def service_and_store() -> tuple[CustomerChatService, FakePersistence]:
    persistence = FakePersistence()
    return CustomerChatService(persistence, FakeKeyDigester()), persistence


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
def test_multilingual_stop_uses_same_customer_message_idempotency_namespace(
    identity: CustomerSessionContext,
    service_and_store: tuple[CustomerChatService, FakePersistence],
    text: str,
) -> None:
    service, persistence = service_and_store

    result = service.submit_message(
        context=identity,
        text=text,
        language_hint=SupportedLanguage.ENGLISH,
        idempotency_key="x" * 40,
        request_id="request-stop-1",
    )

    assert result.status == "QUEUED"
    assert result.request_id == "request-stop-1"
    assert persistence.stops and len(persistence.stops) == 1
    assert persistence.accepted == []
    command = persistence.stops[0][1]
    assert command.operation_namespace == CustomerChatService.CUSTOMER_MESSAGE_NAMESPACE
    assert command.key_version == 1
    assert len(command.key_digest) == 32
    assert len(command.request_hash) == 32
    assert not hasattr(command, "idempotency_key")


@pytest.mark.parametrize(
    "text",
    [
        "Please don't stop sending me updates.",
        "I don't want to stop messaging you.",
        "I am not asking you to stop.",
        "Please don't unsubscribe me.",
        "I don't think you should stop.",
    ],
)
def test_negated_stop_language_does_not_create_permanent_suppression(
    identity: CustomerSessionContext,
    service_and_store: tuple[CustomerChatService, FakePersistence],
    text: str,
) -> None:
    service, persistence = service_and_store

    result = service.submit_message(
        context=identity,
        text=text,
        language_hint=SupportedLanguage.ENGLISH,
        idempotency_key="n" * 40,
        request_id="request-negated-stop",
    )

    assert result.status == "QUEUED"
    assert result.request_id == "request-negated-stop"
    assert len(persistence.accepted) == 1
    assert persistence.stops == []


def test_non_stop_message_uses_customer_scoped_idempotency_digest_and_request_hash(
    identity: CustomerSessionContext,
    service_and_store: tuple[CustomerChatService, FakePersistence],
) -> None:
    service, persistence = service_and_store
    result = service.submit_message(
        context=identity,
        text="Please try tomorrow afternoon.",
        language_hint=SupportedLanguage.ENGLISH,
        idempotency_key="m" * 40,
        request_id="request-message-1",
    )

    assert result.status == "QUEUED"
    assert len(persistence.accepted) == 1
    assert persistence.stops == []
    command = persistence.accepted[0][1]
    assert command.operation_namespace == "customer-message"
    assert (
        command.key_digest
        == FakeKeyDigester()
        .digest(
            tenant_id=identity.tenant_id,
            customer_reference_id=identity.customer_reference_id,
            operation_namespace="customer-message",
            raw_key="m" * 40,
        )
        .key_digest
    )
    canonical = json.dumps(
        {
            "conversation_id": str(identity.conversation_id),
            "language_hint": SupportedLanguage.ENGLISH.value,
            "text": "Please try tomorrow afternoon.",
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    expected_request_fingerprint = FakeKeyDigester().digest(
        tenant_id=identity.tenant_id,
        customer_reference_id=identity.customer_reference_id,
        operation_namespace=CustomerChatService.CUSTOMER_MESSAGE_REQUEST_HASH_NAMESPACE,
        raw_key=canonical.hex(),
    )
    assert command.request_hash == expected_request_fingerprint.key_digest
    assert command.request_hash != hashlib.sha256(canonical).digest()
    assert command.request_hash_candidates == expected_request_fingerprint.candidate_digests
    assert command.request_hash != command.key_digest


def test_request_fingerprint_uses_retained_key_versions_and_a_distinct_domain() -> None:
    resolver = MappingCustomerHmacKeyResolver(
        {
            1: CustomerHmacKeyMaterial(1, b"customer-message-old-test-key-material-0001"),
            2: CustomerHmacKeyMaterial(2, b"customer-message-new-test-key-material-0002"),
        },
        current_version=2,
    )
    service = CustomerChatService(FakePersistence(), VersionedCustomerMessageKeyDigester(resolver))
    identity = CustomerSessionContext(
        tenant_id=uuid4(),
        customer_reference_id=uuid4(),
        conversation_id=uuid4(),
        session_id=uuid4(),
        session_token_digest=hashlib.sha256(b"key-version-session").digest(),
        idle_expires_at=datetime(2026, 12, 25, 11, 50, tzinfo=UTC),
        absolute_expires_at=datetime(2026, 12, 25, 12, 0, tzinfo=UTC),
        csrf_version=1,
        csrf_key_version=1,
    )

    request_hash = service._request_hash(
        context=identity,
        text="12 Krishna Veedhi, Arakkonam",
        language_hint=SupportedLanguage.ENGLISH,
    )

    assert request_hash.key_version == 2
    assert tuple(version for version, _digest in request_hash.candidate_digests) == (2, 1)
    assert all(len(digest) == 32 for _version, digest in request_hash.candidate_digests)


def test_render_ack_namespace_is_stable_across_session_reexchange(
    identity: CustomerSessionContext,
    service_and_store: tuple[CustomerChatService, FakePersistence],
) -> None:
    service, persistence = service_and_store
    message_id = uuid4()
    now = datetime(2026, 12, 25, 9, 0, tzinfo=UTC)

    result = service.acknowledge_rendered_message(
        context=identity,
        message_id=message_id,
        idempotency_key="r" * 40,
        request_id="request-render-1",
        now=now,
    )

    assert result.message_id == message_id
    assert result.status == "DISPLAYED"
    assert result.displayed_at == now
    assert persistence.render_acks[0][2] == "customer-render-ack"


def test_render_ack_same_key_replays_same_digest_after_session_reexchange(
    identity: CustomerSessionContext,
    service_and_store: tuple[CustomerChatService, FakePersistence],
) -> None:
    service, persistence = service_and_store
    message_id = uuid4()
    now = datetime(2026, 12, 25, 9, 0, tzinfo=UTC)
    refreshed_session = replace(
        identity,
        session_id=uuid4(),
        session_token_digest=hashlib.sha256(b"re-exchanged-session").digest(),
    )

    for context in (identity, refreshed_session):
        service.acknowledge_rendered_message(
            context=context,
            message_id=message_id,
            idempotency_key="r" * 40,
            request_id="request-render-replay",
            now=now,
        )

    first, replay = persistence.render_acks
    assert first[1] == replay[1] == message_id
    assert first[2] == replay[2] == "customer-render-ack"
    assert first[3] == replay[3]
    assert first[4] == replay[4]


def test_render_ack_same_key_different_message_reuses_operation_scope(
    identity: CustomerSessionContext,
    service_and_store: tuple[CustomerChatService, FakePersistence],
) -> None:
    service, persistence = service_and_store
    first_message_id = uuid4()
    second_message_id = uuid4()
    key = "different-message-render-ack-key-" + ("r" * 12)
    now = datetime(2026, 12, 25, 9, 0, tzinfo=UTC)

    service.acknowledge_rendered_message(
        context=identity,
        message_id=first_message_id,
        idempotency_key=key,
        request_id="request-render-first",
        now=now,
    )
    service.acknowledge_rendered_message(
        context=identity,
        message_id=second_message_id,
        idempotency_key=key,
        request_id="request-render-second",
        now=now,
    )

    first, second = persistence.render_acks
    assert first[1] == first_message_id
    assert second[1] == second_message_id
    assert first[2] == second[2] == "customer-render-ack"
    assert first[3] == second[3]
    assert first[4] == second[4]


def test_message_request_requires_strong_idempotency_key(
    identity: CustomerSessionContext,
    service_and_store: tuple[CustomerChatService, FakePersistence],
) -> None:
    service, _ = service_and_store
    for key in (None, "", "x" * 31):
        with pytest.raises(CustomerChatRequestError) as exc:
            service.submit_message(
                context=identity,
                text="Hello",
                language_hint=None,
                idempotency_key=key,
                request_id="request-message-2",
            )
        assert exc.value.code in {"IDEMPOTENCY_KEY_REQUIRED", "IDEMPOTENCY_KEY_INVALID"}


def test_confirmation_request_id_is_preserved_or_fails_closed_on_replay(
    identity: CustomerSessionContext,
) -> None:
    class ConfirmationPersistence:
        def __init__(self, result: CustomerProposalConfirmation) -> None:
            self.result = result

        def confirm_customer_proposal(self, **_kwargs) -> CustomerProposalConfirmation:
            return self.result

    proposal_id = uuid4()
    first_result = CustomerProposalConfirmation(
        proposal_id=proposal_id,
        action_id=uuid4(),
        outbox_id=uuid4(),
        status="CONFIRMED",
        confirmed_at=datetime(2026, 12, 25, 9, 0, tzinfo=UTC),
        request_id="original-confirmation-request",
        replayed=False,
    )
    first_service = CustomerChatService(ConfirmationPersistence(first_result), FakeKeyDigester())
    first = first_service.confirm_proposal(
        context=identity,
        proposal_id=proposal_id,
        idempotency_key="proposal-confirm-first-request-" + ("p" * 12),
        request_id="original-confirmation-request",
    )
    assert first.request_id == "original-confirmation-request"

    replay_result = CustomerProposalConfirmation(
        proposal_id=proposal_id,
        action_id=first_result.action_id,
        outbox_id=first_result.outbox_id,
        status="CONFIRMED",
        confirmed_at=first_result.confirmed_at,
        replayed=True,
        request_id="original-confirmation-request",
    )
    replay_service = CustomerChatService(
        ConfirmationPersistence(replay_result),
        FakeKeyDigester(),
    )
    replay = replay_service.confirm_proposal(
        context=identity,
        proposal_id=proposal_id,
        idempotency_key="proposal-confirm-replay-request-" + ("p" * 10),
        request_id="retry-request-must-not-replace-original",
    )
    assert replay.request_id == "original-confirmation-request"
    assert replay.request_id != "retry-request-must-not-replace-original"

    missing_replay_result = CustomerProposalConfirmation(
        proposal_id=proposal_id,
        action_id=first_result.action_id,
        outbox_id=first_result.outbox_id,
        status="CONFIRMED",
        confirmed_at=first_result.confirmed_at,
        request_id=None,
        replayed=True,
    )
    missing_replay_service = CustomerChatService(
        ConfirmationPersistence(missing_replay_result),
        FakeKeyDigester(),
    )
    with pytest.raises(CustomerChatPersistenceError):
        missing_replay_service.confirm_proposal(
            context=identity,
            proposal_id=proposal_id,
            idempotency_key="proposal-confirm-missing-replay-id-" + ("p" * 8),
            request_id="retry-request-must-not-be-used",
        )


def test_message_conflict_code_is_normalized_at_service_boundary(
    identity: CustomerSessionContext,
) -> None:
    class ConflictingPersistence(FakePersistence):
        def accept_customer_message(
            self,
            *,
            context: CustomerSessionContext,
            command: CustomerMessageCommand,
        ) -> CustomerMessageQueuedResponse:
            del context, command
            raise CustomerChatRequestError(
                "IDEMPOTENCY_KEY_CONFLICT",
                "This Idempotency-Key was already used with a different request.",
                409,
            )

    service = CustomerChatService(ConflictingPersistence(), FakeKeyDigester())
    with pytest.raises(CustomerChatRequestError) as conflict:
        service.submit_message(
            context=identity,
            text="Hello",
            language_hint=None,
            idempotency_key="same-logical-submit-key-" + ("k" * 20),
            request_id="request-message-conflict",
        )

    assert conflict.value.code == "IDEMPOTENCY_CONFLICT"
    assert conflict.value.status_code == 409


def test_effective_session_expiry_is_the_earlier_idle_or_absolute_deadline(
    identity: CustomerSessionContext,
) -> None:
    assert identity.expires_at == identity.idle_expires_at
    assert identity.csrf_expires_at == identity.absolute_expires_at


def test_render_ack_rejects_missing_idempotency_key(
    identity: CustomerSessionContext,
    service_and_store: tuple[CustomerChatService, FakePersistence],
) -> None:
    service, _ = service_and_store
    with pytest.raises(CustomerChatRequestError) as exc:
        service.acknowledge_rendered_message(
            context=identity,
            message_id=uuid4(),
            idempotency_key=" ",
            request_id="request-render-2",
        )
    assert exc.value.code == "IDEMPOTENCY_KEY_REQUIRED"


def test_customer_conversation_read_delegates_to_persistence(
    identity: CustomerSessionContext,
    service_and_store: tuple[CustomerChatService, FakePersistence],
) -> None:
    service, _ = service_and_store
    response = service.get_conversation(context=identity, request_id="read-1")
    assert response.request_id == "read-1"
    assert response.conversation.id


def _customer_message_view(
    *,
    display_state: str,
    displayed_at: datetime | None = None,
) -> CustomerMessageView:
    return CustomerMessageView(
        id=uuid4(),
        direction="OUTBOUND",
        text="Your parcel is ready for a delivery reattempt.",
        language=SupportedLanguage.ENGLISH,
        created_at=datetime(2026, 12, 25, 9, 0, tzinfo=UTC),
        display_state=display_state,
        displayed_at=displayed_at,
    )


def test_customer_delivery_projection_uses_available_not_claimed() -> None:
    available = _customer_message_view(display_state="AVAILABLE")
    assert available.display_state == "AVAILABLE"
    assert available.displayed_at is None

    with pytest.raises(ValueError):
        _customer_message_view(display_state="CLAIMED")


def test_customer_displayed_state_requires_timestamp_and_only_displayed_has_timestamp() -> None:
    displayed_at = datetime(2026, 12, 25, 9, 5, tzinfo=UTC)
    displayed = _customer_message_view(
        display_state="DISPLAYED",
        displayed_at=displayed_at,
    )
    assert displayed.displayed_at == displayed_at

    with pytest.raises(ValueError):
        _customer_message_view(display_state="DISPLAYED")
    with pytest.raises(ValueError):
        _customer_message_view(
            display_state="AVAILABLE",
            displayed_at=displayed_at,
        )


def test_versioned_customer_hmac_digest_includes_all_retained_versions() -> None:
    resolver = MappingCustomerHmacKeyResolver(
        {
            1: CustomerHmacKeyMaterial(1, b"customer-message-old-key-material-0000000"),
            2: CustomerHmacKeyMaterial(2, b"customer-message-new-key-material-0000000"),
        },
        current_version=2,
    )
    digester = VersionedCustomerMessageKeyDigester(resolver)
    key = digester.digest(
        tenant_id=uuid4(),
        customer_reference_id=uuid4(),
        operation_namespace="customer-message",
        raw_key="retained-version-replay-key-000000000000",
    )

    assert key.key_version == 2
    assert tuple(version for version, _ in key.candidate_digests) == (2, 1)
    assert key.key_digest == key.candidate_digests[0][1]
    assert all(len(digest) == 32 for _, digest in key.candidate_digests)


def test_render_ack_passes_all_retained_key_versions_to_persistence(
    identity: CustomerSessionContext,
) -> None:
    resolver = MappingCustomerHmacKeyResolver(
        {
            1: CustomerHmacKeyMaterial(1, b"customer-message-old-key-material-0000000"),
            2: CustomerHmacKeyMaterial(2, b"customer-message-new-key-material-0000000"),
        },
        current_version=2,
    )
    persistence = FakePersistence()
    service = CustomerChatService(
        persistence,
        VersionedCustomerMessageKeyDigester(resolver),
    )
    message_id = uuid4()

    service.acknowledge_rendered_message(
        context=identity,
        message_id=message_id,
        idempotency_key="render-rotation-key-000000000000000000",
        request_id="render-rotation-request",
    )

    candidates = persistence.render_acks[0][-1]
    assert tuple(version for version, _ in candidates) == (2, 1)
    assert all(len(digest) == 32 for _, digest in candidates)
