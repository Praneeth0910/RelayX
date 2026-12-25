"""Route contract tests using injected session/persistence fakes (no DB or provider calls)."""

import hashlib
import hmac
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from app.api.routes.customer_web_chat import CUSTOMER_SESSION_COOKIE, router
from app.core.customer_origin import CustomerOriginPolicy
from app.domain.customer_chat_contracts import (
    CustomerGrantExchangeResult,
    CustomerProposalConfirmation,
)
from app.schemas.customer_chat import (
    CustomerConversationResponse,
    CustomerMessageQueuedResponse,
    CustomerProposalConfirmationResponse,
    CustomerRenderAckResponse,
)
from app.services.customer_chat import (
    CustomerChatService,
    CustomerIdempotencyKey,
    CustomerMessageCommand,
    CustomerSessionContext,
)
from fastapi import FastAPI
from fastapi.testclient import TestClient


class FakeSessionProvider:
    def __init__(self) -> None:
        now = datetime.now(UTC)
        absolute = now + timedelta(hours=8)
        self.context = CustomerSessionContext(
            tenant_id=uuid4(),
            customer_reference_id=uuid4(),
            conversation_id=uuid4(),
            session_id=uuid4(),
            session_token_digest=hashlib.sha256(
                b"opaque-test-customer-session-cookie-value"
            ).digest(),
            idle_expires_at=now + timedelta(minutes=30),
            absolute_expires_at=absolute,
            csrf_version=1,
            csrf_key_version=1,
        )
        self.cookie_value = "opaque-test-customer-session-cookie-value"
        self.exchanges = 0
        self.resolve_calls = 0
        self.rotations = 0
        self._csrf = "csrf-token-version-1-" + ("c" * 40)

    def exchange_grant(self, raw_token: str, *, now: datetime):
        self.exchanges += 1
        if raw_token != "g" * 48:
            return None
        return CustomerGrantExchangeResult(context=self.context, cookie_value=self.cookie_value)

    def resolve_session(self, cookie_value: str | None, *, now: datetime, touch_idle: bool):
        self.resolve_calls += 1
        if cookie_value != self.cookie_value or now >= self.context.expires_at:
            return None
        if touch_idle:
            self.context = replace(
                self.context,
                idle_expires_at=min(
                    now + timedelta(minutes=30),
                    self.context.absolute_expires_at,
                ),
            )
        return self.context

    def current_csrf_token(self, context: CustomerSessionContext) -> str:
        assert context.session_id == self.context.session_id
        return self._csrf

    def validate_csrf_token(self, context: CustomerSessionContext, supplied_token: str) -> bool:
        return context.session_id == self.context.session_id and hmac.compare_digest(
            self._csrf, supplied_token
        )

    def rotate_csrf_token(
        self, context: CustomerSessionContext, *, supplied_token: str, now: datetime
    ):
        del now
        if not self.validate_csrf_token(context, supplied_token):
            return None
        self.rotations += 1
        self.context = replace(self.context, csrf_version=self.context.csrf_version + 1)
        self._csrf = f"csrf-token-version-{self.context.csrf_version}-" + ("c" * 40)
        return self.context


class FakeKeyDigester:
    def digest(self, *, tenant_id, customer_reference_id, operation_namespace, raw_key):
        scope = f"{tenant_id}:{customer_reference_id}:{operation_namespace}".encode()
        digest = hmac.new(
            b"route-test-key-never-prod", scope + raw_key.encode(), hashlib.sha256
        ).digest()
        return CustomerIdempotencyKey(
            key_version=1,
            key_digest=digest,
            candidate_digests=((1, digest),),
        )


