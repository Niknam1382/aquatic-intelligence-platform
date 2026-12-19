"""Symmetric encryption helpers for provider and integration secrets.

Secrets are encrypted with Fernet. The key comes from AIP_AI_ENCRYPTION_KEY and
falls back to AIP_MFA_ENCRYPTION_KEY so a single deployment key can be reused.
Plaintext is never logged or returned by any query.
"""

from __future__ import annotations

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from apps.l0.core.errors import ValidationError


def _key() -> str:
    raw = getattr(settings, "AIP_AI_ENCRYPTION_KEY", "") or getattr(settings, "AIP_MFA_ENCRYPTION_KEY", "")
    if not raw:
        raise ImproperlyConfigured(
            "AIP_AI_ENCRYPTION_KEY (or AIP_MFA_ENCRYPTION_KEY) is required to store secrets."
        )
    return str(raw)


def _fernet():
    from cryptography.fernet import Fernet

    try:
        return Fernet(_key().encode("ascii"))
    except Exception as exc:
        raise ImproperlyConfigured("Encryption key must be a valid Fernet key.") from exc


def encrypt_secret(secret: str) -> str:
    if not secret:
        return ""
    return _fernet().encrypt(secret.encode("utf-8")).decode("ascii")


def decrypt_secret(token: str) -> str:
    if not token:
        return ""
    from cryptography.fernet import InvalidToken

    try:
        return _fernet().decrypt(token.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError) as exc:
        raise ValidationError("Stored secret could not be decrypted.") from exc
