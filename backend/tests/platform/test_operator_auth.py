"""Platform-owned operator authentication and tenant-session security tests."""

import io
import json
import jwt
import pytest
import urllib.error
import urllib.request
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

from cryptography.hazmat.primitives.asymmetric import ec, rsa
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import SecretStr, ValidationError

from app.core import operator_auth
from app.core.config import Settings
from app.core.operator_auth import (
    InvalidOperatorToken,
    OperatorAuthNotConfigured,
    OperatorIdentityProviderUnavailable,
    OperatorPermission,
    OperatorPrincipal,
    get_current_operator,
    require_operator_permission,
    verify_operator_token,
)
from app.core.security import TenantPrincipal, get_current_tenant
from app.db import session as db_session


ISSUER = "https://identity.example.test/"
AUDIENCE = "relayx-api"
TENANT_ID = uuid4()
SECRET = SecretStr("platform-test-secret-with-at-least-32-characters")


def base_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {"_env_file": None, "auth_jwt_secret": SECRET}
    values.update(overrides)
    return Settings(**values)


def operator_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "operator_jwks_url": "https://identity.example.test/.well-known/jwks.json",
        "operator_jwt_issuer": ISSUER,
        "operator_jwt_audience": AUDIENCE,
        "operator_jwt_algorithms": "RS256",
    }
    values.update(overrides)
    return base_settings(**values)


class FakeJwksClient:
    """Injected key resolver; tests never call an external identity provider."""

    def __init__(self, keys: dict[str, object]) -> None:
        self.keys = keys
        self.requested_kids: list[str] = []

    def get_signing_key_from_jwt(self, token: str) -> SimpleNamespace:
        kid = jwt.get_unverified_header(token).get("kid")
        self.requested_kids.append(kid)
        if kid not in self.keys:
            raise jwt.PyJWKClientError("unknown key id")
        entry = self.keys[kid]
        if isinstance(entry, tuple):
            key, algorithm_name = entry
        else:
            key = entry
            algorithm_name = jwt.get_unverified_header(token).get("alg")
        return SimpleNamespace(key=key, algorithm_name=algorithm_name)


@pytest.fixture
def rsa_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def jwks(rsa_key: rsa.RSAPrivateKey) -> FakeJwksClient:
    return FakeJwksClient({"rsa-key-1": rsa_key.public_key()})


def make_token(
    private_key: object,
    *,
    kid: str = "rsa-key-1",
    algorithm: str = "RS256",
    headers: dict[str, object] | None = None,
    **claim_overrides: object,
) -> str:
    now = datetime.now(UTC).replace(microsecond=0)
    claims: dict[str, object] = {
        "sub": "operator-123",
        "tenant_id": str(TENANT_ID),
        "iss": ISSUER,
        "aud": AUDIENCE,
        "iat": now,
        "exp": now + timedelta(minutes=5),
        "principal_type": "operator",
        "permissions": ["queue:read", "conversation:read"],
    }
    claims.update(claim_overrides)
    token_headers: dict[str, object] = {"kid": kid}
    token_headers.update(headers or {})
    return jwt.encode(
        claims,
        private_key,
        algorithm=algorithm,
        headers=token_headers,
    )


def test_operator_auth_is_disabled_without_complete_issuer_configuration() -> None:
    settings = base_settings(
        operator_jwks_url="",
        operator_jwt_issuer="",
        operator_jwt_audience="",
    )
    assert settings.operator_auth_enabled is False
    with pytest.raises(OperatorAuthNotConfigured):
        verify_operator_token("not-a-token", settings)


