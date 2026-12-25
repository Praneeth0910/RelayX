"""Tenant-scoped AWB resolution and transactional NDR ingestion callback.

Raw AWBs exist only in process memory long enough to derive a tenant-scoped
lookup HMAC. The canonical NDR fingerprint is built from that opaque lookup
token and provider attempt fields; provider NDR IDs are deliberately not
persisted until their cross-source stability contract is verified.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC
from types import MappingProxyType
from typing import Literal, Protocol
from uuid import UUID

from pydantic import SecretStr
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.db.models import Shipment
from app.db.session import set_tenant_context
from app.integrations.tms.schemas import TmsNdrRecord
from app.services.ingestion.identity import build_ndr_fingerprints, normalized_payload_hash
from app.services.ingestion.ndr import NdrIngestionCandidate, record_ndr_event

PollRecordDisposition = Literal["ACCEPTED", "DUPLICATE", "CONFLICT", "UNMATCHED"]


@dataclass(frozen=True, slots=True)
class TenantNdrKeyMaterial:
    """Secrets needed for AWB lookup and versioned NDR event fingerprints.

    AWB lookup key material must remain stable while existing shipment rows use
    its HMAC. The current Shipment schema has no AWB-HMAC key-version column;
    rotation therefore requires a coordinated shipment reindex migration.
    """

    awb_lookup_key: SecretStr
    fingerprint_keys: Mapping[int, SecretStr]
    primary_fingerprint_key_version: int

    def __post_init__(self) -> None:
        if not isinstance(self.awb_lookup_key, SecretStr):
            raise TypeError("awb_lookup_key must be SecretStr")
        if len(self.awb_lookup_key.get_secret_value().encode()) < 32:
            raise ValueError("AWB lookup key must contain at least 32 bytes")
        if not self.fingerprint_keys:
            raise ValueError("fingerprint keyring must not be empty")
        if self.primary_fingerprint_key_version not in self.fingerprint_keys:
            raise ValueError("primary fingerprint key version is missing")

        validated: dict[int, SecretStr] = {}
        for version, key in self.fingerprint_keys.items():
            if isinstance(version, bool) or not isinstance(version, int) or version <= 0:
                raise ValueError("fingerprint key versions must be positive integers")
            if not isinstance(key, SecretStr):
                raise TypeError("fingerprint key material must use SecretStr")
            if len(key.get_secret_value().encode()) < 32:
                raise ValueError("fingerprint keys must contain at least 32 bytes")
            validated[version] = key
        object.__setattr__(self, "fingerprint_keys", MappingProxyType(validated))


class TenantNdrKeyResolver(Protocol):
    """Trusted secret-manager adapter; never resolve from user-controlled input."""

    def resolve(self, tenant_id: UUID) -> TenantNdrKeyMaterial:
        """Resolve the tenant's AWB lookup key and active NDR fingerprint keyring."""


def _normalize_awb(awb: str) -> str:
    if not isinstance(awb, str):
        raise TypeError("AWB must be a string")
    normalized = awb.strip().upper()
    if not normalized or len(normalized) > 64:
        raise ValueError("AWB must contain 1 to 64 non-whitespace characters")
    return normalized


def build_awb_lookup_hmac(
    tenant_id: UUID,
    awb: str,
    *,
    key: SecretStr,
) -> bytes:
    """Return the canonical HMAC token persisted in Shipment.awb_lookup_hmac."""
    if not isinstance(tenant_id, UUID):
        raise ValueError("tenant_id must be a UUID")
    if not isinstance(key, SecretStr):
        raise TypeError("AWB lookup key must use SecretStr")
    key_bytes = key.get_secret_value().encode()
    if len(key_bytes) < 32:
        raise ValueError("AWB lookup key must contain at least 32 bytes")

    domain = b"relayx:shipment-awb-lookup:v1\x00" + tenant_id.bytes + b"\x00"
    return hmac.new(
        key_bytes, domain + _normalize_awb(awb).encode("utf-8"), hashlib.sha256
    ).digest()


