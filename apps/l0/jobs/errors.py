"""Outbox handler error types."""

from __future__ import annotations


class HandlerError(Exception):
    """Base class for handler failures."""


class TransientHandlerError(HandlerError):
    """Retryable failure (for example a temporary dependency outage)."""


class PermanentHandlerError(HandlerError):
    """Non-retryable failure. Moves the event to dead-letter immediately."""


class PayloadValidationError(PermanentHandlerError):
    """The event payload is missing required fields or has an invalid shape."""


class HandlerExecutionError(Exception):
    """Internal wrapper that keeps the handler specification for retry policy."""

    def __init__(self, spec: object, original: Exception) -> None:
        self.spec = spec
        self.original = original
        super().__init__(str(original))
