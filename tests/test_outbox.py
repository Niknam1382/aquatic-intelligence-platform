from __future__ import annotations

import threading
import uuid
from datetime import timedelta
from io import StringIO

import pytest
from django.core.management import call_command
from django.db import connections, transaction
from django.utils import timezone

from apps.l0.audit.models import AuditEvent
from apps.l0.core.errors import ConflictError, ValidationError
from apps.l0.jobs import outbox
from apps.l0.jobs.errors import PermanentHandlerError, TransientHandlerError
from apps.l0.jobs.models import OutboxEvent, ProcessedEvent
from apps.l0.jobs.registry import clear_handlers, register_handler, unregister_handler


@pytest.fixture(autouse=True)
def _clean_registry():
    clear_handlers()
    yield
    clear_handlers()
    from apps.l2.catalog import handlers as catalog_handlers

    catalog_handlers.register()


def publish_event(event_type: str = "test.event", payload: dict | None = None) -> OutboxEvent:
    with transaction.atomic():
        return outbox.publish(
            event_type,
            aggregate_type="TestAggregate",
            aggregate_id=uuid.uuid4(),
            payload=payload if payload is not None else {"value": 1},
        )


@pytest.mark.django_db(transaction=True)
def test_publish_requires_active_transaction():
    with pytest.raises(RuntimeError):
        outbox.publish(
            "test.event",
            aggregate_type="TestAggregate",
            aggregate_id=uuid.uuid4(),
            payload={},
        )


@pytest.mark.django_db
def test_publish_inside_transaction_persists():
    event = publish_event(payload={"message": "hello"})
    saved = OutboxEvent.objects.get(pk=event.pk)
    assert saved.status == "pending"
    assert saved.event_type == "test.event"
    assert saved.payload == {"message": "hello"}
    assert saved.attempts == 0
    assert saved.schema_version == 1
    assert saved.occurred_at is not None


@pytest.mark.django_db
def test_producer_rollback_removes_event():
    with pytest.raises(RuntimeError), transaction.atomic():
        outbox.publish(
            "test.rolled_back",
            aggregate_type="TestAggregate",
            aggregate_id=uuid.uuid4(),
            payload={"x": 1},
        )
        raise RuntimeError("business failure")
    assert not OutboxEvent.objects.filter(event_type="test.rolled_back").exists()


@pytest.mark.django_db
def test_publish_rejects_sensitive_payload_and_bad_ids():
    with pytest.raises(ValueError), transaction.atomic():
        outbox.publish(
            "test.bad",
            aggregate_type="TestAggregate",
            aggregate_id=uuid.uuid4(),
            payload={"password": "secret"},
        )
    with pytest.raises(ValueError), transaction.atomic():
        outbox.publish(
            "test.bad",
            aggregate_type="TestAggregate",
            aggregate_id="not-a-uuid",
            payload={},
        )
    with pytest.raises(ValueError), transaction.atomic():
        outbox.publish(
            "test.bad",
            aggregate_type="TestAggregate",
            aggregate_id=uuid.uuid4(),
            payload=["not", "object"],
        )


@pytest.mark.django_db
def test_handler_executes_once_and_duplicate_delivery_is_idempotent():
    from apps.l0.core.models import PlatformSetting

    calls = []

    def handler(event: OutboxEvent) -> None:
        calls.append(str(event.event_id))
        PlatformSetting.objects.create(
            key=f"effect.{event.event_id}",
            value={"runs": len(calls)},
        )

    register_handler("test.dedupe", handler, name="test.dedupe.handler")
    event = publish_event("test.dedupe")
    result = outbox.process_outbox()
    assert result.claimed == 1
    assert result.processed == 1
    assert calls == [str(event.event_id)]
    markers = ProcessedEvent.objects.filter(
        event_id=event.event_id, handler_name="test.dedupe.handler"
    )
    assert markers.count() == 1
    assert PlatformSetting.objects.filter(key=f"effect.{event.event_id}").count() == 1

    # Simulate a duplicate delivery of the same event_id.
    OutboxEvent.objects.filter(pk=event.pk).update(
        status="pending", next_attempt_at=timezone.now(), processed_at=None, attempts=0
    )
    result = outbox.process_outbox()
    assert result.processed == 1
    assert calls == [str(event.event_id)]
    assert PlatformSetting.objects.filter(key=f"effect.{event.event_id}").count() == 1
    assert ProcessedEvent.objects.filter(event_id=event.event_id).count() == 1