@pytest.mark.parametrize(
    "overrides",
    [
        {"operator_jwks_url": "https://identity.example.test/jwks"},
        {"operator_jwt_issuer": ISSUER},
        {"operator_jwt_audience": AUDIENCE},
    ],
)
def test_operator_settings_must_be_configured_together(overrides: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        base_settings(**overrides)


@pytest.mark.parametrize(
    "url",
    [
        "http://identity.example.test/jwks",
        "https://user:password@identity.example.test/jwks",
        "https://identity.example.test/jwks?tenant=untrusted",
        "https://identity.example.test/jwks#fragment",
    ],
)
def test_jwks_url_must_be_https_and_have_no_userinfo_query_or_fragment(url: str) -> None:
    with pytest.raises(ValidationError):
        operator_settings(operator_jwks_url=url)


@pytest.mark.parametrize("algorithms", ["HS256", "none", "RS256,RS256", "", "PS256"])
def test_only_unique_allowlisted_asymmetric_algorithms_are_configurable(algorithms: str) -> None:
    with pytest.raises(ValidationError):
        operator_settings(operator_jwt_algorithms=algorithms)


def test_valid_rs256_token_produces_immutable_tenant_bound_principal(
    rsa_key: rsa.RSAPrivateKey,
    jwks: FakeJwksClient,
) -> None:
    principal = verify_operator_token(
        make_token(rsa_key),
        operator_settings(),
        jwks_client=jwks,
    )

    assert principal == OperatorPrincipal(
        tenant_id=TENANT_ID,
        subject="operator-123",
        permissions=frozenset(
            {OperatorPermission.QUEUE_READ, OperatorPermission.CONVERSATION_READ}
        ),
        expires_at=principal.expires_at,
        issuer=ISSUER,
    )
    assert principal.expires_at.tzinfo is UTC
    assert jwks.requested_kids == ["rsa-key-1"]
    with pytest.raises(AttributeError):
        principal.subject = "different-operator"  # type: ignore[misc]


@pytest.mark.parametrize(
    "claims",
    [
        {"iss": "https://untrusted.example.test/"},
        {"aud": "another-api"},
        {"aud": [AUDIENCE, "another-api"]},
        {"exp": datetime.now(UTC) - timedelta(minutes=1)},
        {"exp": "not-a-number"},
        {"exp": True},
        {"nbf": datetime.now(UTC) + timedelta(minutes=5)},
        {"nbf": "not-a-number"},
        {"iat": datetime.now(UTC) + timedelta(minutes=5)},
        {"iat": "not-a-number"},
        {"principal_type": "tenant"},
        {"tenant_id": 12345},
        {"tenant_id": "not-a-uuid"},
        {"sub": " operator-123 "},
        {"permissions": "queue:read"},
        {"permissions": ["queue:read", 7]},
        {"permissions": ["queue:read", "queue:read"]},
        {"permissions": ["queue:read", "tenant:admin"]},
    ],
)
def test_invalid_signed_claims_fail_closed(
    rsa_key: rsa.RSAPrivateKey,
    jwks: FakeJwksClient,
    claims: dict[str, object],
) -> None:
    token = make_token(rsa_key, **claims)
    with pytest.raises(InvalidOperatorToken):
        verify_operator_token(token, operator_settings(), jwks_client=jwks)


def test_required_claims_are_enforced(
    rsa_key: rsa.RSAPrivateKey,
    jwks: FakeJwksClient,
) -> None:
    claims = {
        "sub": "operator-123",
        "tenant_id": str(TENANT_ID),
        "iss": ISSUER,
        "aud": AUDIENCE,
        "iat": datetime.now(UTC),
        "exp": datetime.now(UTC) + timedelta(minutes=5),
        "principal_type": "operator",
    }
    token = jwt.encode(claims, rsa_key, algorithm="RS256", headers={"kid": "rsa-key-1"})
    with pytest.raises(InvalidOperatorToken):
        verify_operator_token(token, operator_settings(), jwks_client=jwks)


def test_missing_or_oversized_kid_is_rejected_before_jwks_lookup(
    rsa_key: rsa.RSAPrivateKey,
    jwks: FakeJwksClient,
) -> None:
    missing_kid = make_token(rsa_key, headers={"kid": None})
    oversized_kid = make_token(rsa_key, kid="k" * 257)

    for token in (missing_kid, oversized_kid):
        with pytest.raises(InvalidOperatorToken):
            verify_operator_token(token, operator_settings(), jwks_client=jwks)

    assert jwks.requested_kids == []


@pytest.mark.parametrize(
    "headers",
    [
        {"jku": "https://attacker.example/jwks.json"},
        {"x5u": "https://attacker.example/cert.pem"},
        {"jwk": {"kty": "RSA", "kid": "attacker"}},
        {"crit": ["unhandled-header-extension"]},
    ],
)
def test_token_cannot_select_its_own_key_discovery_metadata(
    rsa_key: rsa.RSAPrivateKey,
    jwks: FakeJwksClient,
    headers: dict[str, object],
) -> None:
    token = make_token(rsa_key, headers=headers)
    with pytest.raises(InvalidOperatorToken):
        verify_operator_token(token, operator_settings(), jwks_client=jwks)
    assert jwks.requested_kids == []


def test_unsupported_hmac_algorithm_is_rejected_before_jwks_lookup(
    jwks: FakeJwksClient,
) -> None:
    token = make_token(
        "test-hmac-secret-that-is-at-least-thirty-two-bytes-long",
        algorithm="HS256",
        headers={"kid": "rsa-key-1"},
    )
    with pytest.raises(InvalidOperatorToken):
        verify_operator_token(token, operator_settings(), jwks_client=jwks)
    assert jwks.requested_kids == []


def test_unknown_kid_fails_closed(rsa_key: rsa.RSAPrivateKey, jwks: FakeJwksClient) -> None:
    token = make_token(rsa_key, kid="not-present")
    with pytest.raises(InvalidOperatorToken):
        verify_operator_token(token, operator_settings(), jwks_client=jwks)
    assert jwks.requested_kids == ["not-present"]


def test_key_rotation_accepts_a_new_kid_from_the_refreshed_jwks_set(
    jwks: FakeJwksClient,
) -> None:
    rotated_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwks.keys["rsa-key-2"] = rotated_key.public_key()
    token = make_token(rotated_key, kid="rsa-key-2")

    principal = verify_operator_token(token, operator_settings(), jwks_client=jwks)

    assert principal.subject == "operator-123"
    assert jwks.requested_kids == ["rsa-key-2"]


def test_rs256_rejects_weak_or_wrong_key_types(
    jwks: FakeJwksClient,
) -> None:
    weak_rsa = rsa.generate_private_key(public_exponent=65537, key_size=1024)
    wrong_type = ec.generate_private_key(ec.SECP256R1())
    settings = operator_settings()

    for signing_key in (weak_rsa.public_key(), wrong_type.public_key()):
        jwks.keys["rsa-key-1"] = signing_key
        token = make_token(
            rsa.generate_private_key(public_exponent=65537, key_size=2048),
            kid="rsa-key-1",
        )
        with pytest.raises(InvalidOperatorToken):
            verify_operator_token(token, settings, jwks_client=jwks)


def test_jwks_algorithm_metadata_must_match_token_header(
    rsa_key: rsa.RSAPrivateKey,
    jwks: FakeJwksClient,
) -> None:
    jwks.keys["rsa-key-1"] = (rsa_key.public_key(), "ES256")
    token = make_token(rsa_key)
    with pytest.raises(InvalidOperatorToken):
        verify_operator_token(token, operator_settings(), jwks_client=jwks)


def test_es256_rejects_non_p256_curves() -> None:
    key = ec.generate_private_key(ec.SECP384R1())
    resolver = FakeJwksClient({"ec-key-384": key.public_key()})
    token = make_token(key, kid="ec-key-384", algorithm="ES256")

    with pytest.raises(InvalidOperatorToken):
        verify_operator_token(
            token,
            operator_settings(operator_jwt_algorithms="ES256"),
            jwks_client=resolver,
        )


def test_es256_requires_p256_and_verifies_with_ec_key() -> None:
    key = ec.generate_private_key(ec.SECP256R1())
    resolver = FakeJwksClient({"ec-key-1": key.public_key()})
    token = make_token(
        key,
        kid="ec-key-1",
        algorithm="ES256",
    )
    settings = operator_settings(operator_jwt_algorithms="ES256")

    principal = verify_operator_token(token, settings, jwks_client=resolver)

    assert principal.subject == "operator-123"


def test_permission_dependency_returns_principal_or_403(
    rsa_key: rsa.RSAPrivateKey,
    jwks: FakeJwksClient,
) -> None:
    principal = verify_operator_token(
        make_token(rsa_key),
        operator_settings(),
        jwks_client=jwks,
    )
    dependency = require_operator_permission(OperatorPermission.QUEUE_READ)
    assert dependency(principal) is principal

    denied = replace(principal, permissions=frozenset())
    with pytest.raises(HTTPException) as exc:
        dependency(denied)
    assert exc.value.status_code == 403


def test_current_operator_returns_503_when_disabled_and_401_without_credentials() -> None:
    disabled_request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(settings=base_settings()))
    )
    with pytest.raises(HTTPException) as disabled:
        get_current_operator(disabled_request, None)
    assert disabled.value.status_code == 503

    enabled_request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(settings=operator_settings()))
    )
    with pytest.raises(HTTPException) as unauthenticated:
        get_current_operator(enabled_request, None)
    assert unauthenticated.value.status_code == 401


