"""Worker lifecycle heartbeats. Failures never block Celery startup."""

from __future__ import annotations

import logging

from celery.signals import worker_ready, worker_shutdown

logger = logging.getLogger("aip.worker")


def _record(kind: str, name: str) -> None:
    try:
        from apps.l0.jobs.services import record_heartbeat

        record_heartbeat(kind, name)
    except Exception:
        logger.warning("worker.heartbeat_failed", exc_info=True)


@worker_ready.connect(dispatch_uid="aip_jobs_worker_ready")
def _on_worker_ready(sender: object = None, **kwargs: object) -> None:
    name = getattr(sender, "hostname", None) or "worker"
    _record("worker", str(name))


@worker_shutdown.connect(dispatch_uid="aip_jobs_worker_shutdown")
def _on_worker_shutdown(sender: object = None, **kwargs: object) -> None:
    logger.info("worker.shutdown")


def connect_worker_signals() -> None:
    """Signals are connected at import time by decorators; this is a no-op hook."""
    return None
