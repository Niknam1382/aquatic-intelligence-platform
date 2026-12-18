"""Seed users for the catalog browser E2E run against a disposable database.

This script is used only for local browser verification. It creates the owner,
content editor, and customer accounts with known local-only passwords.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")

import django

django.setup()

from apps.l1.identity.models import User  # noqa: E402
from apps.l1.identity.services import assign_role  # noqa: E402


def ensure_owner() -> User:
    owner, created = User.objects.get_or_create(
        email="owner@example.com",
        defaults={"full_name": "Owner", "is_staff": True, "is_superuser": True},
    )
    if created or not owner.check_password("OwnerStrongPass!2026"):
        owner.set_password("OwnerStrongPass!2026")
        owner.is_staff = True
        owner.is_superuser = True
        owner.is_active = True
        owner.save()
    if not owner.role_memberships.filter(role__code="owner").exists():
        assign_role(actor_id=None, user=owner, role_code="owner", reason="e2e seed")
    return owner


def ensure_editor(owner: User) -> User:
    editor, created = User.objects.get_or_create(
        email="editor@example.com",
        defaults={"full_name": "Content Editor", "is_staff": True},
    )
    if created or not editor.check_password("EditorStrongPass!2026"):
        editor.set_password("EditorStrongPass!2026")
        editor.is_staff = True
        editor.is_active = True
        editor.save()
    if not editor.role_memberships.filter(role__code="content_editor").exists():
        assign_role(
            actor_id=owner.public_id,
            user=editor,
            role_code="content_editor",
            reason="e2e seed",
        )
    return editor


def ensure_customer() -> User:
    customer, created = User.objects.get_or_create(
        email="customer@example.com",
        defaults={"full_name": "Customer"},
    )
    if created or not customer.check_password("CustomerStrongPass!2026"):
        customer.set_password("CustomerStrongPass!2026")
        customer.is_staff = False
        customer.is_active = True
        customer.save()
    return customer


def main() -> None:
    owner = ensure_owner()
    ensure_editor(owner)
    ensure_customer()
    print("Seeded owner@example.com, editor@example.com, customer@example.com")


if __name__ == "__main__":
    main()
