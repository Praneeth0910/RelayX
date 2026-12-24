"""Authenticated tenant introspection endpoint."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.security import TenantPrincipal, get_current_tenant
from app.db.models import Tenant
from app.db.session import get_tenant_session
from app.schemas import TenantSelfResponse

router = APIRouter(prefix="/api/v1/tenants", tags=["tenants"])


@router.get("/self", response_model=TenantSelfResponse)
def tenant_self(
    principal: TenantPrincipal = Depends(get_current_tenant),
    session: Session = Depends(get_tenant_session),
) -> TenantSelfResponse:
    """Return the authenticated tenant only; PostgreSQL RLS is also enforced."""

    tenant = session.get(Tenant, principal.tenant_id)
    if tenant is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tenant not found",
        )
    return TenantSelfResponse.model_validate(tenant)
