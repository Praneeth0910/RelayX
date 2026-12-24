"""Structured JSON logging with request correlation and defensive redaction."""

import json
import logging
import re
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

request_id_var: ContextVar[str] = ContextVar("relayx_request_id", default="-")

_SECRET_PATTERN = re.compile(
    r"(?i)(authorization|api[_-]?key|access[_-]?token|password|secret)([=: ]+)([^\s,;]+)"
)
_BEARER_PATTERN = re.compile(r"(?i)Bearer\s+[A-Za-z0-9._~+/=-]+")


def redact_log_text(value: str) -> str:
    """Mask common credential patterns before a record is serialized."""

    value = _BEARER_PATTERN.sub("Bearer ***REDACTED***", value)
    return _SECRET_PATTERN.sub(r"\1\2***REDACTED***", value)


class JsonFormatter(logging.Formatter):
    """Emit a stable JSON object without serializing arbitrary request objects."""

    def format(self, record: logging.LogRecord) -> str:
        message = redact_log_text(record.getMessage())
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": message,
            "request_id": request_id_var.get(),
        }
        for key in ("tenant_id", "route", "method", "status_code", "duration_ms"):
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value
        if record.exc_info:
            payload["exception"] = "exception details intentionally omitted from structured logs"
        return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)


def configure_logging(level: str) -> None:
    """Configure root JSON logging once for the application process."""

    root = logging.getLogger()
    root.setLevel(level.upper())
    stream_handlers = [h for h in root.handlers if isinstance(h, logging.StreamHandler)]
    if not stream_handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(JsonFormatter())
        root.addHandler(handler)
    else:
        for handler in stream_handlers:
            handler.setFormatter(JsonFormatter())