@pytest.mark.django_db
def test_handler_failure_retries_with_backoff_and_redacted_error(settings):
    state = {"calls": 0}

    def handler(event: OutboxEvent) -> None:
        state["calls"] += 1
        if state["calls"] == 1:
            raise TransientHandlerError("temporary outage token=very-secret")

    register_handler("test.retry", handler, name="test.retry.handler")
    event = publish_event("test.retry")
    base = timezone.now() + timedelta(seconds=1)
    result = outbox.process_outbox(now=base)
    assert result.retried == 1
    saved = OutboxEvent.objects.get(pk=event.pk)
    assert saved.status == "pending"
    assert saved.attempts == 1
    assert saved.error_classification == "transient"
    assert "very-secret" not in saved.last_error
    assert "token=[REDACTED]" in saved.last_error
    assert saved.next_attempt_at > base
    assert saved.next_attempt_at <= base + timedelta(
        seconds=settings.AIP_OUTBOX_BACKOFF_MAX_SECONDS * 1.25
    )

    # Not due yet.
    result = outbox.process_outbox(now=base + timedelta(microseconds=1))
    assert result.claimed == 0

    # Due later: retry succeeds.
    result = outbox.process_outbox(now=base + timedelta(seconds=60))
    assert result.processed == 1
    saved = OutboxEvent.objects.get(pk=event.pk)
    assert saved.status == "processed"
    assert saved.attempts == 2
    assert saved.processed_at is not None
    assert state["calls"] == 2


@pytest.mark.django_db
def test_dead_letter_after_max_attempts_and_permanent_error():
    def always_fail(event: OutboxEvent) -> None:
        raise TransientHandlerError("still broken")

    register_handler("test.max_attempts", always_fail, name="test.max.handler", max_attempts=2)
    event = publish_event("test.max_attempts")
    base = timezone.now() + timedelta(seconds=1)
    outbox.process_outbox(now=base)
    saved = OutboxEvent.objects.get(pk=event.pk)
    assert saved.status == "pending"
    outbox.process_outbox(now=base + timedelta(seconds=60))
    saved = OutboxEvent.objects.get(pk=event.pk)
    assert saved.status == "dead_letter"
    assert saved.attempts == 2
    assert saved.error_classification == "transient"

    def permanent(event: OutboxEvent) -> None:
        raise PermanentHandlerError("bad payload shape")

    register_handler("test.permanent", permanent, name="test.permanent.handler")
    bad = publish_event("test.permanent")
    result = outbox.process_outbox(now=base + timedelta(seconds=120))
    saved = OutboxEvent.objects.get(pk=bad.pk)
    assert saved.status == "dead_letter"
    assert saved.attempts == 1
    assert saved.error_classification == "permanent"
    assert result.dead_lettered == 1


@pytest.mark.django_db
def test_missing_handler_dead_letters_event():
    event = publish_event("test.no_handler")
    result = outbox.process_outbox()
    saved = OutboxEvent.objects.get(pk=event.pk)
    assert saved.status == "dead_letter"
    assert saved.error_classification == "permanent"
    assert "No handler" in saved.last_error
    assert result.dead_lettered == 1


@pytest.mark.django_db
def test_expired_lease_is_recovered_and_unexpired_lease_is_not_claimed():
    calls = []

    def handler(event: OutboxEvent) -> None:
        calls.append(str(event.event_id))

    register_handler("test.lease", handler, name="test.lease.handler")
    event = publish_event("test.lease")
    now = timezone.now()
    OutboxEvent.objects.filter(pk=event.pk).update(
        status="processing",
        attempts=1,
        lock_owner="crashed-worker",
        locked_until=now - timedelta(seconds=5),
    )
    # Another worker reclaims the expired lease.
    result = outbox.process_outbox(now=now)
    assert result.processed == 1
    saved = OutboxEvent.objects.get(pk=event.pk)
    assert saved.status == "processed"
    assert saved.attempts == 2
    assert calls == [str(event.event_id)]

    second = publish_event("test.lease")
    OutboxEvent.objects.filter(pk=second.pk).update(
        status="processing",
        attempts=1,
        lock_owner="busy-worker",
        locked_until=now + timedelta(minutes=5),
    )
    result = outbox.process_outbox(now=now)
    assert result.claimed == 0
    assert OutboxEvent.objects.get(pk=second.pk).status == "processing"


