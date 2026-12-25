"""Unit and PostgreSQL platform tests for the operator-request idempotency store."""

from __future__ import annotations

import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier, Event
from time import monotonic, sleep
from uuid import UUID, uuid4

import pytest
from pydantic import SecretStr, ValidationError
from sqlalchemy import delete, func, insert, select, text, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError, ProgrammingError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.operator_auth import OperatorPermission, OperatorPrincipal
from app.core.operator_idempotency import (
    InvalidIdempotencyKeyError,
    OperatorIdempotencyError,
    OperatorIdempotencyOperation,
    OperatorIdempotencyOutcome,
    OperatorIdempotencyStateError,
    begin_operator_idempotency,
    cleanup_expired_operator_idempotency,
    complete_operator_idempotency,
    compute_canonical_request_hash,
    compute_idempotency_key_digest,
    normalize_idempotency_key,
    sanitize_replay_projection,
)
from app.db.models import (
    Brand,
    Conversation,
    HumanIntervention,
    NdrEvent,
    OperatorRequestIdempotency,
    Shipment,
    Tenant,
)
from app.db.session import build_engine, set_tenant_context
from app.domain.enums import ConversationStatus
from app.services.conversations.human_ownership import (
    HumanTakeoverReason,
    takeover_conversation,
)

_TEST_HMAC_SECRET = SecretStr("test-operator-idempotency-hmac-secret-32chars-min")
_TEST_JWT_SECRET = "test-only-signing-secret-not-for-production-0001"


def _new_idempotency_key() -> str:
    """Generate the required 256-bit CSPRNG base64url idempotency token."""

    return secrets.token_urlsafe(32)


def _make_principal(
    tenant_id: UUID,
    subject: str = "op-user-1",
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
        expires_at=datetime.now(UTC) + timedelta(minutes=15),
        issuer="https://idp.example.test",
    )


# ---------------------------------------------------------------------------
# Pure unit tests (no PostgreSQL required)
# ---------------------------------------------------------------------------


def test_settings_reject_short_or_reused_idempotency_hmac_secret() -> None:
    with pytest.raises(ValidationError, match="at least 32"):
        Settings(
            auth_jwt_secret=SecretStr(_TEST_JWT_SECRET),
            operator_idempotency_hmac_secret=SecretStr("too-short"),
        )

    with pytest.raises(ValidationError, match="must not reuse AUTH_JWT_SECRET"):
        Settings(
            auth_jwt_secret=SecretStr(_TEST_JWT_SECRET),
            operator_idempotency_hmac_secret=SecretStr(_TEST_JWT_SECRET),
        )


def test_key_normalization_and_versioned_hmac_digest() -> None:
    with pytest.raises(InvalidIdempotencyKeyError):
        normalize_idempotency_key("short-key")

    key = _new_idempotency_key()
    d1 = compute_idempotency_key_digest(key, hmac_secret=_TEST_HMAC_SECRET, key_version=1)
    d2 = compute_idempotency_key_digest(key, hmac_secret=_TEST_HMAC_SECRET, key_version=2)

    assert len(d1) == 32
    assert len(d2) == 32
    assert d1 != d2
    assert key.encode("utf-8") not in d1


def test_canonical_request_hash_is_order_independent_and_operation_bound() -> None:
    h1 = compute_canonical_request_hash(
        operation=OperatorIdempotencyOperation.CONVERSATION_TAKEOVER,
        request_payload={"conversation_id": "abc", "reason": "escalation"},
    )
    h2 = compute_canonical_request_hash(
        operation=OperatorIdempotencyOperation.CONVERSATION_TAKEOVER,
        request_payload={"reason": "escalation", "conversation_id": "abc"},
    )
    h3 = compute_canonical_request_hash(
        operation=OperatorIdempotencyOperation.CONVERSATION_RELEASE,
        request_payload={"reason": "escalation", "conversation_id": "abc"},
    )

    assert h1 == h2
    assert h1 != h3


