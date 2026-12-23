"""Structured JSON logging with secret/token redaction."""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import UTC, datetime
from typing import Any

REDACTED = "[REDACTED]"

_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE)
_SENSITIVE_KEY_PARTS = ("password", "token", "secret", "authorization", "api_key", "confirmation_id")


def redact_value(key: str, value: Any) -> Any:
    """Redact sensitive fields by key name or Bearer token pattern."""
    lower_key = key.lower()
    if any(part in lower_key for part in _SENSITIVE_KEY_PARTS):
        return REDACTED
    if isinstance(value, str):
        return _BEARER_RE.sub(rf"\1{REDACTED}", value)
    if isinstance(value, dict):
        return {k: redact_value(str(k), v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact_value(key, item) for item in value]
    return value


class JsonFormatter(logging.Formatter):
    """Formats log records as single-line redacted JSON."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": _BEARER_RE.sub(rf"\1{REDACTED}", record.getMessage()),
        }
        for attr in ("trace_id", "user_id", "component", "action", "status_code", "latency_ms", "outcome", "intent_source", "llm_provider", "llm_model"):
            if hasattr(record, attr):
                val = getattr(record, attr)
                payload[attr] = redact_value(attr, val)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: str = "INFO") -> None:
    """Configure root logger for structured JSON output."""
    root = logging.getLogger()
    root.setLevel(level.upper())
    root.handlers.clear()
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root.addHandler(handler)
