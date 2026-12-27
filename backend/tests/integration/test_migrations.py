"""Database schema and migration invariants."""

import importlib.util
import json
from pathlib import Path
from uuid import uuid4

import pytest
from app.core.config import get_settings
from app.db.models import (
    ConversationOutcome,
    CustomerProposal,
    CustomerRenderAckIdempotency,
    CustomerSession,
    CustomerTurnCompletion,
    Message,
    OutboxEvent,
)
from app.db.session import build_engine
from sqlalchemy import CheckConstraint, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError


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
        "operator_request_idempotency",
        "customer_access_grants",
        "customer_sessions",
        "customer_communication_suppressions",
        "customer_message_idempotency",
        "customer_token_bootstrap_index",
        "customer_render_ack_idempotency",
        "customer_proposals",
        "customer_turn_completions",
    }
    assert expected.issubset(tables)


def test_customer_proposal_schema_keeps_legacy_db_check_but_current_model_is_reattempt_only(
    engine: Engine,
) -> None:
    """Migration preserves historic row compatibility; ORM metadata rejects new address rows."""
    model_check_sql = [
        str(constraint.sqltext)
        for constraint in CustomerProposal.__table__.constraints
        if isinstance(constraint, CheckConstraint)
    ]
    assert any("action_type = 'REATTEMPT'" in expression for expression in model_check_sql)
    assert all("ADDRESS_CORRECTION" not in expression for expression in model_check_sql)

    with engine.connect() as connection:
        database_constraint = connection.scalar(
            text(
                "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                "WHERE conrelid = 'customer_proposals'::regclass "
                "AND conname LIKE '%action_type_proposal_allowlisted'"
            )
        )
    assert database_constraint is not None
    assert "ADDRESS_CORRECTION" in database_constraint


