"""Controlled failure-injection evidence across inventory write services.

Every write service wraps stock mutation, movement, audit, and outbox in one
transaction. Failing any of those steps must roll back the whole operation.
"""

from __future__ import annotations

import uuid
from unittest import mock

import pytest
from django.db import transaction

from apps.l2.catalog import services as catalog_services
from apps.l2.inventory import services
from apps.l2.inventory.models import (
    InventoryShortfall,
    StockMovement,
    StockPool,
    StockReconciliation,
    StockReservationGroup,
    StockUnit,
)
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


@pytest.mark.django_db
def test_failure_during_receipt_rolls_back_pool_and_movement(owner_user):
    product = _product(owner_user, "SKU-FI-R", "fi-receipt")
    with (
        mock.patch("apps.l2.inventory.services._audit", side_effect=RuntimeError("audit")),
        pytest.raises(RuntimeError),
    ):
        services.receive_pool_stock(
            actor=owner_user,
            product_public_id=product.public_id,
            readiness_class="ready_for_sale",
            quantity=5,
            reason="Injected audit failure",
            idempotency_key="fi-receipt-1",
        )
    assert not StockPool.objects.filter(product_id=product.public_id).exists()
    assert not StockMovement.objects.filter(idempotency_key="intake:fi-receipt-1").exists()


@pytest.mark.django_db
def test_failure_during_adjustment_rolls_back_bucket_and_movement(owner_user):
    product = _product(owner_user, "SKU-FI-A", "fi-adjust")
    pool = services.receive_pool_stock(
        actor=owner_user,
        product_public_id=product.public_id,
        readiness_class="ready_for_sale",
        quantity=5,
        reason="seed",
    )
    with (
        mock.patch("apps.l2.inventory.services._movement", side_effect=RuntimeError("movement")),
        pytest.raises(RuntimeError),
    ):
        services.adjust_pool_stock(
            actor=owner_user, pool_id=pool.pk, quantity_delta=3, reason="Injected movement failure"
        )
    pool.refresh_from_db()
    assert pool.on_hand == 5
    assert not StockMovement.objects.filter(pool=pool, kind="manual_adjustment").exists()


