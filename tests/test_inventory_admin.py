"""Inventory staff admin access control and HTTP workflow tests."""

from __future__ import annotations

import uuid

import pytest
from django.test import Client

from apps.l0.audit.models import AuditEvent
from apps.l1.identity.capabilities import can
from apps.l1.identity.models import User
from apps.l1.identity.services import assign_role
from apps.l2.catalog import services as catalog_services
from apps.l2.inventory import services
from apps.l2.inventory.models import StockPool
from tests.helpers import catalog_fixtures


@pytest.fixture
def inventory_manager_user(db, owner_user):
    user = User.objects.create_user(
        email="inventory-manager@example.com",
        password="InventoryStrongPass!2026",
        full_name="Inventory Manager",
        is_staff=True,
    )
    assign_role(
        actor_id=owner_user.public_id,
        user=user,
        role_code="inventory_manager",
        reason="test fixture",
    )
    return user


def _product(owner, sku="SKU-ADM-INV", slug="adm-inv"):
    fx = catalog_fixtures(owner)
    return catalog_services.create_product(
        actor=owner,
        sku=sku,
        product_type=fx["product_type"],
        category=fx["child"],
        translations={
            "fa": {"name": "محصول انبار", "slug": f"fa-{slug}", "description": "توضیح"},
            "en": {"name": "Inventory product", "slug": f"en-{slug}", "description": "Description"},
        },
    )


@pytest.mark.django_db
def test_inventory_admin_permission_matrix(
    owner_user,
    inventory_manager_user,
    content_editor_user,
    customer_user,
):
    product = _product(owner_user)
    manager_client = Client()
    manager_client.force_login(inventory_manager_user)
    owner_client = Client()
    owner_client.force_login(owner_user)
    editor_client = Client()
    editor_client.force_login(content_editor_user)
    customer_client = Client()
    customer_client.force_login(customer_user)
    anonymous = Client()

    assert can(owner_user, "inventory.policy.manage")
    assert can(inventory_manager_user, "inventory.receive")
    assert can(inventory_manager_user, "inventory.adjust")
    assert not can(inventory_manager_user, "inventory.policy.manage")
    assert not can(content_editor_user, "inventory.view")
    assert not can(customer_user, "inventory.view")

    urls = [
        "/admin/inventory/inventoryitem/",
        "/admin/inventory/stockpool/",
        "/admin/inventory/stockunit/",
        "/admin/inventory/stockmovement/",
        "/admin/inventory/stockreservationgroup/",
        "/admin/inventory/stockpool/receive/",
        "/admin/inventory/stockunit/receive/",
    ]
    for url in urls:
        assert owner_client.get(url).status_code == 200, url
        assert manager_client.get(url).status_code == 200, url
        assert editor_client.get(url).status_code == 403, url
    # Customers and anonymous users are redirected to admin login.
    assert customer_client.get("/admin/inventory/stockpool/").status_code == 302
    assert anonymous.get("/admin/inventory/stockpool/").status_code == 302

    # Forged POST from a content editor fails and changes nothing.
    forged = editor_client.post(
        "/admin/inventory/stockpool/receive/",
        {
            "product_public_id": str(product.public_id),
            "readiness_class": "ready_for_sale",
            "quantity": "7",
            "reason": "forged",
        },
    )
    assert forged.status_code == 403
    assert not StockPool.objects.filter(product_id=product.public_id).exists()

    # Model tables are read-only: raw add/change views are denied.
    assert manager_client.get("/admin/inventory/stockpool/add/").status_code == 403
    assert (
        manager_client.post(
            "/admin/inventory/stockpool/add/",
            {"product_id": str(product.public_id), "readiness_class": "ready_for_sale", "on_hand": "99"},
        ).status_code
        == 403
    )

    # Authorized manager receives through the domain service.
    received = manager_client.post(
        "/admin/inventory/stockpool/receive/",
        {
            "product_public_id": str(product.public_id),
            "readiness_class": "ready_for_sale",
            "quantity": "5",
            "location": "Rack A",
            "notes": "staff intake",
            "reason": "Supplier arrival",
            "idempotency_key": "admin-receipt-1",
        },
    )
    assert received.status_code == 302
    pool = StockPool.objects.get(product_id=product.public_id)
    assert pool.on_hand == 5
    assert AuditEvent.objects.filter(
        action="inventory.stock_pool.received",
        actor_id=inventory_manager_user.public_id,
        module="inventory",
    ).exists()

    # Authorized adjustment requires and records a reason and actor.
    adjusted = manager_client.post(
        f"/admin/inventory/stockpool/{pool.pk}/adjust/",
        {
            "quantity_delta": "2",
            "reason": "Count correction",
            "reference_type": "count",
            "reference_id": "sheet-1",
            "idempotency_key": "admin-adjust-1",
        },
    )
    assert adjusted.status_code == 302
    pool.refresh_from_db()
    assert pool.on_hand == 7
    assert (
        AuditEvent.objects.filter(
            action="inventory.stockpool.adjusted", actor_id=inventory_manager_user.public_id
        ).exists()
        or AuditEvent.objects.filter(
            action="inventory.stock.adjusted", actor_id=inventory_manager_user.public_id
        ).exists()
    )

    # A forged adjustment post from the content editor is rejected with no delta.
    forged_adjust = editor_client.post(
        f"/admin/inventory/stockpool/{pool.pk}/adjust/",
        {"quantity_delta": "-3", "reason": "forged adjustment"},
    )
    assert forged_adjust.status_code == 403
    pool.refresh_from_db()
    assert pool.on_hand == 7


