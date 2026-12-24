"""PostgreSQL engine and transaction-scoped tenant session."""

from collections.abc import Generator
from uuid import UUID

from fastapi import Depends, Request
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session

from app.core.security import TenantPrincipal, get_current_tenant


def build_engine(database_url: str) -> Engine:
    """Create a synchronous PostgreSQL engine with stale-connection checks."""

    return create_engine(
        database_url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
        pool_recycle=1800,
    )


def get_tenant_session(
    request: Request,
    principal: TenantPrincipal = Depends(get_current_tenant),
) -> Generator[Session, None, None]:
    """Bind PostgreSQL RLS context to the current transaction only."""

    engine: Engine = request.app.state.engine
    with Session(engine, expire_on_commit=False) as session:
        with session.begin():
            session.execute(
                text("SELECT set_config('relayx.tenant_id', :tenant_id, true)"),
                {"tenant_id": str(principal.tenant_id)},
            )
            yield session


def set_tenant_context(session: Session, tenant_id: UUID) -> None:
    """Set RLS context for a transaction; useful in explicit service transactions."""

    session.execute(
        text("SELECT set_config('relayx.tenant_id', :tenant_id, true)"),
        {"tenant_id": str(tenant_id)},
    )
