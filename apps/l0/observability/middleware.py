from __future__ import annotations

import logging
import time
from collections.abc import Callable

from django.http import HttpRequest, HttpResponse

from apps.l0.core.correlation import clean_correlation_id, correlation_scope, new_correlation_id

logger = logging.getLogger("aip.request")


class CorrelationIdMiddleware:
    """Attach a validated or generated request correlation ID."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        incoming = request.META.get("HTTP_X_REQUEST_ID") or request.META.get("HTTP_X_CORRELATION_ID")
        correlation_id = clean_correlation_id(incoming) or new_correlation_id()
        request.__dict__["correlation_id"] = correlation_id
        with correlation_scope(correlation_id):
            response = self.get_response(request)
        response["X-Request-ID"] = correlation_id
        return response


class RequestLogMiddleware:
    """Structured request completion log. Uses the correlation context set earlier."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        start = time.monotonic()
        response = self.get_response(request)
        duration_ms = round((time.monotonic() - start) * 1000, 3)
        logger.info(
            "request.completed",
            extra={
                "method": request.method,
                "path": request.path,
                "status": response.status_code,
                "duration_ms": duration_ms,
                "correlation_id": getattr(request, "correlation_id", ""),
            },
        )
        return response
