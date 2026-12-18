"""Foundation views: root redirect and theme preference."""

from __future__ import annotations

from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import redirect
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_safe

from apps.l0.core import i18n
from apps.l0.core.context_processors import VALID_THEMES


@require_safe
def root_redirect(request: HttpRequest) -> HttpResponse:
    return redirect(f"/{i18n.default_language()}/", permanent=False)


@require_safe
def set_theme(request: HttpRequest, theme: str) -> HttpResponse:
    if theme not in VALID_THEMES:
        return HttpResponse(status=400)
    next_url = request.GET.get("next", "/")
    if not url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        next_url = "/"
    response = HttpResponseRedirect(next_url)
    response.set_cookie(
        "aip_theme",
        theme,
        max_age=365 * 24 * 60 * 60,
        samesite="Lax",
        secure=request.is_secure(),
        httponly=False,
    )
    return response
