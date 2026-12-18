"""Server-rendered frontend shell (foundation UI, not the full storefront)."""

from __future__ import annotations

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.utils import translation
from django.views.decorators.http import require_safe

from apps.l0.core import i18n
from apps.l0.observability.services import readiness_snapshot


def _language_context(request: HttpRequest, language: str) -> None:
    request.__dict__["shell_language"] = language


@require_safe
def home(request: HttpRequest, language: str) -> HttpResponse:
    if language not in i18n.SUPPORTED_LANGUAGES:
        return not_found(request, exception=None)
    _language_context(request, language)
    if not i18n.language_enabled(language):
        with translation.override(language):
            return render(
                request,
                "shell/language_unavailable.html",
                {"unavailable_language": i18n.language_info(language)},
                status=404,
            )
    _, snapshot = readiness_snapshot()
    with translation.override(language):
        return render(
            request,
            "shell/home.html",
            {
                "status_snapshot": snapshot,
                "is_home": True,
                "language": language,
                "seo": {
                    "title": translation.gettext("Aquatic Intelligence Platform"),
                    "description": translation.gettext(
                        "A calm, precise core for aquatic commerce and intelligence."
                    ),
                    "canonical": request.build_absolute_uri(f"/{language}/"),
                    "robots": "index, follow",
                    "og_type": "website",
                    "og_title": translation.gettext("Aquatic Intelligence Platform"),
                    "og_description": translation.gettext(
                        "A calm, precise core for aquatic commerce and intelligence."
                    ),
                    "og_url": request.build_absolute_uri(f"/{language}/"),
                    "og_image": "",
                    "alternate_links": [],
                    "x_default": request.build_absolute_uri("/fa/"),
                },
            },
        )


@require_safe
def status_fragment(request: HttpRequest, language: str) -> HttpResponse:
    if language not in i18n.SUPPORTED_LANGUAGES or not i18n.language_enabled(language):
        return HttpResponse(status=404)
    _language_context(request, language)
    _, snapshot = readiness_snapshot()
    with translation.override(language):
        return render(request, "partials/status_panel.html", {"status_snapshot": snapshot})


@require_safe
def not_found(request: HttpRequest, exception: object = None) -> HttpResponse:
    language = getattr(request, "shell_language", None) or i18n.default_language()
    _language_context(request, language)
    with translation.override(language if language in i18n.SUPPORTED_LANGUAGES else "fa"):
        return render(request, "404.html", {}, status=404)
