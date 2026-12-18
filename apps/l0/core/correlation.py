"""Request correlation identifiers shared by middleware, audit, logs, and outbox."""

from __future__ import annotations

import contextvars
import re
import uuid
from collections.abc import Iterator
from contextlib import contextmanager

_CORRELATION_RE = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")
_correlation_id: contextvars.ContextVar[str] = contextvars.ContextVar("correlation_id", default="")


def new_correlation_id() -> str:
    return str(uuid.uuid4())


def clean_correlation_id(value: str | None) -> str | None:
    if value and _CORRELATION_RE.match(value):
        return value
    return None


def get_correlation_id() -> str:
    return _correlation_id.get()


def set_correlation_id(value: str) -> None:
    _correlation_id.set(value)


@contextmanager
def correlation_scope(value: str | None = None) -> Iterator[str]:
    token = _correlation_id.set(value or new_correlation_id())
    try:
        yield _correlation_id.get()
    finally:
        _correlation_id.reset(token)