class FakePersistence:
    def __init__(self) -> None:
        self.accepted: list[CustomerMessageCommand] = []
        self.stops: list[CustomerMessageCommand] = []
        self.acks: list[tuple] = []
        self.ack_key_candidates: list[tuple[tuple[int, bytes], ...]] = []
        self.confirmations: list[dict] = []
        self.confirmation_request_id: str | None = None
        self.pending_proposal = None

    def accept_customer_message(
        self, *, context: CustomerSessionContext, command: CustomerMessageCommand
    ):
        self.accepted.append(command)
        return CustomerMessageQueuedResponse(
            message_id=uuid4(), status="QUEUED", request_id=command.request_id
        )

    def record_customer_stop(
        self, *, context: CustomerSessionContext, command: CustomerMessageCommand
    ):
        self.stops.append(command)
        return CustomerMessageQueuedResponse(
            message_id=uuid4(), status="QUEUED", request_id=command.request_id
        )

    def record_render_ack(
        self,
        *,
        context,
        message_id,
        operation_namespace,
        key_version,
        key_digest,
        key_candidates=(),
        request_id,
        now,
    ):
        self.acks.append(
            (context, message_id, operation_namespace, key_version, key_digest, request_id, now)
        )
        self.ack_key_candidates.append(key_candidates)
        return CustomerRenderAckResponse(
            message_id=message_id, status="DISPLAYED", displayed_at=now, request_id=request_id
        )

    def confirm_customer_proposal(
        self,
        *,
        context,
        proposal_id,
        operation_namespace,
        key_version,
        key_digest,
        key_candidates=(),
        request_hash,
        request_id,
        now,
    ):
        self.confirmations.append(
            {
                "context": context,
                "proposal_id": proposal_id,
                "operation_namespace": operation_namespace,
                "key_version": key_version,
                "key_digest": key_digest,
                "key_candidates": key_candidates,
                "request_hash": request_hash,
                "request_id": request_id,
                "now": now,
            }
        )
        return CustomerProposalConfirmation(
            proposal_id=proposal_id,
            action_id=uuid4(),
            outbox_id=uuid4(),
            status="CONFIRMED",
            confirmed_at=now,
            replayed=False,
            request_id=self.confirmation_request_id or request_id,
        )

    def get_customer_conversation(self, *, context, request_id):
        return CustomerConversationResponse(
            conversation={
                "id": context.conversation_id,
                "status": "ACTIVE",
                "language": "en",
                "script": "LATIN",
                "started_at": datetime(2026, 12, 25, tzinfo=UTC),
                "last_message_at": None,
                "opted_out": False,
                "pending_prompt": None,
                "pending_proposal": self.pending_proposal,
            },
            messages=[],
            request_id=request_id,
        )


def _client():
    app = FastAPI()

    @app.middleware("http")
    async def add_test_request_id(request, call_next):
        # Mirror create_app's request-correlation middleware so service calls
        # receive the same non-empty request ID as production traffic.
        request.state.request_id = "test-customer-chat-request"
        return await call_next(request)

    app.include_router(router)
    provider = FakeSessionProvider()
    persistence = FakePersistence()
    app.state.customer_session_provider = provider
    app.state.customer_chat_service = CustomerChatService(persistence, FakeKeyDigester())
    app.state.customer_origin_policy = CustomerOriginPolicy(
        ["https://testserver"],
        app_env="test",
    )
    return TestClient(app, base_url="https://testserver"), provider, persistence


def _post(client: TestClient, path: str, **kwargs):
    headers = dict(kwargs.pop("headers", {}) or {})
    headers.setdefault("Origin", "https://testserver")
    return client.post(path, headers=headers, **kwargs)


def _exchange(client: TestClient):
    response = _post(
        client,
        "/api/v1/customer/session/exchange",
        json={"token": "g" * 48},
    )
    assert response.status_code == 200, response.text
    return response


def test_grant_exchange_sets_httponly_secure_cookie_and_returns_effective_expiry():
    client, provider, _persistence = _client()
    response = _exchange(client)
    assert response.json()["conversation_id"] == str(provider.context.conversation_id)
    expires_at = datetime.fromisoformat(response.json()["expires_at"].replace("Z", "+00:00"))
    assert expires_at == provider.context.expires_at
    cookie = response.headers["set-cookie"].lower()
    assert CUSTOMER_SESSION_COOKIE in response.headers["set-cookie"]
    assert "httponly" in cookie and "secure" in cookie and "samesite=lax" in cookie


