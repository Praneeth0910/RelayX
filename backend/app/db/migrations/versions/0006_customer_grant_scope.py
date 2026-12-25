"""Correct customer-grant RLS tenant scope and session-to-grant ownership."""

from alembic import op

revision = "0006_customer_grant_scope"
down_revision = "0005_customer_grant_sessions"
branch_labels = None
depends_on = None


def _replace_tenant_policy(table_name: str, policy_name: str) -> None:
    op.execute(f'DROP POLICY IF EXISTS {policy_name} ON "{table_name}"')
    op.execute(
        f"""
        CREATE POLICY {policy_name} ON "{table_name}"
        USING (tenant_id = NULLIF(current_setting('relayx.tenant_id', true), '')::uuid)
        WITH CHECK (tenant_id = NULLIF(current_setting('relayx.tenant_id', true), '')::uuid)
        """
    )


def upgrade() -> None:
    _replace_tenant_policy("customer_access_grants", "tenant_isolation_customer_access_grants")
    _replace_tenant_policy("customer_sessions", "tenant_isolation_customer_sessions")

    op.create_unique_constraint(
        "uq_customer_access_grants_tenant_conversation_id",
        "customer_access_grants",
        ["tenant_id", "conversation_id", "id"],
    )
    op.drop_constraint(
        "fk_customer_sessions_grant_id_customer_access_grants",
        "customer_sessions",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_customer_sessions_tenant_conversation_grant_customer_access_grants",
        "customer_sessions",
        "customer_access_grants",
        ["tenant_id", "conversation_id", "grant_id"],
        ["tenant_id", "conversation_id", "id"],
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_customer_sessions_tenant_conversation_grant_customer_access_grants",
        "customer_sessions",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_customer_sessions_grant_id_customer_access_grants",
        "customer_sessions",
        "customer_access_grants",
        ["grant_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.drop_constraint(
        "uq_customer_access_grants_tenant_conversation_id",
        "customer_access_grants",
        type_="unique",
    )
    # Keep the corrected relayx.tenant_id policies instead of reinstating the
    # broken app.current_tenant_id setting from revision 0005.