def test_sanitize_replay_projection_rejects_non_allowlisted_keys() -> None:
    clean = sanitize_replay_projection(
        {"operation": "conversation:takeover", "human_owned": True, "status": "HUMAN_QUEUE"}
    )
    assert clean["schema_version"] == 1

    with pytest.raises(OperatorIdempotencyError, match="non-allowlisted"):
        sanitize_replay_projection({"customer_phone": "+919999999999"})

    with pytest.raises(OperatorIdempotencyError, match="bounded string"):
        sanitize_replay_projection({"status": "X" * 81})

    with pytest.raises(OperatorIdempotencyError, match="must be a UUID"):
        sanitize_replay_projection({"conversation_id": {"customer_phone": "+919999999999"}})

    with pytest.raises(OperatorIdempotencyError, match="4 KiB"):
        sanitize_replay_projection({"outcome": "X" * 5000})


# ---------------------------------------------------------------------------
# PostgreSQL integration & concurrency tests
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def postgres_engine() -> Engine:
    engine = build_engine(get_settings().database_url)
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception as exc:
        engine.dispose()
        if (
            get_settings().app_env == "test"
            and os.environ.get("RELAYX_REQUIRE_POSTGRES_TESTS") == "1"
        ):
            pytest.fail(f"PostgreSQL platform tests are required but DB is unavailable: {exc}")
        pytest.skip(f"PostgreSQL platform database unavailable: {exc}")
    yield engine
    engine.dispose()


def _seed_conversation(engine: Engine) -> tuple[UUID, UUID]:
    tenant_id = uuid4()
    brand_id = uuid4()
    shipment_id = uuid4()
    ndr_id = uuid4()
    conversation_id = uuid4()

    with Session(engine) as session, session.begin():
        set_tenant_context(session, tenant_id)
        session.execute(
            insert(Tenant).values(
                id=tenant_id,
                name=f"idem-tenant-{tenant_id}",
                tms_secret_ref="secret://test-only",
            )
        )
        session.execute(
            insert(Brand).values(
                id=brand_id,
                tenant_id=tenant_id,
                name=f"idem-brand-{brand_id}",
                allowed_actions=[],
                supported_languages=["en"],
                config={},
            )
        )
        session.execute(
            insert(Shipment).values(
                id=shipment_id,
                tenant_id=tenant_id,
                brand_id=brand_id,
                awb_ciphertext=b"enc-test-awb",
                awb_lookup_hmac=os.urandom(64),
                tms_status="NDR",
                payment_mode="COD",
            )
        )
        now = datetime.now(UTC)
        session.execute(
            insert(NdrEvent).values(
                id=ndr_id,
                tenant_id=tenant_id,
                shipment_id=shipment_id,
                external_ndr_id=f"ndr-{ndr_id}",
                dedupe_fingerprint=os.urandom(64),
                reason_code="CUSTOMER_NOT_REACHABLE",
                attempt_no=1,
                attempted_at=now,
                occurred_at=now,
                source="WEBHOOK",
                payload_hash=os.urandom(64),
            )
        )
        session.execute(
            insert(Conversation).values(
                id=conversation_id,
                tenant_id=tenant_id,
                shipment_id=shipment_id,
                ndr_event_id=ndr_id,
                status=ConversationStatus.HUMAN_QUEUE.value,
                language="en",
                human_owner_id=None,
            )
        )

    return tenant_id, conversation_id


def test_same_key_same_payload_replays_and_executes_one_transition(
    postgres_engine: Engine,
) -> None:
    tenant_id, conversation_id = _seed_conversation(postgres_engine)
    principal = _make_principal(tenant_id, "op-replay-1")
    idem_key = _new_idempotency_key()
    payload = {
        "conversation_id": str(conversation_id),
        "reason": HumanTakeoverReason.LOW_CONFIDENCE.value,
    }

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, tenant_id)
        decision1 = begin_operator_idempotency(
            session,
            principal,
            operation=OperatorIdempotencyOperation.CONVERSATION_TAKEOVER,
            idempotency_key=idem_key,
            request_payload=payload,
            hmac_secret=_TEST_HMAC_SECRET,
        )
        assert decision1.outcome == OperatorIdempotencyOutcome.NEW
        assert decision1.reservation is not None

        result = takeover_conversation(
            session,
            principal,
            conversation_id=conversation_id,
            reason=HumanTakeoverReason.LOW_CONFIDENCE,
        )
        complete_operator_idempotency(
            session,
            decision1.reservation,
            status_code=200,
            projection={
                "operation": OperatorIdempotencyOperation.CONVERSATION_TAKEOVER.value,
                "conversation_id": str(result.conversation_id),
                "human_owned": True,
                "status": result.status.value,
            },
        )

    # Replay with exact same key and payload
    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, tenant_id)
        decision2 = begin_operator_idempotency(
            session,
            principal,
            operation=OperatorIdempotencyOperation.CONVERSATION_TAKEOVER,
            idempotency_key=idem_key,
            request_payload=payload,
            hmac_secret=_TEST_HMAC_SECRET,
        )
        assert decision2.outcome == OperatorIdempotencyOutcome.REPLAY
        assert decision2.response_status_code == 200
        assert decision2.response_version == 1
        assert decision2.response_projection == {
            "schema_version": 1,
            "operation": "conversation:takeover",
            "conversation_id": str(conversation_id),
            "human_owned": True,
            "status": ConversationStatus.HUMAN_ACTIVE.value,
        }

        intervention_count = session.scalar(
            select(func.count(HumanIntervention.id)).where(
                HumanIntervention.conversation_id == conversation_id
            )
        )
        assert intervention_count == 1


