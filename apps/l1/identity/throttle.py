"""Login abuse protection backed by Redis with a PostgreSQL fallback.

Redis is the primary fast path. If Redis is unavailable, throttling uses
bounded, hashed rows in PostgreSQL so authentication is never left
unprotected. If both stores are unavailable, the login attempt fails closed
with :class:`ThrottleUnavailableError`.

Only SHA-256 hashes of normalized identifiers and IP addresses are stored;
raw passwords, tokens, and personal identifiers never reach either store.
"""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timedelta

from django.conf import settings
from django.core.cache import cache
from django.db import connection, transaction
from django.db.models import Q
from django.utils import timezone

logger = logging.getLogger("aip.identity.throttle")

MAX_FAILURES = 5
WINDOW_SECONDS = 15 * 60
LOCKOUT_SECONDS = 15 * 60
RETENTION_SECONDS = 24 * 60 * 60


class ThrottleUnavailableError(RuntimeError):
    """Raised when neither Redis nor PostgreSQL can answer a throttle check."""


def _limit() -> int:
    return int(getattr(settings, "AIP_LOGIN_MAX_FAILURES", MAX_FAILURES))


def _digest(value: str) -> str:
    return hashlib.sha256(value.strip().lower().encode("utf-8")).hexdigest()


def _keys(identifier: str, ip: str) -> list[tuple[str, str, str]]:
    """Return (scope, db_hash, redis_key) tuples for the throttle subjects."""
    keys: list[tuple[str, str, str]] = []
    if identifier:
        digest = _digest(identifier)
        keys.append(("account", digest, f"login_fail:acct:{digest}"))
    if ip:
        digest = _digest(ip)
        keys.append(("ip", digest, f"login_fail:ip:{digest}"))
    if not keys:
        digest = _digest("unknown")
        keys.append(("account", digest, f"login_fail:{digest}"))
    return keys


# ---------------------------------------------------------------------------
# Redis primary path
# ---------------------------------------------------------------------------


def _redis_read(key: str) -> int:
    value = cache.get(key)
    return int(value) if value is not None else 0


def _redis_is_blocked(keys: list[tuple[str, str, str]], limit: int) -> bool:
    return any(_redis_read(redis_key) >= limit for _, _, redis_key in keys)


def _redis_record_failure(keys: list[tuple[str, str, str]], limit: int) -> None:
    for _, _, redis_key in keys:
        cache.add(redis_key, 0, timeout=WINDOW_SECONDS)
        cache.incr(redis_key)
        if int(cache.get(redis_key) or 0) >= limit:
            # Re-arm a bounded lockout window after reaching the limit.
            cache.touch(redis_key, LOCKOUT_SECONDS)


def _redis_reset(keys: list[tuple[str, str, str]]) -> None:
    for _, _, redis_key in keys:
        cache.delete(redis_key)


# ---------------------------------------------------------------------------
# PostgreSQL fallback path
# ---------------------------------------------------------------------------


def _db_is_blocked(keys: list[tuple[str, str, str]], limit: int) -> bool:
    from apps.l1.identity.models import LoginAttempt

    now = timezone.now()
    cutoff = now - timedelta(seconds=WINDOW_SECONDS)
    blocked_condition = Q(failure_count__gte=limit, window_started_at__gt=cutoff) | Q(
        blocked_until__gt=now
    )
    subject_condition = Q()
    for scope, digest, _ in keys:
        subject_condition |= Q(scope=scope, key_hash=digest)
    return LoginAttempt.objects.filter(subject_condition).filter(blocked_condition).exists()


_UPSERT_SQL = """
INSERT INTO identity_login_attempt
    (scope, key_hash, failure_count, window_started_at, blocked_until, updated_at)
VALUES (%s, %s, 1, %s, NULL, %s)
ON CONFLICT (scope, key_hash) DO UPDATE SET
    failure_count = CASE
        WHEN identity_login_attempt.window_started_at <= %s
          OR (identity_login_attempt.blocked_until IS NOT NULL
              AND identity_login_attempt.blocked_until <= %s)
        THEN 1
        ELSE identity_login_attempt.failure_count + 1
    END,
    window_started_at = CASE
        WHEN identity_login_attempt.window_started_at <= %s
          OR (identity_login_attempt.blocked_until IS NOT NULL
              AND identity_login_attempt.blocked_until <= %s)
        THEN %s
        ELSE identity_login_attempt.window_started_at
    END,
    blocked_until = CASE
        WHEN (
            CASE
                WHEN identity_login_attempt.window_started_at <= %s
                  OR (identity_login_attempt.blocked_until IS NOT NULL
                      AND identity_login_attempt.blocked_until <= %s)
                THEN 1
                ELSE identity_login_attempt.failure_count + 1
            END
        ) >= %s
        THEN %s
        ELSE NULL
    END,
    updated_at = %s
"""


