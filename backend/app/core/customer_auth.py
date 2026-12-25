"""Customer one-time grant and HttpOnly session primitives (OD-1, OD-3)."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime

DEFAULT_GRANT_TTL_SECONDS = 86_400  # 24 hours
MIN_GRANT_TTL_SECONDS = 60
MAX_GRANT_TTL_SECONDS = 259_200  # 72 hours
CUSTOMER_SESSION_COOKIE_NAME = "relayx_customer_session"


def clamp_grant_ttl(ttl_seconds: int | None) -> int:
    """Return a bounded customer-grant TTL in seconds (24h default, 72h max)."""
    if ttl_seconds is None:
        return DEFAULT_GRANT_TTL_SECONDS
    if ttl_seconds < MIN_GRANT_TTL_SECONDS:
        raise ValueError(f"ttl_seconds must be at least {MIN_GRANT_TTL_SECONDS}")
    if ttl_seconds > MAX_GRANT_TTL_SECONDS:
        raise ValueError(f"ttl_seconds must not exceed {MAX_GRANT_TTL_SECONDS}")
    return ttl_seconds


def hash_token_digest(raw_token: str) -> bytes:
    """Return the 32-byte SHA-256 digest of a one-time grant or session token."""
    normalized = raw_token.strip()
    if not normalized:
        raise ValueError("Token must not be empty")
    return hashlib.sha256(normalized.encode("utf-8")).digest()


def build_customer_session_cookie_params(
    expires_at: datetime,
    *,
    secure: bool = True,
) -> dict[str, object]:
    """Return FastAPI/Starlette cookie kwargs for the HttpOnly customer session."""
    if expires_at.tzinfo is None:
        expires_utc = expires_at.replace(tzinfo=UTC)
    else:
        expires_utc = expires_at.astimezone(UTC)
    return {
        "key": CUSTOMER_SESSION_COOKIE_NAME,
        "httponly": True,
        "secure": secure,
        "samesite": "lax",
        "path": "/",
        "expires": expires_utc,
    }
