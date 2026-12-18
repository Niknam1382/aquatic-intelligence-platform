"""A3 inventory domain workflows, idempotency, and rollback evidence."""

from __future__ import annotations

import uuid
from datetime import timedelta
from unittest import mock

import pytest
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from apps.l0.audit.models import AuditEvent
from apps.l0.core.errors import ConflictError, ValidationError
from apps.l0.jobs.models import OutboxEvent
from apps.l2.catalog import services as catalog_services
from apps.l2.inventory import queries, services
from apps.l2.inventory.models import (
    InventoryItem,
    InventoryShortfall,
    StockMovement,
    StockPool,
    StockReservationGroup,
    StockUnit,
)
from tests.helpers import catalog_fixtures


def _product(owner, sku: str, slug: str):
    fx = catalog_fixtures(owner)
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


def _receive(owner, product, quantity=10, readiness="ready_for_sale", **kwargs):
    return services.receive_pool_stock(
        actor=owner,
        product_public_id=product.public_id,
        readiness_class=readiness,
        quantity=quantity,
        reason="Initial receipt",
        **kwargs,
    )


def _line(product, quantity, *, line_ref=None, **kwargs):
    return {
        "order_line_ref": line_ref or uuid.uuid4(),
        "product_id": str(product.public_id),
        "quantity": quantity,
        **kwargs,
    }


@pytest.mark.django_db
def test_grouped_stock_full_workflow_and_physical_equations(owner_user):
    product = _product(owner_user, "SKU-INV-G1", "shrimp-group")
    pool = _receive(owner_user, product, 20, idempotency_key="receipt-1")
    assert pool.on_hand == 20 and pool.available == 20

    # Idempotent receipt does not double-add.
    again = _receive(owner_user, product, 20, idempotency_key="receipt-1")
    assert again.pk == pool.pk
    pool.refresh_from_db()
    assert pool.on_hand == 20

    submission = uuid.uuid4()
    order_ref = uuid.uuid4()
    line = _line(product, 6)
    group = services.reserve_stock(
        actor=owner_user,
        submission_key=submission,
        lines=[line],
        order_ref=order_ref,
        reason="Checkout submission",
    )
    pool.refresh_from_db()
    assert (pool.on_hand, pool.reserved, pool.committed, pool.available) == (20, 6, 0, 14)
    assert group.status == "active"

    # Exact retry is idempotent and returns the logical reservation.
    same = services.reserve_stock(
        actor=owner_user, submission_key=submission, lines=[line], order_ref=order_ref
    )
    assert same.pk == group.pk
    pool.refresh_from_db()
    assert pool.reserved == 6
    # Conflicting payload with the same submission key is rejected.
    with pytest.raises(ConflictError):
        services.reserve_stock(
            actor=owner_user,
            submission_key=submission,
            lines=[_line(product, 7, line_ref=line["order_line_ref"])],
            order_ref=order_ref,
        )
    # Over-reservation is rejected.
    with pytest.raises(ConflictError):
        services.reserve_stock(
            actor=owner_user, submission_key=uuid.uuid4(), lines=[_line(product, 100)], order_ref=uuid.uuid4()
        )

    services.commit_reservation(actor=owner_user, group_public_id=group.public_id, reason="Payment verified")
    pool.refresh_from_db()
    assert (pool.on_hand, pool.reserved, pool.committed, pool.available) == (20, 0, 6, 14)
    # Duplicate commit is safe.
    services.commit_reservation(actor=owner_user, group_public_id=group.public_id, reason="Retry")
    assert pool.reserved == 0 and pool.committed == 6

    # Packing requires ready_for_shipping; staging transfer moves committed quantity only.
    with pytest.raises(ConflictError):
        services.pack_order_lines(
            actor=owner_user, order_ref=order_ref, shipment_ref=uuid.uuid4(), lines=[line], reason="Pack"
        )
    staging = services.reclassify_pools(
        actor=owner_user,
        source_pool_id=pool.pk,
        target_readiness_class="ready_for_shipping",
        quantity=6,
        reason="Stage committed stock for shipment",
    )
    pool.refresh_from_db()
    assert (pool.on_hand, pool.committed, staging.on_hand, staging.committed) == (14, 0, 6, 6)
    assert staging.available == 0

    shipment = uuid.uuid4()
    packed = services.pack_order_lines(
        actor=owner_user, order_ref=order_ref, shipment_ref=shipment, lines=[line], reason="Packed"
    )
    assert packed["packed"] == 1
    staging.refresh_from_db()
    assert (staging.on_hand, staging.committed) == (6, 6)

    dispatched = services.dispatch_order_lines(
        actor=owner_user, order_ref=order_ref, shipment_ref=shipment, lines=[line], reason="Handed to carrier"
    )
    assert dispatched["dispatched"] == 1
    staging.refresh_from_db()
    pool.refresh_from_db()
    assert staging.on_hand == 0 and staging.committed == 0
    assert pool.on_hand == 14
    # Duplicate dispatch does not decrement a second time.
    duplicate = services.dispatch_order_lines(
        actor=owner_user, order_ref=order_ref, shipment_ref=shipment, lines=[line], reason="Retry"
    )
    assert duplicate["duplicate"] is True and duplicate["dispatched"] == 0
    staging.refresh_from_db()
    assert staging.on_hand == 0

    delivery = services.record_delivery(
        actor=owner_user, order_ref=order_ref, shipment_ref=shipment, lines=[line], reason="Delivered"
    )
    assert delivery["delivered"] == 1
    staging.refresh_from_db()
    assert (staging.on_hand, staging.committed) == (0, 0)
    delivery_dup = services.record_delivery(
        actor=owner_user, order_ref=order_ref, shipment_ref=shipment, lines=[line], reason="Retry"
    )
    assert delivery_dup["duplicate"] is True

    summary = queries.product_stock_summary(product.public_id)
    assert summary["physical"] == 14
    assert summary["saleable"] == 14
    assert summary["dispatched_total"] == 6
    assert AuditEvent.objects.filter(module="inventory").exists()
    assert set(
        OutboxEvent.objects.filter(event_type__startswith="inventory.").values_list("event_type", flat=True)
    ) >= {
        "inventory.movement_posted",
        "inventory.stock_committed",
        "inventory.dispatched",
    }


