from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from django.db import transaction
from django.utils import timezone

from apps.l0.core.models import PlatformSetting
from apps.l0.jobs import outbox
from apps.l0.jobs.models import OutboxArchive, OutboxEvent, ProcessedEvent
from apps.l0.jobs.registry import clear_handlers, register_handler
from apps.l1.identity import throttle
from apps.l1.identity.models import LoginAttempt
from apps.l1.identity.tasks import cleanup_login_attempts


@pytest.fixture(autouse=True)
def _restore_handlers():
    clear_handlers()
    yield
    clear_handlers()
    from apps.l2.catalog import handlers as catalog_handlers

    catalog_handlers.register()


def _attempt(now, *, age_hours: int, window_minutes_ago: int, blocked_minutes: int | None):
    row = LoginAttempt.objects.create(
        scope="account",
        key_hash=uuid.uuid4().hex + uuid.uuid4().hex,
        failure_count=5,
        window_started_at=now - timedelta(minutes=window_minutes_ago),
        blocked_until=(
            now + timedelta(minutes=blocked_minutes) if blocked_minutes is not None else None
        ),
        updated_at=now - timedelta(hours=age_hours),
    )
    LoginAttempt.objects.filter(pk=row.pk).update(updated_at=now - timedelta(hours=age_hours))
    return row


def _outbox_event(
    now,
    *,
    event_type: str = "test.retention.event",
    status: str = OutboxEvent.STATUS_PROCESSED,
    processed_at=None,
    payload: dict | None = None,
    event_id: uuid.UUID | None = None,
) -> OutboxEvent:
    return OutboxEvent.objects.create(
        event_id=event_id or uuid.uuid4(),
        event_type=event_type,
        aggregate_type="RetentionAggregate",
        aggregate_id=uuid.uuid4(),
        payload=payload if payload is not None else {"marker": "keep-in-archive"},
        occurred_at=now - timedelta(days=40),
        status=status,
        attempts=1,
        next_attempt_at=now,
        processed_at=processed_at,
        correlation_id="corr-retention-1",
    )


@pytest.mark.django_db
def test_scheduled_login_attempt_cleanup_is_bounded_and_protects_active_windows():
    now = timezone.now()
    old_a = _attempt(now, age_hours=30, window_minutes_ago=120, blocked_minutes=None)
    old_b = _attempt(now, age_hours=29, window_minutes_ago=120, blocked_minutes=None)
    old_c = _attempt(now, age_hours=28, window_minutes_ago=120, blocked_minutes=None)
    # Active window: recent update and lockout must survive.
    active_recent = _attempt(now, age_hours=1, window_minutes_ago=5, blocked_minutes=10)
    # Even with an old update timestamp, an open window or lockout is protected.
    active_old_updated_locked = _attempt(now, age_hours=48, window_minutes_ago=5, blocked_minutes=10)
    active_old_updated_window = _attempt(now, age_hours=48, window_minutes_ago=5, blocked_minutes=None)
    # A row newer than the 24h retention cutoff is not expired even if its window is closed.
    recent_closed = _attempt(now, age_hours=2, window_minutes_ago=20, blocked_minutes=None)

    result = cleanup_login_attempts.apply(kwargs={"batch_size": 2}).result
    assert result == {"deleted": 2}
    remaining = set(LoginAttempt.objects.values_list("pk", flat=True))
    assert old_a.pk not in remaining and old_b.pk not in remaining
    assert {
        old_c.pk,
        active_recent.pk,
        active_old_updated_locked.pk,
        active_old_updated_window.pk,
        recent_closed.pk,
    } <= remaining
    assert LoginAttempt.objects.count() == 5

    # Next scheduled run handles the remaining expired row without touching active rows.
    second = cleanup_login_attempts.apply(kwargs={"batch_size": 100}).result
    assert second == {"deleted": 1}
    remaining = set(LoginAttempt.objects.values_list("pk", flat=True))
    assert old_c.pk not in remaining
    assert {
        active_recent.pk,
        active_old_updated_locked.pk,
        active_old_updated_window.pk,
        recent_closed.pk,
    } <= remaining
    # Direct cleanup with a dangerously short retention still protects open windows
    # and lockouts; only the closed, recent row becomes eligible.
    assert throttle.cleanup_expired_failures(retention_seconds=0, batch_size=100) == 1
    assert not LoginAttempt.objects.filter(pk=recent_closed.pk).exists()
    assert LoginAttempt.objects.filter(pk=active_old_updated_window.pk).exists()
    assert LoginAttempt.objects.filter(pk=active_old_updated_locked.pk).exists()


