"""PostgreSQL-backed contract tests for operator takeover/release HTTP routes."""

from __future__ import annotations

import secrets
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.engine import Engine
from pydantic import SecretStr
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.operator_auth import OperatorPermission, OperatorPrincipal, get_current_operator
from app.db.models import (
    Action,
    AuditEvent,
    Brand,
    Conversation,
    HumanIntervention,
    NdrEvent,
    Shipment,
    Tenant,
)
from app.db.session import build_engine, get_operator_session, set_tenant_context
from app.domain.enums import ActionStatus, ActionType, ConversationStatus
from app.main import create_app


_TEST_AUTH_SECRET = SecretStr("operator-route-test-auth-secret-minimum-32-bytes")
_TEST_IDEMPOTENCY_SECRET = SecretStr(
    "operator-route-test-idempotency-hmac-secret-32-bytes"
)


@dataclass(frozen=True, slots=True)
class OwnershipScenario:
    tenant_id: UUID
    shipment_id: UUID
    conversation_id: UUID


@pytest.fixture(scope="module")
def postgres_engine() -> Engine:
    engine = build_engine(get_settings().database_url)
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception as exc:
        engine.dispose()
        if get_settings().app_env == "test" and __import__("os").environ.get(
            "RELAYX_REQUIRE_POSTGRES_TESTS"
        ) == "1":
            pytest.fail(f"PostgreSQL contract tests are required but DB is unavailable: {exc}")
        pytest.skip(f"PostgreSQL contract database unavailable: {exc}")
    yield engine
    engine.dispose()


def _new_key() -> str:
    return secrets.token_urlsafe(32)


def _principal(
    tenant_id: UUID,
    *,
    subject: str = "operator-route-test",
    permissions: frozenset[OperatorPermission] | None = None,
) -> OperatorPrincipal:
    return OperatorPrincipal(
        tenant_id=tenant_id,
        subject=subject,
        permissions=permissions
        or frozenset(
            {
                OperatorPermission.CONVERSATION_TAKEOVER,
                OperatorPermission.CONVERSATION_RELEASE,
            }
        ),
        expires_at=datetime.now(UTC) + timedelta(hours=1),
        issuer="https://identity.example.test/",
    )


def _seed_scenario(engine: Engine) -> OwnershipScenario:
    tenant_id, brand_id, shipment_id, ndr_event_id, conversation_id = (
        uuid4(),
        uuid4(),
        uuid4(),
        uuid4(),
        uuid4(),
    )
    now = datetime.now(UTC)
    with Session(engine, expire_on_commit=False) as session, session.begin():
        set_tenant_context(session, tenant_id)
        session.add(
            Tenant(
                id=tenant_id,
                name=f"operator-route-tenant-{tenant_id}",
                tms_secret_ref="secret://synthetic-test-only",
                config={"tms_writes_enabled": False},
            )
        )
        session.flush()
        session.add(
            Brand(
                id=brand_id,
                tenant_id=tenant_id,
                name=f"operator-route-brand-{brand_id}",
                allowed_actions=[ActionType.REATTEMPT.value],
                supported_languages=["en", "hi", "hinglish", "ta"],
                config={},
            )
        )
        session.flush()
        session.add(
            Shipment(
                id=shipment_id,
                tenant_id=tenant_id,
                brand_id=brand_id,
                awb_ciphertext=b"synthetic-encrypted-awb",
                awb_lookup_hmac=uuid4().bytes * 2,
                tms_status="NDR",
                currency="INR",
            )
        )
        session.flush()
        session.add(
            NdrEvent(
                id=ndr_event_id,
                tenant_id=tenant_id,
                shipment_id=shipment_id,
                external_ndr_id=None,
                dedupe_fingerprint=uuid4().bytes * 2,
                fingerprint_key_version=1,
                reason_code="CUSTOMER_UNAVAILABLE",
                courier_remark_redacted=None,
                attempt_no=1,
                attempted_at=now,
                occurred_at=now,
                source="POLL",
                payload_hash=b"r" * 64,
            )
        )
        session.flush()
        session.add(
            Conversation(
                id=conversation_id,
                tenant_id=tenant_id,
                shipment_id=shipment_id,
                ndr_event_id=ndr_event_id,
                status=ConversationStatus.HUMAN_QUEUE.value,
                human_owner_id=None,
                reminder_count=0,
            )
        )
    return OwnershipScenario(
        tenant_id=tenant_id,
        shipment_id=shipment_id,
        conversation_id=conversation_id,
    )


