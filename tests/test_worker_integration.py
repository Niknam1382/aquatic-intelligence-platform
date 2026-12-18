"""Real Celery worker process integration for the transactional outbox.

The test starts an actual Celery worker subprocess against the real test
PostgreSQL database and Redis broker. The test-only handler is registered in
an isolated test worker app (`tests.support.outbox_worker_app`) and never in
normal production runtime.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from celery import Celery
from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone

from apps.l0.audit.models import AuditEvent
from apps.l0.core.models import PlatformSetting
from apps.l0.jobs import outbox
from apps.l0.jobs.models import OutboxEvent, ProcessedEvent
from apps.l0.jobs.registry import handlers_for

ROOT = Path(__file__).resolve().parent.parent


def _wait_for(predicate, *, timeout: float = 45.0, interval: float = 0.12):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        last = predicate()
        if last:
            return last
        time.sleep(interval)
    raise AssertionError(f"Condition not met in {timeout}s; last={last!r}")


def _publish(event_type: str, payload: dict, event_id: uuid.UUID | None = None) -> OutboxEvent:
    with transaction.atomic():
        return outbox.publish(
            event_type,
            aggregate_type="WorkerIntegrationTest",
            aggregate_id=uuid.uuid4(),
            payload=payload,
            event_id=event_id,
        )


def _send_process_task() -> None:
    producer = Celery("aip_test_producer", broker=settings.CELERY_BROKER_URL)
    producer.send_task("jobs.tasks.process_outbox", kwargs={"batch_size": 50}, queue="outbox")
    producer.close()


@pytest.fixture
def worker_process():
    log_dir = tempfile.mkdtemp(prefix="aip-worker-test-")
    log_path = Path(log_dir) / "worker.log"
    env = os.environ.copy()
    env.update(
        {
            "DJANGO_SETTINGS_MODULE": "config.settings.test",
            "PYTHONPATH": str(ROOT) + os.pathsep + env.get("PYTHONPATH", ""),
            "DJANGO_JSON_LOGS": "false",
            "DJANGO_LOG_LEVEL": "INFO",
            "POSTGRES_DB": str(connection.settings_dict["NAME"]),
            "POSTGRES_HOST": str(connection.settings_dict["HOST"]),
            "POSTGRES_PORT": str(connection.settings_dict["PORT"]),
            "POSTGRES_USER": str(connection.settings_dict["USER"]),
            "POSTGRES_PASSWORD": str(connection.settings_dict["PASSWORD"]),
            "REDIS_URL": settings.REDIS_URL,
            "CELERY_BROKER_URL": settings.CELERY_BROKER_URL,
            "CACHE_KEY_PREFIX": settings.CACHE_KEY_PREFIX,
        }
    )
    command = [
        sys.executable,
        "-m",
        "celery",
        "-A",
        "tests.support.outbox_worker_app",
        "worker",
        "--loglevel=INFO",
        "--queues=outbox",
        "--concurrency=1",
        "--hostname=worker-test@%h",
        "--without-gossip",
        "--without-mingle",
        "--without-heartbeat",
    ]
    if sys.platform == "win32":
        # Billiard's spawn pool hits Windows semaphore permission errors in
        # some shells; the solo pool still runs a real Celery worker process.
        command.append("--pool=solo")
    with open(log_path, "w", encoding="utf-8") as log_handle:
        process = subprocess.Popen(
            command,
            cwd=ROOT,
            env=env,
            stdout=log_handle,
            stderr=subprocess.STDOUT,
        )
        try:
            def ready() -> bool:
                if process.poll() is not None:
                    raise AssertionError(log_path.read_text(encoding="utf-8", errors="replace"))
                return "ready." in log_path.read_text(encoding="utf-8", errors="replace")

            _wait_for(ready, timeout=60.0)
            yield log_path
        finally:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


@pytest.mark.django_db(transaction=True)
def test_real_celery_worker_processes_outbox_end_to_end(worker_process):
    # The test-only handler is not registered in the normal application process.
    assert handlers_for("test.worker.event") == []

    evidence: dict[str, object] = {}

    # 1. Successful real worker processing inside a committed transaction.
    event_ok = _publish("test.worker.event", {"case": "success"})
    assert OutboxEvent.objects.filter(pk=event_ok.pk, status="pending").exists()
    _send_process_task()
    _wait_for(
        lambda: OutboxEvent.objects.get(pk=event_ok.pk).status == "processed"
    )
    saved = OutboxEvent.objects.get(pk=event_ok.pk)
    assert saved.attempts == 1
    assert saved.processed_at is not None
    assert ProcessedEvent.objects.filter(
        event_id=event_ok.event_id, handler_name="test.worker.handler"
    ).count() == 1
    effect_key = f"test.worker.effect.{event_ok.event_id}"
    assert PlatformSetting.objects.filter(key=effect_key).count() == 1

    # 2. Duplicate delivery of the same logical event: side effect stays once.
    OutboxEvent.objects.filter(pk=event_ok.pk).update(
        status="pending",
        attempts=0,
        processed_at=None,
        next_attempt_at=timezone.now(),
        locked_until=None,
        lock_owner="",
    )
    _send_process_task()
    _wait_for(lambda: OutboxEvent.objects.get(pk=event_ok.pk).status == "processed")
    assert PlatformSetting.objects.filter(key=effect_key).count() == 1
    assert ProcessedEvent.objects.filter(
        event_id=event_ok.event_id, handler_name="test.worker.handler"
    ).count() == 1

    # 3. Retryable failure followed by success.
    event_retry = _publish("test.worker.event", {"case": "retry", "fail_once": True})
    # Worker backoff in test settings is 10-50ms; send wake-up tasks until retry succeeds.
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        _send_process_task()
        time.sleep(0.1)
        saved_retry = OutboxEvent.objects.get(pk=event_retry.pk)
        if saved_retry.status == "processed":
            break
    saved_retry = OutboxEvent.objects.get(pk=event_retry.pk)
    assert saved_retry.status == "processed"
    assert saved_retry.attempts == 2
    assert ProcessedEvent.objects.filter(
        event_id=event_retry.event_id, handler_name="test.worker.handler"
    ).count() == 1
    assert PlatformSetting.objects.filter(key=f"test.worker.effect.{event_retry.event_id}").count() == 1

    # 4. Permanent failure moves the event to dead-letter.
    event_dead = _publish("test.worker.event", {"case": "permanent", "permanent_error": True})
    _send_process_task()
    _wait_for(lambda: OutboxEvent.objects.get(pk=event_dead.pk).status == "dead_letter")
    saved_dead = OutboxEvent.objects.get(pk=event_dead.pk)
    assert saved_dead.error_classification == "permanent"
    assert saved_dead.attempts == 1
    assert "PermanentHandlerError" in saved_dead.last_error
    assert not ProcessedEvent.objects.filter(event_id=event_dead.event_id).exists()
    assert not PlatformSetting.objects.filter(key=f"test.worker.effect.{event_dead.event_id}").exists()

    # 5. Replay of dead-letter after the underlying issue is fixed.
    PlatformSetting.objects.create(key="test.worker.block", value={"blocked": True})
    event_replay = _publish(
        "test.worker.event", {"case": "replay", "blocked_marker": "test.worker.block"}
    )
    _send_process_task()
    _wait_for(lambda: OutboxEvent.objects.get(pk=event_replay.pk).status == "dead_letter")
    PlatformSetting.objects.filter(key="test.worker.block").delete()
    actor = uuid.uuid4()
    replayed = outbox.replay_dead_letter(
        event_replay.event_id, actor_id=actor, reason="worker integration replay test"
    )
    assert replayed.status == "pending"
    assert AuditEvent.objects.filter(action="jobs.outbox.replayed").exists()
    _send_process_task()
    _wait_for(lambda: OutboxEvent.objects.get(pk=event_replay.pk).status == "processed")
    assert PlatformSetting.objects.filter(key=f"test.worker.effect.{event_replay.event_id}").count() == 1
    assert ProcessedEvent.objects.filter(
        event_id=event_replay.event_id, handler_name="test.worker.handler"
    ).count() == 1

    # 6. Expired lease recovery by the real worker process.
    event_lease = _publish("test.worker.event", {"case": "lease"})
    OutboxEvent.objects.filter(pk=event_lease.pk).update(
        status="processing",
        attempts=1,
        lock_owner="crashed-worker",
        locked_until=timezone.now() - timedelta(seconds=5),
    )
    _send_process_task()
    _wait_for(lambda: OutboxEvent.objects.get(pk=event_lease.pk).status == "processed")
    saved_lease = OutboxEvent.objects.get(pk=event_lease.pk)
    assert saved_lease.attempts == 2
    assert PlatformSetting.objects.filter(key=f"test.worker.effect.{event_lease.event_id}").count() == 1

    # Exact side-effect count across all events (permanent failure produced none).
    effects = PlatformSetting.objects.filter(key__startswith="test.worker.effect.").count()
    assert effects == 4
    logs = worker_process.read_text(encoding="utf-8", errors="replace")
    assert "ready." in logs
    assert "jobs.tasks.process_outbox" in logs
    assert "succeeded" in logs
    assert "'retried': 1" in logs
    assert "'dead_lettered': 1" in logs

    evidence = {
        "worker_events": {
            "success": {
                "event_id": str(event_ok.event_id),
                "status": OutboxEvent.objects.get(pk=event_ok.pk).status,
                "attempts": OutboxEvent.objects.get(pk=event_ok.pk).attempts,
            },
            "retry_then_success": {
                "event_id": str(event_retry.event_id),
                "status": OutboxEvent.objects.get(pk=event_retry.pk).status,
                "attempts": OutboxEvent.objects.get(pk=event_retry.pk).attempts,
            },
            "dead_letter": {
                "event_id": str(event_dead.event_id),
                "status": OutboxEvent.objects.get(pk=event_dead.pk).status,
                "attempts": OutboxEvent.objects.get(pk=event_dead.pk).attempts,
                "last_error": OutboxEvent.objects.get(pk=event_dead.pk).last_error,
            },
            "replay": {
                "event_id": str(event_replay.event_id),
                "status": OutboxEvent.objects.get(pk=event_replay.pk).status,
                "attempts": OutboxEvent.objects.get(pk=event_replay.pk).attempts,
            },
            "lease_recovery": {
                "event_id": str(event_lease.event_id),
                "status": OutboxEvent.objects.get(pk=event_lease.pk).status,
                "attempts": OutboxEvent.objects.get(pk=event_lease.pk).attempts,
            },
        },
        "handler_name": "test.worker.handler",
        "side_effect_success_rows": effects,
        "processed_markers": ProcessedEvent.objects.filter(handler_name="test.worker.handler").count(),
        "worker_process": "celery worker subprocess (tests.support.outbox_worker_app)",
        "worker_task_succeeded_log_lines": [
            line for line in logs.splitlines() if "jobs.tasks.process_outbox" in line and "succeeded" in line
        ][:8],
    }
    print("WORKER_EVIDENCE " + json.dumps(evidence, ensure_ascii=False))
