"""PostgreSQL-only tenant isolation and append-only integration tests."""

from uuid import uuid4

import pytest
from app.core.config import get_settings
from app.db.models import AuditEvent, Brand, Tenant
from app.db.session import build_engine
from sqlalchemy import func, insert, select, text, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session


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
            and __import__("os").environ.get("RELAYX_REQUIRE_POSTGRES_TESTS") == "1"
        ):
            pytest.fail(f"PostgreSQL integration tests are required but DB is unavailable: {exc}")
        pytest.skip(f"PostgreSQL integration database unavailable: {exc}")
    yield engine
    engine.dispose()


@pytest.fixture
def tenant_pair(postgres_engine: Engine) -> tuple:
    tenant_a, tenant_b = uuid4(), uuid4()
    brand_a, brand_b = uuid4(), uuid4()

    for tenant_id, brand_id in ((tenant_a, brand_a), (tenant_b, brand_b)):
        with postgres_engine.begin() as connection:
            connection.execute(
                text("SELECT set_config('relayx.tenant_id', :tenant_id, true)"),
                {"tenant_id": str(tenant_id)},
            )
            connection.execute(
                insert(Tenant).values(
                    id=tenant_id,
                    name=f"test-{tenant_id}",
                    tms_secret_ref="secret://test-only-placeholder",
                )
            )
            connection.execute(
                insert(Brand).values(
                    id=brand_id,
                    tenant_id=tenant_id,
                    name=f"brand-{brand_id}",
                    allowed_actions=[],
                    supported_languages=["en", "hi", "hinglish", "ta"],
                    config={},
                )
            )

    # Use unique tenant UUIDs per test and leave rows in the disposable test DB.
    # Append-only evidence triggers must also apply to FK cascades; teardown must
    # not bypass the audit trail by deleting parent tenants.
    yield (tenant_a, tenant_b, brand_a, brand_b)


def _set_tenant(session: Session, tenant_id) -> None:
    session.execute(
        text("SELECT set_config('relayx.tenant_id', :tenant_id, true)"),
        {"tenant_id": str(tenant_id)},
    )


def test_tenant_a_cannot_read_tenant_b_rows(postgres_engine: Engine, tenant_pair: tuple) -> None:
    tenant_a, tenant_b, brand_a, brand_b = tenant_pair
    with Session(postgres_engine) as session, session.begin():
        _set_tenant(session, tenant_a)
        visible = set(session.scalars(select(Brand.id)).all())

    assert brand_a in visible
    assert brand_b not in visible
    assert tenant_b != tenant_a


def test_tenant_a_cannot_write_tenant_b_rows(postgres_engine: Engine, tenant_pair: tuple) -> None:
    tenant_a, tenant_b, _, _ = tenant_pair
    new_brand_id = uuid4()

    with pytest.raises(DBAPIError):
        with postgres_engine.begin() as connection:
            connection.execute(
                text("SELECT set_config('relayx.tenant_id', :tenant_id, true)"),
                {"tenant_id": str(tenant_a)},
            )
            connection.execute(
                insert(Brand).values(
                    id=new_brand_id,
                    tenant_id=tenant_b,
                    name=f"unauthorized-{new_brand_id}",
                    allowed_actions=[],
                    supported_languages=["en"],
                    config={},
                )
            )


def test_missing_tenant_context_returns_no_rows(postgres_engine: Engine) -> None:
    with postgres_engine.connect() as connection:
        with connection.begin():
            count = connection.execute(select(func.count()).select_from(Brand)).scalar_one()

    assert count == 0


def test_transaction_local_tenant_context_does_not_leak(
    postgres_engine: Engine, tenant_pair: tuple
) -> None:
    tenant_a, _, brand_a, _ = tenant_pair
    with postgres_engine.connect() as connection:
        with connection.begin():
            connection.execute(
                text("SELECT set_config('relayx.tenant_id', :tenant_id, true)"),
                {"tenant_id": str(tenant_a)},
            )
            visible = set(connection.execute(select(Brand.id)).scalars().all())
        assert brand_a in visible

        # Reuse the same physical connection in a new transaction without a
        # tenant setting. SET LOCAL/set_config(..., true) must have reset.
        with connection.begin():
            visible_without_context = set(connection.execute(select(Brand.id)).scalars().all())
        assert visible_without_context == set()


