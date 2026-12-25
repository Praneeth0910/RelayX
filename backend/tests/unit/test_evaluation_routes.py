"""Disabled-by-default, side-effect-free evaluation API tests."""

from datetime import UTC, datetime

from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.config import Settings
from app.main import create_app


class _DummyEngine:
    def dispose(self) -> None:
        return None


def _settings(*, enabled: bool) -> Settings:
    return Settings(
        _env_file=None,
        auth_jwt_secret=SecretStr("test-only-signing-secret-longer-than-32-characters"),
        enable_eval_endpoints=enabled,
    )


def _client(monkeypatch, *, enabled: bool) -> TestClient:
    monkeypatch.setattr("app.main.build_engine", lambda _: _DummyEngine())
    return TestClient(create_app(_settings(enabled=enabled)))


def test_evaluation_routes_are_not_mounted_by_default(monkeypatch) -> None:
    with _client(monkeypatch, enabled=False) as client:
        response = client.post(
            "/api/eval/conversations",
            json={"reason_code": "FUTURE_DELIVERY_REQUESTED"},
        )
    assert response.status_code == 404


def test_evaluation_turn_requires_fixture_confirmation_and_never_dispatches(monkeypatch) -> None:
    now = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
    extraction = {
        "language": "en",
        "script": "LATIN",
        "intent": "REATTEMPT_REQUEST",
        "confidence": 0.95,
        "fields": {
            "reattempt_date": "2026-12-26",
            "reattempt_slot": "afternoon",
        },
    }
    with _client(monkeypatch, enabled=True) as client:
        created = client.post(
            "/api/eval/conversations",
            json={
                "reason_code": "FUTURE_DELIVERY_REQUESTED",
                "initial_status": "ACTIVE",
                "allowed_actions": ["REATTEMPT"],
            },
        )
        assert created.status_code == 200
        evaluation_id = created.json()["evaluation_id"]

        proposed = client.post(
            f"/api/eval/conversations/{evaluation_id}/messages",
            json={
                "customer_message": "Please try delivery tomorrow afternoon.",
                "fixture_extraction": extraction,
                "now": now.isoformat(),
            },
        )
        assert proposed.status_code == 200
        assert proposed.json()["decision_kind"] == "AWAIT_CUSTOMER_CONFIRMATION"
        assert proposed.json()["action_ready"] is False
        assert proposed.json()["side_effects"] == {
            "database_write": False,
            "action_dispatch": False,
            "tms_request": False,
            "customer_message": False,
        }

        confirmed = client.post(
            f"/api/eval/conversations/{evaluation_id}/messages",
            json={
                "customer_message": "Yes, please.",
                "fixture_extraction": extraction,
                "fixture_confirmation_recorded": True,
                "now": now.isoformat(),
            },
        )
        assert confirmed.status_code == 200
        assert confirmed.json()["decision_kind"] == "ACTION_READY"
        assert confirmed.json()["action_ready"] is True
        assert "action_id" not in confirmed.json()


def test_evaluation_validation_does_not_echo_customer_text(monkeypatch) -> None:
    private_marker = "PRIVATE-CUSTOMER-TEXT"
    with _client(monkeypatch, enabled=True) as client:
        created = client.post(
            "/api/eval/conversations",
            json={"reason_code": "FUTURE_DELIVERY_REQUESTED"},
        )
        evaluation_id = created.json()["evaluation_id"]
        response = client.post(
            f"/api/eval/conversations/{evaluation_id}/messages",
            json={"customer_message": private_marker + ("x" * 4100)},
        )

    assert response.status_code == 422
    assert private_marker not in response.text


def test_evaluation_stop_suppression_is_sticky_in_the_session(monkeypatch) -> None:
    with _client(monkeypatch, enabled=True) as client:
        created = client.post(
            "/api/eval/conversations",
            json={
                "reason_code": "FUTURE_DELIVERY_REQUESTED",
                "initial_status": "ACTIVE",
                "allowed_actions": ["REATTEMPT", "OPT_OUT"],
            },
        )
        evaluation_id = created.json()["evaluation_id"]
        stopped = client.post(
            f"/api/eval/conversations/{evaluation_id}/messages",
            json={"customer_message": "STOP"},
        )
        after_stop = client.post(
            f"/api/eval/conversations/{evaluation_id}/messages",
            json={"customer_message": "Hello, can we continue?"},
        )

    assert stopped.status_code == 200
    assert stopped.json()["suppress_outbound"] is True
    assert after_stop.status_code == 200
    assert after_stop.json()["suppress_outbound"] is True


def test_evaluation_no_reply_allows_one_reminder_then_escalates(monkeypatch) -> None:
    with _client(monkeypatch, enabled=True) as client:
        created = client.post(
            "/api/eval/conversations",
            json={
                "reason_code": "CUSTOMER_NOT_REACHABLE",
                "initial_status": "CONTACT_PENDING",
                "customer_has_replied": False,
            },
        )
        evaluation_id = created.json()["evaluation_id"]
        reminder = client.post(
            f"/api/eval/conversations/{evaluation_id}/messages",
            json={"customer_has_replied": False},
        )
        handoff = client.post(
            f"/api/eval/conversations/{evaluation_id}/messages",
            json={"customer_has_replied": False},
        )

    assert reminder.status_code == 200
    assert reminder.json()["decision_kind"] == "SEND_SINGLE_REMINDER"
    assert handoff.status_code == 200
    assert handoff.json()["decision_kind"] == "ESCALATE_TO_HUMAN"
