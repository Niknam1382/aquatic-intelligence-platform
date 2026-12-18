"""Isolated Celery worker app for real-worker outbox integration tests.

This module registers a test-only event handler in a dedicated namespace
(`test.worker.event`). Production settings never import this module.
"""

from __future__ import annotations

import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.test")

import django

django.setup()

from celery import Celery  # noqa: E402

from apps.l0.core.models import PlatformSetting  # noqa: E402
from apps.l0.jobs.errors import PermanentHandlerError, TransientHandlerError  # noqa: E402
from apps.l0.jobs.models import OutboxEvent  # noqa: E402
from apps.l0.jobs.registry import register_handler  # noqa: E402

HANDLER_NAME = "test.worker.handler"


def worker_test_handler(event: OutboxEvent) -> None:
    payload = event.payload or {}
    if payload.get("permanent_error"):
        raise PermanentHandlerError("permanent test failure for worker integration")
    if payload.get("fail_once") and event.attempts < 2:
        raise TransientHandlerError("retryable test failure before first success")
    blocked_marker = payload.get("blocked_marker")
    if blocked_marker and PlatformSetting.objects.filter(key=str(blocked_marker)).exists():
        raise PermanentHandlerError("blocked until operator removes marker")
    PlatformSetting.objects.get_or_create(
        key=f"test.worker.effect.{event.event_id}",
        defaults={"value": {"event_id": str(event.event_id), "handler": HANDLER_NAME}},
    )


register_handler("test.worker.event", worker_test_handler, name=HANDLER_NAME)

app = Celery("aip_test_worker")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.conf.task_always_eager = False
app.autodiscover_tasks(["apps.l0.jobs"])