def test_get_session_returns_stable_derived_csrf_and_explicit_expiry_metadata():
    client, provider, _persistence = _client()
    _exchange(client)
    first = client.get("/api/v1/customer/session")
    second = client.get("/api/v1/customer/session")
    assert first.status_code == 200
    assert first.json()["csrf_token"] == second.json()["csrf_token"]
    first_idle = datetime.fromisoformat(first.json()["idle_expires_at"].replace("Z", "+00:00"))
    second_idle = datetime.fromisoformat(second.json()["idle_expires_at"].replace("Z", "+00:00"))
    second_absolute = datetime.fromisoformat(
        second.json()["absolute_expires_at"].replace("Z", "+00:00")
    )
    second_csrf_expiry = datetime.fromisoformat(
        second.json()["csrf_expires_at"].replace("Z", "+00:00")
    )
    assert first_idle <= second_idle == provider.context.idle_expires_at
    assert second_absolute == provider.context.absolute_expires_at
    assert second_csrf_expiry == provider.context.absolute_expires_at
    assert second_idle <= second_absolute


def test_valid_message_activity_slides_idle_cookie_but_never_exceeds_absolute_expiry():
    client, provider, _persistence = _client()
    _exchange(client)
    csrf = client.get("/api/v1/customer/session").json()["csrf_token"]
    now = datetime.now(UTC)
    absolute = now + timedelta(minutes=12)
    provider.context = replace(
        provider.context,
        idle_expires_at=now + timedelta(minutes=1),
        absolute_expires_at=absolute,
    )

    response = _post(
        client,
        "/api/v1/customer/conversation/messages",
        json={"text": "hello"},
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "m" * 40},
    )

    assert response.status_code == 202, response.text
    assert provider.context.idle_expires_at == absolute
    assert response.headers.get("set-cookie")
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "secure" in cookie and "samesite=lax" in cookie
    assert "max-age=" in cookie and "expires=" in cookie


def test_invalid_csrf_does_not_extend_idle_session_or_refresh_cookie():
    client, provider, _persistence = _client()
    _exchange(client)
    now = datetime.now(UTC)
    idle_deadline = now + timedelta(minutes=2)
    provider.context = replace(provider.context, idle_expires_at=idle_deadline)

    response = _post(
        client,
        "/api/v1/customer/conversation/messages",
        json={"text": "hello"},
        headers={"X-CSRF-Token": "stale-csrf-token", "Idempotency-Key": "m" * 40},
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "CSRF_TOKEN_INVALID"
    assert provider.context.idle_expires_at == idle_deadline
    assert "set-cookie" not in response.headers


def test_idle_expired_customer_session_is_rejected():
    client, provider, _persistence = _client()
    _exchange(client)
    provider.context = replace(
        provider.context,
        idle_expires_at=datetime.now(UTC) - timedelta(seconds=1),
    )

    response = client.get("/api/v1/customer/session")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "CUSTOMER_SESSION_EXPIRED"


def test_explicit_csrf_rotation_immediately_invalidates_previous_token():
    client, provider, _persistence = _client()
    _exchange(client)
    old = client.get("/api/v1/customer/session").json()["csrf_token"]
    rotated = _post(
        client,
        "/api/v1/customer/session/csrf/rotate",
        headers={"X-CSRF-Token": old},
    )
    assert rotated.status_code == 200, rotated.text
    assert rotated.json()["csrf_token"] != old
    assert provider.rotations == 1
    rejected = _post(
        client,
        "/api/v1/customer/conversation/messages",
        json={"text": "hello"},
        headers={"X-CSRF-Token": old, "Idempotency-Key": "k" * 40},
    )
    assert rejected.status_code == 403
    accepted = _post(
        client,
        "/api/v1/customer/conversation/messages",
        json={"text": "hello"},
        headers={"X-CSRF-Token": rotated.json()["csrf_token"], "Idempotency-Key": "k" * 40},
    )
    assert accepted.status_code == 202


def test_message_submit_requires_session_csrf_and_idempotency_and_returns_queued():
    client, provider, persistence = _client()
    _exchange(client)
    csrf = client.get("/api/v1/customer/session").json()["csrf_token"]
    missing = _post(client, "/api/v1/customer/conversation/messages", json={"text": "hello"})
    assert missing.status_code == 403
    accepted = _post(
        client,
        "/api/v1/customer/conversation/messages",
        json={"text": "hello", "language_hint": "en"},
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "m" * 40},
    )
    assert accepted.status_code == 202, accepted.text
    assert accepted.json()["status"] == "QUEUED"
    assert len(persistence.accepted) == 1
    assert len(persistence.accepted[0].key_digest) == 32
    assert not hasattr(persistence.accepted[0], "idempotency_key")


