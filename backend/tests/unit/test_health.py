from unittest.mock import MagicMock

from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.exc import OperationalError

from app.core.config import Settings
from app.main import create_app


def make_test_settings() -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        auth_jwt_secret=SecretStr("test-only-signing-secret-not-for-production-0001"),
    )


def test_liveness_is_independent_of_database() -> None:
    app = create_app(make_test_settings())
    with TestClient(app) as client:
        response = client.get("/health/live", headers={"X-Request-ID": "test-request-1"})
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.headers["X-Request-ID"] == "test-request-1"


def test_invalid_request_id_is_replaced() -> None:
    app = create_app(make_test_settings())
    with TestClient(app) as client:
        response = client.get("/health/live", headers={"X-Request-ID": "contains spaces"})
    assert response.status_code == 200
    assert response.headers["X-Request-ID"] != "contains spaces"
    assert len(response.headers["X-Request-ID"]) == 36


def test_readiness_returns_ready_when_database_accepts_query() -> None:
    app = create_app(make_test_settings())
    fake_engine = MagicMock()
    with TestClient(app) as client:
        app.state.engine = fake_engine
        response = client.get("/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "ok"}
    fake_engine.connect.assert_called_once()
    fake_engine.connect.return_value.__enter__.return_value.execute.assert_called_once()


def test_readiness_returns_503_when_database_is_unavailable() -> None:
    app = create_app(make_test_settings())
    fake_engine = MagicMock()
    fake_engine.connect.side_effect = OperationalError("SELECT 1", {}, RuntimeError("offline"))
    with TestClient(app) as client:
        app.state.engine = fake_engine
        response = client.get("/health/ready")
    assert response.status_code == 503
    assert response.json()["detail"] == "Database is not ready"
