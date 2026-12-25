from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import jwt
import pytest
from fastapi import HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import SecretStr

from app.core.config import Settings
from app.core.security import get_current_tenant

SECRET = "unit-test-signing-secret-with-at-least-32-characters"


@pytest.fixture
def settings() -> Settings:
    return Settings(
        _env_file=None,
        auth_jwt_secret=SecretStr(SECRET),
        auth_jwt_issuer="relayx-test",
        auth_jwt_audience="relayx-api-test",
    )


def make_request(settings: Settings, headers: list[tuple[bytes, bytes]] | None = None) -> Request:
    app = SimpleNamespace(state=SimpleNamespace(settings=settings))
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/",
            "headers": headers or [],
            "app": app,
        }
    )


def create_token(
    settings: Settings,
    *,
    tenant_id: str | None = None,
    expires_at: datetime | None = None,
    issuer: str | None = None,
    audience: str | None = None,
) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": "unit-test-subject",
        "tenant_id": tenant_id or str(uuid4()),
        "iss": issuer or settings.auth_jwt_issuer,
        "aud": audience or settings.auth_jwt_audience,
        "iat": now,
        "exp": expires_at or now + timedelta(minutes=5),
    }
    return jwt.encode(payload, SECRET, algorithm="HS256")


def credentials(token: str) -> HTTPAuthorizationCredentials:
    return HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)


def test_valid_token_returns_tenant_principal(settings: Settings) -> None:
    tenant_id = uuid4()
    token = create_token(settings, tenant_id=str(tenant_id))

    principal = get_current_tenant(make_request(settings), credentials(token))

    assert principal.tenant_id == tenant_id
    assert principal.subject == "unit-test-subject"


def test_missing_token_is_rejected(settings: Settings) -> None:
    with pytest.raises(HTTPException) as exc:
        get_current_tenant(make_request(settings), None)
    assert exc.value.status_code == 401


@pytest.mark.parametrize(
    "kwargs",
    [
        {"expires_at": datetime.now(UTC) - timedelta(minutes=1)},
        {"issuer": "wrong-issuer"},
        {"audience": "wrong-audience"},
    ],
)
def test_expired_or_wrong_context_token_is_rejected(settings: Settings, kwargs: dict) -> None:
    with pytest.raises(HTTPException) as exc:
        get_current_tenant(make_request(settings), credentials(create_token(settings, **kwargs)))
    assert exc.value.status_code == 401


def test_malformed_token_is_rejected(settings: Settings) -> None:
    with pytest.raises(HTTPException) as exc:
        get_current_tenant(make_request(settings), credentials("not-a-jwt"))
    assert exc.value.status_code == 401


def test_invalid_tenant_uuid_is_rejected(settings: Settings) -> None:
    token = create_token(settings, tenant_id="not-a-uuid")
    with pytest.raises(HTTPException) as exc:
        get_current_tenant(make_request(settings), credentials(token))
    assert exc.value.status_code == 401


def test_unsigned_tenant_header_cannot_override_signed_tenant_claim(settings: Settings) -> None:
    signed_tenant = uuid4()
    attacker_tenant = uuid4()
    token = create_token(settings, tenant_id=str(signed_tenant))
    request = make_request(
        settings,
        headers=[(b"x-tenant-id", str(attacker_tenant).encode("ascii"))],
    )

    principal = get_current_tenant(request, credentials(token))

    assert principal.tenant_id == signed_tenant
    assert principal.tenant_id != attacker_tenant
