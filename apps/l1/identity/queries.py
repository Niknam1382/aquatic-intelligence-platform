"""Read-only identity queries."""

from __future__ import annotations

import uuid

from apps.l1.identity.models import User


def user_by_public_id(public_id: uuid.UUID | str) -> User | None:
    try:
        return User.objects.filter(public_id=uuid.UUID(str(public_id))).first()
    except (ValueError, TypeError):
        return None
