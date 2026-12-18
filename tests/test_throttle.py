from __future__ import annotations

import hashlib
import threading
from datetime import timedelta

import pytest
from django.contrib.auth import SESSION_KEY
from django.core.cache import cache
from django.db import DatabaseError, connections
from django.test import Client, override_settings
from django.utils import timezone

from apps.l1.identity import throttle
from apps.l1.identity.models import LoginAttempt

BAD_REDIS = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": "redis://:wrong@127.0.0.1:56379/15",
        "OPTIONS": {"socket_connect_timeout": 0.3, "socket_timeout": 0.3},
    }
}


def _post_login(client: Client, password: str, username: str = "owner@example.com"):
    return client.post(
        "/admin/login/",
        {"username": username, "password": password},
        REMOTE_ADDR="192.0.2.50",
    )


@pytest.mark.django_db
def test_redis_healthy_throttles_normally(owner_user):
    client = Client()
    for _ in range(5):
        response = _post_login(client, "wrong-password")
        assert response.status_code == 200
    blocked = _post_login(client, "OwnerStrongPass!2026")
    assert blocked.status_code == 429
    assert b"Too many login attempts" in blocked.content
    keys = throttle._keys("owner@example.com", "192.0.2.50")
    assert any(int(cache.get(k[2]) or 0) >= 5 for k in keys)
    # No PostgreSQL fallback rows were needed while Redis was healthy.
    assert LoginAttempt.objects.count() == 0


@pytest.mark.django_db
def test_redis_outage_uses_postgresql_fallback_and_blocks(owner_user):
    client = Client()
    with override_settings(CACHES=BAD_REDIS):
        for _ in range(5):
            response = _post_login(client, "wrong-password")
            assert response.status_code == 200
        assert LoginAttempt.objects.filter(failure_count__gte=5).exists()
        blocked = _post_login(client, "OwnerStrongPass!2026")
        assert blocked.status_code == 429
        assert b"Too many login attempts" in blocked.content
        # Only hashes are stored; raw identifiers and passwords never appear.
        raw = str(list(LoginAttempt.objects.values()))
        assert "owner@example.com" not in raw
        assert "192.0.2.50" not in raw
        assert "wrong-password" not in raw
        account_hash = hashlib.sha256(b"owner@example.com").hexdigest()
        assert LoginAttempt.objects.filter(scope="account", key_hash=account_hash, failure_count=5).exists()
        ip_hash = hashlib.sha256(b"192.0.2.50").hexdigest()
        assert LoginAttempt.objects.filter(scope="ip", key_hash=ip_hash, failure_count=5).exists()


@pytest.mark.django_db
def test_legitimate_login_after_throttling_window_works(owner_user):
    client = Client()
    with override_settings(CACHES=BAD_REDIS):
        for _ in range(5):
            _post_login(client, "wrong-password")
        assert _post_login(client, "OwnerStrongPass!2026").status_code == 429
        # Move the block and window into the past to simulate window expiry.
        past = timezone.now() - timedelta(hours=1)
        LoginAttempt.objects.update(window_started_at=past, blocked_until=past - timedelta(seconds=1))
        response = _post_login(client, "OwnerStrongPass!2026")
        assert response.status_code == 302
        assert SESSION_KEY in client.session
        # Successful login clears fallback counters.
        assert LoginAttempt.objects.count() == 0
        # New failed attempts are allowed again.
        fresh = Client()
        assert _post_login(fresh, "wrong-password").status_code == 200


@pytest.mark.django_db
def test_redis_recovery_restores_primary_path_and_clears_stale_fallback(owner_user):
    client = Client()
    with override_settings(CACHES=BAD_REDIS):
        for _ in range(3):
            _post_login(client, "wrong-password")
        assert LoginAttempt.objects.count() == 2  # account + ip, below limit
    # Redis healthy again: one failure is recorded in Redis, fallback rows cleared.
    response = _post_login(client, "wrong-password")
    assert response.status_code == 200
    assert LoginAttempt.objects.count() == 0
    client2 = Client()
    with override_settings(CACHES=BAD_REDIS):
        # A fresh outage does not resurrect old fallback counters.
        assert _post_login(client2, "OwnerStrongPass!2026").status_code == 302


@pytest.mark.django_db
def test_fail_closed_when_redis_and_database_both_unavailable(owner_user, monkeypatch):
    client = Client()
    with override_settings(CACHES=BAD_REDIS):
        def boom(*args, **kwargs):
            raise DatabaseError("database down")

        monkeypatch.setattr(throttle, "_db_is_blocked", boom)
        response = _post_login(client, "OwnerStrongPass!2026")
        assert response.status_code == 503
        assert b"temporarily unavailable" in response.content
        assert SESSION_KEY not in client.session
        assert not client.session.get(SESSION_KEY)


@pytest.mark.django_db(transaction=True)
def test_concurrent_failures_cannot_bypass_limit(owner_user):
    keys = throttle._keys("owner@example.com", "192.0.2.77")
    barrier = threading.Barrier(8)
    errors: list[str] = []

    def worker() -> None:
        try:
            connections.close_all()
            barrier.wait(timeout=10)
            throttle._db_record_failure(keys, throttle._limit())
        except Exception as exc:  # pragma: no cover - surfaced in assertion
            errors.append(repr(exc))
        finally:
            connections.close_all()

    with override_settings(CACHES=BAD_REDIS):
        threads = [threading.Thread(target=worker) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)
        assert not errors
        assert not any(thread.is_alive() for thread in threads)
        assert LoginAttempt.objects.filter(scope="account", failure_count__gte=5).exists()
        assert throttle.is_login_blocked(identifier="owner@example.com", ip="192.0.2.77") is True
        assert LoginAttempt.objects.filter(scope="account").count() == 1


@pytest.mark.django_db
def test_fallback_records_are_pruned_and_growth_is_bounded():
    now = timezone.now()
    old = LoginAttempt.objects.create(
        scope="account", key_hash="a" * 64, failure_count=1, window_started_at=now - timedelta(days=3)
    )
    LoginAttempt.objects.filter(pk=old.pk).update(updated_at=now - timedelta(days=3))
    fresh = LoginAttempt.objects.create(
        scope="ip", key_hash="b" * 64, failure_count=2, window_started_at=now
    )
    deleted = throttle.purge_expired_failures()
    assert deleted >= 1
    assert not LoginAttempt.objects.filter(pk=old.pk).exists()
    assert LoginAttempt.objects.filter(pk=fresh.pk).exists()
    # Recording failures also opportunistically prunes old rows.
    stale = LoginAttempt.objects.create(
        scope="account", key_hash="c" * 64, failure_count=1, window_started_at=now - timedelta(days=3)
    )
    LoginAttempt.objects.filter(pk=stale.pk).update(updated_at=now - timedelta(days=3))
    throttle._db_record_failure(throttle._keys("someone@example.com", "192.0.2.9"), 5)
    assert not LoginAttempt.objects.filter(pk=stale.pk).exists()
