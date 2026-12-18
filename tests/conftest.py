from __future__ import annotations

import contextlib
import uuid

import pytest
from django.core.cache import cache


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    with contextlib.suppress(Exception):
        cache.clear()


@pytest.fixture
def owner_user(db):
    from apps.l1.identity.models import User
    from apps.l1.identity.services import assign_role

    user = User.objects.create_superuser(
        email="owner@example.com",
        password="OwnerStrongPass!2026",
        full_name="Owner",
    )
    assign_role(actor_id=None, user=user, role_code="owner", reason="test fixture")
    return user


@pytest.fixture
def staff_user(db):
    from apps.l1.identity.models import User

    return User.objects.create_user(
        email="staff@example.com",
        password="StaffStrongPass!2026",
        full_name="Staff Member",
        is_staff=True,
    )


@pytest.fixture
def actor_uuid():
    return uuid.uuid4()


@pytest.fixture
def content_editor_user(db, owner_user):
    from apps.l1.identity.models import User
    from apps.l1.identity.services import assign_role

    user = User.objects.create_user(
        email="editor@example.com",
        password="EditorStrongPass!2026",
        full_name="Content Editor",
        is_staff=True,
    )
    assign_role(actor_id=owner_user.public_id, user=user, role_code="content_editor", reason="test fixture")
    return user


@pytest.fixture
def administrator_user(db, owner_user):
    from apps.l1.identity.models import User
    from apps.l1.identity.services import assign_role

    user = User.objects.create_user(
        email="admin@example.com",
        password="AdminStrongPass!2026",
        full_name="Administrator",
        is_staff=True,
    )
    assign_role(actor_id=owner_user.public_id, user=user, role_code="administrator", reason="test fixture")
    return user


@pytest.fixture
def support_user(db, owner_user):
    from apps.l1.identity.models import User
    from apps.l1.identity.services import assign_role

    user = User.objects.create_user(
        email="support-staff@example.com",
        password="SupportStrongPass!2026",
        full_name="Support Staff",
        is_staff=True,
    )
    assign_role(actor_id=owner_user.public_id, user=user, role_code="support", reason="test fixture")
    return user


@pytest.fixture
def customer_user(db):
    from apps.l1.identity.models import User

    return User.objects.create_user(
        email="customer@example.com",
        password="CustomerStrongPass!2026",
        full_name="Customer",
    )