def test_address_proposal_guard_preserves_legacy_status_only_transition_without_exposing_rows(
    engine: Engine,
) -> None:
    """Function-level complement; real Alembic sequence coverage is below."""
    tenant_id, customer_id, conversation_id, shipment_id, message_id, proposal_id = (
        uuid4() for _ in range(6)
    )
    synthetic_payload = {
        "line1": "SYNTHETIC-ADDRESS-CANARY-ONLY",
        "landmark": "SYNTHETIC-LANDMARK-CANARY-ONLY",
        "city": "Synthetic City",
        "pincode": "600001",
    }
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                CREATE TEMP TABLE sentinel_legacy_proposal_fixture (
                    id uuid PRIMARY KEY,
                    tenant_id uuid NOT NULL,
                    customer_reference_id uuid NOT NULL,
                    conversation_id uuid NOT NULL,
                    shipment_id uuid NOT NULL,
                    source_message_id uuid NOT NULL,
                    action_type text NOT NULL,
                    payload_redacted jsonb NOT NULL,
                    status text NOT NULL
                ) ON COMMIT DROP
                """
            )
        )
        connection.execute(
            text(
                """
                INSERT INTO sentinel_legacy_proposal_fixture
                    (id, tenant_id, customer_reference_id, conversation_id, shipment_id,
                     source_message_id, action_type, payload_redacted, status)
                VALUES
                    (:id, :tenant, :customer, :conversation, :shipment, :message,
                     'ADDRESS_CORRECTION', CAST(:payload AS jsonb), 'PENDING')
                """
            ),
            {
                "id": proposal_id,
                "tenant": tenant_id,
                "customer": customer_id,
                "conversation": conversation_id,
                "shipment": shipment_id,
                "message": message_id,
                "payload": json.dumps(synthetic_payload),
            },
        )
        connection.execute(
            text(
                """
                CREATE TRIGGER sentinel_legacy_proposal_guard
                BEFORE INSERT OR UPDATE ON sentinel_legacy_proposal_fixture
                FOR EACH ROW EXECUTE FUNCTION public.relayx_reject_unprotected_address_proposal()
                """
            )
        )

        # STOP/expiry may terminalize an old row without rewriting its payload.
        connection.execute(
            text("UPDATE sentinel_legacy_proposal_fixture SET status = 'CANCELLED' WHERE id = :id"),
            {"id": proposal_id},
        )

        for statement, params in (
            (
                "UPDATE sentinel_legacy_proposal_fixture "
                "SET payload_redacted = CAST(:payload AS jsonb) WHERE id = :id",
                {
                    "id": proposal_id,
                    "payload": json.dumps({**synthetic_payload, "line1": "TAMPERED"}),
                },
            ),
            (
                "UPDATE sentinel_legacy_proposal_fixture "
                "SET action_type = 'REATTEMPT' WHERE id = :id",
                {"id": proposal_id},
            ),
            (
                "UPDATE sentinel_legacy_proposal_fixture "
                "SET customer_reference_id = :customer WHERE id = :id",
                {"id": proposal_id, "customer": uuid4()},
            ),
            (
                """
                INSERT INTO sentinel_legacy_proposal_fixture
                    (id, tenant_id, customer_reference_id, conversation_id, shipment_id,
                     source_message_id, action_type, payload_redacted, status)
                VALUES
                    (:id, :tenant, :customer, :conversation, :shipment, :message,
                     'ADDRESS_CORRECTION', CAST(:payload AS jsonb), 'PENDING')
                """,
                {
                    "id": __import__("uuid").uuid4(),
                    "tenant": tenant_id,
                    "customer": customer_id,
                    "conversation": conversation_id,
                    "shipment": shipment_id,
                    "message": message_id,
                    "payload": __import__("json").dumps(synthetic_payload),
                },
            ),
        ):
            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(text(statement), params)

        status, payload_line = connection.execute(
            text(
                "SELECT status, payload_redacted->>'line1' "
                "FROM sentinel_legacy_proposal_fixture WHERE id = :id"
            ),
            {"id": proposal_id},
        ).one()
        assert status == "CANCELLED"
        assert payload_line == "SYNTHETIC-ADDRESS-CANARY-ONLY"


def test_address_payload_guard_migration_downgrade_is_irreversible() -> None:
    migration_path = (
        Path(__file__).resolve().parents[2]
        / "app"
        / "db"
        / "migrations"
        / "versions"
        / "0018_block_unprotected_address_correction.py"
    )
    spec = importlib.util.spec_from_file_location("relayx_migration_0018", migration_path)
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    with pytest.raises(RuntimeError, match="intentionally irreversible"):
        migration.downgrade()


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


def test_application_role_cannot_delete_customer_messages(engine: Engine) -> None:
    with engine.connect() as connection:
        can_delete_messages = connection.scalar(
            text("SELECT has_table_privilege('relayx_app', 'public.messages', 'DELETE')")
        )
    assert can_delete_messages is False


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
        "operator_request_idempotency",
        "customer_access_grants",
        "customer_sessions",
        "customer_communication_suppressions",
        "customer_message_idempotency",
        "customer_render_ack_idempotency",
        "customer_proposals",
        "customer_turn_completions",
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


def test_customer_turn_and_proposal_metadata_matches_postgres(engine: Engine) -> None:
    inspector = inspect(engine)
    for model, table in (
        (ConversationOutcome, "conversation_outcomes"),
        (CustomerProposal, "customer_proposals"),
        (CustomerTurnCompletion, "customer_turn_completions"),
    ):
        metadata_checks = {
            item.name for item in model.__table__.constraints if isinstance(item, CheckConstraint)
        }
        database_checks = {item["name"] for item in inspector.get_check_constraints(table)}
        assert metadata_checks.issubset(database_checks)

    outcome_columns = {item["name"] for item in inspector.get_columns("conversation_outcomes")}
    assert {
        "source_message_id",
        "redaction_replacements",
        "interpreter_used",
        "prompt_version",
    }.issubset(outcome_columns)

    proposal_uniques = {
        item["name"] for item in inspector.get_unique_constraints("customer_proposals")
    }
    assert {
        "uq_customer_proposals_tenant_id",
        "uq_customer_proposals_tenant_source_message",
        "uq_customer_proposals_tenant_action",
    }.issubset(proposal_uniques)
    proposal_indexes = {item["name"] for item in inspector.get_indexes("customer_proposals")}
    assert "uq_customer_proposals_one_pending_per_conversation" in proposal_indexes
    completion_foreign_keys = {
        item["name"] for item in inspector.get_foreign_keys("customer_turn_completions")
    }
    assert {
        "fk_customer_turn_completions_source_message",
        "fk_customer_turn_completions_reply_message",
    }.issubset(completion_foreign_keys)

    outbox_model_index = next(
        index
        for index in OutboxEvent.__table__.indexes
        if index.name == "uq_outbox_customer_message_accepted"
    )
    outbox_database_indexes = {
        item["name"]: item for item in inspector.get_indexes("outbox_events")
    }
    assert "uq_outbox_customer_message_accepted" in outbox_database_indexes
    assert outbox_database_indexes["uq_outbox_customer_message_accepted"]["unique"] is True
    assert "CUSTOMER_CHAT_MESSAGE_ACCEPTED" in str(
        outbox_database_indexes["uq_outbox_customer_message_accepted"]["dialect_options"]
    )
    assert outbox_model_index.unique is True

    with engine.connect() as connection:
        proposal_rls = connection.execute(
            text(
                """
                SELECT relrowsecurity, relforcerowsecurity
                FROM pg_class
                WHERE oid = 'customer_proposals'::regclass
                """
            )
        ).one()
        completion_rls = connection.execute(
            text(
                """
                SELECT relrowsecurity, relforcerowsecurity
                FROM pg_class
                WHERE oid = 'customer_turn_completions'::regclass
                """
            )
        ).one()
        completion_privileges = connection.execute(
            text(
                """
                SELECT
                    has_table_privilege('relayx_app', 'customer_turn_completions', 'SELECT'),
                    has_table_privilege('relayx_app', 'customer_turn_completions', 'INSERT'),
                    has_table_privilege('relayx_app', 'customer_turn_completions', 'UPDATE'),
                    has_table_privilege('relayx_app', 'customer_turn_completions', 'DELETE')
                """
            )
        ).one()
        proposal_privileges = connection.execute(
            text(
                """
                SELECT
                    has_table_privilege('relayx_app', 'customer_proposals', 'SELECT'),
                    has_table_privilege('relayx_app', 'customer_proposals', 'INSERT'),
                    has_table_privilege('relayx_app', 'customer_proposals', 'UPDATE'),
                    has_table_privilege('relayx_app', 'customer_proposals', 'DELETE')
                """
            )
        ).one()
        outcome_privileges = connection.execute(
            text(
                """
                SELECT
                    has_table_privilege('relayx_app', 'conversation_outcomes', 'SELECT'),
                    has_table_privilege('relayx_app', 'conversation_outcomes', 'INSERT'),
                    has_table_privilege('relayx_app', 'conversation_outcomes', 'UPDATE'),
                    has_table_privilege('relayx_app', 'conversation_outcomes', 'DELETE')
                """
            )
        ).one()
        triggers = (
            connection.execute(
                text(
                    """
                    SELECT tgname
                    FROM pg_trigger
                    WHERE NOT tgisinternal
                      AND tgname IN (
                        'relayx_customer_proposal_transition_guard',
                        'relayx_customer_proposal_address_payload_guard',
                        'relayx_customer_turn_completions_append_only',
                        'relayx_conversation_outcomes_append_only'
                      )
                    """
                )
            )
            .scalars()
            .all()
        )

    assert proposal_rls == (True, True)
    assert completion_rls == (True, True)
    assert completion_privileges == (True, True, False, False)
    assert proposal_privileges == (True, True, True, False)
    assert outcome_privileges == (True, True, False, False)
    assert {
        "relayx_customer_proposal_transition_guard",
        "relayx_customer_proposal_address_payload_guard",
        "relayx_customer_turn_completions_append_only",
        "relayx_conversation_outcomes_append_only",
    }.issubset(set(triggers))


def test_phase3b_dispatch_runtime_columns_and_constraints_exist(engine: Engine) -> None:
    inspector = inspect(engine)
    action_columns = {column["name"] for column in inspector.get_columns("actions")}
    permit_columns = {column["name"] for column in inspector.get_columns("action_dispatch_permits")}
    assert "version" in action_columns
    assert {"outbox_id", "action_version"}.issubset(permit_columns)

    outbox_uniques = inspector.get_unique_constraints("outbox_events")
    assert any(
        constraint["name"] == "uq_outbox_events_tenant_id"
        and constraint["column_names"] == ["tenant_id", "id"]
        for constraint in outbox_uniques
    )
    assert any(
        constraint["name"] == "uq_outbox_events_tenant_id_action"
        and constraint["column_names"] == ["tenant_id", "id", "action_id"]
        for constraint in outbox_uniques
    )
    action_checks = inspector.get_check_constraints("actions")
    assert any(constraint["name"] == "ck_actions_version_positive" for constraint in action_checks)
    permit_foreign_keys = inspector.get_foreign_keys("action_dispatch_permits")
    assert any(
        constraint["constrained_columns"] == ["tenant_id", "outbox_id", "action_id"]
        and constraint["referred_table"] == "outbox_events"
        and constraint["referred_columns"] == ["tenant_id", "id", "action_id"]
        for constraint in permit_foreign_keys
    )
    permit_uniques = inspector.get_unique_constraints("action_dispatch_permits")
    assert any(
        constraint["name"] == "uq_dispatch_permits_outbox"
        and constraint["column_names"] == ["tenant_id", "outbox_id"]
        for constraint in permit_uniques
    )

    with engine.connect() as connection:
        revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    assert revision == "0018_addr_payload_block"


def test_operator_request_idempotency_privileges_and_commit_guard(engine: Engine) -> None:
    with engine.connect() as connection:
        (
            app_can_select,
            app_can_insert,
            app_can_delete,
            app_can_update_key,
            app_can_update_expiry,
            app_can_update_id,
        ) = connection.execute(
            text(
                """
                SELECT
                    has_table_privilege('relayx_app', 'operator_request_idempotency', 'SELECT'),
                    has_table_privilege('relayx_app', 'operator_request_idempotency', 'INSERT'),
                    has_table_privilege('relayx_app', 'operator_request_idempotency', 'DELETE'),
                    has_column_privilege(
                        'relayx_app', 'operator_request_idempotency',
                        'idempotency_key_digest', 'UPDATE'
                    ),
                    has_column_privilege(
                        'relayx_app', 'operator_request_idempotency',
                        'expires_at', 'UPDATE'
                    ),
                    has_column_privilege(
                        'relayx_app', 'operator_request_idempotency', 'id', 'UPDATE'
                    )
                """
            )
        ).one()
        maintenance_can_login, maintenance_is_superuser, maintenance_bypasses_rls = (
            connection.execute(
                text(
                    """
                    SELECT rolcanlogin, rolsuper, rolbypassrls
                    FROM pg_roles
                    WHERE rolname = 'relayx_maintenance'
                    """
                )
            ).one()
        )
        maintenance_can_delete = connection.scalar(
            text(
                """
                SELECT has_table_privilege(
                    'relayx_maintenance', 'operator_request_idempotency', 'DELETE'
                )
                """
            )
        )
        maintenance_can_select = connection.scalar(
            text(
                "SELECT has_table_privilege("
                "'relayx_maintenance', 'operator_request_idempotency', 'SELECT')"
            )
        )
        maintenance_can_update_digest = connection.scalar(
            text(
                "SELECT has_column_privilege("
                "'relayx_maintenance', 'operator_request_idempotency', "
                "'idempotency_key_digest', 'UPDATE')"
            )
        )
        maintenance_can_update_hash = connection.scalar(
            text(
                "SELECT has_column_privilege("
                "'relayx_maintenance', 'operator_request_idempotency', 'request_hash', 'UPDATE')"
            )
        )
        maintenance_can_update_id = connection.scalar(
            text(
                """
                SELECT has_column_privilege(
                    'relayx_maintenance', 'operator_request_idempotency', 'id', 'UPDATE'
                )
                """
            )
        )
        cleanup_function = connection.execute(
            text(
                """
                SELECT owner_role.rolname, proc.prosecdef
                FROM pg_proc AS proc
                JOIN pg_roles AS owner_role ON owner_role.oid = proc.proowner
                WHERE proc.proname = 'relayx_purge_operator_request_idempotency'
                """
            )
        ).one()
        trigger_exists = connection.scalar(
            text(
                """
                SELECT EXISTS (
                    SELECT 1
                    FROM pg_trigger
                    WHERE tgname = 'ck_operator_request_must_complete'
                      AND NOT tgisinternal
                )
                """
            )
        )

    assert app_can_select is True
    assert app_can_insert is True
    assert app_can_delete is False
    assert app_can_update_key is False
    assert app_can_update_expiry is True
    assert app_can_update_id is False
    assert maintenance_can_login is False
    assert maintenance_is_superuser is False
    assert maintenance_bypasses_rls is False
    assert maintenance_can_select is True
    assert maintenance_can_delete is True
    assert maintenance_can_update_id is True
    assert maintenance_can_update_digest is False
    assert maintenance_can_update_hash is False
    assert cleanup_function == ("relayx_maintenance", True)
    assert trigger_exists is True

    foreign_keys = inspect(engine).get_foreign_keys("operator_request_idempotency")
    assert any(
        fk["constrained_columns"] == ["tenant_id", "conversation_id"]
        and fk["referred_table"] == "conversations"
        and fk["referred_columns"] == ["tenant_id", "id"]
        for fk in foreign_keys
    )


def test_customer_message_check_constraint_names_match_metadata(engine: Engine) -> None:
    inspector = inspect(engine)
    database_names = {item["name"] for item in inspector.get_check_constraints("messages")}
    metadata_names = {
        item.name for item in Message.__table__.constraints if isinstance(item, CheckConstraint)
    }
    assert metadata_names.issubset(database_names)
    assert {
        "ck_messages_message_display_state_valid",
        "ck_messages_message_display_timestamps_valid",
    }.issubset(database_names)


def test_customer_token_bootstrap_lookup_is_restricted(engine: Engine) -> None:
    with engine.connect() as connection:
        app_can_select = connection.scalar(
            text(
                "SELECT has_table_privilege("
                "'relayx_app', 'customer_token_bootstrap_index', 'SELECT')"
            )
        )
        app_can_insert = connection.scalar(
            text(
                "SELECT has_table_privilege("
                "'relayx_app', 'customer_token_bootstrap_index', 'INSERT')"
            )
        )
        app_can_update = connection.scalar(
            text(
                "SELECT has_table_privilege("
                "'relayx_app', 'customer_token_bootstrap_index', 'UPDATE')"
            )
        )
        app_can_delete = connection.scalar(
            text(
                "SELECT has_table_privilege("
                "'relayx_app', 'customer_token_bootstrap_index', 'DELETE')"
            )
        )
        app_can_lookup = connection.scalar(
            text(
                "SELECT has_function_privilege("
                "'relayx_app', "
                "'public.relayx_customer_token_lookup(text,bytea)', 'EXECUTE')"
            )
        )
        app_can_purge = connection.scalar(
            text(
                "SELECT has_function_privilege("
                "'relayx_app', "
                "'public.relayx_purge_customer_token_bootstrap_index(integer)', 'EXECUTE')"
            )
        )
        owner, security_definer, search_path = connection.execute(
            text(
                """
                SELECT owner_role.rolname, proc.prosecdef, proc.proconfig
                FROM pg_proc AS proc
                JOIN pg_roles AS owner_role ON owner_role.oid = proc.proowner
                WHERE proc.proname = 'relayx_customer_token_lookup'
                  AND pg_catalog.pg_get_function_identity_arguments(proc.oid) = 'p_token_kind text, p_token_digest bytea'
                """
            )
        ).one()
        maintenance = connection.execute(
            text(
                """
                SELECT rolcanlogin, rolsuper, rolbypassrls
                FROM pg_roles WHERE rolname = 'relayx_maintenance'
                """
            )
        ).one()
        maintenance_can_read_index = connection.scalar(
            text(
                "SELECT has_table_privilege("
                "'relayx_maintenance', 'customer_token_bootstrap_index', 'SELECT')"
            )
        )
        rls_enabled, rls_forced = connection.execute(
            text(
                """
                SELECT relrowsecurity, relforcerowsecurity
                FROM pg_class WHERE oid = 'customer_token_bootstrap_index'::regclass
                """
            )
        ).one()
        triggers = (
            connection.execute(
                text(
                    """
                    SELECT tgname
                    FROM pg_trigger
                    WHERE NOT tgisinternal
                      AND tgname IN (
                        'relayx_customer_grant_bootstrap_index',
                        'relayx_customer_session_bootstrap_index'
                      )
                    """
                )
            )
            .scalars()
            .all()
        )

    assert (app_can_select, app_can_insert, app_can_update, app_can_delete) == (
        False,
        False,
        False,
        False,
    )
    assert app_can_lookup is True
    assert app_can_purge is False
    assert owner == "relayx_maintenance"
    assert security_definer is True
    assert search_path == ["search_path=pg_catalog, public"]
    assert maintenance == (False, False, False)
    assert maintenance_can_read_index is True
    # The isolated digest directory is intentionally non-RLS: only its
    # SECURITY DEFINER owner can access it, never the application role.
    assert (rls_enabled, rls_forced) == (False, False)
    assert set(triggers) == {
        "relayx_customer_grant_bootstrap_index",
        "relayx_customer_session_bootstrap_index",
    }


def test_customer_render_ack_idempotency_matches_metadata_and_is_append_only(
    engine: Engine,
) -> None:
    inspector = inspect(engine)
    database_names = {
        item["name"] for item in inspector.get_check_constraints("customer_render_ack_idempotency")
    }
    metadata_names = {
        item.name
        for item in CustomerRenderAckIdempotency.__table__.constraints
        if isinstance(item, CheckConstraint)
    }
    assert metadata_names.issubset(database_names)

    with engine.connect() as connection:
        can_select, can_insert, can_update, can_delete = connection.execute(
            text(
                """
                SELECT
                    has_table_privilege(
                        'relayx_app', 'customer_render_ack_idempotency', 'SELECT'
                    ),
                    has_table_privilege(
                        'relayx_app', 'customer_render_ack_idempotency', 'INSERT'
                    ),
                    has_table_privilege(
                        'relayx_app', 'customer_render_ack_idempotency', 'UPDATE'
                    ),
                    has_table_privilege(
                        'relayx_app', 'customer_render_ack_idempotency', 'DELETE'
                    )
                """
            )
        ).one()
        rls_enabled, rls_forced = connection.execute(
            text(
                """
                SELECT relrowsecurity, relforcerowsecurity
                FROM pg_class
                WHERE oid = 'customer_render_ack_idempotency'::regclass
                """
            )
        ).one()
        trigger_exists = connection.scalar(
            text(
                """
                SELECT EXISTS (
                    SELECT 1 FROM pg_trigger
                    WHERE tgname = 'relayx_customer_render_ack_append_only'
                      AND NOT tgisinternal
                )
                """
            )
        )

    assert (can_select, can_insert, can_update, can_delete) == (
        True,
        True,
        False,
        False,
    )
    assert (rls_enabled, rls_forced) == (True, True)
    assert trigger_exists is True


def test_customer_communication_suppression_is_select_insert_only(engine: Engine) -> None:
    with engine.connect() as connection:
        can_select, can_insert, can_update, can_delete = connection.execute(
            text(
                """
                SELECT
                    has_table_privilege(
                        'relayx_app', 'customer_communication_suppressions', 'SELECT'
                    ),
                    has_table_privilege(
                        'relayx_app', 'customer_communication_suppressions', 'INSERT'
                    ),
                    has_table_privilege(
                        'relayx_app', 'customer_communication_suppressions', 'UPDATE'
                    ),
                    has_table_privilege(
                        'relayx_app', 'customer_communication_suppressions', 'DELETE'
                    )
                """
            )
        ).one()
        rls_enabled, rls_forced = connection.execute(
            text(
                """
                SELECT relrowsecurity, relforcerowsecurity
                FROM pg_class
                WHERE oid = 'customer_communication_suppressions'::regclass
                """
            )
        ).one()
        trigger_exists = connection.scalar(
            text(
                """
                SELECT EXISTS (
                    SELECT 1 FROM pg_trigger
                    WHERE tgname = 'relayx_append_only_guard'
                      AND tgrelid = 'customer_communication_suppressions'::regclass
                      AND NOT tgisinternal
                )
                """
            )
        )

    assert (can_select, can_insert, can_update, can_delete) == (
        True,
        True,
        False,
        False,
    )
    assert (rls_enabled, rls_forced) == (True, True)
    assert trigger_exists is True


def test_customer_maintenance_role_is_least_privileged_and_not_assumable(
    engine: Engine,
) -> None:
    with engine.connect() as connection:
        role_flags = connection.execute(
            text(
                """
                SELECT
                    rolcanlogin,
                    rolsuper,
                    rolcreatedb,
                    rolcreaterole,
                    rolinherit,
                    rolreplication,
                    rolbypassrls
                FROM pg_roles
                WHERE rolname = 'relayx_maintenance'
                """
            )
        ).one()
        app_can_assume = connection.scalar(
            text("SELECT pg_has_role('relayx_app', 'relayx_maintenance', 'MEMBER')")
        )
        app_can_access_bootstrap_index = connection.scalar(
            text(
                "SELECT has_table_privilege("
                "'relayx_app', 'customer_token_bootstrap_index', 'SELECT')"
            )
        )
        app_can_execute_purge = connection.scalar(
            text(
                "SELECT has_function_privilege("
                "'relayx_app', "
                "'public.relayx_purge_customer_token_bootstrap_index(integer)', "
                "'EXECUTE')"
            )
        )

    assert role_flags == (False, False, False, False, False, False, False)
    assert app_can_assume is False
    assert app_can_access_bootstrap_index is False
    assert app_can_execute_purge is False


def test_customer_session_absolute_deadline_matches_metadata_and_is_guarded(
    engine: Engine,
) -> None:
    inspector = inspect(engine)
    database_names = {item["name"] for item in inspector.get_check_constraints("customer_sessions")}
    metadata_names = {
        item.name
        for item in CustomerSession.__table__.constraints
        if isinstance(item, CheckConstraint)
    }
    assert metadata_names.issubset(database_names)
    assert "ck_customer_sessions_absolute_expiry_within_policy" in database_names

    with engine.connect() as connection:
        trigger_exists = connection.scalar(
            text(
                """
                SELECT EXISTS (
                    SELECT 1 FROM pg_trigger
                    WHERE tgname = 'relayx_customer_session_absolute_deadline_guard'
                      AND NOT tgisinternal
                )
                """
            )
        )
        function_definition = connection.scalar(
            text(
                """
                SELECT pg_get_functiondef(
                    'public.relayx_guard_customer_session_absolute_deadline()'::regprocedure
                )
                """
            )
        )
    assert trigger_exists is True
    assert "absolute expiry is immutable" in function_definition
    assert "created_at is immutable" in function_definition


def test_message_lifecycle_trigger_requires_ack_and_guards_initial_insert(
    engine: Engine,
) -> None:
    with engine.connect() as connection:
        trigger_type = connection.scalar(
            text(
                """
                SELECT tgtype
                FROM pg_trigger
                WHERE tgname = 'relayx_message_display_lifecycle_guard'
                  AND NOT tgisinternal
                """
            )
        )
        function_definition = connection.scalar(
            text(
                """
                SELECT pg_get_functiondef('public.relayx_guard_message_display_lifecycle()'::regprocedure)
                """
            )
        )
    assert trigger_type is not None
    # BEFORE (2), ROW (1), INSERT (4), UPDATE (16).
    assert trigger_type & 2
    assert trigger_type & 1
    assert trigger_type & 4
    assert trigger_type & 16
    assert "customer_render_ack_idempotency" in function_definition
    assert "persisted authenticated render acknowledgement" in function_definition


def test_customer_action_key_versions_are_explicit_and_immutable(engine: Engine) -> None:
    inspector = inspect(engine)
    action_columns = {column["name"] for column in inspector.get_columns("actions")}
    assert {"idempotency_key_version", "payload_key_version"}.issubset(action_columns)

    action_checks = {
        constraint["name"] for constraint in inspector.get_check_constraints("actions")
    }
    assert {
        "ck_actions_idempotency_key_version_positive",
        "ck_actions_payload_key_version_positive",
    }.issubset(action_checks)

    with engine.connect() as connection:
        trigger_count = connection.execute(
            text(
                """
                SELECT COUNT(*)
                FROM pg_trigger
                WHERE tgname = 'relayx_customer_action_key_versions_guard'
                  AND NOT tgisinternal
                """
            )
        ).scalar_one()
    assert trigger_count == 1


def test_alembic_0017_to_0018_preserves_synthetic_legacy_rows_and_guard_on_downgrade(
    monkeypatch,
) -> None:
    """Prove the real migration sequence and rollback refusal in an isolated PostgreSQL DB."""
    import os
    from datetime import UTC, datetime, timedelta

    from alembic import command
    from alembic.config import Config
    from app.db.models import (
        Brand,
        Conversation,
        CustomerReference,
        NdrEvent,
        Shipment,
        Tenant,
    )
    from app.db.session import set_tenant_context
    from sqlalchemy import create_engine
    from sqlalchemy.engine import make_url
    from sqlalchemy.orm import Session

    admin_url_text = os.environ.get("MIGRATION_DATABASE_URL")
    app_url_text = os.environ.get("DATABASE_URL")
    if not admin_url_text or not app_url_text:
        message = (
            "MIGRATION_DATABASE_URL and DATABASE_URL are required for the isolated "
            "Alembic/application-role migration test"
        )
        if os.environ.get("RELAYX_REQUIRE_POSTGRES_TESTS") == "1":
            pytest.fail(message)
        pytest.skip(message)

    admin_url = make_url(admin_url_text)
    scratch_name = f"relayx_sentinel_migration_{uuid4().hex}"
    scratch_url = admin_url.set(database=scratch_name)
    admin_engine = create_engine(admin_url.set(database="postgres"), pool_pre_ping=True)
    scratch_engine = None
    scratch_app_engine = None
    database_created = False

    try:
        # The Phase 1 PostgreSQL job supplies an ephemeral migration-admin role.
        # A separate disposable database keeps this revision test isolated from
        # the normal integration-test database and contains synthetic fixtures only.
        with admin_engine.connect().execution_options(
            isolation_level="AUTOCOMMIT"
        ) as admin_connection:
            admin_connection.exec_driver_sql(f'CREATE DATABASE "{scratch_name}"')
        database_created = True

        monkeypatch.setenv(
            "MIGRATION_DATABASE_URL",
            scratch_url.render_as_string(hide_password=False),
        )
        config = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
        config.set_main_option(
            "sqlalchemy.url",
            scratch_url.render_as_string(hide_password=False).replace("%", "%%"),
        )

        command.upgrade(config, "0017_prop_addr_corr")
        scratch_engine = create_engine(scratch_url, pool_pre_ping=True)
        scratch_app_url = make_url(app_url_text).set(database=scratch_name)
        scratch_app_engine = create_engine(scratch_app_url, pool_pre_ping=True)

        tenant_id, brand_id, customer_id, shipment_id = (uuid4() for _ in range(4))
        now = datetime.now(UTC).replace(microsecond=0)
        ndr_ids = [uuid4() for _ in range(3)]
        conversation_ids = [uuid4() for _ in range(3)]
        message_ids = [uuid4() for _ in range(4)]
        proposal_ids = [uuid4() for _ in range(3)]

        with Session(scratch_engine) as db, db.begin():
            set_tenant_context(db, tenant_id)
            db.add(
                Tenant(
                    id=tenant_id,
                    name=f"sentinel-migration-test-{tenant_id}",
                    tms_secret_ref="secret://synthetic-migration-test",
                )
            )
            db.flush()
            db.add(
                Brand(
                    id=brand_id,
                    tenant_id=tenant_id,
                    name=f"sentinel-migration-brand-{brand_id}",
                    allowed_actions=["REATTEMPT"],
                    supported_languages=["en"],
                    config={},
                )
            )
            db.add(
                CustomerReference(
                    id=customer_id,
                    tenant_id=tenant_id,
                    identity_hmac=b"I" * 64,
                    encrypted_contact_ref="synthetic://migration-test",
                )
            )
            db.flush()
            db.add(
                Shipment(
                    id=shipment_id,
                    tenant_id=tenant_id,
                    brand_id=brand_id,
                    customer_reference_id=customer_id,
                    awb_ciphertext=b"synthetic-awb-ciphertext",
                    awb_lookup_hmac=b"A" * 64,
                    tms_status="NDR",
                )
            )
            db.flush()
            for index in range(3):
                db.add(
                    NdrEvent(
                        id=ndr_ids[index],
                        tenant_id=tenant_id,
                        shipment_id=shipment_id,
                        dedupe_fingerprint=bytes([index + 1]) * 64,
                        reason_code="CUSTOMER_UNAVAILABLE",
                        attempt_no=index + 1,
                        attempted_at=now,
                        occurred_at=now,
                        source="POLL",
                        payload_hash=bytes([index + 11]) * 64,
                    )
                )
            db.flush()
            for index in range(3):
                db.add(
                    Conversation(
                        id=conversation_ids[index],
                        tenant_id=tenant_id,
                        shipment_id=shipment_id,
                        ndr_event_id=ndr_ids[index],
                        status="ACTIVE",
                        language="en",
                        script="LATIN",
                        reminder_count=0,
                        started_at=now,
                    )
                )
                db.add(
                    Message(
                        id=message_ids[index],
                        tenant_id=tenant_id,
                        conversation_id=conversation_ids[index],
                        direction="INBOUND",
                        channel="RELAYX_WEB_CHAT",
                        body_redacted="Synthetic migration fixture only.",
                        body_ciphertext=None,
                        language="en",
                        intent="ADDRESS_CORRECTION_REQUEST",
                        pii_scrubbed=True,
                        display_state="NOT_APPLICABLE",
                        created_at=now,
                    )
                )
            # A separate source message is required for the positive REATTEMPT
            # row: customer_proposals is unique on (tenant_id, source_message_id).
            db.add(
                Message(
                    id=message_ids[3],
                    tenant_id=tenant_id,
                    conversation_id=conversation_ids[2],
                    direction="INBOUND",
                    channel="RELAYX_WEB_CHAT",
                    body_redacted="Synthetic REATTEMPT migration fixture only.",
                    body_ciphertext=None,
                    language="en",
                    intent="REATTEMPT_REQUEST",
                    pii_scrubbed=True,
                    display_state="NOT_APPLICABLE",
                    created_at=now,
                )
            )

        synthetic_payload = {
            "line1": "SYNTHETIC-LEGACY-ADDRESS-CANARY",
            "landmark": "SYNTHETIC-LEGACY-LANDMARK-CANARY",
            "city": "Synthetic City",
            "pincode": "600001",
        }
        with scratch_engine.begin() as connection:
            connection.execute(
                text("SELECT set_config('relayx.tenant_id', :tenant_id, true)"),
                {"tenant_id": str(tenant_id)},
            )
            for index in range(3):
                connection.execute(
                    text(
                        """
                        INSERT INTO customer_proposals (
                            id, tenant_id, customer_reference_id, conversation_id,
                            shipment_id, source_message_id, action_type, payload_redacted,
                            status, expires_at, created_at
                        ) VALUES (
                            :id, :tenant_id, :customer_id, :conversation_id,
                            :shipment_id, :message_id, 'ADDRESS_CORRECTION',
                            CAST(:payload AS jsonb), 'PENDING', :expires_at, :created_at
                        )
                        """
                    ),
                    {
                        "id": proposal_ids[index],
                        "tenant_id": tenant_id,
                        "customer_id": customer_id,
                        "conversation_id": conversation_ids[index],
                        "shipment_id": shipment_id,
                        "message_id": message_ids[index],
                        "payload": json.dumps(synthetic_payload),
                        "expires_at": now + timedelta(minutes=15),
                        "created_at": now,
                    },
                )

        # Run the actual Alembic migration against the real table in the
        # disposable database, not a test table with a copied trigger function.
        command.upgrade(config, "0018_addr_payload_block")

        with scratch_app_engine.begin() as connection:
            connection.execute(
                text("SELECT set_config('relayx.tenant_id', :tenant_id, true)"),
                {"tenant_id": str(tenant_id)},
            )
            connection.execute(
                text("UPDATE customer_proposals SET status = 'CANCELLED' WHERE id = :id"),
                {"id": proposal_ids[0]},
            )
            connection.execute(
                text("UPDATE customer_proposals SET status = 'EXPIRED' WHERE id = :id"),
                {"id": proposal_ids[1]},
            )
            connection.execute(
                text("UPDATE customer_proposals SET status = 'SUPERSEDED' WHERE id = :id"),
                {"id": proposal_ids[2]},
            )

            # Terminal legacy rows cannot be reactivated by status-only writes.
            for proposal_id in proposal_ids:
                with pytest.raises(DBAPIError):
                    with connection.begin_nested():
                        connection.execute(
                            text("UPDATE customer_proposals SET status = 'PENDING' WHERE id = :id"),
                            {"id": proposal_id},
                        )

            rejected_updates = (
                (
                    "UPDATE customer_proposals SET payload_redacted = CAST(:value AS jsonb) WHERE id = :id",
                    {
                        "value": json.dumps({**synthetic_payload, "line1": "TAMPERED"}),
                    },
                ),
                ("UPDATE customer_proposals SET action_type = 'REATTEMPT' WHERE id = :id", {}),
                (
                    "UPDATE customer_proposals SET tenant_id = :value WHERE id = :id",
                    {"value": uuid4()},
                ),
                (
                    "UPDATE customer_proposals SET customer_reference_id = :value WHERE id = :id",
                    {"value": uuid4()},
                ),
                (
                    "UPDATE customer_proposals SET conversation_id = :value WHERE id = :id",
                    {"value": uuid4()},
                ),
                (
                    "UPDATE customer_proposals SET shipment_id = :value WHERE id = :id",
                    {"value": uuid4()},
                ),
                (
                    "UPDATE customer_proposals SET source_message_id = :value WHERE id = :id",
                    {"value": uuid4()},
                ),
            )
            for statement, values in rejected_updates:
                with pytest.raises(DBAPIError):
                    with connection.begin_nested():
                        connection.execute(
                            text(statement),
                            {"id": proposal_ids[0], **values},
                        )

            with pytest.raises(DBAPIError):
                with connection.begin_nested():
                    connection.execute(
                        text(
                            """
                            INSERT INTO customer_proposals (
                                id, tenant_id, customer_reference_id, conversation_id,
                                shipment_id, source_message_id, action_type, payload_redacted,
                                status, expires_at, created_at
                            ) VALUES (
                                :id, :tenant_id, :customer_id, :conversation_id,
                                :shipment_id, :message_id, 'ADDRESS_CORRECTION',
                                CAST(:payload AS jsonb), 'PENDING', :expires_at, :created_at
                            )
                            """
                        ),
                        {
                            "id": uuid4(),
                            "tenant_id": tenant_id,
                            "customer_id": customer_id,
                            "conversation_id": conversation_ids[2],
                            "shipment_id": shipment_id,
                            "message_id": message_ids[2],
                            "payload": json.dumps(synthetic_payload),
                            "expires_at": now + timedelta(minutes=15),
                            "created_at": now,
                        },
                    )

            # The same restricted app role can still persist an eligible
            # REATTEMPT proposal after the address-only guard is installed.
            valid_reattempt_id = uuid4()
            reattempt_payload = {
                "date": (now.date() + timedelta(days=1)).isoformat(),
                "slot": "morning",
            }
            connection.execute(
                text(
                    """
                    INSERT INTO customer_proposals (
                        id, tenant_id, customer_reference_id, conversation_id,
                        shipment_id, source_message_id, action_type, payload_redacted,
                        status, expires_at, created_at
                    ) VALUES (
                        :id, :tenant_id, :customer_id, :conversation_id,
                        :shipment_id, :message_id, 'REATTEMPT',
                        CAST(:payload AS jsonb), 'PENDING', :expires_at, :created_at
                    )
                    """
                ),
                {
                    "id": valid_reattempt_id,
                    "tenant_id": tenant_id,
                    "customer_id": customer_id,
                    "conversation_id": conversation_ids[2],
                    "shipment_id": shipment_id,
                    "message_id": message_ids[3],
                    "payload": json.dumps(reattempt_payload),
                    "expires_at": now + timedelta(minutes=15),
                    "created_at": now,
                },
            )

            rows = connection.execute(
                text(
                    """
                    SELECT id, status, payload_redacted->>'line1'
                    FROM customer_proposals
                    WHERE id = ANY(:ids)
                    ORDER BY id
                    """
                ),
                {"ids": proposal_ids},
            ).all()
            assert {row.status for row in rows} == {"CANCELLED", "EXPIRED", "SUPERSEDED"}

            assert all(row[2] == synthetic_payload["line1"] for row in rows)
            valid_reattempt = connection.execute(
                text("SELECT status, payload_redacted FROM customer_proposals WHERE id = :id"),
                {"id": valid_reattempt_id},
            ).one()
            assert valid_reattempt.status == "PENDING"
            assert valid_reattempt.payload_redacted == reattempt_payload

        scratch_app_engine.dispose()
        scratch_app_engine = None
        scratch_engine.dispose()
        scratch_engine = None

        # This invokes Alembic's actual 0018->0017 downgrade path. The
        # migration deliberately raises before dropping its database guard.
        with pytest.raises(RuntimeError, match="intentionally irreversible"):
            command.downgrade(config, "0017_prop_addr_corr")

        scratch_engine = create_engine(scratch_url, pool_pre_ping=True)
        with scratch_engine.connect() as connection:
            revision = connection.scalar(text("SELECT version_num FROM alembic_version"))
            trigger_exists = connection.scalar(
                text(
                    "SELECT EXISTS (SELECT 1 FROM pg_trigger "
                    "WHERE tgrelid = 'customer_proposals'::regclass "
                    "AND tgname = 'relayx_customer_proposal_address_payload_guard' "
                    "AND NOT tgisinternal)"
                )
            )
            function_exists = connection.scalar(
                text(
                    "SELECT to_regprocedure("
                    "'relayx_reject_unprotected_address_proposal()') IS NOT NULL"
                )
            )
        assert revision == "0018_addr_payload_block"
        assert trigger_exists is True
        assert function_exists is True
    finally:
        if scratch_app_engine is not None:
            scratch_app_engine.dispose()
        if scratch_engine is not None:
            scratch_engine.dispose()
        if database_created:
            with admin_engine.connect().execution_options(
                isolation_level="AUTOCOMMIT"
            ) as admin_connection:
                admin_connection.execute(
                    text(
                        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                        "WHERE datname = :database_name AND pid <> pg_backend_pid()"
                    ),
                    {"database_name": scratch_name},
                )
                admin_connection.exec_driver_sql(f'DROP DATABASE IF EXISTS "{scratch_name}"')
        admin_engine.dispose()
