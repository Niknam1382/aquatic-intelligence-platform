"""A3 query quality, scheduled expiry task, and catalog independence checks."""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.l2.catalog import queries as catalog_queries
from apps.l2.catalog import services as catalog_services
from apps.l2.inventory import queries, services
from apps.l2.inventory.models import InventoryItem, StockReservationGroup
from apps.l2.inventory.tasks import expire_reservations
from tests.helpers import catalog_fixtures


def _product(owner, sku, slug):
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


@pytest.mark.django_db
def test_inventory_query_counts_are_bounded_and_avoid_n_plus_one(owner_user):
    pool_products = [_product(owner_user, f"SKU-Q-P{i}", f"query-pool-{i}") for i in range(4)]
    unit_products = [_product(owner_user, f"SKU-Q-U{i}", f"query-unit-{i}") for i in range(3)]
    for index, product in enumerate(pool_products):
        services.receive_pool_stock(
            actor=owner_user,
            product_public_id=product.public_id,
            readiness_class="ready_for_sale",
            quantity=5 + index,
            reason="seed",
        )
    for index, product in enumerate(unit_products):
        services.intake_unit(
            actor=owner_user,
            product_public_id=product.public_id,
            serial_ref=f"Q-UNIT-{index}",
            state="available",
        )
    with CaptureQueriesContext(connection) as captured:
        rows = queries.stock_overview()
        assert len(rows) == 7
        assert {row["available"] for row in rows} >= {5, 6, 7, 8, 1}
    # 3 aggregate queries plus item list; constant regardless of row count.
    assert len(captured) <= 5, [query["sql"] for query in captured.captured_queries]
    overview_sql = " ".join(query["sql"] for query in captured.captured_queries)
    assert "inventory_stockpool" in overview_sql
    assert "inventory_stockunit" in overview_sql

    with CaptureQueriesContext(connection) as detail_captured:
        availability = queries.availability([product.public_id for product in pool_products])
        assert availability[pool_products[0].public_id] == 5
    assert len(detail_captured) <= 3

    summary = queries.product_stock_summary(pool_products[0].public_id)
    assert summary["physical"] == 5 and summary["saleable"] == 5
    assert queries.product_stock_summary(uuid.uuid4())["physical"] == 0
    assert queries.availability([]) == {}
    assert queries.active_groups_for_order(uuid.uuid4()) == []
    assert len(queries.movement_history(limit=10)) <= 10


@pytest.mark.django_db
def test_inventory_expiry_task_is_registered_and_scheduled(owner_user):
    from config.celery import app

    assert expire_reservations.name == "inventory.tasks.expire_reservations"
    assert "inventory.tasks.expire_reservations" in app.tasks
    entry = app.conf.beat_schedule["expire-reservations"]
    assert entry["task"] == "inventory.tasks.expire_reservations"
    assert entry["schedule"] > 0

    product = _product(owner_user, "SKU-Q-T1", "expiry-task")
    services.receive_pool_stock(
        actor=owner_user,
        product_public_id=product.public_id,
        readiness_class="ready_for_sale",
        quantity=2,
        reason="seed",
    )
    group = services.reserve_stock(
        actor=owner_user,
        submission_key=uuid.uuid4(),
        lines=[{"order_line_ref": uuid.uuid4(), "product_id": str(product.public_id), "quantity": 1}],
        order_ref=uuid.uuid4(),
    )
    StockReservationGroup.objects.filter(pk=group.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
    result = expire_reservations.apply(kwargs={"limit": 10}).result
    assert result["expired_groups"] == 1
    group.refresh_from_db()
    assert group.status == "expired"


@pytest.mark.django_db
def test_catalog_publication_and_inventory_stay_independent(owner_user):
    product = _product(owner_user, "SKU-Q-PUB1", "public-no-stock")
    assert not InventoryItem.objects.filter(product_id=product.public_id).exists()
    # Catalog product is created as draft without any inventory record.
    assert product.sale_status == "draft"
    # Publishing in catalog still does not create or imply inventory.
    catalog_services.publish_product(actor=owner_user, product=product, reason="Ready to publish")
    assert not InventoryItem.objects.filter(product_id=product.public_id).exists()
    summary = queries.product_stock_summary(product.public_id)
    assert summary["physical"] == 0 and summary["saleable"] == 0
    page = catalog_queries.get_product_detail(language="fa", slug="fa-public-no-stock")
    assert page is not None
    assert not any(key in page for key in ("inventory", "stock", "quantity", "available"))