def test_identity_provider_outage_is_distinguished_from_invalid_token(
    rsa_key: rsa.RSAPrivateKey,
) -> None:
    class OfflineJwks:
        def get_signing_key_from_jwt(self, token: str) -> SimpleNamespace:
            raise jwt.PyJWKClientConnectionError("provider unavailable")

    token = make_token(rsa_key)
    with pytest.raises(OperatorIdentityProviderUnavailable):
        verify_operator_token(token, operator_settings(), jwks_client=OfflineJwks())


def test_current_operator_maps_jwks_outage_to_sanitized_503(
    monkeypatch: pytest.MonkeyPatch,
    rsa_key: rsa.RSAPrivateKey,
) -> None:
    class OfflineJwks:
        def get_signing_key_from_jwt(self, token: str) -> SimpleNamespace:
            raise jwt.PyJWKClientConnectionError("network details must not reach the client")

    monkeypatch.setattr(operator_auth, "_get_jwks_client", lambda jwks_url: OfflineJwks())
    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(settings=operator_settings()))
    )
    credentials = HTTPAuthorizationCredentials(
        scheme="Bearer",
        credentials=make_token(rsa_key),
    )

    with pytest.raises(HTTPException) as exc:
        get_current_operator(request, credentials)

    assert exc.value.status_code == 503
    assert "network details" not in exc.value.detail


