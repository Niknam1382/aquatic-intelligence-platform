"""PostgreSQL concurrency evidence for A3 inventory locking and idempotency."""

from __future__ import annotations

import threading
import uuid

import pytest
from django.db import connections

from apps.l0.core.errors import ConflictError
from apps.l2.catalog import services as catalog_services
from apps.l2.inventory import services
from apps.l2.inventory.models import StockMovement, StockPool, StockReservationGroup, StockUnit
from tests.helpers import catalog_fixtures


def _product(owner, sku: str, slug: str, fx=None):
    fx = fx or catalog_fixtures(owner)
    return catalog_services.create_product(
        actor=owner,
        sku=sku,
        product_type=fx["product_type"],
        category=fx["child"],
        translations={
            "fa": {"name": f"محصول {slug}", "slug": f"fa-{slug}", "description": "توضیح"},
            "en": {"name": f"Product {slug}", "slug": f"en-{slug}", "description": "Description"},
        },
    )


def _line(product, quantity, **kwargs):
    return {
        "order_line_ref": kwargs.pop("line_ref", uuid.uuid4()),
        "product_id": str(product.public_id),
        "quantity": quantity,
        **kwargs,
    }


def _run_two(target):
    barrier = threading.Barrier(2)
    results: dict[str, object] = {}

    def worker(name: str) -> None:
        try:
            connections.close_all()
            barrier.wait(timeout=10)
            results[name] = target()
        except Exception as exc:  # collected and asserted by the caller
            results[name] = exc
        finally:
            connections.close_all()

    threads = [threading.Thread(target=worker, args=(name,)) for name in ("a", "b")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert not any(t.is_alive() for t in threads)
    return results


@pytest.mark.django_db(transaction=True)
def test_concurrent_reservations_cannot_oversell_pool(owner_user):
    product = _product(owner_user, "SKU-CONC-P1", "conc-pool")
    pool = services.receive_pool_stock(
        actor=owner_user,
        product_public_id=product.public_id,
        readiness_class="ready_for_sale",
        quantity=5,
        reason="seed",
    )

    def reserve():
        try:
            group = services.reserve_stock(
                actor=None,
                submission_key=uuid.uuid4(),
                lines=[_line(product, 4)],
                order_ref=uuid.uuid4(),
            )
            return ("ok", str(group.public_id))
        except ConflictError as exc:
            return ("conflict", str(exc))

    results = _run_two(reserve)
    outcomes = [results["a"], results["b"]]
    assert sorted(item[0] for item in outcomes) == ["conflict", "ok"]
    pool.refresh_from_db()
    assert pool.reserved == 4
    assert pool.on_hand == 5
    assert pool.available == 1
    assert StockReservationGroup.objects.count() == 1


@pytest.mark.django_db(transaction=True)
def test_two_workers_cannot_reserve_the_same_stock_unit(owner_user):
    fx = catalog_fixtures(owner_user)
    product = _product(owner_user, "SKU-CONC-U1", "conc-unit", fx)
    unit = services.intake_unit(
        actor=owner_user, product_public_id=product.public_id, serial_ref="CONC-UNIT-1", state="available"
    )

    def reserve():
        try:
            group = services.reserve_stock(
                actor=None,
                submission_key=uuid.uuid4(),
                lines=[_line(product, 1, unit_id=unit.pk)],
                order_ref=uuid.uuid4(),
            )
            return ("ok", str(group.public_id))
        except ConflictError as exc:
            return ("conflict", str(exc))

    results = _run_two(reserve)
    outcomes = [results["a"], results["b"]]
    assert sorted(item[0] for item in outcomes) == ["conflict", "ok"]
    unit.refresh_from_db()
    assert unit.state == "reserved"
    assert StockMovement.objects.filter(unit=unit, kind="reservation").count() == 1


@pytest.mark.django_db(transaction=True)
def test_concurrent_duplicate_submission_returns_same_group_once(owner_user):
    fx = catalog_fixtures(owner_user)
    product = _product(owner_user, "SKU-CONC-S1", "conc-submission", fx)
    pool = services.receive_pool_stock(
        actor=owner_user,
        product_public_id=product.public_id,
        readiness_class="ready_for_sale",
        quantity=10,
        reason="seed",
    )
    submission = uuid.uuid4()
    order_ref = uuid.uuid4()
    line = _line(product, 3)

    def reserve():
        group = services.reserve_stock(
            actor=None, submission_key=submission, lines=[line], order_ref=order_ref
        )
        return str(group.public_id)

    results = _run_two(reserve)
    assert results["a"] == results["b"]
    pool.refresh_from_db()
    assert pool.reserved == 3
    assert StockReservationGroup.objects.filter(submission_key=submission).count() == 1


@pytest.mark.django_db(transaction=True)
def test_concurrent_commit_is_idempotent_and_does_not_double_commit(owner_user):
    product = _product(owner_user, "SKU-CONC-C1", "conc-commit")
    pool = services.receive_pool_stock(
        actor=owner_user,
        product_public_id=product.public_id,
        readiness_class="ready_for_sale",
        quantity=8,
        reason="seed",
    )
    group = services.reserve_stock(
        actor=owner_user,
        submission_key=uuid.uuid4(),
        lines=[_line(product, 5)],
        order_ref=uuid.uuid4(),
    )

    def commit():
        result = services.commit_reservation(
            actor=None, group_public_id=group.public_id, reason="Concurrent verified payment"
        )
        return result.status

    results = _run_two(commit)
    assert results["a"] == "committed" and results["b"] == "committed"
    pool.refresh_from_db()
    assert (pool.on_hand, pool.reserved, pool.committed) == (8, 0, 5)
    assert StockMovement.objects.filter(kind="commitment").count() == 1


@pytest.mark.django_db(transaction=True)
def test_concurrent_duplicate_dispatch_decrements_physical_stock_once(owner_user):
    product = _product(owner_user, "SKU-CONC-D1", "conc-dispatch")
    pool = services.receive_pool_stock(
        actor=owner_user,
        product_public_id=product.public_id,
        readiness_class="ready_for_sale",
        quantity=6,
        reason="seed",
    )
    order_ref = uuid.uuid4()
    shipment = uuid.uuid4()
    line = _line(product, 4)
    group = services.reserve_stock(
        actor=owner_user, submission_key=uuid.uuid4(), lines=[line], order_ref=order_ref
    )
    services.commit_reservation(actor=owner_user, group_public_id=group.public_id, reason="Paid")
    staging = services.reclassify_pools(
        actor=owner_user,
        source_pool_id=pool.pk,
        target_readiness_class="ready_for_shipping",
        quantity=4,
        reason="Stage",
    )
    services.pack_order_lines(
        actor=owner_user, order_ref=order_ref, shipment_ref=shipment, lines=[line], reason="Pack"
    )

    def dispatch():
        try:
            return services.dispatch_order_lines(
                actor=None, order_ref=order_ref, shipment_ref=shipment, lines=[line], reason="Dispatch"
            )
        except Exception as exc:
            return exc

    results = _run_two(dispatch)
    values = [results["a"], results["b"]]
    assert all(isinstance(value, dict) for value in values), values
    assert sum(1 for value in values if value["duplicate"] is False) == 1
    assert sum(1 for value in values if value["duplicate"] is True) == 1
    staging.refresh_from_db()
    pool.refresh_from_db()
    assert staging.on_hand == 0 and staging.committed == 0
    assert pool.on_hand == 2
    assert StockMovement.objects.filter(kind="dispatch").count() == 1
    assert StockPool.objects.filter(pk=staging.pk).exists()
    assert not StockUnit.objects.filter(product_id=product.public_id).exists()


@pytest.mark.django_db(transaction=True)
def test_independent_pools_reserve_concurrently_without_contention(owner_user):
    product = _product(owner_user, "SKU-CONC-P2", "conc-pool-independent")
    first = services.receive_pool_stock(
        actor=owner_user,
        product_public_id=product.public_id,
        readiness_class="ready_for_sale",
        quantity=3,
        reason="seed",
        batch_ref=uuid.uuid4(),
    )
    second = services.receive_pool_stock(
        actor=owner_user,
        product_public_id=product.public_id,
        readiness_class="ready_for_sale",
        quantity=3,
        reason="seed",
        batch_ref=uuid.uuid4(),
    )
    barrier = threading.Barrier(2)
    results: dict[str, object] = {}

    def worker(name: str, pool_id: int) -> None:
        from django.db import connections

        try:
            connections.close_all()
            barrier.wait(timeout=10)
            group = services.reserve_stock(
                actor=None,
                submission_key=uuid.uuid4(),
                lines=[_line(product, 3, pool_id=pool_id)],
                order_ref=uuid.uuid4(),
            )
            results[name] = str(group.public_id)
        except Exception as exc:
            results[name] = exc
        finally:
            connections.close_all()

    threads = [
        threading.Thread(target=worker, args=("a", first.pk)),
        threading.Thread(target=worker, args=("b", second.pk)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert all(isinstance(value, str) for value in results.values()), results
    first.refresh_from_db()
    second.refresh_from_db()
    assert (first.reserved, second.reserved) == (3, 3)
    assert StockReservationGroup.objects.count() == 2


@pytest.mark.django_db(transaction=True)
def test_distinct_units_reserve_concurrently_and_release_once(owner_user):
    fx = catalog_fixtures(owner_user)
    product = _product(owner_user, "SKU-CONC-U2", "conc-unit-distinct", fx)
    unit_a = services.intake_unit(
        actor=owner_user, product_public_id=product.public_id, serial_ref="CONC-UNIT-A", state="available"
    )
    unit_b = services.intake_unit(
        actor=owner_user, product_public_id=product.public_id, serial_ref="CONC-UNIT-B", state="available"
    )
    barrier = threading.Barrier(2)
    results: dict[str, object] = {}

    def worker(name: str, unit_id: int) -> None:
        from django.db import connections

        try:
            connections.close_all()
            barrier.wait(timeout=10)
            group = services.reserve_stock(
                actor=None,
                submission_key=uuid.uuid4(),
                lines=[_line(product, 1, unit_id=unit_id)],
                order_ref=uuid.uuid4(),
            )
            results[name] = str(group.public_id)
        except Exception as exc:
            results[name] = exc
        finally:
            connections.close_all()

    threads = [
        threading.Thread(target=worker, args=("a", unit_a.pk)),
        threading.Thread(target=worker, args=("b", unit_b.pk)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert all(isinstance(value, str) for value in results.values()), results
    unit_a.refresh_from_db()
    unit_b.refresh_from_db()
    assert (unit_a.state, unit_b.state) == ("reserved", "reserved")

    group = StockReservationGroup.objects.order_by("id").first()
    assert group is not None

    def release():
        services.release_reservation(
            actor=None, group_public_id=group.public_id, reason="Concurrent duplicate release"
        )
        return "ok"

    release_results = _run_two(release)
    assert release_results == {"a": "ok", "b": "ok"}
    assert StockMovement.objects.filter(kind="reservation_release").count() == 1


@pytest.mark.django_db(transaction=True)
def test_conflicting_submission_key_never_creates_second_allocation(owner_user):
    product = _product(owner_user, "SKU-CONC-X1", "conc-conflict-key")
    pool = services.receive_pool_stock(
        actor=owner_user,
        product_public_id=product.public_id,
        readiness_class="ready_for_sale",
        quantity=10,
        reason="seed",
    )
    submission = uuid.uuid4()
    order_ref = uuid.uuid4()
    line = _line(product, 2)
    services.reserve_stock(
        actor=owner_user, submission_key=submission, lines=[line], order_ref=order_ref
    )
    # Conflicting payload with the same key is rejected under lock.
    with pytest.raises(ConflictError):
        services.reserve_stock(
            actor=owner_user,
            submission_key=submission,
            lines=[_line(product, 3, line_ref=line["order_line_ref"])],
            order_ref=order_ref,
        )
    pool.refresh_from_db()
    assert pool.reserved == 2
    assert StockReservationGroup.objects.filter(submission_key=submission).count() == 1