@pytest.mark.django_db
def test_inventory_admin_reservation_actions_and_csrf(
    owner_user, inventory_manager_user, content_editor_user
):
    product = _product(owner_user, sku="SKU-ADM-INV2", slug="adm-inv2")
    pool = services.receive_pool_stock(
        actor=owner_user,
        product_public_id=product.public_id,
        readiness_class="ready_for_sale",
        quantity=4,
        reason="seed",
    )
    line_ref = uuid.uuid4()
    group = services.reserve_stock(
        actor=owner_user,
        submission_key=uuid.uuid4(),
        lines=[{"order_line_ref": line_ref, "product_id": str(product.public_id), "quantity": 2}],
        order_ref=uuid.uuid4(),
    )
    manager_client = Client()
    manager_client.force_login(inventory_manager_user)
    group_url = f"/admin/inventory/stockreservationgroup/{group.pk}/change/"
    response = manager_client.get(group_url)
    assert response.status_code == 200
    body = response.content.decode()
    assert "Commit reservation" in body
    assert "Dispatch shipment" in body
    assert "Delivery recorded" not in body  # no dead/fake button text
    assert "ready_for_sale" in body or "Allocations" in body

    # GET on a state-changing action is rejected (403).
    assert manager_client.get(f"/admin/inventory/stockreservationgroup/{group.pk}/commit/").status_code == 403
    # Content editor cannot commit even with a valid POST.
    editor_client = Client()
    editor_client.force_login(content_editor_user)
    assert (
        editor_client.post(
            f"/admin/inventory/stockreservationgroup/{group.pk}/commit/", {"reason": "forged"}
        ).status_code
        == 403
    )
    group.refresh_from_db()
    assert group.status == "active"

    committed = manager_client.post(
        f"/admin/inventory/stockreservationgroup/{group.pk}/commit/", {"reason": "Payment verified"}
    )
    assert committed.status_code == 302
    group.refresh_from_db()
    assert group.status == "committed"
    pool.refresh_from_db()
    assert (pool.on_hand, pool.reserved, pool.committed) == (4, 0, 2)
    assert AuditEvent.objects.filter(
        action="inventory.reservation.committed", actor_id=inventory_manager_user.public_id
    ).exists()

    # Response includes security headers and rendered inventory admin page works in RTL/LTR.
    page = manager_client.get(group_url, HTTP_ACCEPT_LANGUAGE="fa")
    assert page.status_code == 200
    html = page.content.decode()
    assert '<html lang="fa" dir="rtl"' in html or 'dir="rtl"' in html
    assert page.headers.get("Content-Security-Policy")
    en_page = manager_client.get(group_url, HTTP_ACCEPT_LANGUAGE="en")
    assert en_page.status_code == 200
    assert 'dir="ltr"' in en_page.content.decode() or 'lang="en"' in en_page.content.decode()


def test_inventory_admin_reservation_view_permissions_and_idempotency(
    owner_user, inventory_manager_user, content_editor_user
):
    product = _product(owner_user, sku="SKU-ADM-INV3", slug="adm-inv3")
    pool = services.receive_pool_stock(
        actor=owner_user,
        product_public_id=product.public_id,
        readiness_class="ready_for_sale",
        quantity=5,
        reason="seed",
    )
    submission = uuid.uuid4()
    order_ref = uuid.uuid4()
    payload = {
        "submission_key": str(submission),
        "order_ref": str(order_ref),
        "order_line_ref": str(uuid.uuid4()),
        "product_public_id": str(product.public_id),
        "quantity": "2",
        "pool_id": str(pool.pk),
        "reason": "admin reserve workflow",
    }
    manager_client = Client()
    manager_client.force_login(inventory_manager_user)
    editor_client = Client()
    editor_client.force_login(content_editor_user)
    assert manager_client.get("/admin/inventory/stockreservationgroup/reserve/").status_code == 200
    assert editor_client.get("/admin/inventory/stockreservationgroup/reserve/").status_code == 403
    assert (
        editor_client.post("/admin/inventory/stockreservationgroup/reserve/", payload).status_code == 403
    )
    created = manager_client.post("/admin/inventory/stockreservationgroup/reserve/", payload)
    assert created.status_code == 302
    from apps.l2.inventory.models import StockReservationGroup

    groups = list(StockReservationGroup.objects.filter(submission_key=submission))
    assert len(groups) == 1
    assert created.url == f"/admin/inventory/stockreservationgroup/{groups[0].pk}/change/"
    pool.refresh_from_db()
    assert pool.reserved == 2
    # Retrying the identical POST returns the same group and never double reserves.
    retry = manager_client.post("/admin/inventory/stockreservationgroup/reserve/", payload)
    assert retry.status_code == 302
    assert retry.url == created.url
    pool.refresh_from_db()
    assert pool.reserved == 2
    # Conflicting payload with the same submission key shows an error on the form.
    conflict_payload = dict(payload, quantity="3")
    conflict = manager_client.post("/admin/inventory/stockreservationgroup/reserve/", conflict_payload)
    assert conflict.status_code == 200
    assert b"Conflicting" in conflict.content or b"conflict" in conflict.content.lower()
    pool.refresh_from_db()
    assert pool.reserved == 2
    # Over-reservation shows a meaningful conflict and changes nothing.
    over = manager_client.post(
        "/admin/inventory/stockreservationgroup/reserve/",
        dict(payload, submission_key=str(uuid.uuid4()), quantity="100"),
    )
    assert over.status_code == 200
    assert b"Insufficient" in over.content or b"insufficient" in over.content.lower()
    pool.refresh_from_db()
    assert pool.reserved == 2
