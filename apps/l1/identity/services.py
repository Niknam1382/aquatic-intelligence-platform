"""Identity services: role assignment, capability enforcement, owner lookup."""

from __future__ import annotations

import uuid

from django.db import transaction

from apps.l0.audit import services as audit_services
from apps.l0.core.errors import ConflictError, NotFoundError, PermissionDeniedError
from apps.l1.identity.capabilities import ROLE_OWNER, can, require_capability
from apps.l1.identity.models import Role, User, UserRole
from apps.l1.identity.roles import sync_roles, sync_user_groups


def _actor_uuid(actor_id: uuid.UUID | str | None) -> uuid.UUID | None:
    if not actor_id:
        return None
    return uuid.UUID(str(actor_id))


def assign_role(
    *,
    actor_id: uuid.UUID | str | None,
    user: User,
    role_code: str,
    reason: str = "",
) -> UserRole:
    """Assign a role. actor_id=None is allowed only for the bootstrap/system path."""
    actor_uuid = _actor_uuid(actor_id)
    if actor_uuid is not None:
        actor = User.objects.filter(public_id=actor_uuid, is_active=True).first()
        if actor is None:
            raise PermissionDeniedError("Actor account not found or inactive")
        require_capability(actor, "identity.manage_roles")
    role = Role.objects.filter(code=role_code).first()
    if role is None:
        sync_roles()
        role = Role.objects.filter(code=role_code).first()
    if role is None:
        raise NotFoundError(f"Role not found: {role_code}")
    if not user.is_active:
        raise ConflictError("Cannot assign a role to an inactive user")
    with transaction.atomic():
        membership, created = UserRole.objects.get_or_create(
            user=user,
            role=role,
            defaults={"assigned_by": actor_uuid},
        )
        if created:
            sync_user_groups(user)
            audit_services.record(
                actor_id=actor_uuid,
                actor_type="user" if actor_uuid else "system",
                action="identity.role.assigned",
                target_type="User",
                target_public_id=user.public_id,
                module="identity",
                source="command" if actor_uuid is None else "web",
                reason=reason,
                metadata={"role_code": role_code, "user_email": user.email},
            )
    return membership


def remove_role(
    *,
    actor_id: uuid.UUID | str,
    user: User,
    role_code: str,
    reason: str = "",
) -> bool:
    actor_uuid = _actor_uuid(actor_id)
    if actor_uuid is None:
        raise PermissionDeniedError("Actor account not found or inactive")
    actor = User.objects.filter(public_id=actor_uuid, is_active=True).first()
    if actor is None:
        raise PermissionDeniedError("Actor account not found or inactive")
    require_capability(actor, "identity.manage_roles")
    if user.public_id == actor_uuid and role_code == ROLE_OWNER:
        # Do not allow removing the last owner through the application.
        owner_count = UserRole.objects.filter(role__code=ROLE_OWNER, user__is_active=True).count()
        if owner_count <= 1:
            raise ConflictError("Cannot remove the last active owner role")
    with transaction.atomic():
        deleted, _ = UserRole.objects.filter(user=user, role__code=role_code).delete()
        if deleted:
            sync_user_groups(user)
            audit_services.record(
                actor_id=actor_uuid,
                actor_type="user",
                action="identity.role.removed",
                target_type="User",
                target_public_id=user.public_id,
                module="identity",
                reason=reason,
                metadata={"role_code": role_code, "user_email": user.email},
            )
    return bool(deleted)


def has_role(user: User, role_code: str) -> bool:
    if not user or not user.is_authenticated or not user.is_active:
        return False
    return UserRole.objects.filter(user=user, role__code=role_code).exists()


def owner_public_ids() -> list[uuid.UUID]:
    return list(
        UserRole.objects.filter(role__code=ROLE_OWNER, user__is_active=True).values_list(
            "user__public_id", flat=True
        )
    )


def require_mfa(user: User) -> bool:
    """Return True only when the user has a confirmed TOTP MFA device."""
    from apps.l1.identity.mfa import has_confirmed_mfa

    return has_confirmed_mfa(user)


__all__ = [
    "assign_role",
    "can",
    "has_role",
    "owner_public_ids",
    "remove_role",
    "require_capability",
    "require_mfa",
]
