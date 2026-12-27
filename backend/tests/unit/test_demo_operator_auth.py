"""Security tests for the isolated local judge-demo operator issuer."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
from app.core.config import Settings
from app.core.operator_auth import (
    DEMO_OPERATOR_ISSUER,
    DEMO_OPERATOR_KID,
    DEMO_OPERATOR_PERMISSIONS,
    InvalidOperatorToken,
    issue_demo_operator_token,
    verify_operator_token,
)
from pydantic import SecretStr, ValidationError

DEMO_SECRET = SecretStr("local-demo-token-signing-secret-material-unique-00001")
IDEMPOTENCY_SECRET = SecretStr("local-demo-operator-idempotency-secret-unique-00002")
AUTH_SECRET = SecretStr("local-demo-api-signing-secret-material-unique-00003")


def demo_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "_env_file": None,
        "app_env": "local",
        "auth_jwt_secret": AUTH_SECRET,
        "database_url": "postgresql+psycopg://relayx_app:demo-runtime-secret@127.0.0.1:5432/relayx",
        "customer_chat_acceptance_enabled": True,
        "customer_chat_allowed_origins": ["http://localhost:3000"],
        "tms_writes_enabled": False,
        "tms_dry_run": True,
        "demo_mode": True,
        "demo_operator_token_secret": DEMO_SECRET,
        "demo_tenant_id": uuid4(),
        "operator_idempotency_hmac_secret": IDEMPOTENCY_SECRET,
    }
    values.update(overrides)
    return Settings(**values)


def test_demo_token_is_tenant_bound_short_lived_and_uses_closed_permissions() -> None:
    settings = demo_settings()
    token = issue_demo_operator_token(settings)
    principal = verify_operator_token(token, settings)

    assert principal.tenant_id == settings.demo_tenant_id
    assert principal.subject == "relayx-demo-operator"
    assert principal.issuer == DEMO_OPERATOR_ISSUER
    assert principal.permissions == DEMO_OPERATOR_PERMISSIONS
    assert principal.expires_at > datetime.now(UTC)
    assert principal.expires_at <= datetime.now(UTC) + timedelta(minutes=15)


def test_demo_token_rejects_another_tenant_even_when_signed_with_the_demo_key() -> None:
    settings = demo_settings()
    now = int(datetime.now(UTC).timestamp())
    forged = jwt.encode(
        {
            "sub": "relayx-demo-operator",
            "tenant_id": str(uuid4()),
            "iss": DEMO_OPERATOR_ISSUER,
            "aud": settings.auth_jwt_audience,
            "iat": now,
            "nbf": now,
            "exp": now + 300,
            "principal_type": "operator",
            "permissions": sorted(permission.value for permission in DEMO_OPERATOR_PERMISSIONS),
            "demo_mode": True,
        },
        DEMO_SECRET.get_secret_value(),
        algorithm="HS256",
        headers={"kid": DEMO_OPERATOR_KID},
    )

    with pytest.raises(InvalidOperatorToken):
        verify_operator_token(forged, settings)


def test_demo_token_rejects_permission_expansion() -> None:
    settings = demo_settings()
    now = int(datetime.now(UTC).timestamp())
    forged = jwt.encode(
        {
            "sub": "relayx-demo-operator",
            "tenant_id": str(settings.demo_tenant_id),
            "iss": DEMO_OPERATOR_ISSUER,
            "aud": settings.auth_jwt_audience,
            "iat": now,
            "nbf": now,
            "exp": now + 300,
            "principal_type": "operator",
            "permissions": [
                *sorted(permission.value for permission in DEMO_OPERATOR_PERMISSIONS),
                "brand:write",
            ],
            "demo_mode": True,
        },
        DEMO_SECRET.get_secret_value(),
        algorithm="HS256",
        headers={"kid": DEMO_OPERATOR_KID},
    )

    with pytest.raises(InvalidOperatorToken):
        verify_operator_token(forged, settings)


def test_demo_token_expiry_and_discovery_headers_are_enforced() -> None:
    settings = demo_settings()
    expired = issue_demo_operator_token(settings, now=datetime.now(UTC) - timedelta(hours=1))
    with pytest.raises(InvalidOperatorToken):
        verify_operator_token(expired, settings)

    now = int(datetime.now(UTC).timestamp())
    with_discovery_header = jwt.encode(
        {
            "sub": "relayx-demo-operator",
            "tenant_id": str(settings.demo_tenant_id),
            "iss": DEMO_OPERATOR_ISSUER,
            "aud": settings.auth_jwt_audience,
            "iat": now,
            "nbf": now,
            "exp": now + 300,
            "principal_type": "operator",
            "permissions": sorted(permission.value for permission in DEMO_OPERATOR_PERMISSIONS),
            "demo_mode": True,
        },
        DEMO_SECRET.get_secret_value(),
        algorithm="HS256",
        headers={"kid": DEMO_OPERATOR_KID, "jku": "https://attacker.example/jwks"},
    )
    with pytest.raises(InvalidOperatorToken):
        verify_operator_token(with_discovery_header, settings)


def test_demo_mode_requires_local_app_customer_chat_and_tms_off() -> None:
    with pytest.raises(ValidationError, match="APP_ENV=local"):
        demo_settings(app_env="staging")

    with pytest.raises(ValidationError, match="CUSTOMER_CHAT_ACCEPTANCE_ENABLED"):
        demo_settings(customer_chat_acceptance_enabled=False)

    with pytest.raises(ValidationError, match="TMS_WRITES_ENABLED=false"):
        demo_settings(tms_writes_enabled=True)

    with pytest.raises(ValidationError, match="evaluation endpoints"):
        demo_settings(enable_eval_endpoints=True)

    with pytest.raises(ValidationError, match="must not reuse AUTH_JWT_SECRET"):
        demo_settings(demo_operator_token_secret=AUTH_SECRET)

    with pytest.raises(ValidationError, match="OPERATOR_IDEMPOTENCY_HMAC_SECRET"):
        demo_settings(operator_idempotency_hmac_secret=None)


def test_demo_mode_cannot_mix_with_external_oidc_configuration() -> None:
    with pytest.raises(ValidationError, match="not external OIDC"):
        demo_settings(
            operator_jwks_url="https://identity.example.test/jwks",
            operator_jwt_issuer="https://identity.example.test/",
            operator_jwt_audience="relayx-api",
        )

def test_demo_disabled_normalizes_empty_compose_optional_values() -> None:
    settings = Settings(
        _env_file=None,
        app_env="local",
        auth_jwt_secret=AUTH_SECRET,
        demo_mode=False,
        demo_operator_token_secret="",
        demo_tenant_id="",
    )

    assert settings.demo_operator_token_secret is None
    assert settings.demo_tenant_id is None
    assert settings.operator_auth_enabled is False
\n