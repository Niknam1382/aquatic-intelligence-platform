"""Seed accounts and catalog products for the A3 inventory browser workflow.

Runs against a disposable development database (aip_e2e). Writes the product
UUIDs and credentials to a JSON file for tools/inventory_browser_check.mjs.
"""

from __future__ import annotations

import json
import os
import sys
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


def ensure_manager(owner: User) -> User:
    manager, created = User.objects.get_or_create(
        email="inventory-manager@example.com",
        defaults={"full_name": "Inventory Manager", "is_staff": True},
    )
    if created or not manager.check_password("InventoryStrongPass!2026"):
        manager.set_password("InventoryStrongPass!2026")
        manager.is_staff = True
        manager.is_active = True
        manager.save()
    if not manager.role_memberships.filter(role__code="inventory_manager").exists():
        assign_role(
            actor_id=owner.public_id,
            user=manager,
            role_code="inventory_manager",
            reason="e2e seed",
        )
    return manager


def ensure_editor(owner: User) -> User:
    editor, created = User.objects.get_or_create(
        email="editor@example.com",
        defaults={"full_name": "Content Editor", "is_staff": True},
    )
    if created or not editor.check_password("EditorStrongPass!2026"):
        editor.set_password("EditorStrongPass!2026")
        editor.is_staff = True
        editor.is_active = True
        editor.save()
    if not editor.role_memberships.filter(role__code="content_editor").exists():
        assign_role(
            actor_id=owner.public_id,
            user=editor,
            role_code="content_editor",
            reason="e2e seed",
        )
    return editor


def ensure_customer() -> User:
    customer, created = User.objects.get_or_create(
        email="customer@example.com", defaults={"full_name": "Customer"}
    )
    if created or not customer.check_password("CustomerStrongPass!2026"):
        customer.set_password("CustomerStrongPass!2026")
        customer.is_staff = False
        customer.is_active = True
        customer.save()
    return customer


def ensure_product(owner: User, sku: str, slug: str, product_type, category) -> Product:
    product = Product.objects.filter(sku=sku).first()
    if product is not None:
        return product
    return catalog_services.create_product(
        actor=owner,
        sku=sku,
        product_type=product_type,
        category=category,
        translations={
            "fa": {"name": f"محصول {slug}", "slug": f"fa-{slug}", "description": "توضیح آزمایشی"},
            "en": {"name": f"Product {slug}", "slug": f"en-{slug}", "description": "Test product"},
        },
    )


def main() -> None:
    output_path = sys.argv[1] if len(sys.argv) > 1 else ""
    owner = ensure_owner()
    manager = ensure_manager(owner)
    ensure_editor(owner)
    ensure_customer()

    product_type = ProductType.objects.filter(code="shrimp").first()
    if product_type is None:
        product_type = catalog_services.create_product_type(
            actor=owner, code="shrimp", name="Shrimp", description="Caridina and Neocaridina shrimp"
        )
    category = Category.objects.filter(
        translations__language_code="fa", translations__slug="a3-e2e"
    ).first()
    if category is None:
        category = catalog_services.create_category(
            actor=owner,
            product_type=product_type,
            sort_order=1,
            is_active=True,
            translations={
                "fa": {"name": "دسته آزمایشی", "slug": "a3-e2e", "description": "دسته آزمایشی"},
                "en": {"name": "E2E category", "slug": "a3-e2e-en", "description": "E2E category"},
            },
        )
    grouped = ensure_product(owner, "A3-E2E-SHRIMP", "a3-e2e-shrimp", product_type, category)
    individual = ensure_product(owner, "A3-E2E-BETTA", "a3-e2e-betta", product_type, category)
    data = {
        "owner_password": "OwnerStrongPass!2026",
        "manager_email": manager.email,
        "manager_password": "InventoryStrongPass!2026",
        "editor_email": "editor@example.com",
        "editor_password": "EditorStrongPass!2026",
        "customer_email": "customer@example.com",
        "customer_password": "CustomerStrongPass!2026",
        "grouped_product": str(grouped.public_id),
        "unit_product": str(individual.public_id),
    }
    if output_path:
        Path(output_path).write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(json.dumps(data))


if __name__ == "__main__":
    main()