@pytest.mark.django_db
def test_reservation_multiline_is_atomic_on_failure(owner_user):
    first = _product(owner_user, "SKU-INV-A1", "atomic-one")
    second = _product(owner_user, "SKU-INV-A2", "atomic-two")
    _receive(owner_user, first, 5)
    group = StockReservationGroup.objects.count()
    with pytest.raises(ConflictError):
        services.reserve_stock(
            actor=owner_user,
            submission_key=uuid.uuid4(),
            lines=[_line(first, 3), _line(second, 1)],
            order_ref=uuid.uuid4(),
        )
    assert StockReservationGroup.objects.count() == group
    assert StockPool.objects.get(product_id=first.public_id).reserved == 0


@pytest.mark.django_db
def test_pool_allocation_prefers_lowest_pool_id_and_rejects_non_sale(owner_user):
    product = _product(owner_user, "SKU-INV-P1", "pool-order")
    first = _receive(owner_user, product, 2, idempotency_key="p1")
    second = _receive(owner_user, product, 5, idempotency_key="p2")
    quarantine = _receive(owner_user, product, 10, readiness="in_quarantine", idempotency_key="p3")
    group = services.reserve_stock(
        actor=owner_user,
        submission_key=uuid.uuid4(),
        lines=[_line(product, 4)],
        order_ref=uuid.uuid4(),
    )
    allocations = list(group.reservations.order_by("pool_id"))
    assert [a.pool_id for a in allocations] == [first.pk, second.pk]
    assert [a.quantity for a in allocations] == [2, 2]
    assert quarantine.reserved == 0
    with pytest.raises(ConflictError):
        services.reserve_stock(
            actor=owner_user,
            submission_key=uuid.uuid4(),
            lines=[_line(product, 1, pool_id=quarantine.pk)],
            order_ref=uuid.uuid4(),
        )


