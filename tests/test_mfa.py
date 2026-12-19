"""A5 MFA enrollment, verification, recovery, throttling, and admin-gate tests."""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.test import Client, override_settings
from django.utils import timezone

from apps.l1.identity import mfa
from apps.l1.identity.models import MFADevice, RecoveryCode
from apps.l1.identity.services import require_mfa

pytestmark = pytest.mark.django_db


def _enroll(user):
    _device, secret = mfa.start_enrollment(user)
    step = mfa._current_step()
    _device, codes = mfa.confirm_enrollment(user, mfa.totp_code(secret, step))
    return secret, codes


def test_totp_secret_is_encrypted_at_rest_and_redacted(owner_user):
    secret, codes = _enroll(owner_user)
    device = MFADevice.objects.get(user=owner_user)
    assert device.secret_encrypted != secret
    assert secret not in device.secret_encrypted
    assert mfa._decrypt_secret(device.secret_encrypted) == secret
    assert require_mfa(owner_user) is True
    assert all(not RecoveryCode.objects.filter(user=owner_user, code_hash=code).exists() for code in codes)
    assert len(codes) == mfa.RECOVERY_CODE_COUNT
    assert secret not in str(device)


def test_totp_correct_incorrect_expired_and_replayed(owner_user):
    secret, _codes = _enroll(owner_user)
    now = timezone.now()
    step = mfa._current_step(now)
    assert mfa.verify_totp(owner_user, "000000", now=now) is False
    old = timezone.now() - timedelta(seconds=120)
    assert mfa.verify_totp(owner_user, mfa.totp_code(secret, mfa._current_step(old)), now=now) is False
    valid = mfa.totp_code(secret, step + 1)
    later = now + timedelta(seconds=30)
    assert mfa.verify_totp(owner_user, valid, now=later) is True
    assert mfa.verify_totp(owner_user, valid, now=later) is False


def test_recovery_code_single_use_and_regeneration(owner_user):
    _secret, codes = _enroll(owner_user)
    assert mfa.verify_recovery_code(owner_user, codes[0]) is True
    assert mfa.verify_recovery_code(owner_user, codes[0]) is False
    new_codes = mfa.regenerate_recovery_codes(owner_user)
    assert mfa.verify_recovery_code(owner_user, codes[1]) is False
    assert mfa.verify_recovery_code(owner_user, new_codes[0]) is True


def test_mfa_verification_rate_limit(owner_user):
    _enroll(owner_user)
    for _ in range(5):
        assert mfa.verify_totp(owner_user, "000000") is False
    with pytest.raises(Exception) as exc:
        mfa.verify_totp(owner_user, "000000")
    assert "Too many" in str(exc.value)


def test_admin_route_requires_server_side_mfa_and_forged_values_fail(owner_user):
    _secret, codes = _enroll(owner_user)
    client = Client()
    assert client.login(email="owner@example.com", password="OwnerStrongPass!2026") is True
    with override_settings(AIP_MFA_ENFORCED=True, DEBUG=False, TESTING=False):
        response = client.get("/admin/")
        assert response.status_code == 302
        assert "/account/mfa/verify/" in response["Location"]
        forged = client.get("/admin/?is_mfa_verified=1", HTTP_X_MFA_VERIFIED="true")
        assert forged.status_code == 302
        bad = client.post(
            "/fa/account/mfa/verify/",
            {"method": "totp", "code": "000000", "next": "/admin/"},
        )
        assert bad.status_code == 400
        good = client.post(
            "/fa/account/mfa/verify/",
            {"method": "recovery", "code": codes[0], "next": "/admin/"},
        )
        assert good.status_code == 302 and good["Location"] == "/admin/"
        assert client.get("/admin/").status_code == 200
        client.logout()
        assert client.login(email="owner@example.com", password="OwnerStrongPass!2026") is True
        assert client.get("/admin/").status_code == 302
        # Direct admin model URLs are also gated.
        assert client.get("/admin/identity/user/").status_code == 302


def test_enrollment_view_and_session_persistence(owner_user):
    client = Client()
    client.force_login(owner_user)
    with override_settings(AIP_MFA_ENFORCED=True, DEBUG=False, TESTING=False):
        response = client.get("/fa/account/mfa/setup/")
        assert response.status_code == 200
        device = MFADevice.objects.get(user=owner_user)
        secret = mfa._decrypt_secret(device.secret_encrypted)
        assert secret.encode() in response.content
        assert device.secret_encrypted.encode() not in response.content
        code = mfa.totp_code(secret, mfa._current_step())
        confirmed = client.post(
            "/fa/account/mfa/setup/", {"code": code, "next": "/admin/"}
        )
        assert confirmed.status_code == 200
        assert b"Recovery codes" in confirmed.content
        assert client.get("/admin/").status_code == 200
        assert client.post("/fa/account/logout/").status_code == 302
        assert client.get("/admin/").status_code == 302


def test_non_staff_customer_cannot_enroll_or_verify_mfa(customer_user):
    client = Client()
    client.force_login(customer_user)
    with override_settings(AIP_MFA_ENFORCED=True, DEBUG=False, TESTING=False):
        assert client.get("/fa/account/mfa/setup/").status_code == 403
        assert client.get("/fa/account/mfa/verify/").status_code == 403
        assert client.get("/fa/").status_code == 200


def test_staff_without_mfa_is_redirected_to_setup(staff_user):
    client = Client()
    client.force_login(staff_user)
    with override_settings(AIP_MFA_ENFORCED=True, DEBUG=False, TESTING=False):
        response = client.get("/admin/")
        assert response.status_code == 302
        assert "/account/mfa/setup/" in response["Location"]
        # A6 staff management pages are protected by the same server-side MFA gate.
        for path in ("/fa/manage/species/", "/fa/manage/ai/", "/fa/growth/", "/en/growth/"):
            gated = client.get(path)
            assert gated.status_code == 302, path
            assert "/account/mfa/setup/" in gated["Location"], path


def test_production_like_development_flag_false_does_not_block_customer_routes(customer_user):
    client = Client()
    client.force_login(customer_user)
    with override_settings(AIP_MFA_ENFORCED=True, DEBUG=False, TESTING=False):
        assert client.get("/fa/").status_code == 200
