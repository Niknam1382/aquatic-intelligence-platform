"""Seed and verify representative inventory rows for migration evidence.

Runs against the disposable verification database selected by POSTGRES_DB.
Checks database guards directly, not only ORM validation.
"""

from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")

import django  # noqa: E402

django.setup()

from django.db import DatabaseError, connection, transaction  # noqa: E402

from apps.l1.identity.models import User  # noqa: E402
from apps.l1.identity.services import assign_role  # noqa: E402
from apps.l2.catalog import services as catalog_services  # noqa: E402
from apps.l2.inventory import queries, services  # noqa: E402


def main() -> None:
    owner = User.objects.filter(email="owner@example.com").first()
    if owner is None:
        owner = User.objects.create_user(
            email="migration-owner@example.com",
            password="MigrationStrong!2026",
            full_name="Migration Owner",
            is_staff=True,
            is_superuser=True,
        )
    if not owner.role_memberships.filter(role__code="owner").exists():
        assign_role(actor_id=None, user=owner, role_code="owner", reason="migration seed")
    product_type = catalog_services.create_product_type(
        actor=owner, code="mig-shrimp", name="Migration Shrimp", description="Migration check"
    )
    category = catalog_services.create_category(
        actor=owner,
        product_type=product_type,
        sort_order=1,
        is_active=True,
        translations={
            "fa": {"name": "دسته مهاجرت", "slug": "mig-cat", "description": "دسته آزمایشی"},
            "en": {"name": "Migration category", "slug": "mig-cat-en", "description": "Test category"},
        },
    )
    product = catalog_services.create_product(
        actor=owner,
        sku="MIG-SKU-1",
        product_type=product_type,
        category=category,
        translations={
            "fa": {"name": "محصول مهاجرت", "slug": "mig-prod", "description": "توضیح"},
            "en": {"name": "Migration product", "slug": "en-mig-prod", "description": "Description"},
        },
    )
    pool = services.receive_pool_stock(
        actor=owner,
        product_public_id=product.public_id,
        readiness_class="ready_for_sale",
        quantity=5,
        reason="migration seed",
        idempotency_key="mig-receipt-1",
    )
    order_ref = uuid.uuid4()
    group = services.reserve_stock(
        actor=owner,
        submission_key=uuid.uuid4(),
        lines=[
            {
                "order_line_ref": str(uuid.uuid4()),
                "product_id": str(product.public_id),
                "quantity": 2,
            }
        ],
        order_ref=order_ref,
    )
    unit_product = catalog_services.create_product(
        actor=owner,
        sku="MIG-SKU-2",
        product_type=product_type,
        category=category,
        translations={
            "fa": {"name": "محصول واحدی", "slug": "mig-unit", "description": "توضیح"},
            "en": {"name": "Unit product", "slug": "en-mig-unit", "description": "Description"},
        },
    )
    unit = services.intake_unit(
        actor=owner,
        product_public_id=unit_product.public_id,
        animal_ref=uuid.uuid4(),
        state="available",
        reason="migration unit seed",
    )
    pool.refresh_from_db()
    summary = queries.product_stock_summary(product.public_id)
    assert (pool.on_hand, pool.reserved, pool.committed, pool.available) == (5, 2, 0, 3)
    assert group.status == "active"
    assert summary["physical"] == 5 and summary["saleable"] == 3 and summary["reserved"] == 2
    assert unit.state == "available"
    print("SEEDED_ROWS", pool.pk, unit.pk, group.public_id, summary["physical"], summary["saleable"])

    guard_sql: list[tuple[str, list[object]]] = [
        ("UPDATE inventory_stockmovement SET reason='tamper'", []),
        ("DELETE FROM inventory_stockmovement", []),
        ("UPDATE inventory_inventoryitem SET tracking_mode='unit'", []),
        ("UPDATE inventory_stockpool SET reserved=99", []),
        ("UPDATE inventory_stockpool SET on_hand=-1", []),
        ("UPDATE inventory_stockpool SET readiness_class='ready_for_shipping'", []),
        ("UPDATE inventory_stockpool SET reserved=1, committed=0 WHERE pk=%s", [pool.pk]),
    ]
    rejected = 0
    for sql, params in guard_sql:
        try:
            with transaction.atomic(), connection.cursor() as cursor:
                cursor.execute(sql, params)
        except DatabaseError:
            rejected += 1
    assert rejected == len(guard_sql), (rejected, len(guard_sql))
    print("DB_GUARDS_REJECTED", rejected, "OF", len(guard_sql))

    # Tracking-mode trigger rejects a pool for a unit-mode item.
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT id FROM inventory_inventoryitem WHERE product_id = %s", [str(unit_product.public_id)]
        )
        unit_item_id = cursor.fetchone()[0]
    try:
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO inventory_stockpool "
                "(inventory_item_id, product_id, batch_ref, readiness_class, on_hand, reserved, "
                "committed, location, notes, created_at, updated_at) "
                "VALUES (%s,%s,NULL,'ready_for_sale',1,0,0,'','',now(),now())",
                [unit_item_id, str(unit_product.public_id)],
            )
        raise AssertionError("Tracking-mode trigger did not reject pool for unit-mode item")
    except DatabaseError:
        print("MODE_GUARD_REJECTED_POOL_FOR_UNIT_ITEM")

    # Cross-product pool row is rejected by the trigger.
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT id FROM inventory_inventoryitem WHERE product_id = %s", [str(product.public_id)]
        )
        pool_item_id = cursor.fetchone()[0]
    try:
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO inventory_stockpool "
                "(inventory_item_id, product_id, batch_ref, readiness_class, on_hand, reserved, "
                "committed, location, notes, created_at, updated_at) "
                "VALUES (%s,%s,NULL,'ready_for_sale',1,0,0,'','',now(),now())",
                [pool_item_id, str(unit_product.public_id)],
            )
        raise AssertionError("Pool product trigger did not reject mismatched product_id")
    except DatabaseError:
        print("PRODUCT_GUARD_REJECTED_MISMATCH")


if __name__ == "__main__":
    main()
