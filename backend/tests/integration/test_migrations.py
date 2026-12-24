"""Database schema and migration invariants."""

import pytest
from app.core.config import get_settings
from app.db.session import build_engine
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine


@pytest.fixture(scope="module")
def engine() -> Engine:
    value = build_engine(get_settings().database_url)
    try:
        with value.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception as exc:
        value.dispose()
        if (
            get_settings().app_env == "test"
            and __import__("os").environ.get("RELAYX_REQUIRE_POSTGRES_TESTS") == "1"
        ):
            pytest.fail(f"PostgreSQL migration checks are required but DB is unavailable: {exc}")
        pytest.skip(f"PostgreSQL migration database unavailable: {exc}")
    yield value
    value.dispose()


def test_alembic_head_and_required_tables_exist(engine: Engine) -> None:
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    expected = {
        "alembic_version",
        "tenants",
        "brands",
        "customer_references",
        "shipments",
        "ndr_events",
        "ndr_ingestion_receipts",
        "ndr_ingestion_outbox",
        "conversations",
        "messages",
        "conversation_outcomes",
        "actions",
        "action_attempts",
        "action_attempt_events",
        "action_dispatch_permits",
        "outbox_events",
        "shipment_timeline_events",
        "consent_records",
        "human_interventions",
        "audit_events",
    }
    assert expected.issubset(tables)


def test_application_role_is_not_superuser_or_bypassrls(engine: Engine) -> None:
    with engine.connect() as connection:
        is_superuser, bypass_rls = connection.execute(
            text(
                "SELECT rol.rolsuper, rol.rolbypassrls "
                "FROM pg_roles AS rol WHERE rol.rolname = current_user"
            )
        ).one()
    assert is_superuser is False
    assert bypass_rls is False


def test_forced_row_level_security_is_enabled_on_tenant_tables(engine: Engine) -> None:
    expected = [
        "tenants",
        "brands",
        "customer_references",
        "shipments",
        "ndr_events",
        "ndr_ingestion_receipts",
        "ndr_ingestion_outbox",
        "conversations",
        "messages",
        "conversation_outcomes",
        "actions",
        "action_attempts",
        "action_attempt_events",
        "action_dispatch_permits",
        "outbox_events",
        "shipment_timeline_events",
        "consent_records",
        "human_interventions",
        "audit_events",
    ]
    with engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity "
                "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = current_schema() AND c.relname::text = ANY(:names)"
            ),
            {"names": expected},
        ).all()
    actual = {name: (enabled, forced) for name, enabled, forced in rows}
    assert set(actual) == set(expected)
    assert all(enabled and forced for enabled, forced in actual.values())
