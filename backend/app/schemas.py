"""External response schemas for the foundation API."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str


class ReadinessResponse(BaseModel):
    status: str
    database: str


class TenantSelfResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    created_at: datetime


class OperatorBrandRead(BaseModel):
    """Allowlisted operator-facing brand fields; never expose arbitrary config."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    tone: str | None
    supported_languages: list[str]
    allowed_actions: list[str]
    updated_at: datetime


class OperatorBrandListResponse(BaseModel):
    brands: list[OperatorBrandRead]
    request_id: str


class OperatorBrandResponse(BaseModel):
    brand: OperatorBrandRead
    request_id: str
