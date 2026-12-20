"""Role seed and Django Group/permission synchronization."""

from __future__ import annotations

from typing import Any

from django.contrib.auth.models import Group, Permission
from django.db import transaction

from apps.l1.identity.capabilities import ROLE_DEFINITIONS
from apps.l1.identity.models import Role, User

ROLE_GROUP_PREFIX = "aip_role_"
FOUNDATION_APPS = [
    "core",
    "audit",
    "jobs",
    "observability",
    "identity",
    "media",
    "catalog",
    "inventory",
    "orders",
    "payments",
    "cart",
    "checkout",
    "species",
    "knowledge",
    "compatibility",
    "aquariums",
    "assistant",
    "seo",
    "livestock",
    "breeding",
    "support",
    "accounting",
    "reporting",
]


def group_name(code: str) -> str:
    return f"{ROLE_GROUP_PREFIX}{code}"


def sync_roles() -> None:
    """Create/update system roles and map permissions through Django auth Groups."""
    with transaction.atomic():
        all_foundation = Permission.objects.filter(content_type__app_label__in=FOUNDATION_APPS)
        owner_perms = list(all_foundation.values_list("id", flat=True))
        admin_perms = list(
            Permission.objects.filter(
                content_type__app_label__in=["core", "observability", "identity"]
            ).values_list("id", flat=True)
        ) + list(
            Permission.objects.filter(
                content_type__app_label="audit", codename__startswith="view_"
            ).values_list("id", flat=True)
        )
        for code, definition in ROLE_DEFINITIONS.items():
            role, _ = Role.objects.update_or_create(
                code=code,
                defaults={
                    "name": definition["name"],
                    "description": definition["description"],
                    "is_system": True,
                },
            )
            group, _ = Group.objects.get_or_create(name=group_name(code))
            if code == "owner":
                group.permissions.set(owner_perms)
            elif code == "administrator":
                group.permissions.set(admin_perms)
            else:
                group.permissions.set([])
            if role.group_id != group.id:
                role.group = group
                role.save(update_fields=["group", "updated_at"])


def sync_user_groups(user: User) -> None:
    """Keep Django auth Groups aligned with UserRole memberships.

    Non-role groups are preserved; only groups created by this module are managed.
    """
    role_groups = list(
        user.role_memberships.exclude(role__group__isnull=True).values_list("role__group_id", flat=True)
    )
    managed_group_ids = list(
        Group.objects.filter(name__startswith=ROLE_GROUP_PREFIX).values_list("id", flat=True)
    )
    user.groups.remove(*managed_group_ids)
    if role_groups:
        user.groups.add(*role_groups)


def role_permission_ids(code: str) -> list[int]:
    role = Role.objects.select_related("group").filter(code=code).first()
    if role is None or role.group is None:
        return []
    return list(role.group.permissions.values_list("id", flat=True))


def role_summary() -> list[dict[str, Any]]:
    return [
        {
            "code": code,
            "name": definition["name"],
            "capabilities": list(definition["capabilities"]),
        }
        for code, definition in ROLE_DEFINITIONS.items()
    ]
