"""Read-only operator operations endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.operator_auth import (
    OperatorPermission,
    OperatorPrincipal,
    require_operator_permission,
)
from app.db.models import Brand
from app.db.session import get_operator_session
from app.schemas import (
    OperatorBrandListResponse,
    OperatorBrandResponse,
)

router = APIRouter(prefix="/api/v1/ops", tags=["operations"])
_require_brand_read = require_operator_permission(OperatorPermission.BRAND_READ)


@router.get("/brands", response_model=OperatorBrandListResponse)
def list_brands(
    request: Request,
    principal: OperatorPrincipal = Depends(_require_brand_read),
    session: Session = Depends(get_operator_session),
) -> OperatorBrandListResponse:
    """List only the authenticated operator's tenant brands."""

    statement = (
        select(Brand)
        .where(Brand.tenant_id == principal.tenant_id)
        .order_by(Brand.name.asc(), Brand.id.asc())
    )
    brands = session.scalars(statement).all()
    return OperatorBrandListResponse(
        brands=brands,
        request_id=request.state.request_id,
    )


@router.get("/brands/{brand_id}", response_model=OperatorBrandResponse)
def get_brand(
    brand_id: UUID,
    request: Request,
    principal: OperatorPrincipal = Depends(_require_brand_read),
    session: Session = Depends(get_operator_session),
) -> OperatorBrandResponse:
    """Read one brand within the authenticated operator's tenant only."""

    statement = select(Brand).where(
        Brand.id == brand_id,
        Brand.tenant_id == principal.tenant_id,
    )
    brand = session.scalar(statement)
    if brand is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Brand not found",
        )
    return OperatorBrandResponse(
        brand=brand,
        request_id=request.state.request_id,
    )
