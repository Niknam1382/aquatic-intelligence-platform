"""Insert representative A4 commerce data into the disposable migration database."""

from __future__ import annotations

import os
import sys
import uuid
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")
os.environ["AIP_COMMERCE_CHECKOUT_ENABLED"] = "true"
os.environ["AIP_PAYMENT_TEST_ADAPTER_ENABLED"] = "true"

import django  # noqa: E402

django.setup()

from apps.l1.identity.models import User  # noqa: E402
from apps.l1.identity.services import assign_role  # noqa: E402
from apps.l2.catalog import services as catalog_services  # noqa: E402
from apps.l2.inventory import services as inventory_services  # noqa: E402
from apps.l2.payments import services as payment_services  # noqa: E402
from apps.l3.cart import services as cart_services  # noqa: E402
from apps.l3.checkout import services as checkout_services  # noqa: E402


def main() -> None:
    owner, _ = User.objects.get_or_create(
        email="mig-owner@example.com",
        defaults={"full_name": "Migration Owner", "is_staff": True, "is_superuser": True},
    )
    owner.set_password("MigrationOwner!2026")
    owner.is_staff = True
    owner.is_superuser = True
    owner.is_active = True
    owner.save()
    if not owner.role_memberships.filter(role__code="owner").exists():
        assign_role(actor_id=None, user=owner, role_code="owner", reason="migration seed")
    customer, _ = User.objects.get_or_create(
        email="mig-customer@example.com", defaults={"full_name": "Migration Customer"}
    )
    customer.set_password("MigrationCustomer!2026")
    customer.save()
    payment_services.ensure_test_provider(enabled=True)
    pt = catalog_services.create_product_type(
        actor=owner, code="mig-shrimp", name="Migration Shrimp"
    )
    category = catalog_services.create_category(
        actor=owner,
        product_type=pt,
        translations={"fa": {"name": "دسته مهاجرت", "slug": "mig-category"}},
    )
    product = catalog_services.create_product(
        actor=owner,
        sku="MIG-SKU-1",
        product_type=pt,
        category=category,
        price_amount_rial=100000,
        translations={
            "fa": {"name": "محصول مهاجرت", "slug": "mig-product", "description": "توضیح"}
        },
    )
    catalog_services.publish_product(actor=owner, product=product)
    inventory_services.receive_pool_stock(
        actor=owner,
        product_public_id=product.public_id,
        readiness_class="ready_for_sale",
        quantity=5,
        reason="migration seed",
        idempotency_key=str(uuid.uuid4()),
    )
    cart_services.add_item(customer.public_id, product.public_id, 2)
    result = checkout_services.submit(customer, uuid.uuid4())
    attempt = payment_services.initiate(result.intent.public_id, uuid.uuid4()).attempt
    assert attempt is not None
    verified = payment_services.verify_attempt(attempt.public_id, actor=owner)
    assert verified["outcome"] == "captured", verified
    payment_services.record_settlement(
        provider_code="test",
        settlement_reference="MIG-STL-1",
        settlement_date=date(2026, 12, 18),
        gross_amount_rial=200000,
        fee_amount_rial=2000,
        actor=owner,
    )
    print(f"COMMERCE_SEED_OK order={result.order.public_id} attempt={attempt.public_id}")


if __name__ == "__main__":
    main()
