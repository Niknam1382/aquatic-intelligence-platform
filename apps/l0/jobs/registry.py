"""Minimal event-handler registry.

Rules for handlers:
- A handler receives the OutboxEvent and may only write to its own module's
  tables inside the current transaction.
- A handler must NOT perform external network calls, file I/O to remote
  storage, or payment provider calls. Create another outbound event or a
  dedicated Celery task for external side effects instead.
- Handlers must be idempotent; ProcessedEvent is inserted in the same
  transaction as the handler's local database effects.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from apps.l0.jobs.models import OutboxEvent

HandlerFunc = Callable[[OutboxEvent], None]
_NAME_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,160}$")

_HANDLERS: dict[str, list[HandlerSpec]] = {}


@dataclass(frozen=True)
class HandlerSpec:
    event_type: str
    name: str
    func: HandlerFunc
    max_attempts: int | None = None
    financial: bool = False


def register_handler(
    event_type: str,
    func: HandlerFunc,
    *,
    name: str | None = None,
    max_attempts: int | None = None,
    financial: bool = False,
    replace: bool = False,
) -> HandlerSpec:
    if not event_type or not isinstance(event_type, str):
        raise ValueError("event_type is required")
    handler_name = name or f"{func.__module__}.{func.__qualname__}"
    if not _NAME_RE.match(handler_name):
        raise ValueError(f"Invalid handler name: {handler_name}")
    if max_attempts is not None and max_attempts < 1:
        raise ValueError("max_attempts must be >= 1")
    specs = _HANDLERS.setdefault(event_type, [])
    existing = next((spec for spec in specs if spec.name == handler_name), None)
    spec = HandlerSpec(
        event_type=event_type,
        name=handler_name,
        func=func,
        max_attempts=max_attempts,
        financial=financial,
    )
    if existing is not None:
        if not replace:
            raise ValueError(f"Handler {handler_name!r} is already registered for {event_type!r}")
        specs[specs.index(existing)] = spec
    else:
        specs.append(spec)
    return spec


def handler(
    event_type: str,
    *,
    name: str | None = None,
    max_attempts: int | None = None,
    financial: bool = False,
    replace: bool = False,
) -> Callable[[HandlerFunc], HandlerFunc]:
    def decorator(func: HandlerFunc) -> HandlerFunc:
        register_handler(
            event_type,
            func,
            name=name,
            max_attempts=max_attempts,
            financial=financial,
            replace=replace,
        )
        return func

    return decorator


def handlers_for(event_type: str) -> list[HandlerSpec]:
    return list(_HANDLERS.get(event_type, []))


def unregister_handler(event_type: str, handler_name: str) -> None:
    specs = _HANDLERS.get(event_type, [])
    _HANDLERS[event_type] = [spec for spec in specs if spec.name != handler_name]
    if not _HANDLERS[event_type]:
        _HANDLERS.pop(event_type, None)


def clear_handlers() -> None:
    """Testing helper: remove all registered handlers."""
    _HANDLERS.clear()
