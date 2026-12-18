"""Language configuration. Persian is always enabled; English can be toggled."""

from __future__ import annotations

import uuid
from typing import Any

from apps.l0.core.services import get_setting, set_setting

DEFAULT_LANGUAGE = "fa"
SUPPORTED_LANGUAGES: dict[str, dict[str, Any]] = {
    "fa": {"code": "fa", "name": "فارسی", "dir": "rtl", "short_name": "FA"},
    "en": {"code": "en", "name": "English", "dir": "ltr", "short_name": "EN"},
}
ACTIVE_LANGUAGES_KEY = "core.active_languages"
DEFAULT_LANGUAGE_KEY = "core.default_language"
FALLBACK_ACTIVE = ["fa", "en"]


def _clean_languages(value: Any) -> list[str]:
    if not isinstance(value, list):
        return list(FALLBACK_ACTIVE)
    cleaned: list[str] = []
    for code in value:
        if code in SUPPORTED_LANGUAGES and code not in cleaned:
            cleaned.append(code)
    if DEFAULT_LANGUAGE not in cleaned:
        cleaned.insert(0, DEFAULT_LANGUAGE)
    return cleaned


def active_languages() -> list[str]:
    stored = get_setting(ACTIVE_LANGUAGES_KEY, None)
    if stored is None:
        return list(FALLBACK_ACTIVE)
    return _clean_languages(stored)


def language_enabled(code: str) -> bool:
    return code in active_languages()


def default_language() -> str:
    stored = get_setting(DEFAULT_LANGUAGE_KEY, DEFAULT_LANGUAGE)
    if stored in active_languages():
        return str(stored)
    return DEFAULT_LANGUAGE


def language_info(code: str) -> dict[str, Any]:
    return dict(SUPPORTED_LANGUAGES.get(code, SUPPORTED_LANGUAGES[DEFAULT_LANGUAGE]))


def active_language_infos() -> list[dict[str, Any]]:
    return [language_info(code) for code in active_languages()]


def set_language_enabled(
    *, actor_id: uuid.UUID | str | None, code: str, enabled: bool
) -> list[str]:
    """Enable or disable a language without deleting translation data."""
    if code not in SUPPORTED_LANGUAGES:
        raise ValueError(f"Unsupported language: {code}")
    if code == DEFAULT_LANGUAGE and not enabled:
        raise ValueError("Persian is the default language and is always enabled")
    current = active_languages()
    if enabled:
        updated = current if code in current else [*current, code]
    else:
        updated = [item for item in current if item != code] or [DEFAULT_LANGUAGE]
    set_setting(
        key=ACTIVE_LANGUAGES_KEY,
        value=updated,
        actor_id=actor_id,
        description="Active frontend languages. Disabling a language keeps all stored data.",
    )
    return updated