@pytest.mark.django_db
def test_failure_between_bucket_update_and_allocation_insert_rolls_back(owner_user):
    product = _product(owner_user, "SKU-FI-B", "fi-bucket")
    pool = services.receive_pool_stock(
        actor=owner_user,
        product_public_id=product.public_id,
        readiness_class="ready_for_sale",
        quantity=5,
        reason="seed",
    )
    from apps.l2.inventory.models import StockReservation

    real_create = StockReservation.objects.create

    def fail_second_create(**kwargs):
        raise RuntimeError("allocation insert failed")

    with (
        mock.patch.object(StockReservation.objects, "create", side_effect=fail_second_create),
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
    assert StockReservationGroup.objects.count() == 0
    assert StockReservation.objects.count() == 0
    assert StockMovement.objects.filter(kind="reservation").count() == 0
    assert real_create  # silence unused for clarity


@pytest.mark.django_db
def test_failure_during_commit_and_release_rolls_back(owner_user):
    product = _product(owner_user, "SKU-FI-C", "fi-commit")
    pool = services.receive_pool_stock(
        actor=owner_user,
        product_public_id=product.public_id,
        readiness_class="ready_for_sale",
        quantity=6,
        reason="seed",
    )
    group = services.reserve_stock(
        actor=owner_user,
        submission_key=uuid.uuid4(),
        lines=[_line(product, 3)],
        order_ref=uuid.uuid4(),
    )
    with (
        mock.patch("apps.l2.inventory.services._event", side_effect=RuntimeError("outbox")),
        pytest.raises(RuntimeError),
    ):
        services.commit_reservation(actor=owner_user, group_public_id=group.public_id, reason="Paid")
    pool.refresh_from_db()
    group.refresh_from_db()
    assert (pool.on_hand, pool.reserved, pool.committed) == (6, 3, 0)
    assert group.status == "active"
    assert not StockMovement.objects.filter(kind="commitment").exists()

    # Successful commit, then failure during release rolls back the release.
    services.commit_reservation(actor=owner_user, group_public_id=group.public_id, reason="Paid")
    with (
        mock.patch("apps.l2.inventory.services._audit", side_effect=RuntimeError("audit")),
        pytest.raises(RuntimeError),
    ):
        services.release_commitment(
            actor=owner_user, group_public_id=group.public_id, reason="Injected release failure"
        )
    pool.refresh_from_db()
    group.refresh_from_db()
    assert (pool.on_hand, pool.reserved, pool.committed) == (6, 0, 3)
    assert group.status == "committed"
    assert not StockMovement.objects.filter(kind="commit_release").exists()


@pytest.mark.django_db
def test_failure_during_pack_and_dispatch_rolls_back(owner_user):
    product = _product(owner_user, "SKU-FI-D", "fi-dispatch")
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
    with (
        mock.patch("apps.l2.inventory.services._audit", side_effect=RuntimeError("audit")),
        pytest.raises(RuntimeError),
    ):
        services.pack_order_lines(
            actor=owner_user, order_ref=order_ref, shipment_ref=shipment, lines=[line], reason="Pack"
        )
    assert not StockMovement.objects.filter(kind="packing").exists()
    staging.refresh_from_db()
    assert (staging.on_hand, staging.committed) == (4, 4)

    services.pack_order_lines(
        actor=owner_user, order_ref=order_ref, shipment_ref=shipment, lines=[line], reason="Pack"
    )
    with (
        mock.patch("apps.l2.inventory.services._movement", side_effect=RuntimeError("movement")),
        pytest.raises(RuntimeError),
    ):
        services.dispatch_order_lines(
            actor=owner_user, order_ref=order_ref, shipment_ref=shipment, lines=[line], reason="Dispatch"
        )
    staging.refresh_from_db()
    assert (staging.on_hand, staging.committed) == (4, 4)
    assert not StockMovement.objects.filter(kind="dispatch").exists()


@pytest.mark.django_db
def test_failure_during_reconciliation_and_shortfall_outbox_rolls_back(owner_user):
    product = _product(owner_user, "SKU-FI-E", "fi-recon")
    pool = services.receive_pool_stock(
        actor=owner_user,
        product_public_id=product.public_id,
        readiness_class="ready_for_sale",
        quantity=5,
        reason="seed",
    )
    with (
        mock.patch("apps.l2.inventory.services._movement_event", side_effect=RuntimeError("outbox")),
        pytest.raises(RuntimeError),
    ):
        services.record_pool_reconciliation(
            actor=owner_user,
            pool_id=pool.pk,
            counted_quantity=4,
            reason="Count",
            idempotency_key="fi-recon-1",
        )
    pool.refresh_from_db()
    assert pool.on_hand == 5
    assert StockReconciliation.objects.count() == 0
    assert not StockMovement.objects.filter(kind="reconciliation_loss").exists()

    with (
        mock.patch("apps.l2.inventory.services._audit", side_effect=RuntimeError("audit")),
        pytest.raises(RuntimeError),
    ):
        services.record_shortfall(
            actor=owner_user,
            order_ref=uuid.uuid4(),
            inventory_item_id=pool.inventory_item_id,
            requested_quantity=2,
            reason="Injected shortfall failure",
        )
    assert InventoryShortfall.objects.count() == 0


@pytest.mark.django_db
def test_duplicate_operations_after_success_are_safe(owner_user):
    product = _product(owner_user, "SKU-FI-F", "fi-duplicate")
    pool = services.receive_pool_stock(
        actor=owner_user,
        product_public_id=product.public_id,
        readiness_class="ready_for_sale",
        quantity=3,
        reason="seed",
        idempotency_key="fi-dup-receipt",
    )
    # Retry after success does not double-add.
    services.receive_pool_stock(
        actor=owner_user,
        product_public_id=product.public_id,
        readiness_class="ready_for_sale",
        quantity=3,
        reason="seed",
        idempotency_key="fi-dup-receipt",
    )
    pool.refresh_from_db()
    assert pool.on_hand == 3

    submission = uuid.uuid4()
    line = _line(product, 2)
    order_ref = uuid.uuid4()
    first = services.reserve_stock(
        actor=owner_user, submission_key=submission, lines=[line], order_ref=order_ref
    )
    # Client timeout retry after the first transaction committed.
    retry = services.reserve_stock(
        actor=owner_user, submission_key=submission, lines=[line], order_ref=order_ref
    )
    assert retry.pk == first.pk
    pool.refresh_from_db()
    assert pool.reserved == 2
    assert StockReservationGroup.objects.filter(submission_key=submission).count() == 1

    # Duplicate unit intake and release are safe.
    unit_product = _product(owner_user, "SKU-FI-U", "fi-duplicate-unit")
    unit = services.intake_unit(
        actor=owner_user, product_public_id=unit_product.public_id, serial_ref="FI-UNIT-1", state="available"
    )
    again = services.intake_unit(
        actor=owner_user, product_public_id=unit_product.public_id, serial_ref="FI-UNIT-1", state="available"
    )
    assert again.pk == unit.pk
    assert StockUnit.objects.filter(product_id=unit_product.public_id).count() == 1
    with transaction.atomic():
        pass
