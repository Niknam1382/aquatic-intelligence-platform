"""Owner private-ledger access gate (ADR-013).

Protected prefix: /owner/ledger/. Access requires an authenticated owner
account with the private_ledger.access capability, a confirmed TOTP MFA
session, recent password re-authentication (15 minutes by default), the
feature gate, and a configured isolated database alias. Every failure path
denies safely and never exposes connection strings or credentials.
"""

from __future__ import annotations

import contextlib
from collections.abc import Callable
from urllib.parse import quote

from django.conf import settings
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect

from apps.l0.audit import services as audit_services
from apps.l1.identity import mfa
from apps.l1.identity.capabilities import can
from apps.l1.identity.services import has_role
from apps.l4.private_ledger.router import PRIVATE_ALIAS

PROTECTED_PREFIX = "/owner/ledger/"
REAUTH_PATH = "/owner/ledger/reauth/"
SESSION_REAUTH_KEY = "_aip_private_ledger_reauth_at"


def private_alias_ready() -> bool:
    databases = getattr(settings, "DATABASES", {})
    alias = databases.get(PRIVATE_ALIAS)
    if not isinstance(alias, dict) or not alias.get("NAME"):
        return False
    default = databases.get("default") or {}
    if alias.get("NAME") == default.get("NAME"):
        return False
    return bool(getattr(settings, "AIP_PRIVATE_LEDGER_ENABLED", False))


def _deny(request: HttpRequest, status: int, message: str, *, reason: str) -> HttpResponse:
    user = getattr(request, "user", None)
    if user is not None and getattr(user, "is_authenticated", False):
        with contextlib.suppress(Exception):
            audit_services.record(
                actor_type="user",
                actor_id=user.public_id,
                action="private_ledger.access.denied",
                target_type="PrivateLedgerRoute",
                target_public_id="owner-ledger",
                module="private_ledger",
                source="web",
                reason=reason,
                metadata={"path": request.path, "reason": reason},
            )
    return HttpResponse(message, status=status, content_type="text/plain; charset=utf-8")


class PrivateLedgerAccessMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        if not request.path.startswith(PROTECTED_PREFIX):
            return self.get_response(request)
        user = getattr(request, "user", None)
        if user is None or not getattr(user, "is_authenticated", False) or not user.is_active:
            return HttpResponseRedirect(f"/fa/account/login/?next={quote(request.get_full_path())}")
        is_owner = has_role(user, "owner") or bool(getattr(user, "is_superuser", False))
        if not (is_owner and can(user, "private_ledger.access")):
            return _deny(
                request,
                403,
                "Private ledger access is denied.",
                reason="not_owner",
            )
        if not private_alias_ready():
            return _deny(
                request,
                503,
                "Private ledger is not available.",
                reason="alias_or_gate_unavailable",
            )
        if not mfa.session_mfa_verified(request, user):
            target = "account_mfa_verify" if mfa.has_confirmed_mfa(user) else "account_mfa_setup"
            from django.urls import reverse

            language = "en" if request.path.startswith("/en/") else "fa"
            url = reverse(target, kwargs={"language": language})
            return HttpResponseRedirect(f"{url}?next={quote(request.get_full_path())}")
        from django.utils import timezone

        now = int(timezone.now().timestamp())
        reauth_at = request.session.get(SESSION_REAUTH_KEY)
        max_age = int(getattr(settings, "AIP_PRIVATE_LEDGER_REAUTH_SECONDS", 900))
        valid = isinstance(reauth_at, (int, float)) and (now - int(reauth_at)) <= max_age
        if request.path != REAUTH_PATH and not valid:
            return HttpResponseRedirect(f"{REAUTH_PATH}?next={quote(request.get_full_path())}")
        if request.path == REAUTH_PATH:
            return self.get_response(request)
        if not valid:
            return HttpResponseRedirect(f"{REAUTH_PATH}?next={quote(request.get_full_path())}")
        return self.get_response(request)