def test_same_key_different_payload_returns_typed_conflict(postgres_engine: Engine) -> None:
    tenant_id, conversation_id = _seed_conversation(postgres_engine)
    principal = _make_principal(tenant_id, "op-conflict-1")
    idem_key = _new_idempotency_key()

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, tenant_id)
        d1 = begin_operator_idempotency(
            session,
            principal,
            operation=OperatorIdempotencyOperation.CONVERSATION_TAKEOVER,
            idempotency_key=idem_key,
            request_payload={"conversation_id": str(conversation_id), "reason": "reason-A"},
            hmac_secret=_TEST_HMAC_SECRET,
        )
        assert d1.reservation is not None
        complete_operator_idempotency(
            session,
            d1.reservation,
            status_code=200,
            projection={"conversation_id": str(conversation_id), "human_owned": True},
        )

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, tenant_id)
        conflict = begin_operator_idempotency(
            session,
            principal,
            operation=OperatorIdempotencyOperation.CONVERSATION_TAKEOVER,
            idempotency_key=idem_key,
            request_payload={"conversation_id": str(conversation_id), "reason": "reason-B"},
            hmac_secret=_TEST_HMAC_SECRET,
        )
        assert conflict.outcome == OperatorIdempotencyOutcome.PAYLOAD_CONFLICT
        assert conflict.response_status_code == 409


def test_concurrent_same_key_requests_serialize_and_produce_one_transition(
    postgres_engine: Engine,
) -> None:
    tenant_id, conversation_id = _seed_conversation(postgres_engine)
    principal = _make_principal(tenant_id, "op-concurrent-1")
    idem_key = _new_idempotency_key()
    payload = {
        "conversation_id": str(conversation_id),
        "reason": HumanTakeoverReason.LOW_CONFIDENCE.value,
    }
    barrier = Barrier(2)

    def _worker() -> OperatorIdempotencyOutcome:
        with Session(postgres_engine) as session, session.begin():
            set_tenant_context(session, tenant_id)
            barrier.wait(timeout=5)
            decision = begin_operator_idempotency(
                session,
                principal,
                operation=OperatorIdempotencyOperation.CONVERSATION_TAKEOVER,
                idempotency_key=idem_key,
                request_payload=payload,
                hmac_secret=_TEST_HMAC_SECRET,
            )
            if decision.outcome == OperatorIdempotencyOutcome.NEW:
                assert decision.reservation is not None
                res = takeover_conversation(
                    session,
                    principal,
                    conversation_id=conversation_id,
                    reason=HumanTakeoverReason.LOW_CONFIDENCE,
                )
                complete_operator_idempotency(
                    session,
                    decision.reservation,
                    status_code=200,
                    projection={
                        "conversation_id": str(res.conversation_id),
                        "human_owned": True,
                    },
                )
            return decision.outcome

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(lambda _: _worker(), range(2)))

    assert sorted(o.value for o in outcomes) == ["NEW", "REPLAY"]

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, tenant_id)
        count = session.scalar(
            select(func.count(HumanIntervention.id)).where(
                HumanIntervention.conversation_id == conversation_id
            )
        )
        assert count == 1


