"""Redaction helpers for audit metadata, outbox payloads, and logs.

Rules are intentionally conservative: sensitive keys are replaced, not masked
partially. Text redaction runs on serialized log messages and error strings.
"""

from __future__ import annotations

import re
from typing import Any

REDACTED = "[REDACTED]"

SENSITIVE_KEY_FRAGMENTS = (
    "password",
    "passwd",
    "passphrase",
    "secret",
    "token",
    "api_key",
    "apikey",
    "authorization",
    "cookie",
    "credential",
    "private_key",
    "card",
    "cvv",
    "cvc",
    "otp",
)

_TEXT_PATTERNS = [
    re.compile(r"(?i)(password|passwd|secret|token|api[_-]?key|authorization|cookie)\s*[:=]\s*([^\s,;]+)"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*"),
]


def is_sensitive_key(key: str) -> bool:
    lowered = str(key).lower()
    return any(fragment in lowered for fragment in SENSITIVE_KEY_FRAGMENTS)


def contains_sensitive_key(value: Any, *, _depth: int = 0) -> bool:
    """Return True when a nested mapping uses a sensitive key name."""
    if _depth > 8:
        return True
    if isinstance(value, dict):
        for key, item in value.items():
            if is_sensitive_key(key) or contains_sensitive_key(item, _depth=_depth + 1):
                return True
    elif isinstance(value, list | tuple):
        return any(contains_sensitive_key(item, _depth=_depth + 1) for item in value)
    return False


def sanitize_metadata(value: Any, *, _depth: int = 0) -> Any:
    """Return a JSON-safe, redacted, size-bounded copy of metadata."""
    if _depth > 5:
        return REDACTED
    if value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, str):
        return redact_text(value, limit=500)
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for index, (key, item) in enumerate(value.items()):
            if index >= 50:
                break
            key_text = str(key)[:100]
            if is_sensitive_key(key_text):
                cleaned[key_text] = REDACTED
            else:
                cleaned[key_text] = sanitize_metadata(item, _depth=_depth + 1)
        return cleaned
    if isinstance(value, list | tuple):
        return [sanitize_metadata(item, _depth=_depth + 1) for item in list(value)[:50]]
    return redact_text(str(value), limit=500)


def redact_text(text: Any, *, limit: int = 2000) -> str:
    rendered = str(text)
    for pattern in _TEXT_PATTERNS:
        rendered = pattern.sub(
            lambda match: f"{match.group(1)}={REDACTED}" if match.lastindex else REDACTED,
            rendered,
        )
    if len(rendered) > limit:
        rendered = rendered[: limit - 3] + "..."
    return rendered
