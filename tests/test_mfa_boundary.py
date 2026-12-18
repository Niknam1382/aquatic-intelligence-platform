from __future__ import annotations

import pytest
from django.core.checks import run_checks
from django.test import Client, override_settings

from apps.l1.identity.services import require_mfa


@pytest.mark.django_db
def test_unenrolled_owner_has_no_confirmed_mfa(owner_user):
    assert require_mfa(owner_user) is False
    assert owner_user.is_superuser is True


def test_production_system_check_blocks_admin_without_mfa(settings):
    settings.DEBUG = False
    settings.TESTING = False
    settings.AIP_MFA_ENFORCED = False
    messages = run_checks()
    errors = [message for message in messages if message.id == "observability.E003"]
    assert errors, [str(message) for message in messages]
    assert "MFA" in errors[0].msg


def test_production_system_check_has_no_e003_when_mfa_enforced(settings):
    settings.DEBUG = False
    settings.TESTING = False
    settings.AIP_MFA_ENFORCED = True
    messages = run_checks()
    assert not [message for message in messages if message.id == "observability.E003"]


@pytest.mark.django_db
def test_production_blocks_all_admin_routes_while_development_stays_usable(owner_user):
    with override_settings(DEBUG=False, TESTING=False, AIP_MFA_ENFORCED=False):
        client = Client()
        assert client.get("/admin/").status_code == 403
        assert client.get("/admin/login/").status_code == 403
        response = client.post(
            "/admin/login/",
            {"username": "owner@example.com", "password": "OwnerStrongPass!2026"},
        )
        assert response.status_code == 403
        assert b"MFA" in response.content
        assert client.get("/fa/").status_code == 200
    with override_settings(DEBUG=True, TESTING=False, AIP_MFA_ENFORCED=False):
        dev_client = Client()
        assert dev_client.get("/admin/login/").status_code == 200
        response = dev_client.post(
            "/admin/login/",
            {"username": "owner@example.com", "password": "OwnerStrongPass!2026"},
        )
        assert response.status_code == 302
        assert dev_client.get("/admin/").status_code == 200
