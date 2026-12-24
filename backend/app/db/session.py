"""PostgreSQL engine and transaction-scoped tenant session dependencies."""

from collections.abc import Generator
from uuid import UUID

from fastapi import Depends, Request
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session

from app.core.operator_auth import OperatorPrincipal, get_current_operator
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


def _session_for_tenant(request: Request, tenant_id: UUID) -> Generator[Session, None, None]:
    """Bind RLS context to one tenant for the lifetime of the current transaction."""

    engine: Engine = request.app.state.engine
    with Session(engine, expire_on_commit=False) as session:
        with session.begin():
            session.execute(
                text("SELECT set_config('relayx.tenant_id', :tenant_id, true)"),
                {"tenant_id": str(tenant_id)},
            )
            yield session


def get_tenant_session(
    request: Request,
    principal: TenantPrincipal = Depends(get_current_tenant),
) -> Generator[Session, None, None]:
    """Bind the existing tenant/service principal to transaction-local PostgreSQL RLS."""

    yield from _session_for_tenant(request, principal.tenant_id)


def get_operator_session(
    request: Request,
    principal: OperatorPrincipal = Depends(get_current_operator),
) -> Generator[Session, None, None]:
    """Bind a verified operator's tenant to RLS; routes must also enforce permissions."""

    yield from _session_for_tenant(request, principal.tenant_id)


def set_tenant_context(session: Session, tenant_id: UUID) -> None:
    """Set RLS context for a transaction; useful in explicit service transactions."""

    session.execute(
        text("SELECT set_config('relayx.tenant_id', :tenant_id, true)"),
        {"tenant_id": str(tenant_id)},
    )
