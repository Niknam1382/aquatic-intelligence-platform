"""Seed an isolated database for the A4 commerce browser E2E run.

Runs against the disposable development database (aip_commerce_e2e). Writes
product identifiers and local-only credentials to a JSON file consumed by
tools/commerce_browser_check.mjs. Never run against production.
"""

from __future__ import annotations

import json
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

from apps.l1.identity.models import User  # noqa: E402
from apps.l1.identity.services import assign_role  # noqa: E402
from apps.l2.catalog import services as catalog_services  # noqa: E402
from apps.l2.catalog.models import Category, Product, ProductType  # noqa: E402
from apps.l2.inventory import services as inventory_services  # noqa: E402
from apps.l2.inventory.models import StockPool  # noqa: E402
from apps.l2.payments import services as payment_services  # noqa: E402


def ensure_owner() -> User:
    owner, created = User.objects.get_or_create(
        email="owner@example.com",
        defaults={"full_name": "Owner", "is_staff": True, "is_superuser": True},
    )
    if created or not owner.check_password("OwnerStrongPass!2026"):
        owner.set_password("OwnerStrongPass!2026")
        owner.is_staff = True
        owner.is_superuser = True
        owner.is_active = True
        owner.save()
    if not owner.role_memberships.filter(role__code="owner").exists():
        assign_role(actor_id=None, user=owner, role_code="owner", reason="e2e seed")
    return owner


def ensure_customer(email: str, full_name: str = "Customer") -> User:
    customer, created = User.objects.get_or_create(
        email=email, defaults={"full_name": full_name}
    )
    if created or not customer.check_password("CustomerStrongPass!2026"):
        customer.set_password("CustomerStrongPass!2026")
        customer.is_staff = False
        customer.is_active = True
        customer.save()
    return customer


def ensure_product(
    owner: User, sku: str, slug: str, product_type, category, *, price_rial: int
) -> Product:
    product = Product.objects.filter(sku=sku).first()
    if product is not None:
        return product
    product = catalog_services.create_product(
        actor=owner,
        sku=sku,
        product_type=product_type,
        category=category,
        price_amount_rial=price_rial,
        translations={
            "fa": {
                "name": f"محصول {slug}",
                "slug": f"fa-{slug}",
                "description": "توضیح آزمایشی برای خرید",
            },
            "en": {
                "name": f"Product {slug}",
                "slug": f"en-{slug}",
                "description": "Test product for checkout",
            },
        },
    )
    return catalog_services.publish_product(actor=owner, product=product)


def ensure_stock(owner: User, product: Product, quantity: int) -> None:
    if StockPool.objects.filter(inventory_item__product_id=product.public_id).exists():
        return
    inventory_services.receive_pool_stock(
        actor=owner,
        product_public_id=product.public_id,
        readiness_class="ready_for_sale",
        quantity=quantity,
        reason="A4 browser e2e seed",
        idempotency_key=f"a4-e2e-{uuid.uuid4()}",
    )


def main() -> None:
    output_path = sys.argv[1] if len(sys.argv) > 1 else ""
    owner = ensure_owner()
    customer = ensure_customer("customer@example.com")
    customer2 = ensure_customer("customer2@example.com", "Customer Two")
    # Deterministic test-only provider (development gate requires DEBUG + flag).
    payment_services.ensure_test_provider(enabled=True)

    product_type = ProductType.objects.filter(code="shrimp").first()
    if product_type is None:
        product_type = catalog_services.create_product_type(
            actor=owner, code="shrimp", name="Shrimp", description="Caridina and Neocaridina shrimp"
        )
    category = Category.objects.filter(
        translations__language_code="fa", translations__slug="a4-e2e"
    ).first()
    if category is None:
        category = catalog_services.create_category(
            actor=owner,
            product_type=product_type,
            sort_order=1,
            is_active=True,
            translations={
                "fa": {"name": "دسته خرید آزمایشی", "slug": "a4-e2e", "description": "دسته آزمایشی"},
                "en": {
                    "name": "Commerce E2E category",
                    "slug": "a4-e2e-en",
                    "description": "Commerce E2E category",
                },
            },
        )
    shrimp = ensure_product(
        owner, "A4-E2E-SHRIMP", "a4-e2e-shrimp", product_type, category, price_rial=120000
    )
    ensure_stock(owner, shrimp, 20)

    low = ensure_product(
        owner, "A4-E2E-LOW", "a4-e2e-low", product_type, category, price_rial=90000
    )
    ensure_stock(owner, low, 2)

    archived = ensure_product(
        owner, "A4-E2E-ARCHIVED", "a4-e2e-archived", product_type, category, price_rial=50000
    )
    if archived.sale_status != "archived":
        catalog_services.archive_product(actor=owner, product=archived, reason="e2e archive")

    data = {
        "owner_password": "OwnerStrongPass!2026",
        "customer_email": customer.email,
        "customer_password": "CustomerStrongPass!2026",
        "customer2_email": customer2.email,
        "customer2_password": "CustomerStrongPass!2026",
        "shrimp_product": str(shrimp.public_id),
        "shrimp_fa_slug": "fa-a4-e2e-shrimp",
        "shrimp_en_slug": "en-a4-e2e-shrimp",
        "low_product": str(low.public_id),
        "low_fa_slug": "fa-a4-e2e-low",
        "low_en_slug": "en-a4-e2e-low",
        "archived_fa_slug": "fa-a4-e2e-archived",
    }
    if output_path:
        Path(output_path).write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(json.dumps(data))


if __name__ == "__main__":
    main()
