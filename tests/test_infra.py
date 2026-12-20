from __future__ import annotations

import json
import logging
import subprocess
import sys
from io import StringIO
from pathlib import Path

import pytest
from django.conf import settings
from django.core.management import call_command
from django.db import connection
from django.test import Client, override_settings
from django.utils import timezone

from apps.l0.jobs.models import WorkerHeartbeat
from apps.l0.jobs.services import record_heartbeat
from apps.l0.observability.logging import CorrelationFilter, JsonFormatter

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.django_db
def test_environment_settings_and_postgresql_version():
    assert settings.DATABASES["default"]["ENGINE"] == "django.db.backends.postgresql"
    assert settings.AUTH_USER_MODEL == "identity.User"
    assert settings.SESSION_ENGINE == "django.contrib.sessions.backends.db"
    assert settings.CACHES["default"]["BACKEND"] == "django.core.cache.backends.redis.RedisCache"
    assert settings.CELERY_BROKER_URL.startswith("redis://")
    assert settings.DEBUG is False
    with connection.cursor() as cursor:
        cursor.execute("SHOW server_version")
        version = cursor.fetchone()[0]
    assert version.startswith("18.7"), version


def test_redis_is_not_redis_manager_permission_store():
    # Permissions and sessions are resolved from PostgreSQL models, not Redis.
    from apps.l1.identity.models import UserRole

    assert UserRole.objects.model._meta.db_table == "identity_user_role"
    redis_lock_packages = ("redis_lock", "redlock", "pottery")
    installed = {}
    for name in redis_lock_packages:
        try:
            __import__(name)
            installed[name] = True
        except ImportError:
            installed[name] = False
    assert not any(installed.values())


@pytest.mark.django_db
def test_custom_user_is_in_first_identity_migration_and_migrations_have_no_drift():
    from django.db.migrations.loader import MigrationLoader

    loader = MigrationLoader(connection, ignore_no_migrations=True)
    identity_migrations = sorted(key for key in loader.disk_migrations if key[0] == "identity")
    assert identity_migrations[0][1] == "0001_initial"
    first = loader.disk_migrations[identity_migrations[0]]
    created_models = [
        operation.name
        for operation in first.operations
        if operation.__class__.__name__ == "CreateModel"
    ]
    assert "User" in created_models
    assert "user" in str(created_models).lower() or "User" in created_models
    call_command("makemigrations", "--check", "--dry-run", verbosity=0)


@pytest.mark.django_db
def test_worker_heartbeat_table_ownership_is_jobs_not_observability():
    tables = set(connection.introspection.table_names())
    assert "jobs_worker_heartbeat" in tables
    assert "observability_worker_heartbeat" not in tables
    assert WorkerHeartbeat._meta.app_label == "jobs"
    assert WorkerHeartbeat._meta.db_table == "jobs_worker_heartbeat"


@pytest.mark.django_db
def test_healthz_is_liveness_only_and_readyz_reports_dependencies():
    client = Client()
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response["Cache-Control"] == "no-store"
    assert "X-Request-ID" in response

    record_heartbeat(WorkerHeartbeat.KIND_WORKER, "test-worker")
    record_heartbeat(WorkerHeartbeat.KIND_SCHEDULER, "scheduler")
    response = client.get("/readyz")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["checks"] == {
        "database": "ok",
        "cache": "ok",
        "worker": "ok",
        "scheduler": "ok",
    }
    assert payload["capabilities"] == {"web": "ok", "asynchronous": "ok"}


@pytest.mark.django_db
def test_readyz_reports_stale_worker_as_degraded_not_database_failure():
    WorkerHeartbeat.objects.all().delete()
    client = Client()
    response = client.get("/readyz")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "degraded"
    assert payload["checks"]["database"] == "ok"
    assert payload["checks"]["worker"] == "unknown"
    assert payload["checks"]["scheduler"] == "unknown"
    assert payload["capabilities"]["web"] == "ok"
    assert payload["capabilities"]["asynchronous"] == "degraded"

    WorkerHeartbeat.objects.create(
        kind="worker",
        name="old-worker",
        last_seen_at=timezone.now() - timezone.timedelta(hours=1),
    )
    payload = client.get("/readyz").json()
    assert payload["checks"]["worker"] == "stale"


@pytest.mark.django_db
def test_readyz_redis_failure_is_degraded_and_database_stays_ok():
    record_heartbeat(WorkerHeartbeat.KIND_WORKER, "test-worker")
    record_heartbeat(WorkerHeartbeat.KIND_SCHEDULER, "scheduler")
    bad_cache = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": "redis://:wrong@127.0.0.1:56379/15",
            "OPTIONS": {"socket_connect_timeout": 0.5, "socket_timeout": 0.5},
        }
    }
    with override_settings(CACHES=bad_cache):
        response = Client().get("/readyz")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "degraded"
    assert payload["checks"]["database"] == "ok"
    assert payload["checks"]["cache"] == "unavailable"
    assert payload["capabilities"]["web"] == "ok"
    assert payload["capabilities"]["asynchronous"] == "degraded"
    body = response.content.decode()
    for forbidden in ("password", "SECRET", "Traceback", "wrong"):
        assert forbidden.lower() not in body.lower()


@pytest.mark.django_db
def test_readyz_database_failure_returns_503_unavailable(monkeypatch):
    from apps.l0.observability import services

    monkeypatch.setattr(services, "check_database", lambda: False)
    response = Client().get("/readyz")
    assert response.status_code == 503
    payload = response.json()
    assert payload["status"] == "unavailable"
    assert payload["checks"]["database"] == "error"
    assert payload["capabilities"]["web"] == "unavailable"
    assert "Traceback" not in response.content.decode()


