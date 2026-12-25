"""Unit tests for Phase 5 customer web-chat vertical slice routes."""

from fastapi.testclient import TestClient

from app.api.routes.customer_chat import CUSTOMER_SESSION_COOKIE, CustomerChatStore
from app.core.config import get_settings
from app.main import create_app


def _build_client() -> tuple[TestClient, CustomerChatStore]:
    settings = get_settings().model_copy(update={"app_env": "test"})
    app = create_app(settings)
    store = CustomerChatStore()
    app.state.customer_chat_store = store
    return TestClient(app, base_url="https://testserver"), store


def test_exchange_one_time_link_sets_httponly_cookie_and_rejects_reuse() -> None:
    client, store = _build_client()
    token = store.issue_one_time_link("conv-synthetic-001", ttl_hours=24)

    first = client.post("/api/v1/customer/session/exchange", json={"token": token})
    assert first.status_code == 200
    body = first.json()
    assert body["conversation_id"] == "conv-synthetic-001"
    assert body["mock_only"] is True
    assert CUSTOMER_SESSION_COOKIE in first.cookies
    assert "httponly" in first.headers.get("set-cookie", "").lower()

    second = client.post("/api/v1/customer/session/exchange", json={"token": token})
    assert second.status_code == 401


def test_customer_conversation_requires_session_cookie() -> None:
    client, _ = _build_client()
    resp = client.get("/api/v1/customer/conversation")
    assert resp.status_code == 401


def test_customer_conversation_and_message_deduplication() -> None:
    client, store = _build_client()
    token = store.issue_one_time_link("conv-synthetic-002", ttl_hours=72)
    exchange = client.post(
        "/api/v1/customer/session/exchange", json={"token": token, "ttl_hours": 72}
    )
    assert exchange.status_code == 200

    conv_resp = client.get("/api/v1/customer/conversation")
    assert conv_resp.status_code == 200
    conv_data = conv_resp.json()
    assert conv_data["conversation"]["id"] == "conv-synthetic-002"
    assert conv_data["conversation"]["status"] == "ACTIVE"
    assert conv_data["messages"] == []
    assert conv_data["mock_only"] is True

    payload = {"text": "morning", "client_message_id": "cmid-001"}
    first_msg = client.post("/api/v1/customer/conversation/messages", json=payload)
    assert first_msg.status_code == 200
    first_data = first_msg.json()
    assert first_data["conversation"]["status"] == "ACTION_PENDING"

    dup_msg = client.post("/api/v1/customer/conversation/messages", json=payload)
    assert dup_msg.status_code == 200
    assert dup_msg.json()["message"]["id"] == first_data["message"]["id"]


def test_customer_chat_mock_router_is_not_mounted_outside_test_environment() -> None:
    settings = get_settings().model_copy(update={"app_env": "local"})
    app = create_app(settings)
    with TestClient(app) as client:
        response = client.get("/api/v1/customer/conversation")
    assert response.status_code == 404
