"""Pure tests for tenant-scoped AWB and NDR identity construction."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from app.integrations.tms.schemas import TmsNdrRecord
from app.services.ingestion.adapter import (
    TenantNdrKeyMaterial,
    build_awb_lookup_hmac,
    build_poll_ingestion_candidate,
)
from pydantic import SecretStr


def _key_material() -> TenantNdrKeyMaterial:
    return TenantNdrKeyMaterial(
        awb_lookup_key=SecretStr("integration-awb-lookup-key-material-32"),
        fingerprint_keys={
            1: SecretStr("integration-fingerprint-key-material-v1-32"),
            2: SecretStr("integration-fingerprint-key-material-v2-32"),
        },
        primary_fingerprint_key_version=2,
    )


def _record(
    *,
    ndr_id: str | None = "NDR-1",
    reason_code: str = "CUSTOMER_NOT_REACHABLE",
) -> TmsNdrRecord:
    return TmsNdrRecord(
        ndr_id=ndr_id,
        awb="  abcd123456  ",
        brand="Demo",
        reason_code=reason_code,
        attempt_no=2,
        attempted_at=datetime(2026, 12, 24, 10, 0, tzinfo=UTC),
    )


def test_awb_lookup_hmac_is_tenant_scoped_and_case_normalized() -> None:
    tenant_a, tenant_b = uuid4(), uuid4()
    key = SecretStr("integration-awb-lookup-key-material-32")
    token = build_awb_lookup_hmac(tenant_a, " abcd123456 ", key=key)

    assert token == build_awb_lookup_hmac(tenant_a, "ABCD123456", key=key)
    assert token != build_awb_lookup_hmac(tenant_b, "ABCD123456", key=key)
    assert len(token) == 32
    assert b"ABCD123456" not in token


def test_poll_candidate_uses_versioned_fallback_identity_not_unverified_ndr_id() -> None:
    tenant_id, shipment_id = uuid4(), uuid4()
    keys = _key_material()
    record = _record(ndr_id="NDR-1")

    candidate = build_poll_ingestion_candidate(
        tenant_id,
        shipment_id,
        record,
        key_material=keys,
    )
    same_event_with_other_provider_id = build_poll_ingestion_candidate(
        tenant_id,
        shipment_id,
        _record(ndr_id="NDR-OTHER"),
        key_material=keys,
    )

    assert candidate.external_ndr_id is None
    assert candidate.external_ndr_id_verified is False
    assert candidate.fingerprints == same_event_with_other_provider_id.fingerprints
    assert candidate.primary_fingerprint_key_version == 2
    assert candidate.occurred_at == candidate.attempted_at


def test_different_attempt_dimensions_produce_different_identity() -> None:
    tenant_id, shipment_id = uuid4(), uuid4()
    keys = _key_material()
    first = build_poll_ingestion_candidate(
        tenant_id, shipment_id, _record(reason_code="CUSTOMER_NOT_REACHABLE"), key_material=keys
    )
    second = build_poll_ingestion_candidate(
        tenant_id, shipment_id, _record(reason_code="ADDRESS_ISSUE"), key_material=keys
    )

    assert first.fingerprints != second.fingerprints


def test_fallback_identity_rejects_missing_attempt_number_or_timestamp() -> None:
    tenant_id, shipment_id = uuid4(), uuid4()
    keys = _key_material()
    missing_attempt = TmsNdrRecord(
        ndr_id=None,
        awb="ABCD123456",
        reason_code="CUSTOMER_NOT_REACHABLE",
        attempt_no=None,
        attempted_at=datetime(2026, 12, 24, 10, 0, tzinfo=UTC),
    )
    with pytest.raises(ValueError, match="attempt_no"):
        build_poll_ingestion_candidate(
            tenant_id, shipment_id, missing_attempt, key_material=keys
        )