def test_rollback_before_completion_allows_next_caller_to_acquire(
    postgres_engine: Engine,
) -> None:
    tenant_id, conversation_id = _seed_conversation(postgres_engine)
    principal = _make_principal(tenant_id, "op-rollback-1")
    idem_key = _new_idempotency_key()
    payload = {"conversation_id": str(conversation_id), "reason": "rollback-test"}

    # Caller 1 acquires and rolls back
    with Session(postgres_engine) as session:
        session.begin()
        set_tenant_context(session, tenant_id)
        d1 = begin_operator_idempotency(
            session,
            principal,
            operation=OperatorIdempotencyOperation.CONVERSATION_TAKEOVER,
            idempotency_key=idem_key,
            request_payload=payload,
            hmac_secret=_TEST_HMAC_SECRET,
        )
        assert d1.outcome == OperatorIdempotencyOutcome.NEW
        session.rollback()

    # Caller 2 acquires cleanly
    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, tenant_id)
        d2 = begin_operator_idempotency(
            session,
            principal,
            operation=OperatorIdempotencyOperation.CONVERSATION_TAKEOVER,
            idempotency_key=idem_key,
            request_payload=payload,
            hmac_secret=_TEST_HMAC_SECRET,
        )
        assert d2.outcome == OperatorIdempotencyOutcome.NEW
        assert d2.reservation is not None
        complete_operator_idempotency(
            session,
            d2.reservation,
            status_code=200,
            projection={"conversation_id": str(conversation_id), "human_owned": True},
        )


def test_cross_tenant_operator_and_operation_isolation(postgres_engine: Engine) -> None:
    tenant_a, conv_a = _seed_conversation(postgres_engine)
    tenant_b, conv_b = _seed_conversation(postgres_engine)
    shared_key = _new_idempotency_key()
    payload_a = {"conversation_id": str(conv_a), "resource": "same-shape"}
    payload_b = {"conversation_id": str(conv_b), "resource": "same-shape"}

    p_a1 = _make_principal(tenant_a, "op-shared")
    p_b1 = _make_principal(tenant_b, "op-shared")
    p_a2 = _make_principal(tenant_a, "op-other")

    # Tenant A, op-shared, takeover
    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, tenant_a)
        d = begin_operator_idempotency(
            session,
            p_a1,
            operation=OperatorIdempotencyOperation.CONVERSATION_TAKEOVER,
            idempotency_key=shared_key,
            request_payload=payload_a,
            hmac_secret=_TEST_HMAC_SECRET,
        )
        assert d.outcome == OperatorIdempotencyOutcome.NEW
        assert d.reservation is not None
        complete_operator_idempotency(
            session, d.reservation, status_code=200, projection={"conversation_id": str(conv_a)}
        )

    # Tenant B, same operator_subject, same operation, same key -> isolated
    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, tenant_b)
        d_b = begin_operator_idempotency(
            session,
            p_b1,
            operation=OperatorIdempotencyOperation.CONVERSATION_TAKEOVER,
            idempotency_key=shared_key,
            request_payload=payload_b,
            hmac_secret=_TEST_HMAC_SECRET,
        )
        assert d_b.outcome == OperatorIdempotencyOutcome.NEW
        assert d_b.reservation is not None
        complete_operator_idempotency(
            session, d_b.reservation, status_code=200, projection={"conversation_id": str(conv_b)}
        )
        visible_rows = session.scalars(select(OperatorRequestIdempotency.tenant_id)).all()
        assert all(t == tenant_b for t in visible_rows)

    # Tenant A, different operator_subject, same operation, same key -> isolated
    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, tenant_a)
        d_op = begin_operator_idempotency(
            session,
            p_a2,
            operation=OperatorIdempotencyOperation.CONVERSATION_TAKEOVER,
            idempotency_key=shared_key,
            request_payload=payload_a,
            hmac_secret=_TEST_HMAC_SECRET,
        )
        assert d_op.outcome == OperatorIdempotencyOutcome.NEW
        assert d_op.reservation is not None
        complete_operator_idempotency(
            session, d_op.reservation, status_code=200, projection={"conversation_id": str(conv_a)}
        )

    # Tenant A, same operator_subject, different operation, same key -> isolated
    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, tenant_a)
        d_other_op = begin_operator_idempotency(
            session,
            p_a1,
            operation=OperatorIdempotencyOperation.CONVERSATION_RELEASE,
            idempotency_key=shared_key,
            request_payload=payload_a,
            hmac_secret=_TEST_HMAC_SECRET,
        )
        assert d_other_op.outcome == OperatorIdempotencyOutcome.NEW
        assert d_other_op.reservation is not None
        complete_operator_idempotency(
            session,
            d_other_op.reservation,
            status_code=200,
            projection={"conversation_id": str(conv_a)},
        )


