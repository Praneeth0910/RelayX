"""Versioned HMAC identities and canonical normalized-payload hashes."""

from __future__ import annotations

import hashlib
import hmac
import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TypeAlias
from uuid import UUID

from pydantic import SecretStr

KeyMaterial: TypeAlias = bytes | str | SecretStr


@dataclass(frozen=True, slots=True)
class VersionedFingerprint:
    key_version: int
    digest: bytes


@dataclass(frozen=True, slots=True)
class NdrFingerprintSet:
    primary_key_version: int
    fingerprints: tuple[VersionedFingerprint, ...]


def build_ndr_fingerprints(
    tenant_id: UUID,
    canonical_identity: bytes,
    *,
    keys: Mapping[int, KeyMaterial],
    primary_key_version: int,
) -> NdrFingerprintSet:
    """Only provider-confirmed stable fields may enter canonical_identity."""
    if not isinstance(tenant_id, UUID):
        raise ValueError("tenant_id must be a UUID")
    if not isinstance(canonical_identity, bytes) or not canonical_identity:
        raise ValueError("canonical_identity must be non-empty bytes")
    if len(canonical_identity) > 2048:
        raise ValueError("canonical_identity exceeds 2048 bytes")
    if not keys or primary_key_version not in keys:
        raise ValueError("primary version must exist in a non-empty keyring")
    results = []
    for version, material in sorted(keys.items()):
        if not isinstance(version, int) or version <= 0:
            raise ValueError("key versions must be positive integers")
        if isinstance(material, SecretStr):
            key = material.get_secret_value().encode()
        elif isinstance(material, str):
            key = material.encode()
        elif isinstance(material, bytes):
            key = material
        else:
            raise TypeError("key material must be bytes, str, or SecretStr")
        if not key:
            raise ValueError("fingerprint keys must not be empty")
        domain = (
            b"relayx:ndr-event-fingerprint:v1\x00"
            + tenant_id.bytes
            + version.to_bytes(4, "big")
            + b"\x00"
        )
        results.append(
            VersionedFingerprint(
                version,
                hmac.new(key, domain + canonical_identity, hashlib.sha256).digest(),
            )
        )
    return NdrFingerprintSet(primary_key_version, tuple(results))


def normalized_payload_hash(
    *,
    reason_code: str,
    attempt_no: int | None,
    attempted_at: datetime | None,
    occurred_at: datetime,
    external_ndr_id: str | None = None,
) -> bytes:
    fields = {
        "reason_code": reason_code,
        "attempt_no": attempt_no,
        "attempted_at": attempted_at.astimezone(UTC).isoformat() if attempted_at else None,
        "occurred_at": occurred_at.astimezone(UTC).isoformat(),
        "external_ndr_id": external_ndr_id,
    }
    raw = json.dumps(
        fields, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode()
    return hashlib.sha256(raw).digest()
