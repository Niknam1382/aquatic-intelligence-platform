"""Login throttling and session hardening middleware."""

from __future__ import annotations

from collections.abc import Callable
from urllib.parse import quote

from django.conf import settings
from django.contrib.auth import logout
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.utils import timezone

from apps.l1.identity import throttle

ADMIN_LOGIN_PATH = "/admin/login/"


class AdminLoginThrottleMiddleware:
    """Per-account and per-IP throttling for the Django admin login form."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        if request.method != "POST" or request.path != ADMIN_LOGIN_PATH:
            return self.get_response(request)
        identifier = (request.POST.get("username") or "").strip().lower()
        ip = request.META.get("REMOTE_ADDR", "")
        try:
            blocked = throttle.is_login_blocked(identifier=identifier, ip=ip)
        except throttle.ThrottleUnavailableError:
            # Fail closed: without any throttling store, do not accept logins.
            return HttpResponse(
                "Login is temporarily unavailable. Try again later.",
                status=503,
                content_type="text/plain; charset=utf-8",
            )
        if blocked:
            return HttpResponse(
                "Too many login attempts. Try again later.",
                status=429,
                content_type="text/plain; charset=utf-8",
            )
        response = self.get_response(request)
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            throttle.reset_login_failures(identifier=identifier, ip=ip)
        elif response.status_code == 200:
            # Re-rendered admin login form with an error.
            throttle.record_login_failure(identifier=identifier, ip=ip)
        return response


class ProductionAdminMfaGateMiddleware:
    """Block /admin/ outside development while the approved MFA gate is absent.

    A0.5 requires TOTP MFA for /admin/ and the owner dashboard. MFA is not
    implemented in A1.1, so production-like settings refuse all administrative
    routes unless the MFA gate is explicitly enforced. Development stays usable.
    """

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        if request.path.startswith("/admin"):
            development = bool(getattr(settings, "DEBUG", False))
            testing = bool(getattr(settings, "TESTING", False))
            mfa_enforced = bool(getattr(settings, "AIP_MFA_ENFORCED", False))
            if not development and not testing and not mfa_enforced:
                return HttpResponse(
                    "Administrative access is disabled until MFA is implemented.",
                    status=403,
                    content_type="text/plain; charset=utf-8",
                )
        return self.get_response(request)


class MFARequiredMiddleware:
    """Require server-side MFA verification before protected administrative routes.

    Enforcement is active when AIP_MFA_ENFORCED is true (production/staging).
    The session marker is set only by the MFA views after a verified code; no
    client-controlled field can satisfy this check.
    """

    PUBLIC_ADMIN_PATHS = {"/admin/login/", "/admin/logout/"}
    PROTECTED_PREFIXES = (
        "/admin",
        "/dashboard",
        "/fa/manage/",
        "/en/manage/",
        "/fa/growth/",
        "/en/growth/",
    )

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        if not bool(getattr(settings, "AIP_MFA_ENFORCED", False)):
            return self.get_response(request)
        if not request.path.startswith(self.PROTECTED_PREFIXES):
            return self.get_response(request)
        if request.path in self.PUBLIC_ADMIN_PATHS:
            return self.get_response(request)
        from apps.l1.identity import mfa

        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            return self.get_response(request)
        if not (user.is_staff or user.is_superuser):
            return self.get_response(request)
        if mfa.session_mfa_verified(request, user):
            return self.get_response(request)
        target = "account_mfa_verify" if mfa.has_confirmed_mfa(user) else "account_mfa_setup"
        from django.urls import reverse

        language = "en" if request.path.startswith("/en/") else "fa"
        url = reverse(target, kwargs={"language": language})
        return HttpResponseRedirect(f"{url}?next={quote(request.get_full_path())}")


class IdleSessionMiddleware:
    """Enforce idle and absolute session timeouts and invalidate on password change."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            return self.get_response(request)
        session = request.session
        now = int(timezone.now().timestamp())
        idle_limit = settings.IDLE_SESSION_TIMEOUT_SECONDS
        absolute_limit = settings.SESSION_ABSOLUTE_TIMEOUT_SECONDS
        expired = False
        started = session.get("_aip_session_started")
        last = session.get("_aip_last_activity")
        fingerprint = session.get("_aip_password_fingerprint")
        if fingerprint is not None and fingerprint != user.password:
            expired = True
        if started is None:
            started = now
            session["_aip_session_started"] = started
        if last is not None and (now - int(last)) > idle_limit:
            expired = True
        if (now - int(started)) > absolute_limit:
            expired = True
        if expired:
            logout(request)
            request.session.flush()
            if request.path.startswith("/admin/"):
                return HttpResponseRedirect(f"{ADMIN_LOGIN_PATH}?next={quote(request.get_full_path())}")
            return HttpResponseRedirect("/")
        session["_aip_last_activity"] = now
        session["_aip_password_fingerprint"] = user.password
        return self.get_response(request)
