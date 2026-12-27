"""Database schema and migration invariants."""

import importlib
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from app.core.config import get_settings
from app.db.models import (
    Action,
    ActionAttempt,
    ActionAttemptEvent,
    Brand,
    Conversation,
    ConversationOutcome,
    CustomerProposal,
    CustomerRenderAckIdempotency,
    CustomerSession,
    CustomerTurnCompletion,
    Message,
    NdrEvent,
    OutboxEvent,
    Shipment,
    Tenant,
)
from app.db.session import build_engine, set_tenant_context
from sqlalchemy import CheckConstraint, inspect, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session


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
    assert revision == "0019_revoke_public_exec"
    assert len(revision) <= 32  # Alembic version_num is VARCHAR(32) by default.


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
        cleanup_public_execute = connection.scalar(
            text(
                """
                SELECT EXISTS (
                    SELECT 1
                    FROM pg_proc AS proc
                    CROSS JOIN LATERAL aclexplode(
                        COALESCE(proc.proacl, acldefault('f', proc.proowner))
                    ) AS acl
                    WHERE proc.oid =
                        'public.relayx_purge_operator_request_idempotency(integer)'::regprocedure
                      AND acl.grantee = 0
                      AND acl.privilege_type = 'EXECUTE'
                )
                """
            )
        )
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
    assert cleanup_public_execute is False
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
        lookup_public_execute = connection.scalar(
            text(
                """
                SELECT EXISTS (
                    SELECT 1
                    FROM pg_proc AS proc
                    CROSS JOIN LATERAL aclexplode(
                        COALESCE(proc.proacl, acldefault('f', proc.proowner))
                    ) AS acl
                    WHERE proc.oid =
                        'public.relayx_customer_token_lookup(text,bytea)'::regprocedure
                      AND acl.grantee = 0
                      AND acl.privilege_type = 'EXECUTE'
                )
                """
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
    assert lookup_public_execute is False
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


def test_unverified_attempt_event_insert_and_downgrade_fail_closed(engine: Engine) -> None:
    """All allowed attempt events insert; downgrade refuses to discard the new evidence."""
    tenant_id, brand_id, shipment_id, ndr_event_id, conversation_id = (
        uuid4(),
        uuid4(),
        uuid4(),
        uuid4(),
        uuid4(),
    )
    action_id, attempt_id = uuid4(), uuid4()
    now = datetime.now(UTC)
    payload_hash = b"p" * 64
    event_types = (
        "RESPONSE_RECEIVED",
        "TRANSPORT_ERROR",
        "RECONCILIATION_STARTED",
        "RECONCILIATION_RESULT",
        "HUMAN_DISPOSITION",
        "EXECUTOR_RESULT_UNVERIFIED",
    )
    migration = importlib.import_module("app.db.migrations.versions.0018_unverified_exec_event")
    constraint_name = "ck_action_attempt_events_event_type_valid"
    model_constraint = next(
        item
        for item in ActionAttemptEvent.__table__.constraints
        if isinstance(item, CheckConstraint) and item.name == constraint_name
    )
    model_sql = str(model_constraint.sqltext)

    with engine.connect() as connection:
        outer_transaction = connection.begin()
        try:
            database_checks = {
                item["name"]: item["sqltext"]
                for item in inspect(connection).get_check_constraints("action_attempt_events")
            }
            database_sql = database_checks[constraint_name]
            assert all(f"'{event_type}'" in model_sql for event_type in event_types)
            assert all(f"'{event_type}'" in database_sql for event_type in event_types)
            with Session(
                bind=connection,
                expire_on_commit=False,
                join_transaction_mode="create_savepoint",
            ) as session:
                with session.begin():
                    set_tenant_context(session, tenant_id)
                    session.add(
                        Tenant(
                            id=tenant_id,
                            name=f"migration-event-{tenant_id}",
                            tms_secret_ref="secret://migration-test-placeholder",
                            config={"tms_writes_enabled": True},
                        )
                    )
                    session.flush()
                    session.add(
                        Brand(
                            id=brand_id,
                            tenant_id=tenant_id,
                            name=f"migration-brand-{brand_id}",
                            allowed_actions=["REATTEMPT"],
                            supported_languages=["en"],
                            config={},
                        )
                    )
                    session.flush()
                    session.add(
                        Shipment(
                            id=shipment_id,
                            tenant_id=tenant_id,
                            brand_id=brand_id,
                            customer_reference_id=None,
                            awb_ciphertext=b"encrypted-migration-awb",
                            awb_lookup_hmac=b"h" * 64,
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
                            dedupe_fingerprint=b"d" * 64,
                            fingerprint_key_version=1,
                            reason_code="CUSTOMER_UNAVAILABLE",
                            courier_remark_redacted=None,
                            attempt_no=1,
                            attempted_at=now,
                            occurred_at=now,
                            source="POLL",
                            payload_hash=b"n" * 64,
                        )
                    )
                    session.flush()
                    session.add(
                        Conversation(
                            id=conversation_id,
                            tenant_id=tenant_id,
                            shipment_id=shipment_id,
                            ndr_event_id=ndr_event_id,
                            status="NDR_RECEIVED",
                            reminder_count=0,
                        )
                    )
                    session.flush()
                    session.add(
                        Action(
                            id=action_id,
                            tenant_id=tenant_id,
                            shipment_id=shipment_id,
                            conversation_id=conversation_id,
                            action_type="REATTEMPT",
                            idempotency_key=f"migration-event-{uuid4()}",
                            idempotency_key_version=1,
                            payload_hash=payload_hash,
                            payload_key_version=1,
                            payload_ciphertext=b"encrypted-migration-action",
                            payload_key_ref="test-only:key-reference:v1",
                            authorization_evidence_redacted={"source": "SENTINEL_MIGRATION_TEST"},
                            authorized_by="synthetic-migration-test",
                            authorized_at=now,
                            policy_version="migration-test-v1",
                            status="PENDING",
                        )
                    )
                    session.flush()
                    session.add(
                        ActionAttempt(
                            id=attempt_id,
                            tenant_id=tenant_id,
                            action_id=action_id,
                            attempt_no=1,
                            worker_id="sentinel-migration-test",
                            fencing_token=1,
                            payload_hash=payload_hash,
                            started_at=now,
                        )
                    )
                    session.flush()
                    session.add_all(
                        [
                            ActionAttemptEvent(
                                tenant_id=tenant_id,
                                attempt_id=attempt_id,
                                event_type=event_type,
                                evidence_redacted=(
                                    {
                                        "evidence_source": "UNVERIFIED_EXECUTOR",
                                        "reason_code": "EXECUTOR_RESULT_NOT_PROVIDER_VERIFIED",
                                        "result_status": "HUMAN_REVIEW",
                                        "provider_acknowledged": False,
                                        "definitive_rejection": False,
                                    }
                                    if event_type == "EXECUTOR_RESULT_UNVERIFIED"
                                    else {"migration_test": True}
                                ),
                            )
                            for event_type in event_types
                        ]
                    )
                    session.flush()

                    inserted_types = tuple(
                        session.scalars(
                            select(ActionAttemptEvent.event_type)
                            .where(
                                ActionAttemptEvent.tenant_id == tenant_id,
                                ActionAttemptEvent.attempt_id == attempt_id,
                            )
                            .order_by(ActionAttemptEvent.event_type)
                        ).all()
                    )
                    assert set(inserted_types) == set(event_types)

            migration_context = MigrationContext.configure(connection)
            with Operations.context(migration_context):
                with pytest.raises(
                    RuntimeError,
                    match="cannot downgrade while EXECUTOR_RESULT_UNVERIFIED attempt events exist",
                ):
                    migration.downgrade()

            constraint_sql = connection.scalar(
                text(
                    "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                    "WHERE conname = 'ck_action_attempt_events_event_type_valid' "
                    "AND conrelid = 'action_attempt_events'::regclass"
                )
            )
            assert constraint_sql is not None
            assert "EXECUTOR_RESULT_UNVERIFIED" in constraint_sql
            assert connection.scalar(
                text(
                    "SELECT COUNT(*) FROM action_attempt_events "
                    "WHERE tenant_id = :tenant_id AND attempt_id = :attempt_id"
                ),
                {"tenant_id": tenant_id, "attempt_id": attempt_id},
            ) == len(event_types)
        finally:
            if outer_transaction.is_active:
                outer_transaction.rollback()