def test_correlation_id_echo_and_generation():
    client = Client()
    response = client.get("/healthz", HTTP_X_REQUEST_ID="client-req-123")
    assert response["X-Request-ID"] == "client-req-123"
    response = client.get("/healthz", HTTP_X_REQUEST_ID="bad id with spaces!")
    assert response["X-Request-ID"] != "bad id with spaces!"
    assert len(response["X-Request-ID"]) == 36


def test_structured_log_formatter_redacts_secrets():
    formatter = JsonFormatter()
    record = logging.LogRecord(
        name="aip.test",
        level=logging.ERROR,
        pathname=__file__,
        lineno=1,
        msg="login failed password=supersecret token=abc123",
        args=(),
        exc_info=None,
    )
    record.correlation_id = "corr-log-1"
    record.method = "POST"
    record.path = "/admin/login/"
    record.status = 200
    record.duration_ms = 12.5
    output = formatter.format(record)
    payload = json.loads(output)
    assert payload["correlation_id"] == "corr-log-1"
    assert payload["method"] == "POST"
    assert payload["status"] == 200
    assert "supersecret" not in output
    assert "abc123" not in output
    assert "[REDACTED]" in output
    record_with_filter = logging.LogRecord("aip.test", logging.INFO, __file__, 1, "ok", (), None)
    assert CorrelationFilter().filter(record_with_filter) is True
    assert hasattr(record_with_filter, "correlation_id")


@pytest.mark.django_db
def test_celery_tasks_registered_and_heartbeat_tasks_write_rows():
    import apps.l0.jobs.tasks  # noqa: F401
    from config.celery import app

    names = set(app.tasks.keys())
    assert "jobs.tasks.process_outbox" in names
    assert "jobs.tasks.worker_heartbeat" in names
    assert "jobs.tasks.scheduler_heartbeat" in names
    assert "drain-outbox" in app.conf.beat_schedule
    assert app.conf.beat_schedule["drain-outbox"]["task"] == "jobs.tasks.process_outbox"
    assert app.conf.beat_schedule["worker-heartbeat"]["task"] == "jobs.tasks.worker_heartbeat"
    assert app.conf.beat_schedule["scheduler-heartbeat"]["task"] == "jobs.tasks.scheduler_heartbeat"
    assert app.conf.task_routes["jobs.tasks.process_outbox"]["queue"] == "outbox"

    from apps.l0.jobs.tasks import process_outbox, scheduler_heartbeat, worker_heartbeat

    worker_heartbeat.apply(kwargs={"name": "pytest-worker"})
    scheduler_heartbeat.apply()
    assert WorkerHeartbeat.objects.filter(kind="worker", name="pytest-worker").exists()
    assert WorkerHeartbeat.objects.filter(kind="scheduler", name="scheduler").exists()
    result = process_outbox.apply(kwargs={"batch_size": 1}).result
    assert result["claimed"] == 0


def test_celery_broker_connectivity():
    from config.celery import app

    connection_obj = app.connection_for_write()
    connection_obj.ensure_connection(max_retries=1, timeout=3)
    try:
        assert connection_obj.connected
    finally:
        connection_obj.release()


@pytest.mark.django_db
def test_static_assets_exist_and_are_referenced():
    from django.contrib.staticfiles import finders

    css = finders.find("dist/app.css")
    js = finders.find("dist/app.js")
    assert css and Path(css).stat().st_size > 1000
    assert js and Path(js).stat().st_size > 1000
    response = Client().get("/fa/")
    body = response.content.decode()
    assert "/static/dist/app.css" in body
    assert "/static/dist/app.js" in body
    css_text = Path(css).read_text(encoding="utf-8")
    assert "--primary" in css_text
    assert "prefers-reduced-motion" in css_text


@pytest.mark.django_db
def test_favicon_static_asset_is_referenced_and_served():
    from django.contrib.staticfiles import finders
    from django.contrib.staticfiles.views import serve
    from django.test import RequestFactory

    favicon = finders.find("favicon.svg")
    assert favicon
    favicon_text = Path(favicon).read_text(encoding="utf-8")
    assert favicon_text.lstrip().startswith("<svg")
    assert 'viewBox="0 0 64 64"' in favicon_text
    body = Client().get("/fa/").content.decode()
    assert '<link rel="icon" type="image/svg+xml" href="/static/favicon.svg">' in body
    response = serve(RequestFactory().get("/static/favicon.svg"), "favicon.svg", insecure=True)
    assert response.status_code == 200
    assert response["Content-Type"].startswith("image/svg+xml")
    content = b"".join(response.streaming_content)
    response.close()
    assert content.decode("utf-8") == favicon_text


def test_production_settings_fail_closed_without_secret():
    env = {"PATH": "", "SYSTEMROOT": r"C:\Windows", "PYTHONPATH": str(ROOT)}
    process = subprocess.run(
        [sys.executable, "-c", "import config.settings.production"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert process.returncode != 0
    assert "DJANGO_SECRET_KEY" in process.stderr


def test_secret_scan_finds_no_secrets():
    scanner = ROOT / "tools" / "scan_secrets.py"
    if not scanner.exists():
        pytest.skip("secret scanner not added yet")
    process = subprocess.run(
        [sys.executable, str(scanner)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert process.returncode == 0, process.stdout + process.stderr


def test_django_system_checks_pass_without_errors():
    out = StringIO()
    call_command("check", stdout=out, stderr=out, verbosity=0)
    assert "System check identified no issues" in out.getvalue()