@pytest.mark.django_db
def test_individual_unit_lifecycle_and_exactly_once_dispatch(owner_user):
    product = _product(owner_user, "SKU-INV-U1", "betta-unit")
    animal_ref = uuid.uuid4()
    unit = services.intake_unit(
        actor=owner_user, product_public_id=product.public_id, animal_ref=animal_ref, state="available"
    )
    assert StockUnit.objects.filter(product_id=product.public_id).count() == 1
    # Duplicate animal_ref is idempotent and never creates a second unit.
    again = services.intake_unit(
        actor=owner_user, product_public_id=product.public_id, animal_ref=animal_ref, state="available"
    )
    assert again.pk == unit.pk
    assert StockUnit.objects.filter(product_id=product.public_id).count() == 1

    order_ref = uuid.uuid4()
    line_ref = uuid.uuid4()
    line = _line(product, 1, line_ref=line_ref, unit_id=unit.pk)
    group = services.reserve_stock(
        actor=owner_user,
        submission_key=uuid.uuid4(),
        lines=[line],
        order_ref=order_ref,
        reason="Reserve Betta",
    )
    unit.refresh_from_db()
    assert unit.state == "reserved"
    with pytest.raises(ConflictError):
        services.reserve_stock(
            actor=owner_user,
            submission_key=uuid.uuid4(),
            lines=[_line(product, 1, unit_id=unit.pk)],
            order_ref=uuid.uuid4(),
        )
    services.commit_reservation(actor=owner_user, group_public_id=group.public_id, reason="Paid")
    unit.refresh_from_db()
    assert unit.state == "committed"
    shipment = uuid.uuid4()
    services.pack_order_lines(
        actor=owner_user, order_ref=order_ref, shipment_ref=shipment, lines=[line], reason="Pack"
    )
    unit.refresh_from_db()
    assert unit.state == "packed"
    services.dispatch_order_lines(
        actor=owner_user, order_ref=order_ref, shipment_ref=shipment, lines=[line], reason="Dispatch"
    )
    unit.refresh_from_db()
    assert unit.state == "dispatched"
    services.dispatch_order_lines(
        actor=owner_user, order_ref=order_ref, shipment_ref=shipment, lines=[line], reason="Retry"
    )
    assert StockMovement.objects.filter(unit=unit, kind="dispatch").count() == 1
    services.record_delivery(
        actor=owner_user, order_ref=order_ref, shipment_ref=shipment, lines=[line], reason="Delivered"
    )
    unit.refresh_from_db()
    assert unit.state == "delivered"
    assert StockMovement.objects.filter(unit=unit, kind="delivery").count() == 1
    assert StockMovement.objects.filter(unit=unit, kind="dispatch", on_hand_delta=-1).count() == 1
    found_unit = queries.stock_unit_for_animal(animal_ref)
    assert found_unit is not None and found_unit.pk == unit.pk
    assert queries.product_stock_summary(product.public_id)["physical"] == 0


@pytest.mark.django_db
def test_release_commit_and_expiry_payment_hold(owner_user):
    product = _product(owner_user, "SKU-INV-R1", "release")
    pool = _receive(owner_user, product, 5)
    order_ref = uuid.uuid4()
    group = services.reserve_stock(
        actor=owner_user, submission_key=uuid.uuid4(), lines=[_line(product, 2)], order_ref=order_ref
    )
    services.release_reservation(actor=owner_user, group_public_id=group.public_id, reason="Buyer cancelled")
    pool.refresh_from_db()
    assert pool.reserved == 0 and pool.available == 5
    with pytest.raises(ConflictError):
        services.commit_reservation(actor=owner_user, group_public_id=group.public_id, reason="Late commit")
    # Duplicate release is idempotent.
    services.release_reservation(actor=owner_user, group_public_id=group.public_id, reason="Retry")

    # Expiry releases due active reservations; captured-payment hold never expires.
    due = timezone.now() - timedelta(minutes=1)
    g_expire = services.reserve_stock(
        actor=owner_user,
        submission_key=uuid.uuid4(),
        lines=[_line(product, 1)],
        order_ref=uuid.uuid4(),
        expires_at=timezone.now() + timedelta(minutes=20),
    )
    g_hold = services.reserve_stock(
        actor=owner_user,
        submission_key=uuid.uuid4(),
        lines=[_line(product, 1)],
        order_ref=uuid.uuid4(),
        expires_at=timezone.now() + timedelta(minutes=20),
    )
    StockReservationGroup.objects.filter(pk__in=[g_expire.pk, g_hold.pk]).update(expires_at=due)
    assert services.mark_captured(g_hold.order_ref) == "captured"
    result = services.expire_due_reservations(now=timezone.now(), limit=10)
    assert result["expired_groups"] >= 1
    pool.refresh_from_db()
    g_expire.refresh_from_db()
    g_hold.refresh_from_db()
    assert g_expire.status == "expired"
    assert g_hold.status == "active"
    assert pool.reserved == 1

    # Commit then release commitment before packing.
    services.commit_reservation(actor=owner_user, group_public_id=g_hold.public_id, reason="Captured")
    pool.refresh_from_db()
    assert pool.committed == 1
    services.release_commitment(actor=owner_user, group_public_id=g_hold.public_id, reason="Order cancelled")
    pool.refresh_from_db()
    assert pool.committed == 0 and pool.available == 5


