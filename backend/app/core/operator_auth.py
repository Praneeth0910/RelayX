"""Provider-neutral OIDC/JWKS operator authentication and authorization primitives."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from functools import lru_cache
from uuid import UUID

from cryptography.hazmat.primitives.asymmetric import ec, rsa

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import Settings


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


class _RejectRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Reject every JWKS HTTP redirect instead of following an untrusted target."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> None:
        return None


class _PinnedPyJWKClient(jwt.PyJWKClient):
    """PyJWT client that fetches only the configured JWKS URL and never follows redirects."""

    def fetch_data(self) -> Any:
        request = urllib.request.Request(url=self.uri, headers=self.headers)
        opener = urllib.request.build_opener(
            _RejectRedirectHandler(),
            urllib.request.HTTPSHandler(context=self.ssl_context),
        )
        try:
            with opener.open(request, timeout=self.timeout) as response:
                jwk_set = json.load(response)
        except (urllib.error.URLError, TimeoutError) as exc:
            if isinstance(exc, urllib.error.HTTPError):
                exc.close()
            raise jwt.PyJWKClientConnectionError(
                "Failed to fetch the configured JWKS endpoint; redirects are disabled"
            ) from exc

        if self.jwk_set_cache is not None:
            self.jwk_set_cache.put(jwk_set)
        return jwk_set


@lru_cache(maxsize=8)
def _get_jwks_client(jwks_url: str) -> _PinnedPyJWKClient:
    """Reuse a pinned JWKS client with a five-minute key-set cache and bounded HTTP timeout."""

    return _PinnedPyJWKClient(
        jwks_url,
        timeout=5,
        cache_jwk_set=True,
        lifespan=300,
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


def verify_operator_token(
    token: str,
    settings: Settings,
    *,
    jwks_client: jwt.PyJWKClient | None = None,
) -> OperatorPrincipal:
    """Verify an operator access token using the configured issuer's public JWKS."""

    if not settings.operator_auth_enabled:
        raise OperatorAuthNotConfigured("Operator authentication is not configured")

    allowed_algorithms = settings.operator_jwt_algorithms.split(",")
    try:
        header = jwt.get_unverified_header(token)
    except jwt.InvalidTokenError as exc:
        raise InvalidOperatorToken from exc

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