def test_append_only_audit_events_reject_updates(
    postgres_engine: Engine, tenant_pair: tuple
) -> None:
    tenant_a, _, _, _ = tenant_pair
    event_id = uuid4()
    with postgres_engine.begin() as connection:
        connection.execute(
            text("SELECT set_config('relayx.tenant_id', :tenant_id, true)"),
            {"tenant_id": str(tenant_a)},
        )
        connection.execute(
            insert(AuditEvent).values(
                id=event_id,
                tenant_id=tenant_a,
                actor_type="SYSTEM",
                actor_id="phase1-test",
                entity_type="TEST",
                entity_id=uuid4(),
                event_type="CREATED",
                before_redacted=None,
                after_redacted={"safe": True},
            )
        )

    with pytest.raises(DBAPIError):
        with postgres_engine.begin() as connection:
            connection.execute(
                text("SELECT set_config('relayx.tenant_id', :tenant_id, true)"),
                {"tenant_id": str(tenant_a)},
            )
            connection.execute(
                update(AuditEvent).where(AuditEvent.id == event_id).values(event_type="TAMPERED")
            )



def test_ndr_ingestion_records_duplicate_and_conflict_without_duplicate_work(
    postgres_engine: Engine, tenant_pair: tuple
) -> None:
    from datetime import datetime, timezone
    from pydantic import SecretStr

    from app.db.models import NdrEvent, NdrIngestionOutbox, NdrIngestionReceipt, Shipment
    from app.services.ingestion.identity import build_ndr_fingerprints, normalized_payload_hash
    from app.services.ingestion.ndr import NdrIngestionCandidate, record_ndr_event

    tenant_a, tenant_b, brand_a, _ = tenant_pair
    occurred_at = datetime(2026, 12, 24, 10, 0, tzinfo=timezone.utc)
    attempted_at = datetime(2026, 12, 24, 9, 55, tzinfo=timezone.utc)
    fingerprint_set = build_ndr_fingerprints(
        b"stable-provider-identity-fixture",
        keys={1: SecretStr("integration-only-fingerprint-key-v1")},
        primary_key_version=1,
    )

    with Session(postgres_engine) as session:
        with session.begin():
            _set_tenant(session, tenant_a)
            shipment = Shipment(
                tenant_id=tenant_a,
                brand_id=brand_a,
                awb_ciphertext=b"encrypted-awb-test-fixture",
                awb_lookup_hmac=b"z" * 32,
                tms_status="NDR",
            )
            session.add(shipment)
            session.flush()

            def build_candidate(source: str, reason: str) -> NdrIngestionCandidate:
                payload_hash = normalized_payload_hash(
                    reason_code=reason,
                    attempt_no=1,
                    attempted_at=attempted_at,
                    occurred_at=occurred_at,
                )
                return NdrIngestionCandidate(
                    tenant_id=tenant_a,
                    shipment_id=shipment.id,
                    source=source,
                    reason_code=reason,
                    attempt_no=1,
                    attempted_at=attempted_at,
                    occurred_at=occurred_at,
                    fingerprints=[
                        {"key_version": item.key_version, "digest": item.digest}
                        for item in fingerprint_set.fingerprints
                    ],
                    primary_fingerprint_key_version=1,
                    normalized_payload_hash=payload_hash,
                )

            accepted = record_ndr_event(
                session, build_candidate("POLL", "CUSTOMER_UNAVAILABLE")
            )
            duplicate = record_ndr_event(
                session, build_candidate("WEBHOOK", "CUSTOMER_UNAVAILABLE")
            )
            conflict = record_ndr_event(
                session, build_candidate("POLL", "ADDRESS_ISSUE")
            )

            assert accepted.disposition == "ACCEPTED"
            assert accepted.outbox_id is not None
            assert duplicate.disposition == "DUPLICATE"
            assert duplicate.outbox_id is None
            assert conflict.disposition == "CONFLICT"
            assert conflict.outbox_id is None
            assert session.scalar(select(func.count()).select_from(NdrEvent)) == 1
            assert session.scalar(select(func.count()).select_from(NdrIngestionReceipt)) == 3
            assert session.scalar(select(func.count()).select_from(NdrIngestionOutbox)) == 1
            receipt_id = accepted.receipt_id

        with session.begin():
            _set_tenant(session, tenant_b)
            assert session.get(NdrIngestionReceipt, receipt_id) is None
            assert session.scalar(select(func.count()).select_from(NdrIngestionOutbox)) == 0

        with pytest.raises(DBAPIError):
            with session.begin():
                _set_tenant(session, tenant_a)
                session.execute(
                    update(NdrIngestionReceipt)
                    .where(NdrIngestionReceipt.id == receipt_id)
                    .values(disposition="CONFLICT")
                )



