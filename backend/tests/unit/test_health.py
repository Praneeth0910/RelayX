from unittest.mock import MagicMock

from app.core.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.exc import OperationalError


def make_test_settings() -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        auth_jwt_secret=SecretStr("test-only-signing-secret-not-for-production-0001"),
    )


def test_liveness_is_independent_of_database() -> None:
    app = create_app(make_test_settings())
    try:
        with TestClient(app) as client:
            response = client.get("/health/live", headers={"X-Request-ID": "test-request-1"})
        assert response.status_code == 200
        assert response.json()["status"] == "ok"
        assert response.headers["X-Request-ID"] == "test-request-1"
    finally:
        app.state.engine.dispose()


def test_invalid_request_id_is_replaced() -> None:
    app = create_app(make_test_settings())
    try:
        with TestClient(app) as client:
            response = client.get("/health/live", headers={"X-Request-ID": "contains spaces"})
        assert response.status_code == 200
        assert response.headers["X-Request-ID"] != "contains spaces"
        assert len(response.headers["X-Request-ID"]) == 36
    finally:
        app.state.engine.dispose()



def test_readiness_returns_ready_when_database_accepts_query() -> None:
    app = create_app(make_test_settings())
    original_engine = app.state.engine
    fake_engine = MagicMock()
    app.state.engine = fake_engine
    try:
        with TestClient(app) as client:
            response = client.get("/health/ready")
        assert response.status_code == 200
        assert response.json() == {"status": "ready", "database": "ok"}
        fake_engine.connect.assert_called_once()
        fake_engine.connect.return_value.__enter__.return_value.execute.assert_called_once()
    finally:
        original_engine.dispose()


def test_readiness_returns_503_when_database_is_unavailable() -> None:
    app = create_app(make_test_settings())
    original_engine = app.state.engine
    fake_engine = MagicMock()
    fake_engine.connect.side_effect = OperationalError("SELECT 1", {}, RuntimeError("offline"))
    app.state.engine = fake_engine
    try:
        with TestClient(app) as client:
            response = client.get("/health/ready")
        assert response.status_code == 503
        assert response.json()["detail"] == "Database is not ready"
    finally:
        original_engine.dispose()