def test_jwks_client_has_bounded_cache_and_network_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, dict[str, object]]] = []

    class StubJwksClient:
        def __init__(self, url: str, **kwargs: object) -> None:
            calls.append((url, kwargs))

    monkeypatch.setattr(operator_auth, "_PinnedPyJWKClient", StubJwksClient)
    operator_auth._get_jwks_client.cache_clear()
    client = operator_auth._get_jwks_client("https://identity.example.test/jwks")

    assert isinstance(client, StubJwksClient)
    assert calls == [
        (
            "https://identity.example.test/jwks",
            {"timeout": 5, "cache_jwk_set": True, "lifespan": 300},
        )
    ]
    operator_auth._get_jwks_client.cache_clear()


def _public_jwk(private_key: rsa.RSAPrivateKey, kid: str) -> dict[str, object]:
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private_key.public_key()))
    jwk.update({"kid": kid, "alg": "RS256", "use": "sig"})
    return jwk


def test_jwks_transport_rejects_redirects_without_requesting_new_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configured_url = "https://identity.example.test/.well-known/jwks.json"
    attacker_url = "https://attacker.example.test/steal"
    requests: list[str] = []
    handlers: list[object] = []

    class RedirectResponseOpener:
        def open(self, request: urllib.request.Request, timeout: float) -> object:
            requests.append(request.full_url)
            raise urllib.error.HTTPError(
                request.full_url,
                302,
                "Found",
                {},
                io.BytesIO(b"redirect"),
            )

    def build_opener(*opener_handlers: object) -> RedirectResponseOpener:
        handlers.extend(opener_handlers)
        return RedirectResponseOpener()

    monkeypatch.setattr(operator_auth.urllib.request, "build_opener", build_opener)
    operator_auth._get_jwks_client.cache_clear()
    client = operator_auth._get_jwks_client(configured_url)

    with pytest.raises(jwt.PyJWKClientConnectionError):
        client.fetch_data()

    redirect_handler = next(
        handler
        for handler in handlers
        if isinstance(handler, urllib.request.HTTPRedirectHandler)
    )
    redirect = redirect_handler.redirect_request(
        urllib.request.Request(configured_url),
        io.BytesIO(b"redirect"),
        302,
        "Found",
        {},
        attacker_url,
    )

    assert redirect is None
    assert requests == [configured_url]
    assert attacker_url not in requests
    operator_auth._get_jwks_client.cache_clear()


def test_jwks_unknown_kid_refreshes_cached_key_set_once() -> None:
    old_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    rotated_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    old_set = {"keys": [_public_jwk(old_key, "rsa-key-1")]}
    rotated_set = {"keys": [_public_jwk(rotated_key, "rsa-key-2")]}
    client = operator_auth._PinnedPyJWKClient(
        "https://identity.example.test/.well-known/jwks.json",
        timeout=5,
        cache_jwk_set=True,
        lifespan=300,
    )
    client.jwk_set_cache.put(old_set)
    fetch_count = 0

    def refresh_jwks() -> dict[str, object]:
        nonlocal fetch_count
        fetch_count += 1
        client.jwk_set_cache.put(rotated_set)
        return rotated_set

    client.fetch_data = refresh_jwks  # type: ignore[method-assign]
    token = make_token(rotated_key, kid="rsa-key-2")

    resolved = client.get_signing_key_from_jwt(token)

    assert resolved.key_id == "rsa-key-2"
    assert resolved.algorithm_name == "RS256"
    assert fetch_count == 1


