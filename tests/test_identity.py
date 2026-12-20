from __future__ import annotations

import uuid

import pytest
from django.contrib.auth import authenticate
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, transaction
from django.test import Client

from apps.l0.audit.models import AuditEvent
from apps.l0.core.errors import ConflictError, PermissionDeniedError
from apps.l1.identity.capabilities import can, require_capability, user_capabilities
from apps.l1.identity.models import Role, User, UserRole
from apps.l1.identity.services import assign_role, remove_role


@pytest.mark.django_db
def test_custom_user_creation_uuid_and_password_hashing():
    user = User.objects.create_user(
        email="CUSTOMER@Example.COM",
        password="CustomerStrongPass!2026",
        full_name="Test Customer",
    )
    assert user.email == "customer@example.com"
    assert isinstance(user.public_id, uuid.UUID)
    assert user.is_active is True
    assert user.is_staff is False
    assert user.is_superuser is False
    assert user.password != "CustomerStrongPass!2026"
    assert user.password.startswith("pbkdf2_sha256$")
    assert user.check_password("CustomerStrongPass!2026") is True
    assert User.objects.filter(pk=user.pk).values_list("password", flat=True).get() == user.password
    assert authenticate(email="customer@example.com", password="CustomerStrongPass!2026") == user
    assert authenticate(email="customer@example.com", password="wrong") is None


@pytest.mark.django_db
def test_public_uuid_unique_and_case_insensitive_email():
    first = User.objects.create_user(email="same@example.com", password="StrongPass!2026")
    second = User.objects.create_user(email="other@example.com", password="StrongPass!2026")
    assert first.public_id != second.public_id
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create_user(email="SAME@example.com", password="StrongPass!2026")


@pytest.mark.django_db
def test_inactive_user_cannot_authenticate_or_use_capabilities(owner_user):
    user = User.objects.create_user(
        email="inactive@example.com",
        password="StrongPass!2026",
    )
    assign_role(actor_id=owner_user.public_id, user=user, role_code="administrator")
    assert authenticate(email="inactive@example.com", password="StrongPass!2026") == user
    assert can(user, "audit.read") is True
    user.is_active = False
    user.save(update_fields=["is_active"])
    assert authenticate(email="inactive@example.com", password="StrongPass!2026") is None
    assert can(user, "audit.read") is False


@pytest.mark.django_db
def test_inactive_role_assignment_is_refused(owner_user):
    user = User.objects.create_user(
        email="inactive2@example.com", password="StrongPass!2026", is_active=False
    )
    with pytest.raises(ConflictError):
        assign_role(actor_id=owner_user.public_id, user=user, role_code="support")


@pytest.mark.django_db
def test_roles_are_seeded_and_capabilities_are_scoped(owner_user, staff_user):
    assert set(Role.objects.values_list("code", flat=True)) == {
        "owner",
        "administrator",
        "inventory_manager",
        "order_manager",
        "content_editor",
        "accountant",
        "support",
    }
    assign_role(actor_id=owner_user.public_id, user=staff_user, role_code="administrator")
    assert can(owner_user, "jobs.manage") is True
    assert can(owner_user, "platform.settings.manage") is True
    assert can(staff_user, "audit.read") is True
    assert can(staff_user, "observability.read") is True
    assert can(staff_user, "platform.settings.manage") is False
    assert can(staff_user, "jobs.manage") is False
    assert "jobs.manage" not in user_capabilities(staff_user)
    # Django auth group synced from the role.
    assert staff_user.groups.filter(name="aip_role_administrator").exists()
    audit = AuditEvent.objects.filter(action="identity.role.assigned").order_by("-id").first()
    assert audit is not None
    assert audit.target_public_id == str(staff_user.public_id)
    assert audit.metadata["role_code"] == "administrator"
    with pytest.raises(PermissionDeniedError):
        require_capability(staff_user, "jobs.manage")


@pytest.mark.django_db
def test_non_privileged_roles_have_no_foundation_capabilities(owner_user):
    user = User.objects.create_user(email="support@example.com", password="StrongPass!2026", is_staff=True)
    assign_role(actor_id=owner_user.public_id, user=user, role_code="support")
    # A7 grants the support role only support review and view-only reporting.
    assert user_capabilities(user) == {
        "support.view",
        "support.manage",
        "support.decide",
        "reporting.view",
    }
    assert can(user, "audit.read") is False
    for denied in (
        "accounting.view",
        "accounting.post",
        "private_ledger.access",
        "livestock.view",
        "breeding.view",
        "reporting.export",
        "reporting.manage",
    ):
        assert can(user, denied) is False
    assert user.groups.filter(name="aip_role_support").exists()