@pytest.mark.django_db
def test_outbox_archive_retention_boundaries_keep_pending_dead_letter_and_dedup():
    now = timezone.now()
    cutoff = now - timedelta(days=30)
    old_ids = []
    old_events = [
        _outbox_event(
            now,
            event_type="test.retention.money",
            processed_at=now - timedelta(days=32),
            payload={"amount_rial": 10000, "event": "old-1"},
        ),
        _outbox_event(
            now,
            event_type="test.retention.other",
            processed_at=now - timedelta(days=31),
            payload={"event": "old-2"},
        ),
        _outbox_event(
            now,
            event_type="test.retention.other",
            processed_at=now - timedelta(days=30, seconds=1),
            payload={"event": "old-3"},
        ),
    ]
    old_ids = [event.event_id for event in old_events]
    exact_boundary = _outbox_event(now, processed_at=cutoff)
    recent = _outbox_event(now, processed_at=now - timedelta(days=29, hours=23))
    pending_old = _outbox_event(
        now, status=OutboxEvent.STATUS_PENDING, processed_at=None
    )
    processing_old = _outbox_event(
        now, status=OutboxEvent.STATUS_PROCESSING, processed_at=None
    )
    dead_old = _outbox_event(
        now, status=OutboxEvent.STATUS_DEAD_LETTER, processed_at=None
    )
    # Deduplication markers, including financial handler markers, have older timestamps.
    financial_marker = ProcessedEvent.objects.create(
        event_id=old_events[0].event_id,
        handler_name="test.retention.money.handler",
        event_type="test.retention.money",
    )
    ProcessedEvent.objects.filter(pk=financial_marker.pk).update(
        processed_at=now - timedelta(days=45)
    )
    other_marker = ProcessedEvent.objects.create(
        event_id=old_events[1].event_id,
        handler_name="test.retention.other.handler",
        event_type="test.retention.other",
    )
    ProcessedEvent.objects.filter(pk=other_marker.pk).update(
        processed_at=now - timedelta(days=45)
    )
    markers_before = ProcessedEvent.objects.count()

    first = outbox.archive_processed_events(now=now, retention_days=30, limit=2)
    assert first["archived"] == 2 and first["deleted"] == 2
    assert first["cutoff"] == cutoff.isoformat()
    # Oldest processed rows were archived; the third old row waits for the next bounded run.
    archived_ids = set(OutboxArchive.objects.values_list("event_id", flat=True))
    assert archived_ids == set(old_ids[:2])
    assert OutboxEvent.objects.filter(event_id__in=old_ids[:2]).count() == 0
    assert OutboxEvent.objects.filter(event_id=old_ids[2]).exists()

    archived_money = OutboxArchive.objects.get(event_id=old_ids[0])
    assert archived_money.event_type == "test.retention.money"
    assert archived_money.aggregate_type == "RetentionAggregate"
    assert archived_money.payload == {"amount_rial": 10000, "event": "old-1"}
    assert archived_money.occurred_at is not None
    assert archived_money.processed_at is not None
    assert archived_money.correlation_id == "corr-retention-1"
    assert archived_money.archived_at is not None
    assert len(archived_ids) == 2

    second = outbox.archive_processed_events(now=now, retention_days=30, limit=10)
    assert second["archived"] == 1 and second["deleted"] == 1
    assert OutboxArchive.objects.filter(event_id=old_ids[2]).exists()
    for kept in (exact_boundary, recent, pending_old, processing_old, dead_old):
        assert OutboxEvent.objects.filter(pk=kept.pk).exists()
    assert ProcessedEvent.objects.count() == markers_before
    assert ProcessedEvent.objects.filter(pk=financial_marker.pk).exists()
    assert ProcessedEvent.objects.filter(pk=other_marker.pk).exists()
    # No row is ever archived twice or removed from the archive.
    third = outbox.archive_processed_events(now=now, retention_days=30, limit=10)
    assert third["archived"] == 0 and third["deleted"] == 0
    assert OutboxArchive.objects.count() == 3


