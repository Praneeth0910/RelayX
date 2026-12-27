"""Provider-neutral OIDC/JWKS operator authentication and authorization primitives."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from functools import lru_cache
from uuid import UUID

import jwt
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import Settings


DEMO_OPERATOR_ISSUER = "relayx-local-demo"
DEMO_OPERATOR_KID = "relayx-demo-operator-v1"
DEMO_OPERATOR_MAX_TTL_SECONDS = 900
DEMO_OPERATOR_PERMISSIONS = frozenset(
    {
        OperatorPermission.DASHBOARD_READ,
        OperatorPermission.QUEUE_READ,
        OperatorPermission.CONVERSATION_READ,
        OperatorPermission.CONVERSATION_TAKEOVER,
        OperatorPermission.CONVERSATION_RELEASE,
        OperatorPermission.BRAND_READ,
    }
)


class OperatorPermission(StrEnum):
    """Closed permission vocabulary accepted from a verified operator token."""

    DASHBOARD_READ = "dashboard:read"
    QUEUE_READ = "queue:read"
    CONVERSATION_READ = "conversation:read"
    MESSAGE_SEND = "message:send"
    CONVERSATION_TAKEOVER = "conversation:takeover"
    CONVERSATION_RELEASE = "conversation:release"
    BRAND_READ = "brand:read"
    BRAND_WRITE = "brand:write"
    AUDIT_READ = "audit:read"


@dataclass(frozen=True, slots=True)
class OperatorPrincipal:
    """Immutable operator identity derived only from a verified signed token."""

    tenant_id: UUID
    subject: str
    permissions: frozenset[OperatorPermission]
    expires_at: datetime
    issuer: str


class OperatorAuthNotConfigured(RuntimeError):
    """Raised when operator authentication has not been configured."""


class OperatorIdentityProviderUnavailable(RuntimeError):
    """Raised when the configured JWKS endpoint cannot be reached."""


class InvalidOperatorToken(ValueError):
    """Raised when an operator token or one of its claims is invalid."""


_operator_bearer = HTTPBearer(auto_error=False)


@lru_cache(maxsize=8)
def _get_jwks_client(jwks_url: str) -> jwt.PyJWKClient:
    """Reuse the patched PyJWT client with bounded timeout, cache and refresh cooldown."""

    return jwt.PyJWKClient(
        jwks_url,
        timeout=5,
        cache_jwk_set=True,
        lifespan=300,
        cooldown_duration=30,
    )


def _validate_signing_key(key: object, algorithm: str) -> None:
    """Require the asymmetric public-key type and strength for the selected algorithm."""

    if algorithm == "RS256":
        if not isinstance(key, rsa.RSAPublicKey) or key.key_size < 2048:
            raise InvalidOperatorToken("RS256 requires an RSA public key of at least 2048 bits")
        return

    if algorithm == "ES256":
        if not isinstance(key, ec.EllipticCurvePublicKey):
            raise InvalidOperatorToken("ES256 requires an elliptic-curve public key")
        if key.curve.name != "secp256r1":
            raise InvalidOperatorToken("ES256 requires the P-256 curve")
        return

    raise InvalidOperatorToken("Operator token algorithm is not allowed")


def issue_demo_operator_token(
    settings: Settings,
    *,
    now: datetime | None = None,
    lifetime_seconds: int = DEMO_OPERATOR_MAX_TTL_SECONDS,
) -> str:
    """Issue a short-lived local-only token for the explicitly enabled demo profile."""
    if not settings.demo_mode or settings.app_env != "local":
        raise OperatorAuthNotConfigured("local demo operator authentication is not enabled")
    if settings.demo_tenant_id is None or settings.demo_operator_token_secret is None:
        raise OperatorAuthNotConfigured("local demo operator authentication is incomplete")
    if (
        isinstance(lifetime_seconds, bool)
        or not isinstance(lifetime_seconds, int)
        or not 60 <= lifetime_seconds <= DEMO_OPERATOR_MAX_TTL_SECONDS
    ):
        raise ValueError("demo operator token lifetime must be between 60 and 900 seconds")
    current = now or datetime.now(UTC)
    if current.tzinfo is None or current.utcoffset() is None:
        raise ValueError("demo operator token time must be timezone-aware")
    issued_at = int(current.timestamp())
    claims = {
        "sub": "relayx-demo-operator",
        "tenant_id": str(settings.demo_tenant_id),
        "iss": DEMO_OPERATOR_ISSUER,
        "aud": settings.auth_jwt_audience,
        "iat": issued_at,
        "nbf": issued_at,
        "exp": issued_at + lifetime_seconds,
        "principal_type": "operator",
        "permissions": sorted(permission.value for permission in DEMO_OPERATOR_PERMISSIONS),
        "demo_mode": True,
    }
    return jwt.encode(
        claims,
        settings.demo_operator_token_secret.get_secret_value(),
        algorithm="HS256",
        headers={"kid": DEMO_OPERATOR_KID},
    )


def _verify_demo_operator_token(
    token: str,
    settings: Settings,
    header: dict[str, object],
) -> OperatorPrincipal:
    """Verify a token from the local demo issuer without weakening the OIDC path."""
    if (
        settings.app_env != "local"
        or not settings.demo_mode
        or settings.demo_tenant_id is None
        or settings.demo_operator_token_secret is None
        or header.get("alg") != "HS256"
        or header.get("kid") != DEMO_OPERATOR_KID
        or {"jku", "x5u", "jwk", "crit"}.intersection(header)
    ):
        raise InvalidOperatorToken("Local demo operator token is not accepted")
    try:
        claims = jwt.decode(
            token,
            settings.demo_operator_token_secret.get_secret_value(),
            algorithms=["HS256"],
            audience=settings.auth_jwt_audience,
            issuer=DEMO_OPERATOR_ISSUER,
            leeway=settings.auth_jwt_leeway_seconds,
            options={
                "require": [
                    "exp",
                    "iat",
                    "nbf",
                    "sub",
                    "tenant_id",
                    "iss",
                    "aud",
                    "principal_type",
                    "permissions",
                    "demo_mode",
                ],
                "verify_nbf": True,
            },
        )
        if (
            claims["demo_mode"] is not True
            or claims["principal_type"] != "operator"
            or claims["sub"] != "relayx-demo-operator"
            or claims["iss"] != DEMO_OPERATOR_ISSUER
            or claims["aud"] != settings.auth_jwt_audience
            or claims["tenant_id"] != str(settings.demo_tenant_id)
        ):
            raise ValueError("Local demo operator claims are outside the configured scope")
        for timestamp_claim in ("iat", "exp", "nbf"):
            value = claims.get(timestamp_claim)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"Invalid {timestamp_claim} claim")
        issued_at = float(claims["iat"])
        expires_at_value = float(claims["exp"])
        if (
            expires_at_value <= issued_at
            or expires_at_value - issued_at > DEMO_OPERATOR_MAX_TTL_SECONDS
        ):
            raise ValueError("Local demo operator token lifetime is invalid")
        raw_permissions = claims["permissions"]
        if not isinstance(raw_permissions, list) or not all(
            isinstance(item, str) for item in raw_permissions
        ):
            raise ValueError("Invalid demo operator permissions")
        if len(raw_permissions) != len(set(raw_permissions)):
            raise ValueError("Duplicate demo operator permissions")
        permissions = frozenset(OperatorPermission(item) for item in raw_permissions)
        if permissions != DEMO_OPERATOR_PERMISSIONS:
            raise ValueError("Demo operator permission set is not the fixed local allowlist")
        return OperatorPrincipal(
            tenant_id=settings.demo_tenant_id,
            subject="relayx-demo-operator",
            permissions=permissions,
            expires_at=datetime.fromtimestamp(expires_at_value, tz=UTC),
            issuer=DEMO_OPERATOR_ISSUER,
        )
    except (
        jwt.InvalidTokenError,
        KeyError,
        TypeError,
        ValueError,
        OverflowError,
    ) as exc:
        raise InvalidOperatorToken from exc


def verify_operator_token(
    token: str,
    settings: Settings,
    *,
    jwks_client: jwt.PyJWKClient | None = None,
) -> OperatorPrincipal:
    """Verify an operator access token using the configured issuer's public JWKS."""

    if not settings.operator_auth_enabled:
        raise OperatorAuthNotConfigured("Operator authentication is not configured")

    try:
        header = jwt.get_unverified_header(token)
    except jwt.InvalidTokenError as exc:
        raise InvalidOperatorToken from exc

    if settings.demo_mode:
        return _verify_demo_operator_token(token, settings, header)

    allowed_algorithms = settings.operator_jwt_algorithms.split(",")

    key_id = header.get("kid")
    if not isinstance(key_id, str) or not key_id or len(key_id) > 256:
        raise InvalidOperatorToken("Operator token must contain a bounded key id")
    if header.get("alg") not in allowed_algorithms:
        raise InvalidOperatorToken("Operator token algorithm is not allowed")
    if {"jku", "x5u", "jwk", "crit"}.intersection(header):
        raise InvalidOperatorToken("Token-provided key discovery metadata is not allowed")

    if jwks_client is None:
        assert settings.operator_jwks_url is not None
        jwks_client = _get_jwks_client(str(settings.operator_jwks_url))

    try:
        resolved_key = jwks_client.get_signing_key_from_jwt(token)
        signing_key = resolved_key.key
        key_algorithm = getattr(resolved_key, "algorithm_name", None)
        if key_algorithm is not None and key_algorithm != header["alg"]:
            raise InvalidOperatorToken("JWKS key algorithm does not match token header")
        _validate_signing_key(signing_key, header["alg"])
    except jwt.PyJWKClientConnectionError as exc:
        raise OperatorIdentityProviderUnavailable from exc
    except jwt.PyJWKClientError as exc:
        raise InvalidOperatorToken from exc

    try:
        claims = jwt.decode(
            token,
            signing_key,
            algorithms=allowed_algorithms,
            audience=settings.operator_jwt_audience,
            issuer=settings.operator_jwt_issuer,
            leeway=settings.auth_jwt_leeway_seconds,
            options={
                "require": [
                    "exp",
                    "iat",
                    "sub",
                    "tenant_id",
                    "iss",
                    "aud",
                    "principal_type",
                    "permissions",
                ],
                "verify_nbf": True,
            },
        )
        if claims["principal_type"] != "operator":
            raise ValueError("Unexpected principal type")
        if claims["iss"] != settings.operator_jwt_issuer:
            raise ValueError("Operator issuer must match exactly")
        if claims["aud"] != settings.operator_jwt_audience:
            raise ValueError("Operator audience must match exactly")
        for timestamp_claim in ("iat", "exp", "nbf"):
            value = claims.get(timestamp_claim)
            if value is not None and (
                isinstance(value, bool) or not isinstance(value, (int, float))
            ):
                raise ValueError(f"Invalid {timestamp_claim} claim")

        raw_subject = claims["sub"]
        if (
            not isinstance(raw_subject, str)
            or not raw_subject.strip()
            or raw_subject != raw_subject.strip()
        ):
            raise ValueError("Invalid operator subject")

        raw_tenant_id = claims["tenant_id"]
        if not isinstance(raw_tenant_id, str):
            raise ValueError("Invalid operator tenant claim")
        tenant_id = UUID(raw_tenant_id)
        raw_permissions = claims["permissions"]
        if not isinstance(raw_permissions, list) or not all(
            isinstance(item, str) for item in raw_permissions
        ):
            raise ValueError("Invalid operator permissions claim")
        if len(raw_permissions) != len(set(raw_permissions)):
            raise ValueError("Duplicate operator permissions")

        permissions = frozenset(OperatorPermission(item) for item in raw_permissions)
        expires_at = datetime.fromtimestamp(float(claims["exp"]), tz=UTC)
        issuer = claims["iss"]
        if not isinstance(issuer, str) or not issuer:
            raise ValueError("Invalid operator issuer")

        return OperatorPrincipal(
            tenant_id=tenant_id,
            subject=raw_subject,
            permissions=permissions,
            expires_at=expires_at,
            issuer=issuer,
        )
    except (
        jwt.InvalidTokenError,
        KeyError,
        TypeError,
        ValueError,
        OverflowError,
    ) as exc:
        raise InvalidOperatorToken from exc


def get_current_operator(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_operator_bearer),
) -> OperatorPrincipal:
    """Resolve an operator from a signed bearer token; never trust browser tenant input."""

    settings: Settings = request.app.state.settings
    if not settings.operator_auth_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Operator authentication is not configured",
        )

    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Operator bearer token required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        return verify_operator_token(credentials.credentials, settings)
    except OperatorAuthNotConfigured as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Operator authentication is not configured",
        ) from exc
    except OperatorIdentityProviderUnavailable as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Operator identity verification is temporarily unavailable",
        ) from exc
    except InvalidOperatorToken as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired operator token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def require_operator_permission(
    permission: OperatorPermission,
) -> Callable[..., OperatorPrincipal]:
    """Build a FastAPI dependency that enforces one server-side permission."""

    def dependency(
        principal: OperatorPrincipal = Depends(get_current_operator),
    ) -> OperatorPrincipal:
        if permission not in principal.permissions:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Operator permission denied",
            )
        return principal

    return dependency