def test_unknown_kid_fails_after_one_jwks_refresh() -> None:
    cached_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwks_set = {"keys": [_public_jwk(cached_key, "rsa-key-1")]}
    client = operator_auth._PinnedPyJWKClient(
        "https://identity.example.test/.well-known/jwks.json",
        timeout=5,
        cache_jwk_set=True,
        lifespan=300,
    )
    client.jwk_set_cache.put(jwks_set)
    fetch_count = 0

    def refresh_jwks() -> dict[str, object]:
        nonlocal fetch_count
        fetch_count += 1
        client.jwk_set_cache.put(jwks_set)
        return jwks_set

    client.fetch_data = refresh_jwks  # type: ignore[method-assign]
    token = make_token(
        rsa.generate_private_key(public_exponent=65537, key_size=2048),
        kid="unknown-key",
    )

    with pytest.raises(jwt.PyJWKClientError):
        client.get_signing_key_from_jwt(token)

    assert fetch_count == 1


class FakeSession:
    def __init__(self) -> None:
        self.context_events: list[str] = []
        self.executed: list[tuple[str, dict[str, str]]] = []

    def __enter__(self) -> "FakeSession":
        self.context_events.append("enter")
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.context_events.append("exit")

    def begin(self) -> "FakeSession":
        return self

    def execute(self, statement: object, params: dict[str, str]) -> None:
        self.executed.append((str(statement), params))


def run_session_dependency(
    monkeypatch: pytest.MonkeyPatch,
    dependency: object,
    principal: object,
) -> tuple[FakeSession, list[str]]:
    fake = FakeSession()
    monkeypatch.setattr(
        db_session,
        "Session",
        lambda engine, expire_on_commit=False: fake,
    )
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=object())))
    generator = dependency(request, principal)
    assert next(generator) is fake
    sql, params = fake.executed[0]
    assert "set_config('relayx.tenant_id'" in sql
    assert params["tenant_id"] == str(principal.tenant_id)
    assert "true" in sql.lower()
    assert fake.context_events == ["enter", "enter"]
    generator.close()
    assert fake.context_events == ["enter", "enter", "exit", "exit"]
    return fake, fake.context_events


def test_existing_tenant_hs256_verifier_is_preserved_and_separate(
    rsa_key: rsa.RSAPrivateKey,
    jwks: FakeJwksClient,
) -> None:
    settings = base_settings(
        auth_jwt_issuer="relayx-test",
        auth_jwt_audience="relayx-api-test",
    )
    now = datetime.now(UTC).replace(microsecond=0)
    claims = {
        "sub": "tenant-service",
        "tenant_id": str(TENANT_ID),
        "iss": "relayx-test",
        "aud": "relayx-api-test",
        "iat": now,
        "exp": now + timedelta(minutes=5),
    }
    tenant_token = jwt.encode(
        claims,
        SECRET.get_secret_value(),
        algorithm="HS256",
    )
    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(settings=settings)),
        headers={"X-Tenant-ID": str(uuid4())},
    )
    credentials = HTTPAuthorizationCredentials(
        scheme="Bearer",
        credentials=tenant_token,
    )

    principal = get_current_tenant(request, credentials)

    assert principal == TenantPrincipal(tenant_id=TENANT_ID, subject="tenant-service")
    with pytest.raises(InvalidOperatorToken):
        verify_operator_token(tenant_token, operator_settings(), jwks_client=jwks)

    operator_token = make_token(rsa_key)
    with pytest.raises(HTTPException) as rejected:
        get_current_tenant(request, HTTPAuthorizationCredentials(
            scheme="Bearer",
            credentials=operator_token,
        ))
    assert rejected.value.status_code == 401


def test_operator_session_derives_transaction_local_rls_tenant_from_verified_principal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    principal = OperatorPrincipal(
        tenant_id=TENANT_ID,
        subject="operator-123",
        permissions=frozenset({OperatorPermission.QUEUE_READ}),
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
        issuer=ISSUER,
    )
    run_session_dependency(monkeypatch, db_session.get_operator_session, principal)


def test_tenant_session_keeps_existing_verified_tenant_rls_behavior(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    principal = TenantPrincipal(tenant_id=TENANT_ID, subject="tenant-service")
    run_session_dependency(monkeypatch, db_session.get_tenant_session, principal)
