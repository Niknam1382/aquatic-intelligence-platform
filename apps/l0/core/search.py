"""Shared text normalization for Persian/English search (ODD-21)."""

from __future__ import annotations

import re

_ARABIC_TO_PERSIAN = str.maketrans(
    {
        "ي": "ی",
        "ك": "ک",
        "ة": "ه",
        "أ": "ا",
        "إ": "ا",
        "آ": "ا",
        "ٱ": "ا",
        "ؤ": "و",
        "ئ": "ی",
        "ى": "ی",
        "ٔ": "",
        "ء": "",
    }
)
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_DIACRITICS_RE = re.compile(r"[\u064B-\u065F\u0670]")
_NON_WORD_RE = re.compile(r"[^\w\u0600-\u06FF]+", re.UNICODE)
_SPACE_RE = re.compile(r"\s+")


def normalize_text(value: str) -> str:
    """Normalize Persian/Arabic variants, ZWNJ, diacritics, digits, and whitespace."""
    text = (value or "").translate(_ARABIC_TO_PERSIAN).translate(_DIGITS)
    text = _DIACRITICS_RE.sub("", text)
    text = text.replace("\u200c", " ").replace("\u200d", " ").replace("\u0640", "")
    text = text.lower()
    text = _NON_WORD_RE.sub(" ", text)
    return _SPACE_RE.sub(" ", text).strip()


def tokenize(value: str) -> list[str]:
    normalized = normalize_text(value)
    return [token for token in normalized.split(" ") if token]


def _safe_prefix_terms(value: str) -> list[str]:
    terms: list[str] = []
    seen: set[str] = set()
    for token in tokenize(value):
        safe = "".join(ch for ch in token if ch.isalnum() or "\u0600" <= ch <= "\u06ff")
        if safe and safe not in seen:
            seen.add(safe)
            terms.append(f"{safe}:*")
    return terms


def build_or_prefix_query(value: str) -> str:
    """Build a safe tsquery string: OR of normalized tokens with prefix matching."""
    return " | ".join(_safe_prefix_terms(value))


def build_and_prefix_query(value: str) -> str:
    """Build a safe tsquery string: AND of normalized tokens with prefix matching."""
    return " & ".join(_safe_prefix_terms(value))