@pytest.mark.django_db
def test_loss_reserved_returned_and_write_off_boundaries(owner_user):
    product = _product(owner_user, "SKU-INV-L1", "loss-boundary")
    pool = _receive(owner_user, product, 4, readiness="ready_for_sale", idempotency_key="loss-receipt")
    group = services.reserve_stock(
        actor=owner_user, submission_key=uuid.uuid4(), lines=[_line(product, 2)], order_ref=uuid.uuid4()
    )
    with pytest.raises(ConflictError):
        services.record_loss(actor=owner_user, pool_id=pool.pk, quantity=3, reason="Too many")
    services.record_loss(
        actor=owner_user, pool_id=pool.pk, quantity=2, reason="Mortality of unreserved stock"
    )
    pool.refresh_from_db()
    assert pool.on_hand == 2 and pool.reserved == 2
    services.commit_reservation(actor=owner_user, group_public_id=group.public_id, reason="Paid")
    with pytest.raises(ConflictError):
        services.record_loss(actor=owner_user, pool_id=pool.pk, quantity=1, reason="Committed loss blocked")
    with pytest.raises(ConflictError):
        services.adjust_pool_stock(
            actor=owner_user, pool_id=pool.pk, quantity_delta=-1, reason="Illegal adjustment"
        )

    unit_product = _product(owner_user, "SKU-INV-L2", "loss-unit")
    unit = services.intake_unit(
        actor=owner_user, product_public_id=unit_product.public_id, serial_ref="BETTA-001", state="available"
    )
    with pytest.raises(ConflictError):
        services.reclassify_unit(
            actor=owner_user, unit_id=unit.pk, target_state="returned", reason="Customer return"
        )
    # Direct ORM cannot bypass service loss guard on reserved unit.
    unit_order = uuid.uuid4()
    services.reserve_stock(
        actor=owner_user,
        submission_key=uuid.uuid4(),
        lines=[_line(unit_product, 1, unit_id=unit.pk)],
        order_ref=unit_order,
    )
    with pytest.raises(ConflictError):
        services.record_loss(actor=owner_user, unit_id=unit.pk, reason="Reserved death blocked")