def test_expiry_reuse_and_least_privilege_delete_restriction(
    postgres_engine: Engine,
) -> None:
    tenant_id, conv_id = _seed_conversation(postgres_engine)
    principal = _make_principal(tenant_id, "op-expiry-1")
    idem_key = _new_idempotency_key()
    payload = {"conversation_id": str(conv_id), "step": 1}

    migration_url = os.environ.get("MIGRATION_DATABASE_URL")
    if not migration_url:
        if os.environ.get("RELAYX_REQUIRE_POSTGRES_TESTS") == "1":
            pytest.fail("MIGRATION_DATABASE_URL is required for maintenance-role cleanup tests")
        pytest.skip("MIGRATION_DATABASE_URL is not configured for maintenance-role cleanup")
    admin_engine = build_engine(migration_url)

    try:
        with Session(postgres_engine) as session, session.begin():
            set_tenant_context(session, tenant_id)
            first = begin_operator_idempotency(
                session,
                principal,
                operation=OperatorIdempotencyOperation.CONVERSATION_TAKEOVER,
                idempotency_key=idem_key,
                request_payload=payload,
                hmac_secret=_TEST_HMAC_SECRET,
            )
            assert first.reservation is not None
            complete_operator_idempotency(
                session,
                first.reservation,
                status_code=200,
                projection={"conversation_id": str(conv_id)},
            )

        # The application role cannot directly delete idempotency records.
        with Session(postgres_engine) as session:
            with session.begin():
                set_tenant_context(session, tenant_id)
                with pytest.raises((ProgrammingError, DBAPIError)):
                    session.execute(
                        delete(OperatorRequestIdempotency).where(
                            OperatorRequestIdempotency.id == first.reservation.record_id
                        )
                    )
                session.rollback()

        # Force expiration using PostgreSQL time, then reserve the same key.
        with Session(postgres_engine) as session, session.begin():
            set_tenant_context(session, tenant_id)
            session.execute(
                update(OperatorRequestIdempotency)
                .where(OperatorRequestIdempotency.id == first.reservation.record_id)
                .values(
                    created_at=func.clock_timestamp() - text("INTERVAL '2 seconds'"),
                    expires_at=func.clock_timestamp() - text("INTERVAL '1 second'"),
                )
            )

        # Hold the app row lock after renewal while cleanup runs on a separate
        # maintenance Session. SKIP LOCKED must leave this renewed row intact.
        with Session(postgres_engine) as app_session, app_session.begin():
            set_tenant_context(app_session, tenant_id)
            reused = begin_operator_idempotency(
                app_session,
                principal,
                operation=OperatorIdempotencyOperation.CONVERSATION_TAKEOVER,
                idempotency_key=idem_key,
                request_payload={"conversation_id": str(conv_id), "step": 2},
                hmac_secret=_TEST_HMAC_SECRET,
            )
            assert reused.outcome == OperatorIdempotencyOutcome.NEW
            assert reused.reservation is not None

            with Session(admin_engine) as cleanup_session, cleanup_session.begin():
                cleanup_session.execute(text("SET LOCAL ROLE relayx_maintenance"))
                set_tenant_context(cleanup_session, tenant_id)
                skipped_locked = cleanup_expired_operator_idempotency(cleanup_session, limit=10)
                assert skipped_locked == 0

            complete_operator_idempotency(
                app_session,
                reused.reservation,
                status_code=200,
                projection={"conversation_id": str(conv_id)},
            )

        # Once the row is explicitly expired again and unlocked, the same
        # tenant-scoped maintenance path may purge it.
        with Session(postgres_engine) as session, session.begin():
            set_tenant_context(session, tenant_id)
            session.execute(
                update(OperatorRequestIdempotency)
                .where(OperatorRequestIdempotency.id == first.reservation.record_id)
                .values(
                    created_at=func.clock_timestamp() - text("INTERVAL '2 seconds'"),
                    expires_at=func.clock_timestamp() - text("INTERVAL '1 second'"),
                )
            )

        with Session(admin_engine) as cleanup_session, cleanup_session.begin():
            cleanup_session.execute(text("SET LOCAL ROLE relayx_maintenance"))
            set_tenant_context(cleanup_session, tenant_id)
            deleted = cleanup_expired_operator_idempotency(cleanup_session, limit=10)
            assert deleted == 1
    finally:
        admin_engine.dispose()


