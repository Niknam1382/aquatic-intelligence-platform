from __future__ import annotations

from django.http import HttpRequest, HttpResponseForbidden, JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_safe

from apps.l0.core import hooks
from apps.l0.observability import services


@require_safe
def healthz(request: HttpRequest) -> JsonResponse:
    """Liveness: process is up. Performs no dependency calls."""
    response = JsonResponse({"status": "ok"})
    response["Cache-Control"] = "no-store"
    return response


@require_safe
def readyz(request: HttpRequest) -> JsonResponse:
    """Readiness: database, cache, and asynchronous capability status."""
    status_code, payload = services.readiness_snapshot()
    response = JsonResponse(payload, status=status_code)
    response["Cache-Control"] = "no-store"
    return response


@require_safe
def operations_status(request: HttpRequest):
    """Staff/operator dashboard: safe indicators only, capability checked."""
    user = getattr(request, "user", None)
    if (
        user is None
        or not user.is_authenticated
        or not user.is_active
        or not user.is_staff
        or not hooks.has_capability(user, "observability.read")
    ):
        return HttpResponseForbidden("Staff observability access is required.")
    status_code, payload = services.readiness_snapshot()
    return render(
        request,
        "observability/operations_status.html",
        {
            "language": "fa",
            "is_home": False,
            "payload": payload,
            "status_code": status_code,
        },
        status=status_code,
    )
