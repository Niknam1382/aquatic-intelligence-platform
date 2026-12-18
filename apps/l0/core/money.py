"""Canonical integer-Rial money formatting.

All stored money is non-negative integer Rial with currency_code IRR
(SYSTEM_ARCHITECTURE 8.1). Toman is not applied here because the display
preference (ODD-17) is still open; this formatter shows exact Rial only and
never performs silent conversion.
"""

from __future__ import annotations

import re

_INTEGER_RE = re.compile(r"^[+-]?\d+$")


def parse_integer(value: object, field: str, *, minimum: int | None = None) -> int:
    """Parse an exact integer; reject floats, booleans, and fractional strings."""
    if isinstance(value, bool):
        raise ValueError(f"{field} must be an integer.")
    if isinstance(value, int):
        number = value
    elif isinstance(value, str):
        text = value.strip()
        if not _INTEGER_RE.match(text):
            raise ValueError(f"{field} must be an integer.")
        number = int(text)
    else:
        raise ValueError(f"{field} must be an integer.")
    if minimum is not None and number < minimum:
        raise ValueError(f"{field} is below the minimum value.")
    return number


def format_rial(amount_rial: int, language: str = "fa") -> str:
    if isinstance(amount_rial, bool) or not isinstance(amount_rial, int) or amount_rial < 0:
        raise ValueError("amount_rial must be a non-negative integer Rial value.")
    grouped = f"{amount_rial:,}"
    return f"{grouped} ریال" if language == "fa" else f"{grouped} IRR"