def test_ndr_ingestion_records_duplicate_and_conflict_without_duplicate_work(
    postgres_engine: Engine, tenant_pair: tuple
) -> None:
    from datetime import datetime, timezone
    from pydantic import SecretStr

    from app.db.models import NdrEvent, NdrIngestionOutbox, NdrIngestionReceipt, Shipment
    from app.services.ingestion.identity import build_ndr_fingerprints, normalized_payload_hash
    from app.services.ingestion.ndr import NdrIngestionCandidate, record_ndr_event

    tenant_a, tenant_b, brand_a, _ = tenant_pair
    occurred_at = datetime(2026, 12, 24, 10, 0, tzinfo=timezone.utc)
    attempted_at = datetime(2026, 12, 24, 9, 55, tzinfo=timezone.utc)
    fingerprints = build_ndr_fingerprints(
        tenant_a,
        b"stable-provider-identity-fixture",
        keys={1: SecretStr("integration-only-fingerprint-key-v1")},
        primary_key_version=1,
    )

    with Session(postgres_engine) as session:
        with session.begin():
            _set_tenant(session, tenant_a)
            shipment = Shipment(
                tenant_id=tenant_a,
                brand_id=brand_a,
                awb_ciphertext=b"encrypted-awb-test-fixture",
                awb_lookup_hmac=b"z" * 32,
                tms_status="NDR",
            )
            session.add(shipment)
            session.flush()

            def build_candidate(source: str, reason: str) -> NdrIngestionCandidate:
                payload_hash = normalized_payload_hash(
                    reason_code=reason,
                    attempt_no=1,
                    attempted_at=attempted_at,
                    occurred_at=occurred_at,
                )
                return NdrIngestionCandidate(
                    tenant_id=tenant_a,
                    shipment_id=shipment.id,
                    source=source,
                    reason_code=reason,
                    attempt_no=1,
                    attempted_at=attempted_at,
                    occurred_at=occurred_at,
                    fingerprints=[
                        {"key_version": item.key_version, "digest": item.digest}
                        for item in fingerprints.fingerprints
                    ],
                    primary_fingerprint_key_version=1,
                    normalized_payload_hash=payload_hash,
                )

            accepted = record_ndr_event(
                session, build_candidate("POLL", "CUSTOMER_UNAVAILABLE")
            )
            duplicate = record_ndr_event(
                session, build_candidate("WEBHOOK", "CUSTOMER_UNAVAILABLE")
            )
            conflict = record_ndr_event(
                session, build_candidate("POLL", "ADDRESS_ISSUE")
            )

            assert accepted.disposition == "ACCEPTED"
            assert accepted.outbox_id is not None
            assert duplicate.disposition == "DUPLICATE"
            assert duplicate.outbox_id is None
            assert conflict.disposition == "CONFLICT"
            assert conflict.outbox_id is None
            assert session.scalar(select(func.count()).select_from(NdrEvent)) == 1
            assert session.scalar(select(func.count()).select_from(NdrIngestionReceipt)) == 3
            assert session.scalar(select(func.count()).select_from(NdrIngestionOutbox)) == 1
            receipt_id = accepted.receipt_id

        with session.begin():
            _set_tenant(session, tenant_b)
            assert session.get(NdrIngestionReceipt, receipt_id) is None
            assert session.scalar(select(func.count()).select_from(NdrIngestionOutbox)) == 0

        with pytest.raises(DBAPIError):
            with session.begin():
                _set_tenant(session, tenant_a)
                session.execute(
                    update(NdrIngestionReceipt)
                    .where(NdrIngestionReceipt.id == receipt_id)
                    .values(disposition="CONFLICT")
                )
