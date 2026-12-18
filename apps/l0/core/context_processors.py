"""Template context for the shell: language, direction, active languages, theme."""

from __future__ import annotations

from typing import Any

from django.http import HttpRequest

from apps.l0.core import i18n

VALID_THEMES = {"light", "dark"}


def resolve_theme(request: HttpRequest) -> str:
    cookie = request.COOKIES.get("aip_theme")
    if cookie in VALID_THEMES:
        return str(cookie)
    return "system"


def shell_context(request: HttpRequest) -> dict[str, Any]:
    language = getattr(request, "shell_language", None) or i18n.default_language()
    info = i18n.language_info(language)
    return {
        "current_language": info["code"],
        "language_dir": info["dir"],
        "language_name": info["name"],
        "active_languages": i18n.active_language_infos(),
        "theme": resolve_theme(request),
        "is_rtl": info["dir"] == "rtl",
    }