def _make_client(
    engine: Engine,
    principal: OperatorPrincipal,
) -> TestClient:
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url=get_settings().database_url,
        auth_jwt_secret=_TEST_AUTH_SECRET,
        operator_jwks_url="https://identity.example.test/jwks",
        operator_jwt_issuer="https://identity.example.test/",
        operator_jwt_audience="relayx-api",
        operator_idempotency_hmac_secret=_TEST_IDEMPOTENCY_SECRET,
    )
    app = create_app(settings)

    def current_operator() -> OperatorPrincipal:
        return principal

    def operator_session():
        with Session(engine, expire_on_commit=False) as session, session.begin():
            set_tenant_context(session, principal.tenant_id)
            yield session

    app.dependency_overrides[get_current_operator] = current_operator
    app.dependency_overrides[get_operator_session] = operator_session
    return TestClient(app)


def _add_human_review_action(
    engine: Engine,
    scenario: OwnershipScenario,
) -> None:
    with Session(engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        session.add(
            Action(
                tenant_id=scenario.tenant_id,
                shipment_id=scenario.shipment_id,
                conversation_id=scenario.conversation_id,
                action_type=ActionType.REATTEMPT.value,
                idempotency_key=f"operator-route-action-{uuid4()}",
                payload_hash=b"a" * 64,
                payload_ciphertext=b"synthetic-ciphertext",
                payload_key_ref="kms://synthetic-test-ref",
                authorization_evidence_redacted={"policy_passed": True},
                authorized_by="synthetic-test-principal",
                policy_version="test-policy-v1",
                status=ActionStatus.HUMAN_REVIEW.value,
            )
        )


def test_takeover_release_and_original_takeover_replay_are_stable(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    principal = _principal(scenario.tenant_id)
    takeover_key = _new_key()
    release_key = _new_key()

    with _make_client(postgres_engine, principal) as client:
        takeover = client.post(
            f"/api/v1/ops/conversations/{scenario.conversation_id}/takeover",
            headers={"Idempotency-Key": takeover_key},
            json={"reason": "CUSTOMER_REQUEST"},
        )
        assert takeover.status_code == 200
        takeover_body = takeover.json()
        assert takeover_body["conversation"]["status"] == "HUMAN_ACTIVE"
        assert takeover_body["conversation"]["human_owner"]["operator_ref"] == "current_operator"
        assert takeover_body["intervention"]["status"] == "ACTIVE"
        assert takeover_body["intervention"]["reason_code"] == "CUSTOMER_REQUEST"
        assert takeover_body["intervention"]["released_at"] is None

        release = client.post(
            f"/api/v1/ops/conversations/{scenario.conversation_id}/release",
            headers={"Idempotency-Key": release_key},
            json={"reason": "OPERATOR_RELEASED"},
        )
        assert release.status_code == 200
        release_body = release.json()
        assert release_body["conversation"]["status"] == "ACTIVE"
        assert release_body["conversation"]["human_owner"] is None
        assert release_body["intervention"]["status"] == "RELEASED"
        assert release_body["intervention"]["reason_code"] == "OPERATOR_RELEASED"
        assert release_body["intervention"]["released_at"] is not None

        replay = client.post(
            f"/api/v1/ops/conversations/{scenario.conversation_id}/takeover",
            headers={"Idempotency-Key": takeover_key},
            json={"reason": "CUSTOMER_REQUEST"},
        )
        assert replay.status_code == 200
        replay_body = replay.json()
        assert replay_body["conversation"]["status"] == takeover_body["conversation"]["status"]
        assert replay_body["intervention"] == takeover_body["intervention"]
        assert replay_body["conversation"]["human_owner"] == takeover_body["conversation"]["human_owner"]
        assert replay_body["request_id"] != takeover_body["request_id"]

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        conversation = session.get(Conversation, scenario.conversation_id)
        interventions = list(
            session.scalars(
                select(HumanIntervention).where(
                    HumanIntervention.tenant_id == scenario.tenant_id,
                    HumanIntervention.conversation_id == scenario.conversation_id,
                )
            ).all()
        )
        audits = list(
            session.scalars(
                select(AuditEvent).where(
                    AuditEvent.tenant_id == scenario.tenant_id,
                    AuditEvent.entity_id == scenario.conversation_id,
                    AuditEvent.event_type.in_(
                        ["CONVERSATION_TAKEOVER", "CONVERSATION_RELEASE"]
                    ),
                )
            ).all()
        )
        assert conversation is not None
        assert conversation.status == ConversationStatus.ACTIVE.value
        assert conversation.human_owner_id is None
        assert len(interventions) == 1
        assert interventions[0].status == "RELEASED"
        assert len(audits) == 2


def test_same_key_with_changed_payload_returns_idempotency_conflict(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    key = _new_key()
    with _make_client(postgres_engine, _principal(scenario.tenant_id)) as client:
        first = client.post(
            f"/api/v1/ops/conversations/{scenario.conversation_id}/takeover",
            headers={"Idempotency-Key": key},
            json={"reason": "CUSTOMER_REQUEST"},
        )
        changed = client.post(
            f"/api/v1/ops/conversations/{scenario.conversation_id}/takeover",
            headers={"Idempotency-Key": key},
            json={"reason": "LOW_CONFIDENCE"},
        )
    assert first.status_code == 200
    assert changed.status_code == 409
    assert changed.json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"


def test_missing_idempotency_key_and_missing_permission_fail_closed(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    no_key_client = _make_client(postgres_engine, _principal(scenario.tenant_id))
    with no_key_client:
        response = no_key_client.post(
            f"/api/v1/ops/conversations/{scenario.conversation_id}/takeover",
            json={"reason": "CUSTOMER_REQUEST"},
        )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_REQUEST"

    no_permission = _principal(
        scenario.tenant_id,
        permissions=frozenset({OperatorPermission.QUEUE_READ}),
    )
    with _make_client(postgres_engine, no_permission) as client:
        response = client.post(
            f"/api/v1/ops/conversations/{scenario.conversation_id}/takeover",
            headers={"Idempotency-Key": _new_key()},
            json={"reason": "CUSTOMER_REQUEST"},
        )
    assert response.status_code == 403


def test_release_conflict_for_unresolved_action_is_replayed_safely(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    principal = _principal(scenario.tenant_id)
    takeover_key = _new_key()
    release_key = _new_key()
    with _make_client(postgres_engine, principal) as client:
        takeover = client.post(
            f"/api/v1/ops/conversations/{scenario.conversation_id}/takeover",
            headers={"Idempotency-Key": takeover_key},
            json={"reason": "CUSTOMER_REQUEST"},
        )
        assert takeover.status_code == 200

        _add_human_review_action(postgres_engine, scenario)
        release = client.post(
            f"/api/v1/ops/conversations/{scenario.conversation_id}/release",
            headers={"Idempotency-Key": release_key},
            json={"reason": "OPERATOR_RELEASED"},
        )
        replay = client.post(
            f"/api/v1/ops/conversations/{scenario.conversation_id}/release",
            headers={"Idempotency-Key": release_key},
            json={"reason": "OPERATOR_RELEASED"},
        )
    assert release.status_code == 409
    assert release.json()["error"]["code"] == "ACTION_REQUIRES_HUMAN_REVIEW"
    assert replay.status_code == 409
    assert replay.json()["error"]["code"] == "ACTION_REQUIRES_HUMAN_REVIEW"


def test_concurrent_same_key_http_requests_create_one_intervention(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    principal = _principal(scenario.tenant_id)
    key = _new_key()
    barrier = Barrier(2)
    with _make_client(postgres_engine, principal) as client:
        def submit():
            barrier.wait(timeout=10)
            return client.post(
                f"/api/v1/ops/conversations/{scenario.conversation_id}/takeover",
                headers={"Idempotency-Key": key},
                json={"reason": "CUSTOMER_REQUEST"},
            )

        with ThreadPoolExecutor(max_workers=2) as executor:
            responses = list(executor.map(lambda _: submit(), range(2)))

    assert [response.status_code for response in responses] == [200, 200]
    bodies = [response.json() for response in responses]
    assert bodies[0]["conversation"]["id"] == bodies[1]["conversation"]["id"]
    assert bodies[0]["intervention"]["id"] == bodies[1]["intervention"]["id"]
    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, scenario.tenant_id)
        count = session.scalar(
            select(func.count(HumanIntervention.id)).where(
                HumanIntervention.tenant_id == scenario.tenant_id,
                HumanIntervention.conversation_id == scenario.conversation_id,
            )
        )
        audit_count = session.scalar(
            select(func.count(AuditEvent.id)).where(
                AuditEvent.tenant_id == scenario.tenant_id,
                AuditEvent.entity_id == scenario.conversation_id,
                AuditEvent.event_type == "CONVERSATION_TAKEOVER",
            )
        )
        assert count == 1
        assert audit_count == 1


def test_tenant_scope_hides_other_tenant_conversations(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    other_tenant_id = uuid4()
    principal = _principal(other_tenant_id)
    with _make_client(postgres_engine, principal) as client:
        response = client.post(
            f"/api/v1/ops/conversations/{scenario.conversation_id}/takeover",
            headers={"Idempotency-Key": _new_key()},
            json={"reason": "CUSTOMER_REQUEST"},
        )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_invalid_request_values_are_not_echoed_in_validation_errors(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    with _make_client(postgres_engine, _principal(scenario.tenant_id)) as client:
        response = client.post(
            f"/api/v1/ops/conversations/{scenario.conversation_id}/takeover",
            headers={"Idempotency-Key": _new_key()},
            json={"reason": "PRIVATE-CUSTOMER-PAYLOAD", "unexpected": "PRIVATE-EXTRA-FIELD"},
        )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "POLICY_VALIDATION_FAILED"
    assert "PRIVATE-CUSTOMER-PAYLOAD" not in response.text
    assert "PRIVATE-EXTRA-FIELD" not in response.text

def test_operator_ownership_routes_have_strict_openapi_request_contract(
    postgres_engine: Engine,
) -> None:
    scenario = _seed_scenario(postgres_engine)
    with _make_client(
        postgres_engine,
        _principal(scenario.tenant_id),
    ) as client:
        schema = client.get("/openapi.json").json()
    paths = schema["paths"]
    takeover = paths[f"/api/v1/ops/conversations/{{conversation_id}}/takeover"]["post"]
    release = paths[f"/api/v1/ops/conversations/{{conversation_id}}/release"]["post"]
    for operation in (takeover, release):
        parameters = {item["name"]: item for item in operation["parameters"]}
        assert parameters["Idempotency-Key"]["required"] is True
        request_schema = operation["requestBody"]["content"]["application/json"]["schema"]
        assert request_schema["additionalProperties"] is False
    assert "CUSTOMER_REQUEST" in str(takeover)
    assert "OPERATOR_RELEASED" in str(release)
