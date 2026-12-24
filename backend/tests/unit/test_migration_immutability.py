"""Guards against mutating the initial Alembic baseline through live ORM models."""

from pathlib import Path

from app.db.migrations.phase1_schema import Base as FrozenBase


BACKEND_ROOT = Path(__file__).resolve().parents[2]
REVISION_PATH = (
    BACKEND_ROOT
    / "app"
    / "db"
    / "migrations"
    / "versions"
    / "0001_phase1_foundation.py"
)


def test_initial_revision_imports_frozen_schema_only() -> None:
    source = REVISION_PATH.read_text(encoding="utf-8")

    assert "from app.db.migrations.phase1_schema import Base as Phase1Base" in source
    assert "app.db.models" not in source
    assert "from app.db.base import Base" not in source
    assert "Phase1Base.metadata.create_all" in source
    assert "Phase1Base.metadata.drop_all" in source


def test_frozen_baseline_contains_all_phase1_domain_tables() -> None:
    expected = {
        "tenants",
        "brands",
        "customer_references",
        "shipments",
        "ndr_events",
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

    assert expected == set(FrozenBase.metadata.tables)


def test_frozen_metadata_owns_a_separate_declarative_registry() -> None:
    from app.db.base import Base as RuntimeBase

    assert FrozenBase is not RuntimeBase
    assert FrozenBase.metadata is not RuntimeBase.metadata
