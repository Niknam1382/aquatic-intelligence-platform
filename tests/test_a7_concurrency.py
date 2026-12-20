"""True PostgreSQL concurrency evidence for A7 accounting, breeding and outbox.

Each test uses two real worker threads, two independent PostgreSQL connections,
a threading barrier before the competing action, and transaction=True so the
test observes committed rows. No SQLite or sequential-call substitute is used.
"""

from __future__ import annotations

import threading
import uuid
from datetime import date

import pytest
from django.db import connections
from django.utils import timezone

from apps.l0.jobs import outbox
from apps.l0.jobs.models import OutboxEvent, ProcessedEvent
from apps.l0.jobs.registry import handlers_for
from apps.l2.breeding import services as breeding_services
from apps.l2.inventory.models import StockMovement, StockPool
from apps.l4.accounting import handlers as accounting_handlers
from apps.l4.accounting import services as accounting_services
from apps.l4.accounting.models import JournalEntry, JournalLine
from tests.helpers import catalog_fixtures


def _run_two(target):
    barrier = threading.Barrier(2)
    results: dict[str, object] = {}

    def worker(name: str) -> None:
        try:
            connections.close_all()
            barrier.wait(timeout=10)
            results[name] = target(name)
        except Exception as exc:  # collected and asserted by the caller
            results[name] = exc
        finally:
            connections.close_all()

    threads = [threading.Thread(target=worker, args=(name,)) for name in ("a", "b")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert not any(thread.is_alive() for thread in threads), "concurrent worker did not finish"
    return results


def _product(owner, sku: str):
    from apps.l2.catalog import services as catalog_services
    from apps.l2.catalog.models import Product

    existing = Product.objects.filter(sku=sku).first()
    if existing is not None:
        return existing
    fx = catalog_fixtures(owner)
    slug = sku.lower().replace("_", "-")
    return catalog_services.create_product(
        actor=owner,
        sku=sku,
        product_type=fx["product_type"],
        category=fx["child"],
        translations={
            "fa": {
                "name": f"x {sku}",
                "slug": f"{slug}-fa",
                "short_description": "A7",
                "description": "A7 concurrency",
            },
            "en": {
                "name": f"Product {sku}",
                "slug": f"{slug}-en",
                "short_description": "A7",
                "description": "A7 concurrency",
            },
        },
    )


@pytest.mark.django_db(transaction=True)
def test_concurrent_same_source_accounting_posting_creates_one_entry(owner_user):
    accounting_services.seed_chart_of_accounts(actor=None)
    source_id = str(uuid.uuid4())
    external_key = f"concurrent-payment:{source_id}"
    line_spec = [
        {"account_code": "1010", "debit": 250000},
        {"account_code": "2100", "credit": 250000},
    ]

    def post(_name: str):
        entry = accounting_services.post_entry(
            actor=owner_user,
            source_type="test.concurrent",
            source_id=source_id,
            external_key=external_key,
            accounting_date=date.today(),
            memo="Concurrent posting test",
            lines=line_spec,
        )
        return {"entry_pk": entry.pk, "entry_public_id": str(entry.public_id)}

    results = _run_two(post)
    for key in ("a", "b"):
        assert not isinstance(results[key], Exception), results[key]
    a = results["a"]
    b = results["b"]
    assert isinstance(a, dict) and isinstance(b, dict)
    assert a["entry_public_id"] == b["entry_public_id"]
    entries = JournalEntry.objects.filter(source_type="test.concurrent", source_id=source_id)
    assert entries.count() == 1
    assert JournalLine.objects.filter(entry=entries.get()).count() == 2
    assert entries.get().lines.count() == 2


@pytest.mark.django_db(transaction=True)
def test_concurrent_breeding_sale_ready_handoff_creates_one_pool(owner_user):
    product = _product(owner_user, "SKU-A7-CONC-BREED")
    colony = breeding_services.create_colony(
        actor=owner_user, name="Concurrency colony", start_date=date.today()
    )
    cycle = breeding_services.create_cycle(
        actor=owner_user,
        colony_id=colony.public_id,
        name="Concurrency cycle",
        start_date=date.today(),
    )
    batch = breeding_services.create_batch(
        actor=owner_user,
        cycle_id=cycle.public_id,
        entry_date=date.today(),
        public_code="BB-CONC-001",
        product_ref=product.public_id,
    )

    def sale_ready(_name: str):
        result = breeding_services.mark_sale_ready(
            actor=owner_user,
            batch_id=batch.public_id,
            quantities_by_readiness_class={"ready_for_sale": 12},
        )
        return {"pk": result.pk, "status": result.status, "pools": result.inventory_pool_ids}

    results = _run_two(sale_ready)
    for key in ("a", "b"):
        assert not isinstance(results[key], Exception), results[key]
    a = results["a"]
    b = results["b"]
    assert isinstance(a, dict) and isinstance(b, dict)
    assert a["pk"] == b["pk"]
    assert a["status"] == b["status"] == "sale_ready"
    assert a["pools"] == b["pools"]
    pool_ids = [item["pool_id"] for item in a["pools"]]
    assert len(pool_ids) == 1
    assert StockPool.objects.filter(pk__in=pool_ids).count() == 1
    assert StockPool.objects.get(pk__in=pool_ids).on_hand == 12
    intake = StockMovement.objects.filter(
        idempotency_key__startswith=f"intake:breeding-intake:{batch.public_id}"
    )
    assert intake.count() == 1
    assert intake.get().quantity == 12

    # A later retry after both concurrent calls is still idempotent.
    retried = breeding_services.mark_sale_ready(
        actor=owner_user,
        batch_id=batch.public_id,
        quantities_by_readiness_class={"ready_for_sale": 12},
    )
    assert retried.inventory_pool_ids == a["pools"]
    assert StockPool.objects.filter(pk__in=pool_ids).count() == 1
    assert (
        StockMovement.objects.filter(
            idempotency_key__startswith=f"intake:breeding-intake:{batch.public_id}"
        ).count()
        == 1
    )


@pytest.mark.django_db(transaction=True)
def test_concurrent_duplicate_outbox_delivery_posts_once(owner_user):
    # Some earlier outbox tests clear the global registry and restore only the
    # catalog handlers; re-register accounting consumers for this test.
    if not handlers_for("payment.captured"):
        accounting_handlers.register()
    accounting_services.seed_chart_of_accounts(actor=None)
    attempt_id = uuid.uuid4()
    event = OutboxEvent.objects.create(
        event_id=uuid.uuid4(),
        event_type="payment.captured",
        aggregate_type="PaymentAttempt",
        aggregate_id=attempt_id,
        payload={"attempt_id": str(attempt_id), "amount_rial": 98765, "currency_code": "IRR"},
        schema_version=1,
        occurred_at=timezone.now(),
        status=OutboxEvent.STATUS_PROCESSING,
        lock_owner="dup-worker",
        locked_until=timezone.now() + timezone.timedelta(minutes=5),
        attempts=1,
    )

    def deliver(_name: str):
        applied = outbox._apply_event(event, "dup-worker")
        return {"applied": applied}

    results = _run_two(deliver)
    for key in ("a", "b"):
        assert not isinstance(results[key], Exception), results[key]
    a = results["a"]
    b = results["b"]
    assert isinstance(a, dict) and isinstance(b, dict)
    assert sorted([a["applied"], b["applied"]]) == [False, True]

    event.refresh_from_db()
    assert event.status == OutboxEvent.STATUS_PROCESSED
    assert ProcessedEvent.objects.filter(
        event_id=event.event_id, handler_name="accounting.handlers.payment.captured"
    ).count() == 1
    entries = JournalEntry.objects.filter(
        source_type="payment.captured", source_id=str(attempt_id)
    )
    assert entries.count() == 1
    assert entries.get().lines.count() == 2

    # Retry/replay path in the outbox processor: reset to pending and process.
    OutboxEvent.objects.filter(pk=event.pk).update(
        status=OutboxEvent.STATUS_PENDING,
        attempts=0,
        lock_owner="",
        locked_until=None,
        next_attempt_at=timezone.now(),
        processed_at=None,
    )
    result = outbox.process_outbox(limit=10, worker_name="retry-worker")
    assert result.claimed >= 1
    assert result.processed >= 1
    event.refresh_from_db()
    assert event.status == OutboxEvent.STATUS_PROCESSED
    assert JournalEntry.objects.filter(
        source_type="payment.captured", source_id=str(attempt_id)
    ).count() == 1
    assert ProcessedEvent.objects.filter(event_id=event.event_id).count() == 1