@pytest.mark.django_db
def test_role_assignment_requires_capability(owner_user, staff_user):
    assign_role(actor_id=owner_user.public_id, user=staff_user, role_code="support")
    other = User.objects.create_user(email="other@example.com", password="StrongPass!2026")
    with pytest.raises(PermissionDeniedError):
        assign_role(actor_id=staff_user.public_id, user=other, role_code="administrator")
    with pytest.raises(PermissionDeniedError):
        assign_role(actor_id=uuid.uuid4(), user=other, role_code="administrator")
    with pytest.raises(PermissionDeniedError):
        assign_role(actor_id=other.public_id, user=other, role_code="owner")


@pytest.mark.django_db
def test_last_owner_role_cannot_be_removed(owner_user):
    with pytest.raises(ConflictError):
        remove_role(actor_id=owner_user.public_id, user=owner_user, role_code="owner", reason="test")
    assert UserRole.objects.filter(role__code="owner").count() == 1


@pytest.mark.django_db
def test_owner_bootstrap_safeguards(monkeypatch):
    monkeypatch.delenv("AIP_BOOTSTRAP_OWNER_PASSWORD", raising=False)
    with pytest.raises(CommandError):
        call_command("bootstrap_owner", "--email", "owner@example.com", verbosity=0)

    monkeypatch.setenv("AIP_BOOTSTRAP_OWNER_PASSWORD", "short")
    with pytest.raises(CommandError):
        call_command("bootstrap_owner", "--email", "owner@example.com", verbosity=0)
    assert not User.objects.filter(email="owner@example.com").exists()

    password = "OwnerBootstrapStrong!2026"
    monkeypatch.setenv("AIP_BOOTSTRAP_OWNER_PASSWORD", password)
    from io import StringIO

    out = StringIO()
    call_command("bootstrap_owner", "--email", "Owner@Example.com", stdout=out, verbosity=0)
    owner = User.objects.get(email="owner@example.com")
    assert owner.is_superuser is True
    assert owner.is_staff is True
    assert owner.is_active is True
    assert owner.check_password(password) is True
    assert password not in out.getvalue()
    assert UserRole.objects.filter(user=owner, role__code="owner").exists()
    assert AuditEvent.objects.filter(action="identity.owner.bootstrapped").exists()

    # Second bootstrap refuses.
    with pytest.raises(CommandError):
        call_command("bootstrap_owner", "--email", "owner2@example.com", verbosity=0)

    # Existing non-owner email is not promoted silently.
    User.objects.create_user(email="existing@example.com", password="StrongPass!2026")
    owner.delete()
    monkeypatch.setenv("AIP_BOOTSTRAP_OWNER_PASSWORD", password)
    with pytest.raises(CommandError):
        call_command("bootstrap_owner", "--email", "existing@example.com", verbosity=0)


@pytest.mark.django_db
def test_admin_permissions_are_restricted_by_capability(owner_user, staff_user):
    client = Client()
    client.force_login(staff_user)
    response = client.get("/admin/audit/auditevent/")
    assert response.status_code == 403

    assign_role(actor_id=owner_user.public_id, user=staff_user, role_code="administrator")
    response = client.get("/admin/audit/auditevent/")
    assert response.status_code == 200
    # Administrator cannot manage outbox events (owner-only capability).
    response = client.get("/admin/jobs/outboxevent/")
    assert response.status_code == 403

    owner_client = Client()
    owner_client.force_login(owner_user)
    assert owner_client.get("/admin/jobs/outboxevent/").status_code == 200
    assert owner_client.get("/admin/audit/auditevent/").status_code == 200


@pytest.mark.django_db
def test_admin_login_throttle_blocks_after_failures(owner_user):
    client = Client()
    for _ in range(5):
        response = client.post(
            "/admin/login/",
            {"username": "owner@example.com", "password": "wrong-password"},
        )
        assert response.status_code == 200
    blocked = client.post(
        "/admin/login/",
        {"username": "owner@example.com", "password": "OwnerStrongPass!2026"},
    )
    assert blocked.status_code == 429
    assert b"Too many login attempts" in blocked.content


@pytest.mark.django_db
def test_idle_and_absolute_session_timeouts_and_password_change(owner_user):
    client = Client()
    assert client.login(email="owner@example.com", password="OwnerStrongPass!2026") is True
    session = client.session
    session["_aip_last_activity"] = 1
    session.save()
    response = client.get("/fa/")
    assert response.status_code == 302
    assert response["Location"] == "/"

    client2 = Client()
    assert client2.login(email="owner@example.com", password="OwnerStrongPass!2026") is True
    session = client2.session
    session["_aip_session_started"] = 1
    session.save()
    response = client2.get("/fa/")
    assert response.status_code == 302

    client3 = Client()
    assert client3.login(email="owner@example.com", password="OwnerStrongPass!2026") is True
    assert client3.get("/admin/").status_code == 200
    owner_user.set_password("NewOwnerStrongPass!2026")
    owner_user.save()
    response = client3.get("/admin/")
    assert response.status_code == 302
    assert "/admin/login/" in response["Location"]
    assert client3.session.get("_auth_user_id") is None
