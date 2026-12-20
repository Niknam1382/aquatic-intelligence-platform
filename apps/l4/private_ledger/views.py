"""Private ledger foundation status and recent re-authentication views.

No business finance domain is implemented here while ODD-14 remains open.
The status page performs only a connection health check and never reads or
writes private financial data.
"""

from __future__ import annotations

import time
from typing import Any

from django.conf import settings
from django.contrib.auth import authenticate
from django.db import connections
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_safe

from apps.l0.audit import services as audit_services
from apps.l4.private_ledger.middleware import SESSION_REAUTH_KEY, private_alias_ready
from apps.l4.private_ledger.router import PRIVATE_ALIAS


def _safe_next(value: str | None) -> str:
    raw = (value or "").strip()
    if raw.startswith("/owner/ledger/") and "//" not in raw and "\\" not in raw:
        return raw
    return "/owner/ledger/"


def _audit(
    request: HttpRequest, action: str, *, metadata: dict[str, Any] | None = None, reason: str = ""
) -> None:
    user: Any = request.user
    audit_services.record(
        actor_type="user",
        actor_id=user.public_id,
        action=action,
        target_type="PrivateLedgerRoute",
        target_public_id="owner-ledger",
        module="private_ledger",
        source="web",
        reason=reason,
        metadata=metadata or {},
    )


@require_safe
def status(request: HttpRequest) -> HttpResponse:
    if not private_alias_ready():
        return HttpResponse(
            "Private ledger is not available.",
            status=503,
            content_type="text/plain; charset=utf-8",
        )
    database_ok = False
    try:
        connection = connections[PRIVATE_ALIAS]
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            row = cursor.fetchone()
            database_ok = bool(row and row[0] == 1)
    except Exception:
        database_ok = False
    if not database_ok:
        return HttpResponse(
            "Private ledger is not available.",
            status=503,
            content_type="text/plain; charset=utf-8",
        )
    reauth_at = request.session.get(SESSION_REAUTH_KEY)
    remaining = 0
    if isinstance(reauth_at, (int, float)):
        the_now = int(timezone.now().timestamp())
        remaining = max(0, int(settings.AIP_PRIVATE_LEDGER_REAUTH_SECONDS) - (the_now - int(reauth_at)))
    _audit(request, "private_ledger.access.status_viewed", metadata={"reauth_remaining_seconds": remaining})
    context = {
        "language": "fa",
        "is_home": False,
        "seo": {
            "title": "Owner private ledger",
            "description": "",
            "canonical": request.build_absolute_uri("/owner/ledger/"),
            "robots": "noindex, nofollow",
            "og_type": "website",
            "alternate_links": [],
        },
        "database_alias": PRIVATE_ALIAS,
        "isolated_database_ok": True,
        "reauth_remaining_seconds": remaining,
        "domain_status": (
            "ODD-14 open: technical isolation foundation only; "
            "no ledger domain models or screens exist."
        ),
    }
    return render(request, "private_ledger/status.html", context)


@require_http_methods(["GET", "POST"])
def reauth(request: HttpRequest) -> HttpResponse:
    error = ""
    next_url = _safe_next(request.GET.get("next") or request.POST.get("next"))
    if request.method == "POST":
        password = request.POST.get("password", "")
        user = authenticate(request, username=request.user.get_username(), password=password)
        if user is not None and user.pk == request.user.pk:
            request.session[SESSION_REAUTH_KEY] = int(time.time())
            request.session.modified = True
            _audit(
                request,
                "private_ledger.reauth.succeeded",
                metadata={"reauth_seconds": int(settings.AIP_PRIVATE_LEDGER_REAUTH_SECONDS)},
            )
            return redirect(next_url)
        _audit(request, "private_ledger.reauth.failed", metadata={}, reason="password_mismatch")
        error = "Password confirmation failed. You can try again."
    context = {
        "language": "fa",
        "is_home": False,
        "seo": {
            "title": "Private ledger re-authentication",
            "description": "",
            "canonical": request.build_absolute_uri("/owner/ledger/reauth/"),
            "robots": "noindex, nofollow",
            "og_type": "website",
            "alternate_links": [],
        },
        "error": error,
        "next": next_url,
    }
    return render(request, "private_ledger/reauth.html", context, status=400 if error else 200)