@pytest.mark.django_db(transaction=True)
def test_financial_idempotency_survives_retention_archive_and_duplicate_delivery():
    now = timezone.now()
    calls: list[str] = []

    def financial_handler(event: OutboxEvent) -> None:
        calls.append(str(event.event_id))
        PlatformSetting.objects.create(
            key=f"effect.{event.event_id}", value={"amount_rial": event.payload["amount_rial"]}
        )

    register_handler(
        "test.retention.money",
        financial_handler,
        name="test.retention.money.handler",
        financial=True,
    )
    with transaction.atomic():
        event = outbox.publish(
            "test.retention.money",
            aggregate_type="Journal",
            aggregate_id=uuid.uuid4(),
            payload={"amount_rial": 25000},
        )
    result = outbox.process_outbox()
    assert result.processed == 1
    assert calls == [str(event.event_id)]
    assert PlatformSetting.objects.filter(key=f"effect.{event.event_id}").count() == 1
    assert ProcessedEvent.objects.filter(
        event_id=event.event_id, handler_name="test.retention.money.handler"
    ).exists()

    # Age only the processed timestamp so retention applies.
    OutboxEvent.objects.filter(pk=event.pk).update(processed_at=now - timedelta(days=31))
    archive_result = outbox.archive_processed_events(now=now, retention_days=30, limit=10)
    assert archive_result["archived"] == 1 and archive_result["deleted"] == 1
    assert not OutboxEvent.objects.filter(event_id=event.event_id).exists()
    archived = OutboxArchive.objects.get(event_id=event.event_id)
    assert archived.payload == {"amount_rial": 25000}
    # The financial deduplication marker survives the retention task.
    assert ProcessedEvent.objects.filter(
        event_id=event.event_id, handler_name="test.retention.money.handler"
    ).exists()

    # Duplicate delivery after archive/replay is still a no-op for side effects.
    with transaction.atomic():
        outbox.publish(
            "test.retention.money",
            aggregate_type="Journal",
            aggregate_id=uuid.uuid4(),
            payload={"amount_rial": 25000},
            event_id=event.event_id,
        )
    duplicate_result = outbox.process_outbox()
    assert duplicate_result.processed == 1
    assert calls == [str(event.event_id)]
    assert PlatformSetting.objects.filter(key=f"effect.{event.event_id}").count() == 1
    assert (
        ProcessedEvent.objects.filter(
            event_id=event.event_id, handler_name="test.retention.money.handler"
        ).count()
        == 1
    )
    assert OutboxArchive.objects.filter(event_id=event.event_id).count() == 1


@pytest.mark.django_db(transaction=True)
def test_outbox_archive_failure_between_archive_and_delete_rolls_back(monkeypatch):
    from django.db import connection

    now = timezone.now()
    event = _outbox_event(now, processed_at=now - timedelta(days=31))
    original_delete = OutboxEvent.delete

    def failing_delete(self, *args, **kwargs):
        raise RuntimeError("injected failure after archive insert")

    monkeypatch.setattr(OutboxEvent, "delete", failing_delete)
    with pytest.raises(RuntimeError):
        outbox.archive_processed_events(now=now, retention_days=30, limit=10)
    # Atomic rollback: both archive insert and live deletion are undone.
    assert OutboxEvent.objects.filter(pk=event.pk).exists()
    assert not OutboxArchive.objects.filter(event_id=event.event_id).exists()
    assert connection.vendor == "postgresql"
    monkeypatch.setattr(OutboxEvent, "delete", original_delete)
    result = outbox.archive_processed_events(now=now, retention_days=30, limit=10)
    assert result["archived"] == 1 and result["deleted"] == 1
    assert OutboxArchive.objects.filter(event_id=event.event_id).count() == 1


@pytest.mark.django_db(transaction=True)
def test_concurrent_archive_workers_do_not_duplicate_or_lose_events():
    import threading

    from django.db import connections

    now = timezone.now()
    events = [
        _outbox_event(now, processed_at=now - timedelta(days=31 + index), payload={"n": index})
        for index in range(6)
    ]
    marker = ProcessedEvent.objects.create(
        event_id=events[0].event_id,
        handler_name="test.retention.concurrent.handler",
        event_type=events[0].event_type,
    )
    barrier = threading.Barrier(2)
    results: dict[str, dict] = {}
    errors: list[Exception] = []

    def worker(name: str) -> None:
        try:
            connections.close_all()
            barrier.wait(timeout=10)
            results[name] = outbox.archive_processed_events(now=now, retention_days=30, limit=10)
        except Exception as exc:
            errors.append(exc)
        finally:
            connections.close_all()

    threads = [threading.Thread(target=worker, args=(name,)) for name in ("a", "b")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert not errors
    assert not any(t.is_alive() for t in threads)
    assert sum(result["archived"] for result in results.values()) == 6
    assert sum(result["deleted"] for result in results.values()) == 6
    assert OutboxArchive.objects.filter(event_id__in=[e.event_id for e in events]).count() == 6
    assert not OutboxEvent.objects.filter(event_id__in=[e.event_id for e in events]).exists()
    assert ProcessedEvent.objects.filter(pk=marker.pk).exists()
    for event in events:
        assert OutboxArchive.objects.filter(event_id=event.event_id).count() == 1


def test_retention_tasks_are_registered_and_scheduled():
    from apps.l0.jobs import tasks as job_tasks
    from apps.l1.identity import tasks as identity_tasks
    from config.celery import app

    assert job_tasks.archive_outbox.name == "jobs.tasks.archive_outbox"
    assert identity_tasks.cleanup_login_attempts.name == "identity.tasks.cleanup_login_attempts"
    assert "jobs.tasks.archive_outbox" in app.tasks
    assert "identity.tasks.cleanup_login_attempts" in app.tasks
    assert app.conf.beat_schedule["archive-outbox"]["task"] == "jobs.tasks.archive_outbox"
    assert (
        app.conf.beat_schedule["login-attempt-cleanup"]["task"]
        == "identity.tasks.cleanup_login_attempts"
    )
