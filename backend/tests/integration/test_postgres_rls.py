"""PostgreSQL-only tenant isolation and append-only integration tests."""

from uuid import uuid4

import pytest
from sqlalchemy import delete, func, insert, select, text, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import AuditEvent, Brand, Tenant
from app.db.session import build_engine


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

    yield (tenant_a, tenant_b, brand_a, brand_b)

    for tenant_id in (tenant_a, tenant_b):
        with postgres_engine.begin() as connection:
            connection.execute(
                text("SELECT set_config('relayx.tenant_id', :tenant_id, true)"),
                {"tenant_id": str(tenant_id)},
            )
            connection.execute(delete(Tenant).where(Tenant.id == tenant_id))


def _set_tenant(session: Session, tenant_id) -> None:
    session.execute(
        text("SELECT set_config('relayx.tenant_id', :tenant_id, true)"),
        {"tenant_id": str(tenant_id)},
    )


def test_tenant_a_cannot_read_tenant_b_rows(
    postgres_engine: Engine, tenant_pair: tuple
) -> None:
    tenant_a, tenant_b, brand_a, brand_b = tenant_pair
    with Session(postgres_engine) as session, session.begin():
        _set_tenant(session, tenant_a)
        visible = set(session.scalars(select(Brand.id)).all())

    assert brand_a in visible
    assert brand_b not in visible
    assert tenant_b != tenant_a


def test_tenant_a_cannot_write_tenant_b_rows(
    postgres_engine: Engine, tenant_pair: tuple
) -> None:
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
                update(AuditEvent)
                .where(AuditEvent.id == event_id)
                .values(event_type="TAMPERED")
            )
