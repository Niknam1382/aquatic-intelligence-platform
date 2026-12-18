"""A5 production hardening, observability, Celery policy, and fail-closed config tests."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from django.test import Client, override_settings

from apps.l0.jobs import tasks as job_tasks
from apps.l1.identity.models import User
from apps.l2.catalog import admin as catalog_admin
from apps.l2.inventory import tasks as inventory_tasks
from apps.l2.payments import tasks as payment_tasks

ROOT = Path(__file__).resolve().parent.parent


def _settings_subprocess(settings_module: str, overrides: dict[str, str]) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env.update(
        {
            "DJANGO_SETTINGS_MODULE": settings_module,
            "DJANGO_DEBUG": "false",
            "DJANGO_SECRET_KEY": "x" * 64,
            "DJANGO_ALLOWED_HOSTS": "staging.example.test",
            "DJANGO_CSRF_TRUSTED_ORIGINS": "https://staging.example.test",
            "POSTGRES_PASSWORD": "not-a-real-secret",
            "AIP_MFA_ENCRYPTION_KEY": "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=",
            "PYTHONPATH": str(ROOT),
        }
    )
    env.update(overrides)
    return subprocess.run(
        [sys.executable, "-c", "import django; from django.conf import settings; print(settings.DEBUG)"],
        cwd=ROOT,
        env=env,
        text=True,
        capture_output=True,
        check=False,
        timeout=60,
    )


@pytest.mark.django_db
def test_superuser_without_role_does_not_bypass_admin_capability(owner_user):
    raw_superuser = User.objects.create_superuser(
        email="rawsuper@example.com",
        password="RawSuperStrongPass!2026",
        full_name="Raw Super",
    )
    assert raw_superuser.is_superuser is True
    assert catalog_admin._cap(raw_superuser, "catalog.create") is False
    assert catalog_admin._cap(owner_user, "catalog.create") is True


@pytest.mark.django_db
def test_operations_dashboard_requires_capability_and_is_safe(owner_user, staff_user, customer_user):
    with override_settings(AIP_MFA_ENFORCED=False):
        owner_client = Client()
        owner_client.force_login(owner_user)
        response = owner_client.get("/operations/status/")
        assert response.status_code == 200
        body = response.content.decode()
        assert "payments_unknown_attempts" in body
        assert "outbox_dead_letter" in body
        assert "not-a-real" not in body
        for client_user in (staff_user, customer_user):
            client = Client()
            client.force_login(client_user)
            assert client.get("/operations/status/").status_code == 403
        health = owner_client.get("/readyz")
        assert health.status_code in {200, 503}
        payload = health.json()
        assert "operations" in payload
        assert "payments_unknown_attempts" in payload["operations"]
        assert "outbox_pending" in payload["operations"]
        assert "password" not in health.content.decode().lower()


def test_celery_tasks_have_bounded_timeouts_retries_and_acks_late():
    tasks = [
        job_tasks.process_outbox,
        job_tasks.archive_outbox,
        job_tasks.worker_heartbeat,
        job_tasks.scheduler_heartbeat,
        inventory_tasks.expire_reservations,
        payment_tasks.reconcile_payments,
    ]
    for task in tasks:
        assert task.soft_time_limit is not None and task.soft_time_limit > 0, task.name
        assert task.time_limit is not None and task.time_limit > task.soft_time_limit, task.name
        assert task.max_retries is not None and task.max_retries >= 2, task.name
        assert task.acks_late is True, task.name


def test_production_and_staging_settings_fail_closed():
    good = _settings_subprocess("config.settings.production", {})
    assert good.returncode == 0, good.stderr[-1000:]
    bad_mfa = _settings_subprocess(
        "config.settings.production", {"AIP_MFA_ENCRYPTION_KEY": "not-a-fernet-key"}
    )
    assert bad_mfa.returncode != 0
    debug = _settings_subprocess("config.settings.production", {"DJANGO_DEBUG": "true"})
    assert debug.returncode != 0
    short_secret = _settings_subprocess("config.settings.production", {"DJANGO_SECRET_KEY": "short"})
    assert short_secret.returncode != 0
    wildcard = _settings_subprocess("config.settings.staging", {"DJANGO_ALLOWED_HOSTS": "*"})
    assert wildcard.returncode != 0
    no_origins = _settings_subprocess("config.settings.staging", {"DJANGO_CSRF_TRUSTED_ORIGINS": ""})
    assert no_origins.returncode != 0
    staging_good = _settings_subprocess("config.settings.staging", {})
    assert staging_good.returncode == 0, staging_good.stderr[-1000:]