def test_requires_active_transaction_and_operation_permission(postgres_engine: Engine) -> None:
    tenant_id, conversation_id = _seed_conversation(postgres_engine)
    principal = _make_principal(
        tenant_id,
        "op-limited",
        permissions=frozenset({OperatorPermission.CONVERSATION_TAKEOVER}),
    )
    payload = {"conversation_id": str(conversation_id), "reason": "permission-test"}

    with Session(postgres_engine) as session:
        with pytest.raises(OperatorIdempotencyStateError, match="active caller-owned transaction"):
            begin_operator_idempotency(
                session,
                principal,
                operation=OperatorIdempotencyOperation.CONVERSATION_TAKEOVER,
                idempotency_key=_new_idempotency_key(),
                request_payload=payload,
                hmac_secret=_TEST_HMAC_SECRET,
            )

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, tenant_id)
        with pytest.raises(OperatorIdempotencyStateError, match="lacks permission"):
            begin_operator_idempotency(
                session,
                principal,
                operation=OperatorIdempotencyOperation.CONVERSATION_RELEASE,
                idempotency_key=_new_idempotency_key(),
                request_payload=payload,
                hmac_secret=_TEST_HMAC_SECRET,
            )


def test_incomplete_reservation_cannot_commit(postgres_engine: Engine) -> None:
    tenant_id, conversation_id = _seed_conversation(postgres_engine)
    principal = _make_principal(tenant_id, "op-incomplete-commit")
    key = _new_idempotency_key()

    with Session(postgres_engine) as session:
        session.begin()
        set_tenant_context(session, tenant_id)
        decision = begin_operator_idempotency(
            session,
            principal,
            operation=OperatorIdempotencyOperation.CONVERSATION_TAKEOVER,
            idempotency_key=key,
            request_payload={"conversation_id": str(conversation_id), "reason": "test"},
            hmac_secret=_TEST_HMAC_SECRET,
        )
        assert decision.outcome == OperatorIdempotencyOutcome.NEW
        with pytest.raises(DBAPIError, match="must complete before transaction commit"):
            session.commit()
        session.rollback()

    with Session(postgres_engine) as session, session.begin():
        set_tenant_context(session, tenant_id)
        count = session.scalar(
            select(func.count(OperatorRequestIdempotency.id)).where(
                OperatorRequestIdempotency.operator_subject == principal.subject
            )
        )
        assert count == 0


def test_rls_and_missing_context_fail_closed(postgres_engine: Engine) -> None:
    tenant_id, _ = _seed_conversation(postgres_engine)
    principal = _make_principal(tenant_id, "op-rls-1")

    with Session(postgres_engine) as session, session.begin():
        with pytest.raises(OperatorIdempotencyStateError, match="Missing"):
            begin_operator_idempotency(
                session,
                principal,
                operation=OperatorIdempotencyOperation.CONVERSATION_TAKEOVER,
                idempotency_key=_new_idempotency_key(),
                request_payload={"x": 1},
                hmac_secret=_TEST_HMAC_SECRET,
            )

    # Direct raw SQL query without relayx.tenant_id returns zero rows (RLS fail-closed)
    with Session(postgres_engine) as session, session.begin():
        rows = session.scalars(select(OperatorRequestIdempotency.id)).all()
        assert rows == []


