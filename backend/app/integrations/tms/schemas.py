"""Typed, deliberately minimal read models for observed TMS responses.

Unknown provider fields are ignored. Customer objects, addresses, courier remarks
and free-form timeline details are not retained by these DTOs.
"""

from __future__ import annotations

from datetime import date as Date
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class _TmsReadModel(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)


class TmsNdrRecord(_TmsReadModel):
    """Minimal NDR fields needed for later normalization and deduplication."""

    ndr_id: str | None = Field(default=None, min_length=1, max_length=160)
    awb: str = Field(min_length=1, max_length=64)
    brand: str | None = Field(default=None, min_length=1, max_length=160)
    reason_code: str | None = Field(default=None, min_length=1, max_length=80)
    attempt_no: int | None = Field(default=None, ge=0)
    attempted_at: datetime | None = None
    payment_mode: str | None = Field(default=None, max_length=40)
    cod_amount: Decimal | None = Field(default=None, ge=0)


class TmsNdrPage(_TmsReadModel):
    """Observed paginated NDR envelope."""

    data: list[TmsNdrRecord]
    next_page: int | None = Field(default=None, ge=1)
    page: int = Field(ge=1)
    per_page: int = Field(ge=1, le=500)
    total: int = Field(ge=0)


class TmsNextAttempt(_TmsReadModel):
    date: Date | None = None
    slot: str | None = Field(default=None, max_length=20)


class TmsShipmentSnapshot(_TmsReadModel):
    """PII-minimized shipment projection; omits address and timeline details."""

    awb: str = Field(min_length=1, max_length=64)
    brand: str | None = Field(default=None, max_length=160)
    status: str = Field(min_length=1, max_length=80)
    next_attempt: TmsNextAttempt | None = None
    opted_out: bool | None = None
    payment_mode: str | None = Field(default=None, max_length=40)
    cod_amount: Decimal | None = Field(default=None, ge=0)


class TmsPincodeResult(_TmsReadModel):
    pincode: str = Field(pattern=r"^\d{6}$")
    valid: bool
    serviceable: bool
