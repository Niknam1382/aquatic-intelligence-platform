"""TOTP MFA, encrypted secret storage, and one-time recovery codes (ADR-007)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import uuid
from datetime import datetime
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.utils import timezone

from apps.l0.audit import services as audit_services
from apps.l0.core.errors import ConflictError, ValidationError
from apps.l1.identity import throttle
from apps.l1.identity.models import MFADevice, RecoveryCode, User

TOTP_STEP_SECONDS = 30
TOTP_DIGITS = 6
TOTP_WINDOW = 1
RECOVERY_CODE_COUNT = 10
MFA_SESSION_KEY = "_aip_mfa_verified_at"
MFA_SESSION_USER_KEY = "_aip_mfa_user_id"


def _fernet() -> Fernet:
    raw = getattr(settings, "AIP_MFA_ENCRYPTION_KEY", "") or ""
    if not raw:
        if getattr(settings, "DEBUG", False) or getattr(settings, "TESTING", False):
            digest = hashlib.sha256(str(settings.SECRET_KEY).encode("utf-8")).digest()
            raw = base64.urlsafe_b64encode(digest).decode("ascii")
        else:
            raise ImproperlyConfigured("AIP_MFA_ENCRYPTION_KEY is required outside development/testing.")
    try:
        return Fernet(raw.encode("ascii"))
    except Exception as exc:
        raise ImproperlyConfigured("AIP_MFA_ENCRYPTION_KEY must be a valid Fernet key.") from exc


def _encrypt_secret(secret: str) -> str:
    return _fernet().encrypt(secret.encode("ascii")).decode("ascii")


def _decrypt_secret(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode("ascii")).decode("ascii")
    except InvalidToken as exc:
        raise ValidationError("MFA secret could not be decrypted.") from exc


def generate_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def provisioning_uri(email: str, secret: str) -> str:
    import urllib.parse

    issuer = "Aquatic Intelligence Platform"
    label = urllib.parse.quote(f"{issuer}:{email}")
    query = urllib.parse.urlencode(
        {
            "secret": secret,
            "issuer": issuer,
            "algorithm": "SHA1",
            "digits": TOTP_DIGITS,
            "period": TOTP_STEP_SECONDS,
        }
    )
    return f"otpauth://totp/{label}?{query}"


def totp_code(secret: str, step: int) -> str:
    padded = secret.upper() + "=" * ((8 - len(secret) % 8) % 8)
    key = base64.b32decode(padded, casefold=True)
    counter = struct.pack(">Q", step)
    digest = hmac.new(key, counter, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(value % (10**TOTP_DIGITS)).zfill(TOTP_DIGITS)


def _current_step(now: datetime | None = None) -> int:
    current = now or timezone.now()
    return int(current.timestamp() // TOTP_STEP_SECONDS)


def _match_step(secret: str, code: str, now: datetime | None = None) -> int | None:
    text = (code or "").strip().replace(" ", "")
    if len(text) != TOTP_DIGITS or not text.isdigit():
        return None
    current = _current_step(now)
    for step in range(current - TOTP_WINDOW, current + TOTP_WINDOW + 1):
        if hmac.compare_digest(totp_code(secret, step), text):
            return step
    return None


def _audit(user: User, action: str, metadata: dict[str, Any] | None = None, *, reason: str = "") -> None:
    audit_services.record(
        actor_id=user.public_id,
        actor_type="user",
        action=action,
        target_type="User",
        target_public_id=user.public_id,
        module="identity",
        source="web",
        reason=reason,
        metadata=metadata or {},
    )


def has_confirmed_mfa(user: User) -> bool:
    if not user or not getattr(user, "pk", None):
        return False
    return MFADevice.objects.filter(user=user, confirmed_at__isnull=False).exists()


def start_enrollment(user: User) -> tuple[MFADevice, str]:
    """Create or rotate an unconfirmed TOTP device. Secret is returned once."""
    with transaction.atomic():
        device = MFADevice.objects.select_for_update().filter(user=user).first()
        if device is not None and device.confirmed_at is not None:
            raise ConflictError("MFA is already enrolled for this account.")
        secret = generate_totp_secret()
        encrypted = _encrypt_secret(secret)
        if device is None:
            device = MFADevice.objects.create(user=user, secret_encrypted=encrypted)
        else:
            device.secret_encrypted = encrypted
            device.save(update_fields=["secret_encrypted", "updated_at"])
        _audit(user, "identity.mfa.enrollment_started")
    return device, secret


def confirm_enrollment(
    user: User, code: str, *, now: datetime | None = None
) -> tuple[MFADevice, list[str]]:
    """Confirm a pending TOTP device and issue one-time recovery codes."""
    with transaction.atomic():
        device = MFADevice.objects.select_for_update().filter(user=user).first()
        if device is None:
            raise ValidationError("No MFA enrollment is in progress.")
        if device.confirmed_at is not None:
            raise ConflictError("MFA is already confirmed for this account.")
        step = _match_step(_decrypt_secret(device.secret_encrypted), code, now=now)
        if step is None:
            raise ValidationError("Invalid verification code.")
        device.confirmed_at = timezone.now()
        device.last_used_step = step
        device.save(update_fields=["confirmed_at", "last_used_step", "updated_at"])
        RecoveryCode.objects.filter(user=user).delete()
        raw_codes = [_new_recovery_code() for _ in range(RECOVERY_CODE_COUNT)]
        RecoveryCode.objects.bulk_create(
            [
                RecoveryCode(user=user, code_hash=make_password(_normalize_recovery_code(code)))
                for code in raw_codes
            ]
        )
        _audit(user, "identity.mfa.enrolled")
    return device, raw_codes


def _new_recovery_code() -> str:
    raw = base64.b32encode(secrets.token_bytes(10)).decode("ascii").rstrip("=").upper()
    return "-".join(raw[i : i + 4] for i in range(0, len(raw), 4))


def _normalize_recovery_code(code: str) -> str:
    return "".join(ch for ch in (code or "").upper() if ch.isalnum())


def _mfa_identifier(user: User) -> str:
    return f"mfa:{user.public_id}"


def mfa_throttle_blocked(user: User) -> bool:
    return throttle.is_login_blocked(identifier=_mfa_identifier(user))


def verify_totp(user: User, code: str, *, now: datetime | None = None) -> bool:
    """Verify a TOTP code, preventing replay and enforcing throttling."""
    if mfa_throttle_blocked(user):
        raise ValidationError("Too many verification attempts. Try again later.")
    identifier = _mfa_identifier(user)
    try:
        with transaction.atomic():
            device = MFADevice.objects.select_for_update().filter(
                user=user, confirmed_at__isnull=False
            ).first()
            if device is None:
                throttle.record_login_failure(identifier=identifier)
                return False
            step = _match_step(_decrypt_secret(device.secret_encrypted), code, now=now)
            if step is None or (device.last_used_step is not None and step <= device.last_used_step):
                throttle.record_login_failure(identifier=identifier)
                _audit(user, "identity.mfa.failed", {"reason": "invalid_or_replayed"})
                return False
            device.last_used_step = step
            device.save(update_fields=["last_used_step", "updated_at"])
            throttle.reset_login_failures(identifier=identifier)
            _audit(user, "identity.mfa.verified")
            return True
    except throttle.ThrottleUnavailableError:
        raise ValidationError("MFA verification is temporarily unavailable.") from None


def verify_recovery_code(user: User, code: str) -> bool:
    """Consume one valid recovery code exactly once."""
    if mfa_throttle_blocked(user):
        raise ValidationError("Too many verification attempts. Try again later.")
    normalized = _normalize_recovery_code(code)
    if not normalized:
        return False
    identifier = _mfa_identifier(user)
    try:
        with transaction.atomic():
            codes = list(RecoveryCode.objects.select_for_update().filter(user=user, used_at__isnull=True))
            matched: RecoveryCode | None = None
            for candidate in codes:
                if check_password(normalized, candidate.code_hash):
                    matched = candidate
                    break
            if matched is None:
                throttle.record_login_failure(identifier=identifier)
                _audit(user, "identity.mfa.recovery_failed")
                return False
            matched.used_at = timezone.now()
            matched.save(update_fields=["used_at"])
            throttle.reset_login_failures(identifier=identifier)
            _audit(user, "identity.mfa.recovery_used")
            return True
    except throttle.ThrottleUnavailableError:
        raise ValidationError("MFA verification is temporarily unavailable.") from None


def regenerate_recovery_codes(user: User) -> list[str]:
    """Invalidate all old recovery codes and return new one-time codes."""
    with transaction.atomic():
        if not has_confirmed_mfa(user):
            raise ConflictError("MFA must be confirmed before recovery codes can be generated.")
        RecoveryCode.objects.filter(user=user).delete()
        raw_codes = [_new_recovery_code() for _ in range(RECOVERY_CODE_COUNT)]
        RecoveryCode.objects.bulk_create(
            [
                RecoveryCode(user=user, code_hash=make_password(_normalize_recovery_code(code)))
                for code in raw_codes
            ]
        )
        _audit(user, "identity.mfa.recovery_regenerated")
    return raw_codes


def mark_session_verified(request: Any, user: User) -> None:
    request.session[MFA_SESSION_USER_KEY] = str(user.pk)
    request.session[MFA_SESSION_KEY] = int(timezone.now().timestamp())
    request.session.modified = True


def clear_session_mfa(request: Any) -> None:
    request.session.pop(MFA_SESSION_USER_KEY, None)
    request.session.pop(MFA_SESSION_KEY, None)


def session_mfa_verified(request: Any, user: Any) -> bool:
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    if request.session.get(MFA_SESSION_USER_KEY) != str(user.pk):
        return False
    verified_at = request.session.get(MFA_SESSION_KEY)
    if not isinstance(verified_at, int):
        return False
    max_age = int(getattr(settings, "AIP_MFA_SESSION_MAX_AGE_SECONDS", 12 * 60 * 60))
    return (int(timezone.now().timestamp()) - verified_at) <= max_age


def safe_device_id(device: MFADevice) -> uuid.UUID:
    return device.public_id