def _db_record_failure(keys: list[tuple[str, str, str]], limit: int) -> None:
    now = timezone.now()
    cutoff = now - timedelta(seconds=WINDOW_SECONDS)
    blocked_until = now + timedelta(seconds=LOCKOUT_SECONDS)
    with transaction.atomic(), connection.cursor() as cursor:
        for scope, digest, _ in keys:
            cursor.execute(
                _UPSERT_SQL,
                [
                    scope,
                    digest,
                    now,
                    now,
                    cutoff,
                    now,
                    cutoff,
                    now,
                    now,
                    cutoff,
                    now,
                    limit,
                    blocked_until,
                    now,
                ],
            )
    _purge_expired(now=now)


def _db_reset(keys: list[tuple[str, str, str]]) -> None:
    from apps.l1.identity.models import LoginAttempt

    for scope, digest, _ in keys:
        LoginAttempt.objects.filter(scope=scope, key_hash=digest).delete()


def cleanup_expired_failures(
    *,
    retention_seconds: int | None = None,
    batch_size: int | None = None,
    now: datetime | None = None,
) -> int:
    """Delete one bounded batch of expired, inactive throttle rows.

    A row is never deleted while its failure window or lockout is still open,
    even if its update timestamp is old or retention is misconfigured short.
    Uses PostgreSQL row locking with SKIP LOCKED so concurrent cleanups are safe.
    """
    from apps.l1.identity.models import LoginAttempt

    current = now or timezone.now()
    if retention_seconds is None:
        retention = int(getattr(settings, "AIP_LOGIN_ATTEMPT_RETENTION_SECONDS", RETENTION_SECONDS))
    else:
        retention = retention_seconds
    if batch_size is None:
        batch_size = int(getattr(settings, "AIP_LOGIN_ATTEMPT_CLEANUP_BATCH_SIZE", 1000))
    if retention < 0 or batch_size < 1:
        raise ValueError("retention_seconds must be >= 0 and batch_size must be >= 1")
    retention_cutoff = current - timedelta(seconds=retention)
    window_expired = current - timedelta(seconds=WINDOW_SECONDS)
    inactive = Q(blocked_until__isnull=True) | Q(blocked_until__lte=current)
    with transaction.atomic():
        ids = list(
            LoginAttempt.objects.select_for_update(skip_locked=True)
            .filter(
                updated_at__lt=retention_cutoff,
                window_started_at__lte=window_expired,
            )
            .filter(inactive)
            .order_by("updated_at", "id")
            .values_list("id", flat=True)[:batch_size]
        )
        if not ids:
            return 0
        deleted, _ = LoginAttempt.objects.filter(pk__in=ids).delete()
        return int(deleted)


def _purge_expired(*, now: datetime | None = None) -> int:
    return cleanup_expired_failures(now=now)


def purge_expired_failures(
    *, retention_seconds: int | None = None, batch_size: int | None = None
) -> int:
    """Operational cleanup for expired throttle rows (bounded batch)."""
    return cleanup_expired_failures(retention_seconds=retention_seconds, batch_size=batch_size)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def is_login_blocked(*, identifier: str, ip: str = "") -> bool:
    """Return True when either identifier or IP is currently blocked.

    Raises ThrottleUnavailableError when both Redis and PostgreSQL fail, so the
    caller can fail closed instead of allowing an unprotected attempt.
    """
    keys = _keys(identifier, ip)
    limit = _limit()
    try:
        return _redis_is_blocked(keys, limit)
    except Exception:
        logger.warning("login.throttle.redis_unavailable_fallback_database")
    try:
        return _db_is_blocked(keys, limit)
    except Exception:
        logger.error("login.throttle.unavailable_fail_closed")
    raise ThrottleUnavailableError("Login throttling stores are unavailable")


def record_login_failure(*, identifier: str, ip: str = "") -> None:
    keys = _keys(identifier, ip)
    limit = _limit()
    try:
        _redis_record_failure(keys, limit)
        # Redis is authoritative again; clear stale fallback rows.
        try:
            _db_reset(keys)
        except Exception:
            logger.warning("login.throttle.database_reset_failed")
        return
    except Exception:
        logger.warning("login.throttle.redis_unavailable_fallback_database")
    try:
        _db_record_failure(keys, limit)
    except Exception:
        logger.error("login.throttle.record_failed")


def reset_login_failures(*, identifier: str, ip: str = "") -> None:
    keys = _keys(identifier, ip)
    try:
        _redis_reset(keys)
    except Exception:
        logger.warning("login.throttle.redis_unavailable_fallback_database")
    try:
        _db_reset(keys)
    except Exception:
        logger.warning("login.throttle.database_reset_failed")