def build_poll_ingestion_candidate(
    tenant_id: UUID,
    shipment_id: UUID,
    record: TmsNdrRecord,
    *,
    key_material: TenantNdrKeyMaterial,
) -> NdrIngestionCandidate:
    """Build a PII-minimal POLL candidate using fallback event identity fields."""
    attempted_at = record.attempted_at
    if attempted_at is None or attempted_at.tzinfo is None or attempted_at.utcoffset() is None:
        raise ValueError("NDR attempted_at must be timezone-aware")
    if record.attempt_no is None:
        raise ValueError("NDR attempt_no is required for fallback event identity")
    if not isinstance(record.reason_code, str) or not record.reason_code.strip():
        raise ValueError("NDR reason_code is required")
    reason_code = record.reason_code.strip()

    occurred_at = attempted_at.astimezone(UTC)
    normalized_attempted_at = occurred_at.isoformat()
    awb_token = build_awb_lookup_hmac(
        tenant_id,
        record.awb,
        key=key_material.awb_lookup_key,
    )
    canonical_identity = json.dumps(
        {
            "awb_lookup_hmac": awb_token.hex(),
            "reason_code": reason_code,
            "attempt_no": record.attempt_no,
            "attempted_at": normalized_attempted_at,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    fingerprints = build_ndr_fingerprints(
        tenant_id,
        canonical_identity,
        keys=key_material.fingerprint_keys,
        primary_key_version=key_material.primary_fingerprint_key_version,
    )
    payload_hash = normalized_payload_hash(
        reason_code=reason_code,
        attempt_no=record.attempt_no,
        attempted_at=occurred_at,
        occurred_at=occurred_at,
    )
    return NdrIngestionCandidate(
        tenant_id=tenant_id,
        shipment_id=shipment_id,
        source="POLL",
        reason_code=reason_code,
        attempt_no=record.attempt_no,
        attempted_at=occurred_at,
        occurred_at=occurred_at,
        fingerprints=[
            {"key_version": item.key_version, "digest": item.digest}
            for item in fingerprints.fingerprints
        ],
        primary_fingerprint_key_version=fingerprints.primary_key_version,
        normalized_payload_hash=payload_hash,
        external_ndr_id=None,
        external_ndr_id_verified=False,
    )


def ingest_polled_ndr_record(
    session: Session,
    tenant_id: UUID,
    record: TmsNdrRecord,
    *,
    key_material: TenantNdrKeyMaterial,
) -> PollRecordDisposition:
    """Resolve a shipment by tenant AWB HMAC and stage durable ingestion.

    The caller owns the transaction and must set the same RLS tenant context.
    An unmatched AWB is not quarantined because no approved encrypted-retention
    path exists; the poll may encounter it again on the next full sweep.
    """
    if not session.in_transaction():
        raise RuntimeError("active caller transaction required")
    active_tenant = session.execute(
        text("SELECT NULLIF(current_setting('relayx.tenant_id', true), '')")
    ).scalar_one_or_none()
    if active_tenant != str(tenant_id):
        raise PermissionError("tenant differs from RLS transaction context")

    lookup_token = build_awb_lookup_hmac(
        tenant_id,
        record.awb,
        key=key_material.awb_lookup_key,
    )
    matches = list(
        session.scalars(
            select(Shipment.id)
            .where(
                Shipment.tenant_id == tenant_id,
                Shipment.awb_lookup_hmac == lookup_token,
            )
            .limit(2)
        ).all()
    )
    if not matches:
        return "UNMATCHED"
    if len(matches) != 1:
        raise RuntimeError("tenant AWB lookup returned multiple shipment rows")

    candidate = build_poll_ingestion_candidate(
        tenant_id,
        matches[0],
        record,
        key_material=key_material,
    )
    result = record_ndr_event(session, candidate)
    return result.disposition


def build_tenant_poll_ingest_callback(
    session_factory: Callable[[], Session],
    tenant_id: UUID,
    key_resolver: TenantNdrKeyResolver,
) -> Callable[[TmsNdrRecord], PollRecordDisposition]:
    """Create a per-tenant callback whose secrets are resolved before polling.

    The tenant UUID must come from a trusted scheduler/control-plane binding,
    never a customer request, webhook body, or provider record.
    """
    if not isinstance(tenant_id, UUID):
        raise ValueError("tenant_id must be a UUID")
    key_material = key_resolver.resolve(tenant_id)
    if not isinstance(key_material, TenantNdrKeyMaterial):
        raise TypeError("key resolver returned invalid NDR key material")

    def ingest(record: TmsNdrRecord) -> PollRecordDisposition:
        with session_factory() as session:
            with session.begin():
                set_tenant_context(session, tenant_id)
                disposition = ingest_polled_ndr_record(
                    session,
                    tenant_id,
                    record,
                    key_material=key_material,
                )
            return disposition

    return ingest