def test_cleanup_deletes_before_waiting_request_then_request_reinserts(
    postgres_engine: Engine,
) -> None:
    tenant_id, conversation_id = _seed_conversation(postgres_engine)
    principal = _make_principal(tenant_id, "op-cleanup-first")
    idempotency_key = _new_idempotency_key()
    payload = {"conversation_id": str(conversation_id), "step": 1}
    migration_url = os.environ.get("MIGRATION_DATABASE_URL")
    if not migration_url:
        if os.environ.get("RELAYX_REQUIRE_POSTGRES_TESTS") == "1":
            pytest.fail("MIGRATION_DATABASE_URL is required for cleanup race tests")
        pytest.skip("MIGRATION_DATABASE_URL is not configured for cleanup race tests")

    admin_engine = build_engine(migration_url)
    started = Event()
    try:
        with Session(postgres_engine) as session, session.begin():
            set_tenant_context(session, tenant_id)
            initial = begin_operator_idempotency(
                session,
                principal,
                operation=OperatorIdempotencyOperation.CONVERSATION_TAKEOVER,
                idempotency_key=idempotency_key,
                request_payload=payload,
                hmac_secret=_TEST_HMAC_SECRET,
            )
            assert initial.reservation is not None
            complete_operator_idempotency(
                session,
                initial.reservation,
                status_code=200,
                projection={"conversation_id": str(conversation_id)},
            )

        with Session(postgres_engine) as session, session.begin():
            set_tenant_context(session, tenant_id)
            session.execute(
                update(OperatorRequestIdempotency)
                .where(OperatorRequestIdempotency.id == initial.reservation.record_id)
                .values(
                    created_at=func.clock_timestamp() - text("INTERVAL '2 seconds'"),
                    expires_at=func.clock_timestamp() - text("INTERVAL '1 second'"),
                )
            )

        def waiting_request() -> OperatorIdempotencyOutcome:
            with Session(postgres_engine) as app_session, app_session.begin():
                set_tenant_context(app_session, tenant_id)
                app_session.execute(
                    text("SET LOCAL application_name = 'relayx_cleanup_first_race_request'")
                )
                started.set()
                decision = begin_operator_idempotency(
                    app_session,
                    principal,
                    operation=OperatorIdempotencyOperation.CONVERSATION_TAKEOVER,
                    idempotency_key=idempotency_key,
                    request_payload={"conversation_id": str(conversation_id), "step": 2},
                    hmac_secret=_TEST_HMAC_SECRET,
                )
                assert decision.outcome == OperatorIdempotencyOutcome.NEW
                assert decision.reservation is not None
                complete_operator_idempotency(
                    app_session,
                    decision.reservation,
                    status_code=200,
                    projection={"conversation_id": str(conversation_id), "outcome": "REINSERTED"},
                )
                return decision.outcome

        with ThreadPoolExecutor(max_workers=1) as pool:
            with Session(admin_engine) as cleanup_session, cleanup_session.begin():
                cleanup_session.execute(text("SET LOCAL ROLE relayx_maintenance"))
                set_tenant_context(cleanup_session, tenant_id)
                deleted = cleanup_expired_operator_idempotency(cleanup_session, limit=10)
                assert deleted == 1

                future = pool.submit(waiting_request)
                assert started.wait(timeout=5)

                # The app transaction is waiting on the unique-index conflict
                # with the uncommitted cleanup DELETE. Observe the lock wait on
                # the separate backend before releasing the maintenance tx.
                lock_wait_seen = False
                wait_until = monotonic() + 5
                while monotonic() < wait_until:
                    with Session(admin_engine) as observer:
                        rows = observer.execute(
                            text(
                                "SELECT pid FROM pg_stat_activity "
                                "WHERE application_name = 'relayx_cleanup_first_race_request' "
                                "AND state = 'active' AND wait_event_type = 'Lock'"
                            )
                        ).all()
                    if rows:
                        lock_wait_seen = True
                        break
                    sleep(0.05)
                assert lock_wait_seen, "waiting request did not reach the unique-key lock"

            # Maintenance transaction commits here, removing the conflicting row.
            outcome = future.result(timeout=10)

        assert outcome == OperatorIdempotencyOutcome.NEW
        with Session(postgres_engine) as session, session.begin():
            set_tenant_context(session, tenant_id)
            rows = session.execute(
                select(
                    OperatorRequestIdempotency.status,
                    func.count(OperatorRequestIdempotency.id),
                ).group_by(OperatorRequestIdempotency.status)
            ).all()
            assert rows == [("COMPLETED", 1)]
    finally:
        admin_engine.dispose()