def test_stop_uses_same_message_idempotency_namespace_and_has_no_outbound_reply():
    client, _provider, persistence = _client()
    _exchange(client)
    csrf = client.get("/api/v1/customer/session").json()["csrf_token"]
    stopped = _post(
        client,
        "/api/v1/customer/conversation/messages",
        json={"text": "STOP"},
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "s" * 40},
    )
    assert stopped.status_code == 202
    assert stopped.json()["status"] == "QUEUED"
    assert len(persistence.stops) == 1
    assert persistence.stops[0].operation_namespace == "customer-message"
    assert persistence.accepted == []


def test_render_ack_is_session_csrf_and_message_bound():
    client, _provider, persistence = _client()
    _exchange(client)
    csrf = client.get("/api/v1/customer/session").json()["csrf_token"]
    message_id = uuid4()
    ack = _post(
        client,
        f"/api/v1/customer/conversation/messages/{message_id}/render-ack",
        json={},
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "a" * 40},
    )
    assert ack.status_code == 200, ack.text
    assert ack.json()["status"] == "DISPLAYED"
    assert persistence.acks[0][1] == message_id
    assert persistence.ack_key_candidates == [((1, persistence.acks[0][4]),)]


def test_missing_session_fails_closed_with_sanitized_error():
    client, _provider, _persistence = _client()
    response = client.get("/api/v1/customer/session")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "CUSTOMER_SESSION_EXPIRED"


def test_explicit_proposal_confirmation_requires_session_csrf_and_idempotency():
    client, _provider, persistence = _client()
    _exchange(client)
    csrf = client.get("/api/v1/customer/session").json()["csrf_token"]
    proposal_id = uuid4()
    persistence.confirmation_request_id = "persisted-original-confirmation-request"
    path = f"/api/v1/customer/conversation/proposals/{proposal_id}/confirm"

    missing_csrf = _post(
        client,
        path,
        headers={"Idempotency-Key": "p" * 40},
    )
    assert missing_csrf.status_code == 403
    assert persistence.confirmations == []

    confirmed = _post(
        client,
        path,
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "p" * 40},
    )
    assert confirmed.status_code == 200, confirmed.text
    payload = confirmed.json()
    assert payload["proposal_id"] == str(proposal_id)
    assert payload["status"] == "CONFIRMED"
    assert payload["replayed"] is False
    assert payload["request_id"] == "persisted-original-confirmation-request"
    assert "action_id" not in payload
    assert "outbox_id" not in payload
    assert isinstance(
        CustomerProposalConfirmationResponse.model_validate(payload),
        CustomerProposalConfirmationResponse,
    )

    assert len(persistence.confirmations) == 1
    command = persistence.confirmations[0]
    assert command["proposal_id"] == proposal_id
    assert command["operation_namespace"] == "customer-proposal-confirm"
    assert command["key_version"] == 1
    assert len(command["key_digest"]) == 32
    assert command["key_candidates"] == ((1, command["key_digest"]),)
    assert len(command["request_hash"]) == 32
    assert command["request_id"]
    assert command["now"].tzinfo is not None


