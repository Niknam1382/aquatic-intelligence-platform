"""Customer-facing login and logout views (identity owns authentication)."""

from __future__ import annotations

from typing import cast
from urllib.parse import quote

from django.contrib.auth import authenticate, login, logout
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.utils import translation
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_http_methods, require_POST

from apps.l0.core import i18n
from apps.l1.identity import throttle
from apps.l1.identity.models import User as IdentityUser


def _language(request: HttpRequest, language: str) -> str:
    if language not in i18n.SUPPORTED_LANGUAGES or not i18n.language_enabled(language):
        return i18n.default_language()
    return language


def _safe_next(request: HttpRequest, value: str, language: str) -> str:
    if value and url_has_allowed_host_and_scheme(
        value, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return value
    return f"/{language}/"


@require_http_methods(["GET", "POST"])
def login_view(request: HttpRequest, language: str) -> HttpResponse:
    language = _language(request, language)
    request.shell_language = language  # type: ignore[attr-defined]
    next_url = request.POST.get("next") or request.GET.get("next") or ""
    error = ""
    status = 200
    with translation.override(language):
        if request.method == "POST":
            email = (request.POST.get("email") or "").strip().lower()
            password = request.POST.get("password") or ""
            ip = request.META.get("REMOTE_ADDR", "")
            try:
                blocked = throttle.is_login_blocked(identifier=email, ip=ip)
            except throttle.ThrottleUnavailableError:
                status = 503
                error = translation.gettext("Login is temporarily unavailable. Try again later.")
                blocked = False
            if blocked:
                status = 429
                error = translation.gettext("Too many login attempts. Try again later.")
            elif not error:
                user = authenticate(request, email=email, password=password)
                if user is None or not user.is_active:
                    try:
                        throttle.record_login_failure(identifier=email, ip=ip)
                    except throttle.ThrottleUnavailableError:
                        status = 503
                        error = translation.gettext(
                            "Login is temporarily unavailable. Try again later."
                        )
                    else:
                        status = 400
                        error = translation.gettext("Email or password is incorrect.")
                else:
                    throttle.reset_login_failures(identifier=email, ip=ip)
                    login(request, user)
                    return redirect(_safe_next(request, next_url, language))
        return render(
            request,
            "identity/login.html",
            {
                "language": language,
                "next": next_url,
                "error": error,
                "is_home": False,
                "seo": {
                    "title": translation.gettext("Sign in"),
                    "description": "",
                    "canonical": request.build_absolute_uri(f"/{language}/account/login/"),
                    "robots": "noindex, nofollow",
                    "og_type": "website",
                    "og_title": translation.gettext("Sign in"),
                    "og_description": "",
                    "og_url": request.build_absolute_uri(f"/{language}/account/login/"),
                    "og_image": "",
                    "alternate_links": [],
                    "x_default": "",
                    "language_links": [],
                },
            },
            status=status,
        )


@require_POST
def logout_view(request: HttpRequest, language: str) -> HttpResponse:
    language = _language(request, language)
    logout(request)
    return redirect(f"/{language}/")


def login_redirect(language: str, request: HttpRequest) -> HttpResponse:
    return redirect(f"/{language}/account/login/?next={quote(request.get_full_path())}")


def _staff_or_403(request: HttpRequest) -> bool:
    user = getattr(request, "user", None)
    return bool(
        user is not None
        and user.is_authenticated
        and user.is_active
        and (user.is_staff or user.is_superuser)
    )


@require_http_methods(["GET", "POST"])
def mfa_setup(request: HttpRequest, language: str) -> HttpResponse:
    from django.http import HttpResponseForbidden

    from apps.l1.identity import mfa
    from apps.l1.identity.models import MFADevice

    language = _language(request, language)
    request.shell_language = language  # type: ignore[attr-defined]
    if not _staff_or_403(request):
        return HttpResponseForbidden("Staff access is required.")
    user = cast(IdentityUser, request.user)
    next_url = request.POST.get("next") or request.GET.get("next") or ""
    if request.method == "POST":
        code = request.POST.get("code") or ""
        try:
            _device, recovery_codes = mfa.confirm_enrollment(user, code)
        except Exception as exc:
            return render(
                request,
                "identity/mfa_setup.html",
                {"language": language, "error": getattr(exc, "message", str(exc)), "next": next_url},
                status=400,
            )
        mfa.mark_session_verified(request, user)
        return render(
            request,
            "identity/mfa_setup.html",
            {
                "language": language,
                "recovery_codes": recovery_codes,
                "next": next_url,
                "is_home": False,
            },
        )
    device = MFADevice.objects.filter(user=user).first()
    if device is not None and device.confirmed_at is not None:
        if mfa.session_mfa_verified(request, user):
            return redirect(_safe_next(request, next_url, language))
        return redirect(f"/{language}/account/mfa/verify/?next={quote(next_url)}")
    device, secret = mfa.start_enrollment(user)
    return render(
        request,
        "identity/mfa_setup.html",
        {
            "language": language,
            "secret": secret,
            "provisioning_uri": mfa.provisioning_uri(user.email, secret),
            "next": next_url,
            "is_home": False,
        },
    )


@require_http_methods(["GET", "POST"])
def mfa_verify(request: HttpRequest, language: str) -> HttpResponse:
    from django.http import HttpResponseForbidden

    from apps.l1.identity import mfa

    language = _language(request, language)
    request.shell_language = language  # type: ignore[attr-defined]
    if not _staff_or_403(request):
        return HttpResponseForbidden("Staff access is required.")
    user = cast(IdentityUser, request.user)
    next_url = request.POST.get("next") or request.GET.get("next") or ""
    error = ""
    status = 200
    if request.method == "POST":
        method = request.POST.get("method") or "totp"
        code = request.POST.get("code") or ""
        try:
            ok = mfa.verify_recovery_code(user, code) if method == "recovery" else mfa.verify_totp(user, code)
        except Exception as exc:
            ok = False
            error = getattr(exc, "message", str(exc))
            status = 429 if "Too many" in error else 400
        if ok:
            mfa.mark_session_verified(request, user)
            return redirect(_safe_next(request, next_url, language))
        if not error:
            error = "Invalid or expired verification code."
            status = 400
    return render(
        request,
        "identity/mfa_verify.html",
        {"language": language, "error": error, "next": next_url, "is_home": False},
        status=status,
    )


@require_http_methods(["GET", "POST"])
def mfa_recovery_codes(request: HttpRequest, language: str) -> HttpResponse:
    from django.http import HttpResponseForbidden

    from apps.l1.identity import mfa

    language = _language(request, language)
    request.shell_language = language  # type: ignore[attr-defined]
    if not _staff_or_403(request):
        return HttpResponseForbidden("Staff access is required.")
    user = cast(IdentityUser, request.user)
    if not mfa.session_mfa_verified(request, user):
        return redirect(f"/{language}/account/mfa/verify/")
    codes: list[str] | None = None
    if request.method == "POST":
        if not user.mfa_device.confirmed_at:
            return HttpResponseForbidden("MFA is not confirmed.")
        codes = mfa.regenerate_recovery_codes(user)
    return render(
        request,
        "identity/mfa_recovery_codes.html",
        {"language": language, "codes": codes, "is_home": False},
    )
