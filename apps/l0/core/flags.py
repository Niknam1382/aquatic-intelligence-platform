"""Feature flag services.

Flags are operational switches only. They never bypass authorization, payment
integrity, or financial rules.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

from django.core.cache import cache
from django.db import transaction

from apps.l0.core import hooks
from apps.l0.core.models import FeatureFlag
from apps.l0.core.services import KEY_RE

logger = logging.getLogger("aip.core.flags")
FLAG_CACHE_PREFIX = "feature_flag:"


def _cache_key(key: str) -> str:
    return f"{FLAG_CACHE_PREFIX}{key}"


def _invalidate(key: str) -> None:
    try:
        cache.delete(_cache_key(key))
    except Exception:  # Redis is an accelerator; writes still succeed.
        logger.debug("feature_flag.cache_invalidate_failed", exc_info=True)


def is_enabled(key: str) -> bool:
    """Return the flag state. Defaults to False for missing flags.

    Reads Redis cache when available; falls back to PostgreSQL if Redis fails.
    """
    try:
        cached = cache.get(_cache_key(key))
        if cached is not None:
            return bool(cached)
    except Exception:
        cached = None
    row = FeatureFlag.objects.filter(key=key).only("enabled").first()
    enabled = bool(row.enabled) if row is not None else False
    try:
        cache.set(_cache_key(key), enabled, timeout=60)
    except Exception:
        logger.debug("feature_flag.cache_set_failed", exc_info=True)
    return enabled


def get_flag(key: str) -> FeatureFlag | None:
    return FeatureFlag.objects.filter(key=key).first()


def list_flags() -> list[FeatureFlag]:
    return list(FeatureFlag.objects.all())


def set_flag(
    *,
    key: str,
    enabled: bool,
    actor_id: uuid.UUID | str | None = None,
    description: str | None = None,
    config: dict[str, Any] | None = None,
) -> FeatureFlag:
    if not KEY_RE.match(key):
        raise ValueError("Flag key must match ^[a-z][a-z0-9_.-]{1,127}$")
    if config is not None and not isinstance(config, dict):
        raise ValueError("Feature flag config must be a JSON object")
    actor_uuid = uuid.UUID(str(actor_id)) if actor_id else None
    with transaction.atomic():
        existing = FeatureFlag.objects.select_for_update().filter(key=key).first()
        previous_enabled = existing.enabled if existing else None
        if existing is None:
            flag = FeatureFlag.objects.create(
                key=key,
                enabled=bool(enabled),
                description=description or "",
                config=config or {},
                updated_by=actor_uuid,
            )
        else:
            existing.enabled = bool(enabled)
            if description is not None:
                existing.description = description
            if config is not None:
                existing.config = config
            existing.updated_by = actor_uuid
            existing.save(
                update_fields=["enabled", "description", "config", "updated_by", "updated_at"]
            )
            flag = existing
        hooks.emit_audit(
            actor_type="user" if actor_uuid else "system",
            actor_id=actor_uuid,
            action="core.feature_flag.updated",
            target_type="FeatureFlag",
            target_public_id=key,
            module="core",
            metadata={
                "key": key,
                "previous_enabled": previous_enabled,
                "enabled": flag.enabled,
            },
        )
    _invalidate(key)
    return flag
