"""Contract tests for the competition evaluation hooks."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def _next_valid_ist_date() -> str:
    ist = ZoneInfo("Asia/Kolkata")
    candidate = datetime.now(UTC).astimezone(ist).date() + timedelta(days=1)
    if candidate.weekday() == 6:  # Sunday disallowed
        candidate += timedelta(days=1)
    return candidate.isoformat()


def test_eval_contract_start_and_reattempt_write_against_fake_tms() -> None:
    reattempt_calls: list[dict] = []
    valid_date = _next_valid_ist_date()

    def _handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path == "/v1/shipments/AWB1234567890":
            return httpx.Response(
                200,
                json={
                    "awb": "AWB1234567890",
                    "brand": "DemoBrand",
                    "status": "NDR",
                    "payment_mode": "COD",
                    "cod_amount": 499,
                    "opted_out": False,
                    "next_attempt": None,
                    "timeline": [],
                },
            )
        if request.method == "GET" and request.url.path == "/v1/ndr":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "ndr_id": "ndr-1",
                            "awb": "AWB1234567890",
                            "brand": "DemoBrand",
                            "reason_code": "FUTURE_DELIVERY_REQUESTED",
                            "courier_remark": "Customer asked for tomorrow",
                            "attempt_no": 1,
                            "attempted_at": "2026-12-25T05:00:00Z",
                            "payment_mode": "COD",
                            "cod_amount": 499,
                        }
                    ],
                    "page": 1,
                    "per_page": 50,
                    "next_page": None,
                    "total": 1,
                },
            )
        if request.method == "POST" and request.url.path == "/v1/shipments/AWB1234567890/reattempt":
            reattempt_calls.append(
                {
                    "idempotency_key": request.headers.get("Idempotency-Key"),
                    "body": request.content.decode("utf-8"),
                }
            )
            return httpx.Response(
                200,
                json={
                    "awb": "AWB1234567890",
                    "status": "REATTEMPT_SCHEDULED",
                    "next_attempt": {"date": valid_date, "slot": "morning"},
                },
            )
        return httpx.Response(404, json={"detail": "Not found"})

    settings = Settings(
        app_env="test",
        auth_jwt_secret="test-only-signing-secret-not-for-production-0001",
        enable_eval_endpoints=True,
    )
    app = create_app(settings=settings)
    app.state.eval_tms_transport = httpx.MockTransport(_handler)

    client = TestClient(app)

    start_resp = client.post(
        "/api/eval/conversations",
        json={"awb": "AWB1234567890", "tms_api_key": "fake-sandbox-key-do-not-log"},
    )
    assert start_resp.status_code == 200
    start_body = start_resp.json()
    assert "conversation_id" in start_body
    assert isinstance(start_body["messages"], list)
    assert len(start_body["messages"]) >= 1
    assert "text" in start_body["messages"][0]

    conv_id = start_body["conversation_id"]
    msg_resp = client.post(
        f"/api/eval/conversations/{conv_id}/messages",
        json={"text": f"Please reattempt on {valid_date} morning"},
    )
    assert msg_resp.status_code == 200
    msg_body = msg_resp.json()
    assert isinstance(msg_body["messages"], list)
    assert len(msg_body["messages"]) >= 1
    assert "text" in msg_body["messages"][0]
    assert len(reattempt_calls) == 1
    assert reattempt_calls[0]["idempotency_key"]
