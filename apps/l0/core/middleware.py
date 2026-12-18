"""Language cookie sync for language-prefixed customer routes.

Django's LocaleMiddleware activates a language from the URL prefix but does not
persist it. Payment callbacks have no language prefix, so they need the last
customer language to return the customer to the matching order page.
"""

from __future__ import annotations

from collections.abc import Callable

from django.conf import settings
from django.http import HttpRequest, HttpResponse

from apps.l0.core import i18n


class LanguageCookieMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        response = self.get_response(request)
        parts = request.path_info.strip("/").split("/", 1)
        prefix = parts[0] if parts else ""
        if (
            prefix in i18n.SUPPORTED_LANGUAGES
            and i18n.language_enabled(prefix)
            and not request.path_info.startswith("/admin/")
        ):
            response.set_cookie(
                settings.LANGUAGE_COOKIE_NAME,
                prefix,
                max_age=365 * 24 * 60 * 60,
                samesite="Lax",
                secure=request.is_secure(),
            )
        return response
