import json
import logging

from app.core.logging import JsonFormatter, redact_log_text, request_id_var


def test_redacts_bearer_and_named_secret_patterns() -> None:
    message = "Authorization: Bearer abc.def.ghi api_key=supersecret password=not-for-logs"

    redacted = redact_log_text(message)

    assert "abc.def.ghi" not in redacted
    assert "supersecret" not in redacted
    assert "not-for-logs" not in redacted
    assert "***REDACTED***" in redacted


def test_json_formatter_includes_request_id_without_raw_query_or_body() -> None:
    token = request_id_var.set("request-123")
    try:
        record = logging.LogRecord(
            name="relayx.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=10,
            msg="request completed",
            args=(),
            exc_info=None,
        )
        record.route = "/api/v1/tenants/self"
        record.method = "GET"
        record.status_code = 200
        record.duration_ms = 2.5

        payload = json.loads(JsonFormatter().format(record))
    finally:
        request_id_var.reset(token)

    assert payload["request_id"] == "request-123"
    assert payload["route"] == "/api/v1/tenants/self"
    assert "query" not in payload
