"""Platform tests for OD-1 customer grant TTLs, token hashing, and HttpOnly cookies."""

from datetime import UTC, datetime, timedelta

import pytest
from app.core.customer_auth import (
    CUSTOMER_SESSION_COOKIE_NAME,
    DEFAULT_GRANT_TTL_SECONDS,
    MAX_GRANT_TTL_SECONDS,
    build_customer_session_cookie_params,
    clamp_grant_ttl,
    hash_token_digest,
)

import pytest


def test_clamp_grant_ttl_defaults_to_24h_and_caps_at_72h() -> None:
    assert clamp_grant_ttl(None) == DEFAULT_GRANT_TTL_SECONDS == 86_400
    assert clamp_grant_ttl(3600) == 3600
    assert clamp_grant_ttl(MAX_GRANT_TTL_SECONDS) == 259_200

    with pytest.raises(ValueError):
        clamp_grant_ttl(59)
    with pytest.raises(ValueError):
        clamp_grant_ttl(MAX_GRANT_TTL_SECONDS + 1)


def test_hash_token_digest_returns_32_byte_sha256() -> None:
    digest = hash_token_digest("sample-one-time-token")
    assert len(digest) == 32
    assert digest == hash_token_digest("  sample-one-time-token  ")

    with pytest.raises(ValueError):
        hash_token_digest("   ")


def test_build_customer_session_cookie_params_enforces_httponly() -> None:
    expires = datetime.now(UTC) + timedelta(hours=24)
    params = build_customer_session_cookie_params(expires, secure=True)
    assert params["key"] == CUSTOMER_SESSION_COOKIE_NAME
    assert params["httponly"] is True
    assert params["secure"] is True
    assert params["samesite"] == "lax"
    assert params["path"] == "/"
    assert params["expires"] == expires
