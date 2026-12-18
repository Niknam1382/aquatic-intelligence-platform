"""Structured JSON logging with mandatory redaction."""

from __future__ import annotations

import json
import logging
import traceback
from datetime import UTC, datetime
from typing import Any

from apps.l0.core.correlation import get_correlation_id
from apps.l0.core.redaction import redact_text

_EXTRA_FIELDS = ("method", "path", "status", "duration_ms", "module", "user_id")


class CorrelationFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.correlation_id = getattr(record, "correlation_id", "") or get_correlation_id()
        return True


class JsonFormatter(logging.Formatter):
    """Emit one JSON object per log record. Secrets never appear in output."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_text(record.getMessage(), limit=2000),
            "correlation_id": getattr(record, "correlation_id", "") or get_correlation_id(),
        }
        for field in _EXTRA_FIELDS:
            value = getattr(record, field, None)
            if value is not None:
                payload[field] = record_value(value)
        if record.exc_info:
            trace = "".join(traceback.format_exception(*record.exc_info))
            payload["exception"] = redact_text(trace, limit=4000)
        return json.dumps(payload, ensure_ascii=False, default=str)


def record_value(value: Any) -> Any:
    if isinstance(value, bool | int | float):
        return value
    return redact_text(value, limit=500)
