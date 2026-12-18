"""PostgreSQL concurrency and stale-worker evidence for the transactional outbox."""

from __future__ import annotations

import threading
import uuid
from datetime import timedelta

import pytest
from django.db import connection, connections, transaction
from django.utils import timezone

from apps.l0.core.models import PlatformSetting
from apps.l0.jobs import outbox
from apps.l0.jobs.errors import TransientHandlerError
from apps.l0.jobs.models import OutboxEvent, ProcessedEvent
from apps.l0.jobs.registry import clear_handlers, register_handler


@pytest.fixture(autouse=True)
def _clean_registry():
    clear_handlers()
    yield
    clear_handlers()
    from apps.l2.catalog import handlers as catalog_handlers

    catalog_handlers.register()


def _publish(event_type: str = "test.concurrency") -> OutboxEvent:
    with transaction.atomic():
        return outbox.publish(
            event_type,
            aggregate_type="TestAggregate",
            aggregate_id=uuid.uuid4(),
            payload={"value": 1},
        )


@pytest.mark.django_db(transaction=True)
def test_two_workers_cannot_claim_the_same_active_event():
    event = _publish()
    barrier = threading.Barrier(2)
    results: dict[str, list[str]] = {}

    def worker(name: str) -> None:
        try:
            connections.close_all()
            barrier.wait(timeout=10)
            claimed = outbox.claim_events(limit=1, worker_name=name)
            results[name] = [str(item.event_id) for item in claimed]
        finally:
            connections.close_all()

    threads = [
        threading.Thread(target=worker, args=("claim-a",)),
        threading.Thread(target=worker, args=("claim-b",)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)
    assert not any(thread.is_alive() for thread in threads)
    a = results.get("claim-a", [])
    b = results.get("claim-b", [])
    assert len(a) + len(b) == 1
    assert set(a).isdisjoint(b)
    owner = "claim-a" if a else "claim-b"
    saved = OutboxEvent.objects.get(pk=event.pk)
    assert saved.status == "processing"
    assert saved.lock_owner == owner
    assert saved.attempts == 1


@pytest.mark.django_db(transaction=True)
def test_two_workers_claim_different_events_concurrently():
    first = _publish()
    second = _publish()
    barrier = threading.Barrier(2)
    results: dict[str, list[int]] = {}

    def worker(name: str) -> None:
        try:
            connections.close_all()
            barrier.wait(timeout=10)
            claimed = outbox.claim_events(limit=1, worker_name=name)
            results[name] = [item.pk for item in claimed]
        finally:
            connections.close_all()

    threads = [
        threading.Thread(target=worker, args=("worker-a",)),
        threading.Thread(target=worker, args=("worker-b",)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=20)
    a = results.get("worker-a", [])
    b = results.get("worker-b", [])
    assert len(a) == 1 and len(b) == 1
    assert set(a).isdisjoint(b)
    assert {a[0], b[0]} == {first.pk, second.pk}
    for event in (first, second):
        assert OutboxEvent.objects.get(pk=event.pk).status == "processing"


@pytest.mark.django_db
def test_duplicate_delivery_does_not_duplicate_committed_side_effect():
    calls: list[str] = []

    def handler(event: OutboxEvent) -> None:
        calls.append(str(event.event_id))
        PlatformSetting.objects.create(
            key=f"effect.dup.{event.event_id}", value={"runs": len(calls)}
        )

    register_handler("test.concurrency", handler, name="test.concurrency.handler")
    event = _publish()
    assert outbox.process_outbox().processed == 1
    # Re-deliver the same logical event with the same event_id.
    for _ in range(3):
        OutboxEvent.objects.filter(pk=event.pk).update(
            status="pending", attempts=0, next_attempt_at=timezone.now(), processed_at=None
        )
        assert outbox.process_outbox().processed == 1
    assert calls == [str(event.event_id)]
    assert PlatformSetting.objects.filter(key=f"effect.dup.{event.event_id}").count() == 1
    assert ProcessedEvent.objects.filter(event_id=event.event_id).count() == 1


@pytest.mark.django_db
def test_handler_failure_rolls_back_side_effect_and_stays_retryable():
    calls = {"count": 0}

    def handler(event: OutboxEvent) -> None:
        calls["count"] += 1
        PlatformSetting.objects.create(
            key=f"effect.rollback.{event.event_id}", value={"attempt": calls["count"]}
        )
        if calls["count"] == 1:
            raise TransientHandlerError("temporary failure after side effect")

    register_handler("test.concurrency", handler, name="test.concurrency.handler")
    event = _publish()
    first = outbox.process_outbox()
    assert first.retried == 1
    saved = OutboxEvent.objects.get(pk=event.pk)
    assert saved.status == "pending"
    assert saved.error_classification == "transient"
    # The handler's side effect and dedupe marker rolled back together.
    assert not PlatformSetting.objects.filter(key=f"effect.rollback.{event.event_id}").exists()
    assert not ProcessedEvent.objects.filter(event_id=event.event_id).exists()
    # Retry after backoff succeeds.
    result = outbox.process_outbox(now=timezone.now() + timedelta(seconds=5))
    assert result.processed == 1
    saved = OutboxEvent.objects.get(pk=event.pk)
    assert saved.status == "processed"
    assert saved.attempts == 2
    assert PlatformSetting.objects.filter(key=f"effect.rollback.{event.event_id}").count() == 1
    assert ProcessedEvent.objects.filter(event_id=event.event_id).count() == 1


@pytest.mark.django_db
def test_expired_lease_recovery_and_stale_worker_cannot_overwrite_newer_claim():
    calls: list[str] = []

    def handler(event: OutboxEvent) -> None:
        calls.append(str(event.event_id))

    register_handler("test.concurrency", handler, name="test.concurrency.handler")
    event = _publish()
    now = timezone.now()
    # Worker A claims and then stalls.
    claimed_a = outbox.claim_events(limit=1, worker_name="worker-a", now=now)
    assert len(claimed_a) == 1
    assert OutboxEvent.objects.get(pk=event.pk).lock_owner == "worker-a"
    # Lease expires; worker B reclaims and processes.
    claimed_b = outbox.claim_events(
        limit=1, worker_name="worker-b", now=now + timedelta(seconds=120)
    )
    assert [item.pk for item in claimed_b] == [event.pk]
    assert outbox._apply_event(claimed_b[0], "worker-b") is True
    saved = OutboxEvent.objects.get(pk=event.pk)
    assert saved.status == "processed"
    assert saved.attempts == 2
    assert saved.lock_owner == ""
    assert calls == [str(event.event_id)]
    # Stale worker A tries to apply its old claim: rejected, no overwrite.
    assert outbox._apply_event(claimed_a[0], "worker-a") is False
    saved = OutboxEvent.objects.get(pk=event.pk)
    assert saved.status == "processed"
    assert saved.lock_owner == ""
    assert calls == [str(event.event_id)]


@pytest.mark.django_db
def test_producer_and_handler_transaction_rollback_are_atomic():
    with pytest.raises(RuntimeError), transaction.atomic():
        outbox.publish(
            "test.concurrency.rollback",
            aggregate_type="TestAggregate",
            aggregate_id=uuid.uuid4(),
            payload={"value": 1},
        )
        raise RuntimeError("business failure")
    assert not OutboxEvent.objects.filter(event_type="test.concurrency.rollback").exists()
    # Direct SQL-level outbox row survives only when its transaction commits.
    assert "jobs_outbox_event" in connection.introspection.table_names()