def test_proposal_confirmation_rejects_missing_idempotency_key_without_persisting():
    client, _provider, persistence = _client()
    _exchange(client)
    csrf = client.get("/api/v1/customer/session").json()["csrf_token"]
    response = _post(
        client,
        f"/api/v1/customer/conversation/proposals/{uuid4()}/confirm",
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "IDEMPOTENCY_KEY_REQUIRED"
    assert persistence.confirmations == []


def test_all_unsafe_mutations_reject_missing_duplicate_and_disallowed_origin_before_side_effects() -> (
    None
):
    """Origin is checked before consuming grants, resolving sessions, CSRF or persistence."""

    def origin_headers(mode: str, base: dict[str, str] | None = None):
        pairs = list((base or {}).items())
        if mode == "missing":
            return pairs
        encoded_pairs = [(key.encode("ascii"), value.encode("ascii")) for key, value in pairs]
        if mode == "duplicate":
            return [
                (b"origin", b"https://testserver"),
                (b"origin", b"https://evil.example.test"),
                *encoded_pairs,
            ]
        return [(b"origin", b"https://evil.example.test"), *encoded_pairs]

    modes = ("missing", "duplicate", "disallowed")
    for mode in modes:
        client, provider, _persistence = _client()
        try:
            response = client.post(
                "/api/v1/customer/session/exchange",
                json={"token": "g" * 48},
                headers=origin_headers(mode),
            )
            assert response.status_code == 403
            assert "evil.example.test" not in response.text
            assert provider.exchanges == 0
            assert provider.resolve_calls == 0
        finally:
            client.close()

    csrf = "csrf-token-version-1-" + ("c" * 40)
    scenarios = (
        (
            "/api/v1/customer/session/csrf/rotate",
            None,
            {"X-CSRF-Token": csrf},
        ),
        (
            "/api/v1/customer/conversation/messages",
            {"text": "hello"},
            {"X-CSRF-Token": csrf, "Idempotency-Key": "m" * 40},
        ),
        (
            f"/api/v1/customer/conversation/messages/{uuid4()}/render-ack",
            {},
            {"X-CSRF-Token": csrf, "Idempotency-Key": "a" * 40},
        ),
        (
            f"/api/v1/customer/conversation/proposals/{uuid4()}/confirm",
            None,
            {"X-CSRF-Token": csrf, "Idempotency-Key": "p" * 40},
        ),
    )
    for mode in modes:
        for path, payload, base_headers in scenarios:
            client, provider, persistence = _client()
            try:
                _exchange(client)
                provider.resolve_calls = 0
                response = client.post(
                    path,
                    json=payload,
                    headers=origin_headers(mode, base_headers),
                )
                assert response.status_code == 403
                assert "evil.example.test" not in response.text
                assert provider.resolve_calls == 0
                assert provider.rotations == 0
                assert persistence.accepted == []
                assert persistence.stops == []
                assert persistence.acks == []
                assert persistence.confirmations == []
            finally:
                client.close()


def test_conversation_read_returns_session_bound_opaque_pending_proposal() -> None:
    client, provider, persistence = _client()
    _exchange(client)
    expires_at = datetime.now(UTC) + timedelta(minutes=15)
    proposal_id = uuid4()
    persistence.pending_proposal = {
        "proposal_id": proposal_id,
        "status": "PENDING",
        "expires_at": expires_at,
    }

    response = client.get("/api/v1/customer/conversation")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["conversation"]["id"] == str(provider.context.conversation_id)
    assert payload["conversation"]["pending_proposal"] == {
        "proposal_id": str(proposal_id),
        "status": "PENDING",
        "expires_at": expires_at.isoformat().replace("+00:00", "Z"),
    }
    assert "date" not in payload["conversation"]["pending_proposal"]
    assert "slot" not in payload["conversation"]["pending_proposal"]
