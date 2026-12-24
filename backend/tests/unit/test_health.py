from fastapi.testclient import TestClient
from pydantic import SecretStr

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