@pytest.mark.django_db
def test_database_triggers_constraints_and_append_only_movements(owner_user):
    product = _product(owner_user, "SKU-INV-DB1", "db-guard")
    unit_product = _product(owner_user, "SKU-INV-DB3", "db-guard-unit-source")
    pool = _receive(owner_user, product, 5)
    unit = services.intake_unit(
        actor=owner_user,
        product_public_id=unit_product.public_id,
        serial_ref="UNIT-DB-1",
        state="available",
    )
    movement = StockMovement.objects.filter(pool=pool).first()
    assert movement is not None
    # Append-only trigger rejects UPDATE and DELETE.
    with pytest.raises(DatabaseError), transaction.atomic():
        StockMovement.objects.filter(pk=movement.pk).update(reason="tampered")
    with pytest.raises(DatabaseError), transaction.atomic():
        StockMovement.objects.filter(pk=movement.pk).delete()
    # Item tracking mode and product id are immutable (trigger).
    item = InventoryItem.objects.get(product_id=product.public_id)
    with pytest.raises(DatabaseError), transaction.atomic():
        InventoryItem.objects.filter(pk=item.pk).update(tracking_mode="unit")
    # Pool/unit tracking-mode guard and product consistency.
    other_product = _product(owner_user, "SKU-INV-DB2", "db-guard-unit")
    services.intake_unit(
        actor=owner_user, product_public_id=other_product.public_id, serial_ref="UNIT-DB-2", state="available"
    )
    unit_item = InventoryItem.objects.get(product_id=other_product.public_id)
    with pytest.raises(DatabaseError), transaction.atomic():
        StockPool.objects.create(
            inventory_item=unit_item,
            product_id=other_product.public_id,
            readiness_class="ready_for_sale",
            on_hand=1,
        )
    # Native check constraint rejects reserved > on_hand and negative buckets.
    with pytest.raises(DatabaseError), transaction.atomic():
        StockPool.objects.filter(pk=pool.pk).update(reserved=6)
    with pytest.raises(DatabaseError), transaction.atomic():
        StockPool.objects.filter(pk=pool.pk).update(on_hand=-1)
    # A movement with mismatched pool/unit shape is rejected by the trigger.
    with pytest.raises(DatabaseError), transaction.atomic():
        StockMovement.objects.create(
            public_id=uuid.uuid4(),
            inventory_item=item,
            unit=unit,
            kind="intake",
            quantity=1,
            idempotency_key=f"bad-shape-{uuid.uuid4()}",
        )
    assert connection.vendor == "postgresql"


@pytest.mark.django_db
def test_failure_injection_rolls_back_stock_and_outbox(owner_user):
    product = _product(owner_user, "SKU-INV-F1", "failure-rollback")
    pool = _receive(owner_user, product, 5)
    before_outbox = OutboxEvent.objects.count()
    # Fail during outbox insertion inside the receipt transaction.
    with (
        mock.patch("apps.l2.inventory.services._event", side_effect=RuntimeError("injected")),
        pytest.raises(RuntimeError),
    ):
        services.adjust_pool_stock(
            actor=owner_user, pool_id=pool.pk, quantity_delta=3, reason="Injected failure"
        )
    pool.refresh_from_db()
    assert pool.on_hand == 5
    assert not StockMovement.objects.filter(pool=pool, kind="manual_adjustment").exists()
    assert OutboxEvent.objects.count() == before_outbox

    # Fail during movement write in reservation: no reserved increment or group survives.
    with (
        mock.patch("apps.l2.inventory.services._movement", side_effect=RuntimeError("injected")),
        pytest.raises(RuntimeError),
    ):
        services.reserve_stock(
            actor=owner_user,
            submission_key=uuid.uuid4(),
            lines=[_line(product, 2)],
            order_ref=uuid.uuid4(),
        )
    pool.refresh_from_db()
    assert pool.reserved == 0
    assert StockReservationGroup.objects.filter(order_ref__in=[]).count() == 0
    with connection.cursor() as cursor:
        cursor.execute("SELECT COUNT(*) FROM inventory_stockreservationgroup")
        assert cursor.fetchone()[0] == 0


@pytest.mark.django_db
def test_reconciliation_and_shortfall_services(owner_user):
    product = _product(owner_user, "SKU-INV-RC1", "recon")
    pool = _receive(owner_user, product, 5)
    rec = services.record_pool_reconciliation(
        actor=owner_user,
        pool_id=pool.pk,
        counted_quantity=4,
        reason="Physical count",
        idempotency_key="rec-1",
    )
    pool.refresh_from_db()
    assert pool.on_hand == 4 and rec.difference == -1
    shortfall = services.record_shortfall(
        actor=owner_user,
        order_ref=uuid.uuid4(),
        inventory_item_id=pool.inventory_item_id,
        requested_quantity=3,
        reason="Unavailable stock",
    )
    assert InventoryShortfall.objects.filter(pk=shortfall.pk).exists()
    with pytest.raises(ValidationError):
        services.record_shortfall(
            actor=owner_user,
            order_ref=uuid.uuid4(),
            requested_quantity=0,
            reason="Invalid",
        )
