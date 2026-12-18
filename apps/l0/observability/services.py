"""Health checks. Never returns configuration details."""

from __future__ import annotations

from typing import Any

from django.core.cache import cache
from django.db import DatabaseError, connection

from apps.l0.core import hooks


def check_database() -> bool:
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        return True
    except DatabaseError:
        return False
    except Exception:
        return False


def check_cache() -> bool:
    try:
        key = "aip:healthcheck:probe"
        cache.set(key, "1", timeout=10)
        return cache.get(key) == "1"
    except Exception:
        return False


def readiness_snapshot(*, now: Any = None) -> tuple[int, dict[str, Any]]:
    """Return (http_status, payload).

    Database failure is "unavailable" (503). Redis or worker degradation is
    reported as "degraded" (200) because ordinary web requests still work.
    """
    database_ok = check_database()
    cache_ok = check_cache() if database_ok else False
    if database_ok:
        heartbeats = hooks.health_snapshot(now=now)
        worker = heartbeats.get("worker", "unknown")
        scheduler = heartbeats.get("scheduler", "unknown")
    else:
        worker = "unknown"
        scheduler = "unknown"

    async_ok = cache_ok and worker == "ok" and scheduler == "ok"
    if not database_ok:
        overall = "unavailable"
        http_status = 503
    elif async_ok:
        overall = "ok"
        http_status = 200
    else:
        overall = "degraded"
        http_status = 200

    payload = {
        "status": overall,
        "checks": {
            "database": "ok" if database_ok else "error",
            "cache": "ok" if cache_ok else "unavailable",
            "worker": worker,
            "scheduler": scheduler,
        },
        "capabilities": {
            "web": "ok" if database_ok else "unavailable",
            "asynchronous": "ok" if async_ok else "degraded",
        },
        "operations": hooks.operations_snapshot() if database_ok else {},
    }
    return http_status, payload
