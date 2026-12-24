"""Versioned event identity unit tests."""

from datetime import UTC, datetime, timedelta, timezone
from uuid import uuid4

import pytest
from app.services.ingestion.identity import build_ndr_fingerprints, normalized_payload_hash
from app.services.ingestion.ndr import NdrIngestionCandidate
from pydantic import SecretStr


def test_fingerprint_versions_support_rotation() -> None:
    tenant_id = uuid4()
    old = build_ndr_fingerprints(
        tenant_id,
        b"stable-provider-identity",
        keys={1: SecretStr("old-key-material")},
        primary_key_version=1,
    )
    dual = build_ndr_fingerprints(
        tenant_id,
        b"stable-provider-identity",
        keys={1: "old-key-material", 2: "new-key-material"},
        primary_key_version=2,
    )
    assert old.fingerprints[0].digest in {x.digest for x in dual.fingerprints}
    assert dual.primary_key_version == 2
    assert len(dual.fingerprints[1].digest) == 32


@pytest.mark.parametrize(
    "identity,keys,version",
    [
        (b"", {1: "x"}, 1),
        (b"abc", {}, 1),
        (b"abc", {2: "x"}, 1),
        (b"abc", {1: ""}, 1),
        (b"x" * 2049, {1: "x"}, 1),
        (b"abc", {0: "x"}, 0),
    ],
)
def test_bad_fingerprint_inputs_fail_closed(identity, keys, version) -> None:
    with pytest.raises((ValueError, TypeError)):
        build_ndr_fingerprints(
            uuid4(), identity, keys=keys, primary_key_version=version
        )


def test_payload_hash_is_deterministic() -> None:
    when = datetime(2026, 12, 24, 10, 0, tzinfo=UTC)
    values = dict(reason_code="NDR", attempt_no=1, attempted_at=None, occurred_at=when)
    assert normalized_payload_hash(**values) == normalized_payload_hash(**values)
    shifted = dict(
        values,
        occurred_at=when.astimezone(timezone(timedelta(hours=5, minutes=30))),
    )
    assert normalized_payload_hash(**values) == normalized_payload_hash(**shifted)


def test_external_ndr_id_requires_verified_contract() -> None:
    tenant_id = uuid4()
    fp = build_ndr_fingerprints(
        tenant_id, b"identity", keys={1: "secret"}, primary_key_version=1
    )
    payload = {
        "tenant_id": tenant_id,
        "shipment_id": uuid4(),
        "source": "POLL",
        "reason_code": "NDR",
        "occurred_at": datetime.now(UTC),
        "fingerprints": [
            {"key_version": 1, "digest": fp.fingerprints[0].digest}
        ],
        "primary_fingerprint_key_version": 1,
        "normalized_payload_hash": b"h" * 32,
        "external_ndr_id": "external-1",
    }
    with pytest.raises(ValueError, match="verified provider contract"):
        NdrIngestionCandidate(**payload)
