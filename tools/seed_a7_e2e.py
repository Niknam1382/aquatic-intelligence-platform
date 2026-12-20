"""Seed deterministic synthetic accounts and a product for the A7 browser E2E run.

Runs against the disposable browser verification database only. Writes local
test account credentials and sentinel values to a JSON file consumed by
tools/a7_browser_check.mjs. Never contains real customer, financial or animal data.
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

from apps.l1.identity.models import MFADevice, RecoveryCode, User  # noqa: E402
from apps.l1.identity.services import assign_role  # noqa: E402
from apps.l2.catalog import services as catalog_services  # noqa: E402
from apps.l2.catalog.models import Category, Product, ProductType  # noqa: E402

PASSWORD = "A7StrongPass!2026"


def ensure_user(email: str, role: str | None, full_name: str, *, staff: bool = False) -> User:
    user, _created = User.objects.get_or_create(
        email=email, defaults={"full_name": full_name, "is_staff": staff}
    )
    changed = False
    if not user.check_password(PASSWORD):
        user.set_password(PASSWORD)
        changed = True
    if user.full_name != full_name or user.is_staff != staff or not user.is_active:
        user.full_name = full_name
        user.is_staff = staff
        user.is_active = True
        changed = True
    if changed:
        user.save()
    if role and not user.role_memberships.filter(role__code=role).exists():
        assign_role(actor_id=None, user=user, role_code=role, reason="A7 e2e seed")
    return user


def ensure_product(owner: User, sku: str = "A7-E2E-SHRIMP", code_suffix: str = "shrimp") -> Product:
    existing = Product.objects.filter(sku=sku).first()
    if existing is not None:
        return existing
    product_type = ProductType.objects.filter(code="a7-e2e-shrimp").first()
    if product_type is None:
        product_type = catalog_services.create_product_type(
            actor=owner,
            code="a7-e2e-shrimp",
            name="A7 E2E Shrimp",
            description="Synthetic product type for A7 browser acceptance",
        )
    root_slug = f"a7-e2e-root-{code_suffix}"
    root = Category.objects.filter(
        translations__language_code="en", translations__slug=root_slug
    ).first()
    if root is None:
        root = catalog_services.create_category(
            actor=owner,
            product_type=product_type,
            sort_order=1,
            is_active=True,
            translations={
                "fa": {"name": "دسته آزمایشی A7", "slug": f"{root_slug}-fa", "description": "آزمایشی"},
                "en": {"name": "A7 E2E Root", "slug": root_slug, "description": "Synthetic"},
            },
        )
    child_slug = f"a7-e2e-child-{code_suffix}"
    child = Category.objects.filter(
        translations__language_code="en", translations__slug=child_slug
    ).first()
    if child is None:
        child = catalog_services.create_category(
            actor=owner,
            parent=root,
            product_type=product_type,
            sort_order=1,
            is_active=True,
            translations={
                "fa": {"name": "زیردسته A7", "slug": f"{child_slug}-fa", "description": "آزمایشی"},
                "en": {"name": "A7 E2E Child", "slug": child_slug, "description": "Synthetic"},
            },
        )
    product = catalog_services.create_product(
        actor=owner,
        sku=sku,
        product_type=product_type,
        category=child,
        translations={
            "fa": {
                "name": f"محصول آزمایشی A7 {code_suffix}",
                "slug": f"a7-e2e-{code_suffix}-fa",
                "short_description": "محصول آزمایشی",
                "description": "محصول آزمایشی برای پذیرش A7",
            },
            "en": {
                "name": f"A7 E2E {code_suffix}",
                "slug": f"a7-e2e-{code_suffix}-en",
                "short_description": "Synthetic product",
                "description": "Synthetic product for A7 acceptance",
            },
        },
    )
    catalog_services.publish_product(actor=owner, product=product)
    return Product.objects.get(pk=product.pk)


def main() -> None:
    owner = ensure_user("a7-owner@example.com", "owner", "A7 Owner", staff=True)
    # Fresh deterministic MFA enrollment on each browser run.
    MFADevice.objects.filter(user=owner).delete()
    RecoveryCode.objects.filter(user=owner).delete()
    ensure_user("a7-admin@example.com", "administrator", "A7 Administrator", staff=True)
    ensure_user("a7-support@example.com", "support", "A7 Support", staff=True)
    ensure_user("a7-accountant@example.com", "accountant", "A7 Accountant", staff=True)
    ensure_user("a7-customer@example.com", None, "A7 Customer")
    ensure_user("a7-other@example.com", None, "A7 Other Customer")
    product = ensure_product(owner, "A7-E2E-SHRIMP", "shrimp")
    breeding_product = ensure_product(owner, "A7-E2E-BREED", "breed")
    seed = {
        "owner_email": "a7-owner@example.com",
        "admin_email": "a7-admin@example.com",
        "support_email": "a7-support@example.com",
        "accountant_email": "a7-accountant@example.com",
        "customer_email": "a7-customer@example.com",
        "other_email": "a7-other@example.com",
        "password": PASSWORD,
        "owner_password": PASSWORD,
        "support_password": PASSWORD,
        "accountant_password": PASSWORD,
        "customer_password": PASSWORD,
        "other_password": PASSWORD,
        "product_public_id": str(product.public_id),
        "breeding_product_public_id": str(breeding_product.public_id),
        "sentinels": {
            "supplier": "SUPPLIER-SECRET-A7-4411",
            "supplier_price": "987654321",
            "internal_note": "PRIVATE-INTERNAL-NOTE-A7-5522",
            "internal_observation": "INTERNAL-HEALTH-OBS-A7-6633",
            "public_observation": "PUBLIC-HEALTH-OBS-A7-7744",
            "evidence_filename": "evidence-private-a7.png",
            "private_identifier": "PRIVATE-COST-998877",
        },
    }
    out = sys.argv[1] if len(sys.argv) > 1 else "a7-e2e-seed.json"
    Path(out).write_text(json.dumps(seed, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"seed_file": out, "product_public_id": seed["product_public_id"]}))


if __name__ == "__main__":
    main()
