"""Platform setting services."""

from __future__ import annotations

import re
import uuid
from typing import Any

from django.db import transaction

from apps.l0.core import hooks
from apps.l0.core.models import PlatformSetting

KEY_RE = re.compile(r"^[a-z][a-z0-9_.-]{1,127}$")


def get_setting(key: str, default: Any = None) -> Any:
    row = PlatformSetting.objects.filter(key=key).only("value").first()
    if row is None:
        return default
    return row.value


def set_setting(
    *,
    key: str,
    value: Any,
    actor_id: uuid.UUID | str | None,
    description: str = "",
) -> PlatformSetting:
    if not KEY_RE.match(key):
        raise ValueError("Setting key must match ^[a-z][a-z0-9_.-]{1,127}$")
    actor_uuid = uuid.UUID(str(actor_id)) if actor_id else None
    with transaction.atomic():
        previous = PlatformSetting.objects.select_for_update().filter(key=key).first()
        if previous is None:
            setting = PlatformSetting.objects.create(
                key=key,
                value=value,
                description=description,
                updated_by=actor_uuid,
            )
        else:
            previous.value = value
            previous.updated_by = actor_uuid
            if description:
                previous.description = description
            previous.save(update_fields=["value", "description", "updated_by", "updated_at"])
            setting = previous
        hooks.emit_audit(
            actor_type="user" if actor_uuid else "system",
            actor_id=actor_uuid,
            action="core.setting.changed",
            target_type="PlatformSetting",
            target_public_id=key,
            module="core",
            metadata={"key": key, "value": value},
        )
    return setting
