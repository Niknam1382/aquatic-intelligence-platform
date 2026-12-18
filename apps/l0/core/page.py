"""Shared helpers for customer-facing commerce pages."""

from __future__ import annotations

from typing import Any

from django.http import HttpRequest
from django.utils import translation

from apps.l0.core import i18n
from apps.l0.core.money import format_rial


def set_language(request: HttpRequest, language: str) -> str | None:
    """Set shell language; return None when unsupported/disabled."""
    if language not in i18n.SUPPORTED_LANGUAGES or not i18n.language_enabled(language):
        return None
    request.shell_language = language  # type: ignore[attr-defined]
    return language


def seo_context(
    request: HttpRequest,
    language: str,
    title: str,
    *,
    robots: str = "noindex, nofollow",
    canonical_path: str | None = None,
) -> dict[str, Any]:
    path = canonical_path or request.path
    canonical = request.build_absolute_uri(path)
    return {
        "title": title[:200],
        "description": "",
        "canonical": canonical,
        "robots": robots,
        "og_type": "website",
        "og_title": title[:200],
        "og_description": "",
        "og_url": canonical,
        "og_image": "",
        "alternate_links": [],
        "x_default": canonical,
        "language_links": [],
    }


def money(amount: int | None, language: str) -> str:
    if amount is None:
        return "—"
    return format_rial(int(amount), language)


def translate_label(text: str) -> str:
    return str(translation.gettext(text))