@pytest.mark.django_db(transaction=True)
def test_concurrent_claiming_uses_skip_locked_and_never_duplicates():
    events = [publish_event("test.concurrent") for _ in range(4)]
    barrier = threading.Barrier(2)
    results: dict[str, list[str]] = {}

    def worker(name: str) -> None:
        try:
            connections.close_all()
            barrier.wait(timeout=5)
            claimed = outbox.claim_events(limit=2, worker_name=name)
            results[name] = [str(event.event_id) for event in claimed]
        finally:
            connections.close_all()

    threads = [
        threading.Thread(target=worker, args=("thread-a",)),
        threading.Thread(target=worker, args=("thread-b",)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert not any(thread.is_alive() for thread in threads)
    a_events = set(results.get("thread-a", []))
    b_events = set(results.get("thread-b", []))
    assert a_events.isdisjoint(b_events)
    claimed_total = len(a_events | b_events)
    assert 2 <= claimed_total <= 4
    assert claimed_total >= len(events) - 2
    # All claimed events are leased to exactly one worker.
    for event in events:
        saved = OutboxEvent.objects.get(pk=event.pk)
        if str(saved.event_id) in a_events:
            assert saved.lock_owner == "thread-a"
            assert saved.status == "processing"
        if str(saved.event_id) in b_events:
            assert saved.lock_owner == "thread-b"
            assert saved.status == "processing"


@pytest.mark.django_db
def test_safe_replay_without_duplicate_local_effect():
    from apps.l0.core.models import PlatformSetting

    calls = []

    def handler(event: OutboxEvent) -> None:
        calls.append(1)
        PlatformSetting.objects.create(
            key=f"effect.replay.{event.event_id}", value={"runs": len(calls)}
        )

    register_handler("test.replay", handler, name="test.replay.handler")
    event = publish_event("test.replay")
    outbox.process_outbox()
    assert len(calls) == 1

    # Simulate operator marking a processed event dead-letter, then replaying.
    OutboxEvent.objects.filter(pk=event.pk).update(
        status="dead_letter", processed_at=None, attempts=3, error_classification="transient"
    )
    actor = uuid.uuid4()
    replayed = outbox.replay_dead_letter(event.event_id, actor_id=actor, reason="operator retest")
    assert replayed.status == "pending"
    assert replayed.attempts == 0
    assert AuditEvent.objects.filter(action="jobs.outbox.replayed").exists()
    outbox.process_outbox()
    # ProcessedEvent marker still exists, so the handler is a no-op.
    assert len(calls) == 1
    assert PlatformSetting.objects.filter(key=f"effect.replay.{event.event_id}").count() == 1

    # Requeueing one handler deliberately is a separate audited action.
    OutboxEvent.objects.filter(pk=event.pk).update(status="dead_letter", processed_at=None)
    outbox.replay_dead_letter(
        event.event_id,
        actor_id=actor,
        reason="handler fix applied",
        requeue_handler="test.replay.handler",
    )
    assert AuditEvent.objects.filter(action="jobs.outbox.handler_requeued").exists()
    assert not ProcessedEvent.objects.filter(event_id=event.event_id).exists()
    outbox.process_outbox()
    assert len(calls) == 2
    assert PlatformSetting.objects.filter(key=f"effect.replay.{event.event_id}").count() == 1


@pytest.mark.django_db
def test_replay_requires_dead_letter_and_reason():
    event = publish_event("test.replay.pending")
    actor = uuid.uuid4()
    with pytest.raises(ConflictError):
        outbox.replay_dead_letter(event.event_id, actor_id=actor, reason="not dead")
    OutboxEvent.objects.filter(pk=event.pk).update(status="dead_letter")
    with pytest.raises(ValidationError):
        outbox.replay_dead_letter(event.event_id, actor_id=actor, reason=" ")


@pytest.mark.django_db
def test_replay_command_and_outbox_status_command():
    def fail(event: OutboxEvent) -> None:
        raise PermanentHandlerError("broken")

    register_handler("test.cli", fail, name="test.cli.handler")
    event = publish_event("test.cli")
    outbox.process_outbox(now=timezone.now())

    out = StringIO()
    call_command("outbox_status", "--json", stdout=out, verbosity=0)
    import json

    stats = json.loads(out.getvalue())
    assert stats["dead_letter"] == 1

    actor = uuid.uuid4()
    out = StringIO()
    call_command(
        "replay_outbox",
        str(event.event_id),
        "--actor",
        str(actor),
        "--reason",
        "fix verified",
        stdout=out,
        verbosity=0,
    )
    payload = json.loads(out.getvalue())
    assert payload["status"] == "pending"
    assert payload["attempts"] == 0

    out = StringIO()
    call_command("process_outbox", "--json", stdout=out, verbosity=0)
    payload = json.loads(out.getvalue())
    assert payload["claimed"] == 1
    assert payload["dead_lettered"] == 1


@pytest.mark.django_db
def test_backoff_exponential_with_jitter_is_bounded():
    import random

    rng = random.Random(42)
    delays = [outbox.compute_backoff(n, base_seconds=5, max_seconds=30, rng=rng) for n in range(1, 7)]
    assert delays[0] >= 5 and delays[0] <= 6.25
    assert delays[1] >= 10 and delays[1] <= 12.5
    assert delays[2] >= 20 and delays[2] <= 25
    assert delays[3] >= 30 and delays[3] <= 37.5
    assert all(delay <= 37.5 for delay in delays)
    # Jitter makes values non-deterministic between runs.
    other = random.Random(7)
    assert delays[0] != outbox.compute_backoff(1, base_seconds=5, max_seconds=30, rng=other)


@pytest.mark.django_db
def test_unregister_handler_and_schema_version():
    with transaction.atomic():
        event = outbox.publish(
            "test.schema",
            aggregate_type="TestAggregate",
            aggregate_id=uuid.uuid4(),
            payload={"v": 2},
            schema_version=2,
        )
    assert event.schema_version == 2
    register_handler("test.schema", lambda event: None, name="temp.handler")
    unregister_handler("test.schema", "temp.handler")
    assert outbox.process_outbox().dead_lettered == 1
