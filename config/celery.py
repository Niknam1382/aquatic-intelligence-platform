"""Celery application for the Aquatic Intelligence Platform."""

from __future__ import annotations

import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")

app = Celery("aquatic_intelligence_platform")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks(
    [
        "apps.l0.jobs",
        "apps.l0.observability",
        "apps.l1.identity",
        "apps.l2.inventory",
        "apps.l2.payments",
        "apps.l3.assistant",
        "apps.l3.seo",
        "apps.l4.accounting",
        "apps.l4.reporting",
    ]
)

# Worker liveness is recorded only after the worker is ready. Failures here
# must never prevent the worker from starting.
from apps.l0.jobs.celery_signals import connect_worker_signals  # noqa: E402

connect_worker_signals()
