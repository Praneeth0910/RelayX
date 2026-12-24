"""Unit tests for read-only operator brand APIs."""

from datetime import UTC, datetime
from uuid import uuid4

from app.core.config import Settings
from app.core.operator_auth import (
    OperatorPermission,
    OperatorPrincipal,
    get_current_operator,
)
from app.db.models import Brand
from app.db.session import get_operator_session
from app.main import create_app

from fastapi.testclient import TestClient
from pydantic import SecretStr


TEST_JWT_SECRET = "test-only-signing-secret-not-for-production-0001"


class FakeScalarRows:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows


class FakeSession:
    def __init__(self, *, brands=None, brand=None):
        self.brands = brands or []
        self.brand = brand
        self.statement = None

    def scalars(self, statement):
        self.statement = statement
        return FakeScalarRows(self.brands)

    def scalar(self, statement):
        self.statement = statement
        return self.brand


def _settings() -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        auth_jwt_secret=SecretStr(TEST_JWT_SECRET),
    )


def _brand(tenant_id, name="Northwind"):
    now = datetime(2026, 12, 24, 12, 0, tzinfo=UTC)
    return Brand(
        id=uuid4(),
        tenant_id=tenant_id,
        name=name,
        tone="calm and concise",
        supported_languages=["en", "hi"],
        allowed_actions=["REATTEMPT"],
        config={"private_internal_config": "must-not-be-exposed"},
        created_at=now,
        updated_at=now,
    )


def _operator(tenant_id, permissions=None):
    return OperatorPrincipal(
        tenant_id=tenant_id,
        subject="operator-subject-1",
        permissions=frozenset(
            permissions
            if permissions is not None
            else {OperatorPermission.BRAND_READ}
        ),
        expires_at=datetime(2027, 1, 1, tzinfo=UTC),
        issuer="https://identity.example.test",
    )


def _app(session, principal):
    application = create_app(_settings())
    application.dependency_overrides[get_current_operator] = lambda: principal
    application.dependency_overrides[get_operator_session] = lambda: session
    return application


def test_list_brands_is_tenant_scoped_stable_and_allowlisted() -> None:
    tenant_id = uuid4()
    brand = _brand(tenant_id)
    session = FakeSession(brands=[brand])
    app = _app(session, _operator(tenant_id))
    try:
        with TestClient(app) as client:
            response = client.get(
                "/api/v1/ops/brands",
                headers={"X-Request-ID": "brand-read-test"},
            )
        assert response.status_code == 200
        payload = response.json()
        assert payload["request_id"] == "brand-read-test"
        assert len(payload["brands"]) == 1
        returned_brand = payload["brands"][0]
        assert returned_brand["id"] == str(brand.id)
        assert returned_brand["name"] == "Northwind"
        assert returned_brand["tone"] == "calm and concise"
        assert returned_brand["supported_languages"] == ["en", "hi"]
        assert returned_brand["allowed_actions"] == ["REATTEMPT"]
        assert (
            datetime.fromisoformat(returned_brand["updated_at"].replace("Z", "+00:00"))
            == brand.updated_at
        )
        assert "config" not in returned_brand
        compiled = session.statement.compile()
        assert "brands.tenant_id" in str(session.statement)
        assert tenant_id in compiled.params.values()
        assert "ORDER BY brands.name" in str(session.statement)
    finally:
        app.state.engine.dispose()


def test_get_brand_is_scoped_to_verified_operator_tenant() -> None:
    tenant_id = uuid4()
    brand = _brand(tenant_id)
    session = FakeSession(brand=brand)
    app = _app(session, _operator(tenant_id))
    try:
        with TestClient(app) as client:
            response = client.get(f"/api/v1/ops/brands/{brand.id}")
        assert response.status_code == 200
        payload = response.json()
        assert payload["brand"]["id"] == str(brand.id)
        assert payload["brand"]["name"] == "Northwind"
        assert "config" not in payload["brand"]
        compiled = session.statement.compile()
        assert "brands.id" in str(session.statement)
        assert "brands.tenant_id" in str(session.statement)
        assert brand.id in compiled.params.values()
        assert tenant_id in compiled.params.values()
    finally:
        app.state.engine.dispose()


def test_cross_tenant_brand_lookup_is_indistinguishable_from_missing() -> None:
    tenant_id = uuid4()
    foreign_brand_id = uuid4()
    session = FakeSession(brand=None)
    app = _app(session, _operator(tenant_id))
    try:
        with TestClient(app) as client:
            response = client.get(f"/api/v1/ops/brands/{foreign_brand_id}")
        assert response.status_code == 404
        assert response.json()["detail"] == "Brand not found"
        compiled = session.statement.compile()
        assert "brands.tenant_id" in str(session.statement)
        assert tenant_id in compiled.params.values()
        assert foreign_brand_id in compiled.params.values()
    finally:
        app.state.engine.dispose()


def test_brand_read_requires_explicit_permission() -> None:
    tenant_id = uuid4()
    session = FakeSession(brands=[])
    app = _app(session, _operator(tenant_id, permissions=set()))
    try:
        with TestClient(app) as client:
            response = client.get("/api/v1/ops/brands")
        assert response.status_code == 403
        assert response.json()["detail"] == "Operator permission denied"
    finally:
        app.state.engine.dispose()


def test_operator_routes_fail_closed_when_operator_auth_is_disabled() -> None:
    app = create_app(_settings())
    try:
        with TestClient(app) as client:
            response = client.get("/api/v1/ops/brands")
        assert response.status_code == 503
        assert response.json()["detail"] == "Operator authentication is not configured"
    finally:
        app.state.engine.dispose()
