"""External response schemas for the foundation API."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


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

class OperatorHumanOwnerRef(BaseModel):
    """Opaque self-reference; never expose an identity-provider subject."""

    operator_ref: str


class OperatorOwnershipConversationRead(BaseModel):
    id: UUID
    status: str
    human_owner: OperatorHumanOwnerRef | None


class OperatorOwnershipInterventionRead(BaseModel):
    id: UUID
    status: str
    reason_code: str
    released_at: datetime | None = None


class OperatorConversationOwnershipResponse(BaseModel):
    conversation: OperatorOwnershipConversationRead
    intervention: OperatorOwnershipInterventionRead
    request_id: str


class OperatorOwnershipErrorDetail(BaseModel):
    code: str
    message: str
    retryable: bool
    request_id: str
    field_errors: list[dict[str, str]] = Field(default_factory=list)


class OperatorOwnershipErrorResponse(BaseModel):
    error: OperatorOwnershipErrorDetail


class OperatorTakeoverRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    reason: Literal[
        "CUSTOMER_REQUEST",
        "NO_REPLY",
        "LOW_CONFIDENCE",
        "REPEATED_TMS_FAILURE",
        "COMPLAINT_OR_ABUSE",
        "COMPLEX_CASE",
        "OTHER",
    ]


class OperatorReleaseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    reason: Literal["OPERATOR_RELEASED"]
