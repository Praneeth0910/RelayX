"""Transactional persistence for already-authenticated, normalized NDR events."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

from app.db.models import NdrEvent, NdrIngestionOutbox, NdrIngestionReceipt
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session


class VersionedNdrFingerprint(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    key_version: int = Field(gt=0)
    digest: bytes = Field(min_length=32, max_length=32)


class NdrIngestionCandidate(BaseModel):
    """Provider adapter supplies only verified tenant and PII-minimal fields."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    tenant_id: UUID
    shipment_id: UUID
    source: Literal["POLL"]
    reason_code: str = Field(min_length=1, max_length=80)
    attempt_no: int | None = Field(default=None, ge=0)
    attempted_at: datetime | None = None
    occurred_at: datetime
    fingerprints: tuple[VersionedNdrFingerprint, ...] = Field(min_length=1)
    primary_fingerprint_key_version: int = Field(gt=0)
    normalized_payload_hash: bytes = Field(min_length=32, max_length=32)
    external_ndr_id: str | None = Field(default=None, min_length=1, max_length=160)
    external_ndr_id_verified: bool = False

    @field_validator("attempted_at", "occurred_at")
    @classmethod
    def require_aware(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("timestamps must be timezone-aware")
        return value

    @field_validator("reason_code")
    @classmethod
    def require_reason(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("reason_code must not be blank")
        return value.strip()

    @model_validator(mode="after")
    def validate_identity(self):
        versions = [item.key_version for item in self.fingerprints]
        if len(versions) != len(set(versions)):
            raise ValueError("fingerprint key versions must be unique")
        if self.primary_fingerprint_key_version not in versions:
            raise ValueError("primary fingerprint version is missing")
        if self.external_ndr_id and not self.external_ndr_id_verified:
            raise ValueError("external_ndr_id requires a verified provider contract")
        if self.external_ndr_id_verified and not self.external_ndr_id:
            raise ValueError("verified external ID must be present")
        return self


@dataclass(frozen=True, slots=True)
class NdrIngestionResult:
    ndr_event_id: UUID
    receipt_id: UUID
    disposition: Literal["ACCEPTED", "DUPLICATE", "CONFLICT"]
    outbox_id: UUID | None


class NdrIdentityConflict(RuntimeError):
    """Multiple rows match active identity material."""


def _matches(session: Session, item: NdrIngestionCandidate) -> list[NdrEvent]:
    predicates = [
        NdrEvent.dedupe_fingerprint.in_([x.digest for x in item.fingerprints])
    ]
    if item.external_ndr_id:
        predicates.append(NdrEvent.external_ndr_id == item.external_ndr_id)
    return list(
        session.scalars(
            select(NdrEvent).where(
                NdrEvent.tenant_id == item.tenant_id, or_(*predicates)
            )
        ).all()
    )


def _disposition(
    event: NdrEvent, item: NdrIngestionCandidate
) -> Literal["DUPLICATE", "CONFLICT"]:
    fingerprint = event.dedupe_fingerprint in {x.digest for x in item.fingerprints}
    external = bool(
        item.external_ndr_id and event.external_ndr_id == item.external_ndr_id
    )
    ids_compatible = not (
        item.external_ndr_id
        and event.external_ndr_id
        and item.external_ndr_id != event.external_ndr_id
    )
    identity = (
        (fingerprint or external)
        and event.shipment_id == item.shipment_id
        and ids_compatible
    )
    return (
        "DUPLICATE"
        if identity and event.payload_hash == item.normalized_payload_hash
        else "CONFLICT"
    )


def record_ndr_event(
    session: Session, item: NdrIngestionCandidate
) -> NdrIngestionResult:
    """Stage event, immutable receipt, and one outbox row; never commits."""

    if not session.in_transaction():
        raise RuntimeError("active caller transaction required")
    tenant = session.execute(
        text("SELECT NULLIF(current_setting('relayx.tenant_id', true), '')")
    ).scalar_one_or_none()
    if tenant != str(item.tenant_id):
        raise PermissionError("tenant differs from RLS transaction context")
    session.flush()
    matches = _matches(session, item)
    if len(matches) > 1:
        raise NdrIdentityConflict("identity matches multiple NDR events")
    outbox = None
    if matches:
        event = matches[0]
        disposition = _disposition(event, item)
    else:
        primary = next(
            x
            for x in item.fingerprints
            if x.key_version == item.primary_fingerprint_key_version
        )
        event = NdrEvent(
            tenant_id=item.tenant_id,
            shipment_id=item.shipment_id,
            external_ndr_id=item.external_ndr_id,
            dedupe_fingerprint=primary.digest,
            fingerprint_key_version=primary.key_version,
            reason_code=item.reason_code,
            attempt_no=item.attempt_no,
            attempted_at=item.attempted_at,
            occurred_at=item.occurred_at,
            source=item.source,
            payload_hash=item.normalized_payload_hash,
        )
        try:
            with session.begin_nested():
                session.add(event)
                session.flush()
            disposition = "ACCEPTED"
        except IntegrityError:
            matches = _matches(session, item)
            if len(matches) != 1:
                raise
            event = matches[0]
            disposition = _disposition(event, item)
    receipt = NdrIngestionReceipt(
        tenant_id=item.tenant_id,
        ndr_event_id=event.id,
        source=item.source,
        disposition=disposition,
        normalized_payload_hash=item.normalized_payload_hash,
    )
    session.add(receipt)
    if disposition == "ACCEPTED":
        outbox = NdrIngestionOutbox(
            tenant_id=item.tenant_id,
            ndr_event_id=event.id,
            event_type="NDR_INGESTED",
            status="PENDING",
        )
        session.add(outbox)
    session.flush()
    return NdrIngestionResult(
        event.id, receipt.id, disposition, outbox.id if outbox else None
    )
