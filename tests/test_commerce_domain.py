"""A4 commerce domain, orchestration, payment invariants, and DB guards."""

from __future__ import annotations

import uuid
from datetime import date, timedelta

import pytest
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.test import override_settings
from django.utils import timezone

from apps.l0.core.errors import (
    AppError,
    ConflictError,
    PermissionDeniedError,
    UnavailableError,
    ValidationError,
)
from apps.l0.jobs import outbox
from apps.l0.jobs.models import OutboxEvent
from apps.l1.identity import capabilities as caps
from apps.l1.identity.models import User
from apps.l1.identity.services import assign_role
from apps.l2.catalog import services as catalog_services
from apps.l2.catalog.models import Product
from apps.l2.inventory import services as inventory_services
from apps.l2.inventory.models import InventoryShortfall, StockReservationGroup
from apps.l2.orders import services as order_services
from apps.l2.orders.models import Order, OrderStatusHistory
from apps.l2.payments import gateways
from apps.l2.payments import services as payment_services
from apps.l2.payments.models import (
    ATTEMPT_AMOUNT_MISMATCH,
    ATTEMPT_CAPTURED,
    ATTEMPT_FAILED,
    ATTEMPT_REDIRECTED,
    ATTEMPT_UNKNOWN,
    PaymentAttempt,
    PaymentIntent,
    PaymentProvider,
    PaymentReconciliationIssue,
    PaymentSettlement,
)
from apps.l3.cart import queries as cart_queries
from apps.l3.cart import services as cart_services
from apps.l3.checkout import services as checkout_services
from tests.helpers import catalog_fixtures

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _commerce_settings(settings):
    settings.AIP_COMMERCE_CHECKOUT_ENABLED = True
    settings.AIP_PAYMENT_TEST_ADAPTER_ENABLED = True
    gateways.reset_test_scenarios()
    payment_services.ensure_test_provider(enabled=True)
    yield
    gateways.reset_test_scenarios()


def _product(owner, sku: str, slug: str, *, price: int = 250000) -> Product:
    fx = catalog_fixtures(owner)
    product = catalog_services.create_product(
        actor=owner,
        sku=sku,
        product_type=fx["product_type"],
        category=fx["child"],
        price_amount_rial=price,
        translations={
            "fa": {"name": f"محصول {slug}", "slug": f"fa-{slug}", "description": "توضیح"},
            "en": {"name": f"Product {slug}", "slug": f"en-{slug}", "description": "Description"},
        },
    )
    return catalog_services.publish_product(actor=owner, product=product)


def _stock(owner, product: Product, quantity: int = 10):
    return inventory_services.receive_pool_stock(
        actor=owner,
        product_public_id=product.public_id,
        readiness_class="ready_for_sale",
        quantity=quantity,
        reason="test seed",
        idempotency_key=str(uuid.uuid4()),
    )


def _cart_and_order(customer, product: Product, quantity: int = 2, *, key=None):
    cart_services.add_item(customer.public_id, product.public_id, quantity)
    key = key or uuid.uuid4()
    result = checkout_services.submit(customer, key)
    return key, result


def _new_customer(email: str = "customer2@example.com"):
    return User.objects.create_user(
        email=email, password="CustomerStrongPass!2026", full_name="Customer Two"
    )


def _order_manager(owner):
    user = User.objects.create_user(
        email="ordermgr@example.com",
        password="OrderMgrStrongPass!2026",
        full_name="Order Manager",
        is_staff=True,
    )
    assign_role(actor_id=owner.public_id, user=user, role_code="order_manager", reason="test")
    return user


def _accountant(owner):
    user = User.objects.create_user(
        email="accountant@example.com",
        password="AccountantStrongPass!2026",
        full_name="Accountant",
        is_staff=True,
    )
    assign_role(actor_id=owner.public_id, user=user, role_code="accountant", reason="test")
    return user


def test_full_test_commerce_workflow(owner_user, customer_user):
    product = _product(owner_user, "SKU-C-FLOW", "flow")
    pool = _stock(owner_user, product, 5)
    assert Order.objects.count() == 0

    cart_services.add_item(customer_user.public_id, product.public_id, 1)
    # Cart never reserves stock.
    pool.refresh_from_db()
    assert pool.reserved == 0 and pool.available == 5
    cart_services.update_quantity(customer_user.public_id, product.public_id, 3)
    cart_view = cart_queries.cart_view(customer_user.public_id, language="fa")
    assert cart_view["lines"][0]["quantity"] == 3
    assert cart_view["subtotal_rial"] == 750000
    assert cart_view["show_totals"] is True and cart_view["can_checkout"] is True
    assert cart_view["lines"][0]["available"] is True

    key = uuid.uuid4()
    result = checkout_services.submit(customer_user, key)
    order = result.order
    assert result.created is True
    assert order.total_rial == 750000 and order.currency_code == "IRR"
    assert order.financial_status == "unpaid" and order.stock_status == "reserved"
    assert order.customer_ref == customer_user.public_id
    assert order.lines.count() == 1
    line = order.lines.first()
    assert line.quantity == 3 and line.unit_price_rial == 250000 and line.line_total_rial == 750000
    assert line.product_id == product.public_id and line.sku == "SKU-C-FLOW"
    assert result.reservation_group is not None
    assert result.reservation_group.order_ref == order.public_id
    assert result.intent is not None
    assert result.intent.amount_rial == 750000 and result.intent.currency_code == "IRR"
    assert PaymentAttempt.objects.filter(intent=result.intent).count() == 0
    assert OutboxEvent.objects.filter(event_type="checkout.completed").count() == 1
    pool.refresh_from_db()
    assert (pool.on_hand, pool.reserved, pool.committed, pool.available) == (5, 3, 0, 2)
    # Cart converted: new active cart is empty.
    assert cart_services.get_or_create_cart(customer_user.public_id).lines.count() == 0
    # Duplicate checkout submission returns the same logical result.
    again = checkout_services.submit(customer_user, key)
    assert again.created is False and again.order.pk == order.pk
    assert Order.objects.count() == 1
    assert StockReservationGroup.objects.count() == 1
    assert PaymentIntent.objects.count() == 1
    assert OutboxEvent.objects.filter(event_type="checkout.completed").count() == 1

    # Snapshot immutability when catalog price changes later.
    catalog_services.update_product(actor=owner_user, product=product, price_amount_rial=990000)
    line.refresh_from_db()
    order.refresh_from_db()
    assert line.unit_price_rial == 250000 and order.total_rial == 750000

    # Initiate through the sole owner service.
    request_id = str(uuid.uuid4())
    initiation = payment_services.initiate(result.intent.public_id, request_id)
    attempt = initiation.attempt
    assert initiation.created is True and attempt.status == ATTEMPT_REDIRECTED
    assert attempt.provider_code == "test" and attempt.provider_reference
    assert PaymentAttempt.objects.filter(intent=result.intent).count() == 1
    repeated = payment_services.initiate(result.intent.public_id, request_id)
    assert repeated.created is False and repeated.attempt.pk == attempt.pk
    duplicate_click = payment_services.initiate(result.intent.public_id, uuid.uuid4())
    assert duplicate_click.created is False and duplicate_click.blocked is True
    assert duplicate_click.attempt.pk == attempt.pk
    held_group = StockReservationGroup.objects.get(order_ref=order.public_id)
    assert held_group.payment_hold_reason == "unresolved_attempt"

    # Callback alone (with verification evidence OK) triggers server verification.
    callback = payment_services.handle_callback(
        "test", result.intent.public_id, {"Authority": attempt.provider_reference, "Status": "OK"}
    )
    assert callback["outcome"] == "captured"
    order.refresh_from_db()
    attempt.refresh_from_db()
    result.intent.refresh_from_db()
    assert order.financial_status == "paid" and order.paid_at is not None
    assert order.stock_status == "committed"
    assert order.payment_ref == attempt.public_id
    assert order.captured_amount_rial == 750000
    assert attempt.status == ATTEMPT_CAPTURED and attempt.captured_amount_rial == 750000
    assert result.intent.status == "captured" and result.intent.captured_at is not None
    pool.refresh_from_db()
    assert (pool.on_hand, pool.reserved, pool.committed, pool.available) == (5, 0, 3, 2)
    group = StockReservationGroup.objects.get(order_ref=order.public_id)
    assert group.status == "committed"
    assert group.payment_hold_reason == "captured_awaiting_commit"
    assert OutboxEvent.objects.filter(event_type="payment.captured").count() == 1
    assert OutboxEvent.objects.filter(event_type="order.paid").count() == 1
    # Duplicate callback is idempotent and does not double-capture.
    duplicate = payment_services.handle_callback(
        "test", result.intent.public_id, {"Authority": attempt.provider_reference, "Status": "OK"}
    )
    assert duplicate["outcome"] == "captured"
    assert PaymentAttempt.objects.filter(intent=result.intent).count() == 1
    assert OutboxEvent.objects.filter(event_type="payment.captured").count() == 1
    # Fulfilment is idempotent.
    assert payment_services.fulfil_captured(order.public_id)["idempotent"] is True
    # No accounting/revenue tables or journal in A4.
    assert not hasattr(payment_services, "post_revenue")


def test_conflicting_idempotency_key_reuse_is_rejected(owner_user, customer_user):
    product = _product(owner_user, "SKU-C-IDEM", "idem")
    _stock(owner_user, product, 9)
    key, _result = _cart_and_order(customer_user, product, 1)
    cart_services.add_item(customer_user.public_id, product.public_id, 2)
    with pytest.raises(ConflictError):
        checkout_services.submit(customer_user, key)
    # Different customer reusing the same key is also rejected.
    other = _new_customer()
    cart_services.add_item(other.public_id, product.public_id, 1)
    with pytest.raises(ConflictError):
        checkout_services.submit(other, key)
    assert Order.objects.count() == 1


def test_checkout_rollback_leaves_no_partial_writes(owner_user, customer_user):
    product = _product(owner_user, "SKU-C-ROLL", "roll")
    pool = _stock(owner_user, product, 4)
    cart_services.add_item(customer_user.public_id, product.public_id, 2)
    # Disable provider so intent creation fails after reservation is inserted.
    PaymentProvider.objects.filter(code="test").update(enabled=False)
    with pytest.raises(UnavailableError):
        checkout_services.submit(customer_user, uuid.uuid4())
    pool.refresh_from_db()
    assert pool.reserved == 0 and pool.available == 4
    assert Order.objects.count() == 0
    assert StockReservationGroup.objects.count() == 0
    assert PaymentIntent.objects.count() == 0
    assert OutboxEvent.objects.filter(event_type="checkout.completed").count() == 0
    assert OutboxEvent.objects.filter(event_type="checkout.failed").count() == 1
    # Customer cart is still usable after the failure.
    assert cart_queries.cart_view(customer_user.public_id)["lines"][0]["quantity"] == 2


def test_cart_rejects_invalid_inputs_and_unpublished_products(owner_user, customer_user):
    product = _product(owner_user, "SKU-C-CART", "cart")
    with pytest.raises(ValidationError):
        cart_services.add_item(customer_user.public_id, uuid.uuid4(), 1)
    with pytest.raises(ValidationError):
        cart_services.add_item(customer_user.public_id, product.public_id, 0)
    with pytest.raises(ValidationError):
        cart_services.add_item(customer_user.public_id, product.public_id, 100)
    # Product with no price cannot enter cart.
    fx = catalog_fixtures(owner_user)
    unpriced = catalog_services.create_product(
        actor=owner_user,
        sku="SKU-C-NOPRICE",
        product_type=fx["product_type"],
        category=fx["child"],
        translations={
            "fa": {"name": "بدون قیمت", "slug": "fa-noprice", "description": "توضیح"},
            "en": {"name": "No price", "slug": "en-noprice", "description": "Description"},
        },
    )
    catalog_services.publish_product(actor=owner_user, product=unpriced)
    with pytest.raises(ValidationError):
        cart_services.add_item(customer_user.public_id, unpriced.public_id, 1)
    # Add then unpublish: line becomes blocked and checkout is refused.
    _stock(owner_user, product, 5)
    cart_services.add_item(customer_user.public_id, product.public_id, 1)
    catalog_services.unpublish_product(actor=owner_user, product=product, reason="test")
    view = cart_queries.cart_view(customer_user.public_id)
    assert view["can_checkout"] is False and len(view["blockers"]) == 1
    with pytest.raises(ValidationError):
        checkout_services.submit(customer_user, uuid.uuid4())
    assert Order.objects.count() == 0


def test_checkout_disabled_hides_totals_and_blocks_submission(owner_user, customer_user, settings):
    product = _product(owner_user, "SKU-C-OFF", "off")
    _stock(owner_user, product, 3)
    cart_services.add_item(customer_user.public_id, product.public_id, 1)
    settings.AIP_COMMERCE_CHECKOUT_ENABLED = False
    view = cart_queries.cart_view(customer_user.public_id)
    assert view["show_totals"] is False and view["can_checkout"] is False
    with pytest.raises(UnavailableError):
        checkout_services.submit(customer_user, uuid.uuid4())


def test_unverified_callback_cannot_mark_order_paid(owner_user, customer_user):
    product = _product(owner_user, "SKU-C-CB", "cb")
    _stock(owner_user, product, 5)
    _, result = _cart_and_order(customer_user, product, 1)
    attempt = payment_services.initiate(result.intent.public_id, uuid.uuid4()).attempt
    gateways.set_verify_scenario(attempt.provider_reference, "timeout")
    outcome = payment_services.handle_callback(
        "test", result.intent.public_id, {"Authority": attempt.provider_reference, "Status": "OK"}
    )
    assert outcome["outcome"] == "unknown"
    result.order.refresh_from_db()
    attempt.refresh_from_db()
    result.intent.refresh_from_db()
    assert result.order.financial_status == "unpaid"
    assert attempt.status == ATTEMPT_UNKNOWN and result.intent.status == "unresolved"
    # Callback with wrong authority is rejected and changes nothing.
    rejected = payment_services.handle_callback(
        "test", result.intent.public_id, {"Authority": "FORGED", "Status": "OK"}
    )
    assert rejected["outcome"] == "rejected"
    # A new independent attempt is blocked while unresolved.
    blocked = payment_services.initiate(result.intent.public_id, uuid.uuid4())
    assert blocked.created is False and blocked.blocked is True
    # Later verification with real evidence captures once.
    gateways.set_verify_scenario(attempt.provider_reference, "success")
    verified = payment_services.verify_attempt(attempt.public_id, actor=owner_user)
    assert verified["outcome"] == "captured"
    result.order.refresh_from_db()
    result.intent.refresh_from_db()
    assert result.order.financial_status == "paid"
    assert result.intent.status == "captured"


def test_timeout_initiation_is_unknown_and_reconciled_later(owner_user, customer_user):
    product = _product(owner_user, "SKU-C-TO", "timeout")
    _stock(owner_user, product, 5)
    cart_services.add_item(customer_user.public_id, product.public_id, 1)
    submission = uuid.uuid4()
    # Predict order_ref by using timeout scenario keyed on product? Use scenario in provider config.
    PaymentProvider.objects.filter(code="test").update(
        config={"create_scenario": "timeout", "verify_scenario": "success"}
    )
    result = checkout_services.submit(customer_user, submission)
    initiation = payment_services.initiate(result.intent.public_id, uuid.uuid4())
    attempt = initiation.attempt
    assert initiation.created is True and initiation.blocked is True
    assert attempt.status == ATTEMPT_UNKNOWN and attempt.provider_reference is None
    assert OutboxEvent.objects.filter(event_type="payment.unknown").count() == 1
    # Retry does not create a new attempt.
    retry = payment_services.initiate(result.intent.public_id, uuid.uuid4())
    assert retry.created is False and retry.attempt.pk == attempt.pk
    assert PaymentAttempt.objects.filter(intent=result.intent).count() == 1
    # Staff resolution requires evidence and capability; resolved_refunded is not available.
    with pytest.raises(UnavailableError):
        payment_services.resolve_attempt(
            attempt.public_id,
            resolution="resolved_refunded",
            actor=owner_user,
            reason="refund request",
        )
    editor = User.objects.create_user(
        email="editor2@example.com", password="EditorStrongPass!2026", full_name="Editor", is_staff=True
    )
    assign_role(actor_id=owner_user.public_id, user=editor, role_code="content_editor", reason="test")
    with pytest.raises(PermissionDeniedError):
        payment_services.resolve_attempt(
            attempt.public_id,
            resolution="resolved_not_paid",
            actor=editor,
            reason="no permission",
        )
    resolved = payment_services.resolve_attempt(
        attempt.public_id,
        resolution="resolved_not_paid",
        actor=owner_user,
        reason="provider confirms no payment",
        evidence_ref="EVID-1",
    )
    assert resolved["outcome"] == "resolved_not_paid"
    attempt.refresh_from_db()
    result.intent.refresh_from_db()
    assert attempt.status == ATTEMPT_FAILED and result.intent.status == "failed"
    # A new attempt can now be initiated; it must be a new attempt_no.
    PaymentProvider.objects.filter(code="test").update(
        config={"create_scenario": "accept", "verify_scenario": "success"}
    )
    second = payment_services.initiate(result.intent.public_id, uuid.uuid4())
    assert second.created is True and second.attempt.attempt_no == 2
    assert second.attempt.status == ATTEMPT_REDIRECTED


def test_callback_timeout_then_reconcile_pending_captures(owner_user, customer_user):
    product = _product(owner_user, "SKU-C-REC", "reconcile")
    _stock(owner_user, product, 4)
    _, result = _cart_and_order(customer_user, product, 2)
    attempt = payment_services.initiate(result.intent.public_id, uuid.uuid4()).attempt
    gateways.set_verify_scenario(attempt.provider_reference, "timeout")
    payload = {"Authority": attempt.provider_reference, "Status": "OK"}
    first = payment_services.handle_callback("test", result.intent.public_id, payload)
    assert first["outcome"] == "unknown"
    result.order.refresh_from_db()
    assert result.order.financial_status == "unpaid"
    # Reconciliation task queries provider and captures once.
    gateways.set_query_scenario(attempt.provider_reference, "verified")
    stats = payment_services.reconcile_pending()
    assert stats.get("captured", 0) >= 1
    result.order.refresh_from_db()
    attempt.refresh_from_db()
    result.intent.refresh_from_db()
    assert attempt.status == ATTEMPT_CAPTURED
    assert result.intent.status == "captured"
    assert result.order.financial_status == "paid"
    # Running reconciliation again is idempotent.
    payment_services.reconcile_pending()
    assert OutboxEvent.objects.filter(event_type="payment.captured").count() == 1


def test_amount_mismatch_and_wrong_reference_block_capture(owner_user, customer_user):
    product = _product(owner_user, "SKU-C-MM", "mismatch")
    _stock(owner_user, product, 6)
    _, result = _cart_and_order(customer_user, product, 1)
    attempt = payment_services.initiate(result.intent.public_id, uuid.uuid4()).attempt
    gateways.set_verify_scenario(attempt.provider_reference, "wrong_amount_verified")
    callback = payment_services.handle_callback(
        "test", result.intent.public_id, {"Authority": attempt.provider_reference, "Status": "OK"}
    )
    assert callback["outcome"] == "amount_mismatch"
    result.order.refresh_from_db()
    attempt.refresh_from_db()
    result.intent.refresh_from_db()
    assert result.order.financial_status == "unpaid"
    assert attempt.status == ATTEMPT_AMOUNT_MISMATCH
    assert result.intent.status == "unresolved"
    issue = PaymentReconciliationIssue.objects.get(intent=result.intent)
    assert issue.kind == "verification_correlation_failed" and issue.status == "open"
    # No independent new attempt can bypass the unresolved mismatch.
    blocked = payment_services.initiate(result.intent.public_id, uuid.uuid4())
    assert blocked.created is False and blocked.blocked is True
    assert PaymentAttempt.objects.filter(intent=result.intent, status=ATTEMPT_CAPTURED).count() == 0
    # Wrong reference is also rejected.
    product2 = _product(owner_user, "SKU-C-MM2", "mismatch2")
    _stock(owner_user, product2, 3)
    _, result2 = _cart_and_order(customer_user, product2, 1)
    attempt2 = payment_services.initiate(result2.intent.public_id, uuid.uuid4()).attempt
    gateways.set_verify_scenario(attempt2.provider_reference, "wrong_reference")
    cb2 = payment_services.handle_callback(
        "test", result2.intent.public_id, {"Authority": attempt2.provider_reference, "Status": "OK"}
    )
    assert cb2["outcome"] == "amount_mismatch"
    result2.order.refresh_from_db()
    assert result2.order.financial_status == "unpaid"


def test_mandatory_capture_preserved_when_stock_commit_shortfall(owner_user, customer_user):
    """Capture step 3a remains even when step 3b commitment hits a shortfall."""
    product = _product(owner_user, "SKU-C-SHORT", "shortfall")
    pool = _stock(owner_user, product, 5)
    _, result = _cart_and_order(customer_user, product, 3)
    order = result.order
    attempt = payment_services.initiate(result.intent.public_id, uuid.uuid4()).attempt
    # Real inventory conflict: reservation is released before commitment.
    inventory_services.release_reservation(
        actor=owner_user, order_ref=order.public_id, reason="forced expiry before commit"
    )
    gateways.set_verify_scenario(attempt.provider_reference, "success")
    verified = payment_services.verify_attempt(attempt.public_id, actor=owner_user)
    assert verified["outcome"] == "captured"
    assert verified["fulfilment"]["outcome"] == "needs_stock_resolution"
    order.refresh_from_db()
    attempt.refresh_from_db()
    result.intent.refresh_from_db()
    group = StockReservationGroup.objects.get(order_ref=order.public_id)
    assert order.financial_status == "paid" and order.paid_at is not None
    assert order.stock_status == "needs_stock_resolution"
    assert order.captured_amount_rial == 750000
    assert attempt.status == ATTEMPT_CAPTURED and attempt.captured_amount_rial == 750000
    assert result.intent.status == "captured"
    assert group.status == "released"
    shortfall = InventoryShortfall.objects.get(order_ref=order.public_id)
    assert shortfall.requested_quantity == 3
    issue = PaymentReconciliationIssue.objects.get(
        intent=result.intent, kind="stock_shortfall_after_capture", status="open"
    )
    assert issue.priority == "high"
    pool.refresh_from_db()
    assert (pool.on_hand, pool.reserved, pool.committed) == (5, 0, 0)
    assert OutboxEvent.objects.filter(event_type="order.paid").count() == 1
    assert OutboxEvent.objects.filter(event_type="payment.captured").count() == 1
    # No fake refund is recorded.
    assert PaymentSettlement.objects.count() == 0
    with pytest.raises(AppError):
        payment_services.resolve_attempt(
            attempt.public_id,
            resolution="resolved_refunded",
            actor=owner_user,
            reason="do not fabricate",
        )


def test_settlement_recorded_once_and_authorization(owner_user, content_editor_user, customer_user):
    with pytest.raises(PermissionDeniedError):
        payment_services.record_settlement(
            provider_code="test",
            settlement_reference="STL-1",
            settlement_date=date(2026, 12, 17),
            gross_amount_rial=100000,
            fee_amount_rial=5000,
            actor=content_editor_user,
        )
    with pytest.raises(PermissionDeniedError):
        payment_services.record_settlement(
            provider_code="test",
            settlement_reference="STL-1",
            settlement_date=date(2026, 12, 17),
            gross_amount_rial=100000,
            fee_amount_rial=5000,
            actor=customer_user,
        )
    settlement = payment_services.record_settlement(
        provider_code="test",
        settlement_reference="STL-1",
        settlement_date=date(2026, 12, 17),
        gross_amount_rial=100000,
        fee_amount_rial=5000,
        actor=owner_user,
    )
    assert settlement.net_amount_rial == 95000 and settlement.currency_code == "IRR"
    same = payment_services.record_settlement(
        provider_code="test",
        settlement_reference="STL-1",
        settlement_date=date(2026, 12, 17),
        gross_amount_rial=100000,
        fee_amount_rial=5000,
        actor=owner_user,
    )
    assert same.pk == settlement.pk
    assert OutboxEvent.objects.filter(event_type="settlement.recorded").count() == 1
    with pytest.raises(ConflictError):
        payment_services.record_settlement(
            provider_code="test",
            settlement_reference="STL-1",
            settlement_date=date(2026, 12, 17),
            gross_amount_rial=120000,
            fee_amount_rial=0,
            actor=owner_user,
        )
    with pytest.raises(ValidationError):
        payment_services.record_settlement(
            provider_code="test",
            settlement_reference="STL-2",
            settlement_date=date(2026, 12, 17),
            gross_amount_rial=100000,
            fee_amount_rial=0,
            currency_code="IRT",
            actor=owner_user,
        )


def test_provider_toggle_and_production_gates(owner_user, content_editor_user, settings):
    with pytest.raises(PermissionDeniedError):
        payment_services.toggle_provider("test", enabled=False, actor=content_editor_user)
    provider = payment_services.toggle_provider("test", enabled=False, actor=owner_user, reason="test")
    assert provider.enabled is False
    with pytest.raises(UnavailableError):
        payment_services.select_provider()
    payment_services.toggle_provider("test", enabled=True, actor=owner_user, reason="test")
    # Zarinpal remains intentionally disabled (ODD-28).
    with pytest.raises(UnavailableError):
        gateways.get_gateway("zarinpal")
    # Test adapter unavailable outside TESTING/DEBUG or when flag is off.
    settings.AIP_PAYMENT_TEST_ADAPTER_ENABLED = False
    with pytest.raises(AppError):
        gateways.get_gateway("test")
    with pytest.raises(UnavailableError):
        payment_services.ensure_test_provider(enabled=True)
    with (
        override_settings(AIP_PAYMENT_TEST_ADAPTER_ENABLED=True, TESTING=False, DEBUG=False),
        pytest.raises(AppError),
    ):
        gateways.get_gateway("test")


def test_role_capabilities_matrix(owner_user, customer_user, content_editor_user):
    order_manager = _order_manager(owner_user)
    accountant = _accountant(owner_user)
    assert caps.can(order_manager, "orders.view") and caps.can(order_manager, "orders.manage")
    assert caps.can(order_manager, "payments.view") and caps.can(order_manager, "payments.reconcile")
    assert not caps.can(order_manager, "payments.settlement.manage")
    assert not caps.can(order_manager, "payments.provider.manage")
    assert not caps.can(accountant, "payments.reconcile")
    assert not caps.can(accountant, "payments.settlement.manage")
    assert not caps.can(accountant, "payments.provider.manage")
    assert not caps.can(accountant, "orders.manage")
    assert not caps.can(content_editor_user, "orders.view")
    assert not caps.can(content_editor_user, "payments.view")
    assert not caps.can(customer_user, "orders.view")
    assert not caps.can(customer_user, "payments.reconcile")


def test_database_triggers_and_constraints_guard_commerce_facts(owner_user, customer_user):
    product = _product(owner_user, "SKU-C-DB", "dbguard")
    _stock(owner_user, product, 3)
    _, result = _cart_and_order(customer_user, product, 1)
    order = result.order
    line = order.lines.first()
    # Order physical delete is blocked.
    with pytest.raises(DatabaseError), transaction.atomic():
        Order.objects.filter(pk=order.pk).delete()
    # Order snapshot fields are immutable.
    with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("UPDATE orders_order SET total_rial = total_rial + 10 WHERE id = %s", [order.pk])
    # Financial status cannot regress from paid to unpaid.
    attempt = payment_services.initiate(result.intent.public_id, uuid.uuid4()).attempt
    payment_services.handle_callback(
        "test", result.intent.public_id, {"Authority": attempt.provider_reference, "Status": "OK"}
    )
    order.refresh_from_db()
    assert order.financial_status == "paid"
    with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
        cursor.execute(
            "UPDATE orders_order SET financial_status = 'unpaid' WHERE id = %s", [order.pk]
        )
    # OrderLine is immutable and append-only history rejects update/delete.
    with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("UPDATE orders_orderline SET quantity = 99 WHERE id = %s", [line.pk])
    history = OrderStatusHistory.objects.filter(order=order).first()
    assert history is not None
    with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("DELETE FROM orders_orderstatushistory WHERE id = %s", [history.pk])
    # Payment rows cannot be deleted.
    with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("DELETE FROM payments_paymentattempt WHERE public_id = %s", [attempt.public_id])
    with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
        cursor.execute(
            "UPDATE payments_paymentattempt SET amount_rial = 1 WHERE public_id = %s",
            [attempt.public_id],
        )
    # Captured attempt cannot leave captured except reversed.
    with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
        cursor.execute(
            "UPDATE payments_paymentattempt SET status = 'failed' WHERE public_id = %s",
            [attempt.public_id],
        )
    # Partial unique index: only one unresolved attempt per intent.
    result.intent.refresh_from_db()
    # Duplicate intent for same order is rejected by unique order_ref.
    with pytest.raises(IntegrityError), transaction.atomic():
        PaymentIntent.objects.create(
            order_ref=order.public_id,
            amount_rial=order.total_rial,
            idempotency_key="intent:dup",
            provider_code="test",
        )
    # Settlement fact cannot be deleted; net formula and currency constraints hold.
    settlement = payment_services.record_settlement(
        provider_code="test",
        settlement_reference="STL-DB",
        settlement_date=date(2026, 12, 17),
        gross_amount_rial=50000,
        fee_amount_rial=1000,
        actor=owner_user,
    )
    with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("DELETE FROM payments_paymentsettlement WHERE id = %s", [settlement.pk])
    with pytest.raises(IntegrityError), transaction.atomic():
        PaymentSettlement.objects.create(
            provider_code="test",
            settlement_reference="STL-BAD",
            settlement_date=date(2026, 12, 17),
            gross_amount_rial=1000,
            fee_amount_rial=0,
            net_amount_rial=900,
            currency_code="IRR",
        )
    assert PaymentSettlement.objects.count() == 1


def test_cancel_unpaid_order_releases_reservation_and_blocks_paid_cancel(owner_user, customer_user):
    product = _product(owner_user, "SKU-C-CANCEL", "cancel")
    pool = _stock(owner_user, product, 4)
    _, result = _cart_and_order(customer_user, product, 2)
    order = result.order
    cancelled = checkout_services.cancel_unpaid_order(
        order.public_id, actor=customer_user, reason="customer changed mind"
    )
    assert cancelled.cancelled_at is not None
    pool.refresh_from_db()
    assert pool.reserved == 0 and pool.available == 4
    group = StockReservationGroup.objects.get(order_ref=order.public_id)
    assert group.status == "released"
    result.intent.refresh_from_db()
    assert result.intent.status == "cancelled"
    # Cannot pay a cancelled order.
    with pytest.raises(ConflictError):
        payment_services.initiate(result.intent.public_id, uuid.uuid4())
    # Paid order cannot be cancelled in A4 (refund policy unresolved).
    product2 = _product(owner_user, "SKU-C-CANCEL2", "cancel2")
    _stock(owner_user, product2, 3)
    _, result2 = _cart_and_order(customer_user, product2, 1)
    attempt2 = payment_services.initiate(result2.intent.public_id, uuid.uuid4()).attempt
    payment_services.handle_callback(
        "test", result2.intent.public_id, {"Authority": attempt2.provider_reference, "Status": "OK"}
    )
    with pytest.raises(ConflictError):
        checkout_services.cancel_unpaid_order(
            result2.order.public_id, actor=owner_user, reason="paid cancel attempt"
        )


def test_capture_without_reservation_group_records_shortfall_and_keeps_paid(
    owner_user, customer_user
):
    """A paid order with no reservation group must not stay stuck in reserved."""
    product = _product(owner_user, "SKU-C-NOGROUP", "nogroup")
    order = order_services.create_order(
        order_ref=uuid.uuid4(),
        customer_ref=customer_user.public_id,
        customer_email=customer_user.email,
        submission_key=uuid.uuid4(),
        request_fingerprint="no-group-fingerprint",
        lines=[
            {
                "line_ref": uuid.uuid4(),
                "product_id": product.public_id,
                "quantity": 2,
                "unit_price_rial": 250000,
                "sku": product.sku,
                "name": "Product nogroup",
                "slug": "en-nogroup",
            }
        ],
    )
    assert StockReservationGroup.objects.filter(order_ref=order.public_id).count() == 0
    intent = payment_services.create_intent(
        order_ref=order.public_id,
        amount_rial=order.total_rial,
        idempotency_key="no-group-intent",
    )
    attempt = payment_services.initiate(intent.public_id, uuid.uuid4()).attempt
    gateways.set_verify_scenario(attempt.provider_reference, "success")
    verified = payment_services.verify_attempt(attempt.public_id, actor=owner_user)
    assert verified["outcome"] == "captured"
    assert verified["fulfilment"]["outcome"] == "needs_stock_resolution"
    order.refresh_from_db()
    assert order.financial_status == "paid"
    assert order.stock_status == "needs_stock_resolution"
    assert InventoryShortfall.objects.filter(order_ref=order.public_id).exists()
    assert PaymentReconciliationIssue.objects.filter(
        intent=intent, kind="stock_shortfall_after_capture", status="open"
    ).exists()


def test_cancel_unpaid_order_after_reservation_expiry(owner_user, customer_user):
    """Cancellation must succeed when the reservation already expired."""
    product = _product(owner_user, "SKU-C-EXPIRED", "expired")
    pool = _stock(owner_user, product, 3)
    _, result = _cart_and_order(customer_user, product, 2)
    order = result.order
    expired = inventory_services.expire_due_reservations(
        now=timezone.now() + timedelta(days=2)
    )
    assert expired["expired_groups"] >= 1
    group = StockReservationGroup.objects.get(order_ref=order.public_id)
    assert group.status == "expired"
    cancelled = checkout_services.cancel_unpaid_order(
        order.public_id, actor=customer_user, reason="cancel after expiry"
    )
    assert cancelled.cancelled_at is not None
    result.intent.refresh_from_db()
    assert result.intent.status == "cancelled"
    order.refresh_from_db()
    assert order.stock_status == "released"
    pool.refresh_from_db()
    assert pool.reserved == 0 and pool.available == 3


def test_fractional_money_and_quantity_inputs_are_rejected(owner_user, customer_user):
    product = _product(owner_user, "SKU-C-FRACTION", "fraction")
    with pytest.raises(ValidationError):
        cart_services.add_item(customer_user.public_id, product.public_id, 1.5)
    with pytest.raises(ValidationError):
        cart_services.update_quantity(customer_user.public_id, product.public_id, 1.5)
    with pytest.raises(ValidationError):
        catalog_services.create_product(
            actor=owner_user,
            sku="SKU-C-FRACTION-PRICE",
            product_type=product.product_type,
            category=product.category,
            price_amount_rial=1000.5,
        )
    with pytest.raises(ValidationError):
        payment_services.create_intent(
            order_ref=uuid.uuid4(),
            amount_rial=1000.5,
            idempotency_key="fraction-intent",
        )
    with pytest.raises(ValidationError):
        order_services.create_order(
            order_ref=uuid.uuid4(),
            customer_ref=customer_user.public_id,
            customer_email=customer_user.email,
            submission_key=uuid.uuid4(),
            request_fingerprint="fraction-order",
            lines=[
                {
                    "line_ref": uuid.uuid4(),
                    "product_id": product.public_id,
                    "quantity": 1,
                    "unit_price_rial": 1000.5,
                    "sku": product.sku,
                    "name": "Fraction",
                }
            ],
        )
    with pytest.raises(ValidationError):
        payment_services.record_settlement(
            provider_code="test",
            settlement_reference="STL-FRACTION",
            settlement_date=date(2026, 12, 17),
            gross_amount_rial=1000.5,
            fee_amount_rial=0,
            actor=owner_user,
        )


def test_expired_reservation_event_normalizes_order_and_blocks_payment(owner_user, customer_user):
    """Inventory expiry event moves an unpaid reserved order to released; payment initiation is blocked."""
    product = _product(owner_user, "SKU-C-EXPEVT", "expevt")
    _stock(owner_user, product, 3)
    _, result = _cart_and_order(customer_user, product, 2)
    order = result.order
    expired = inventory_services.expire_due_reservations(now=timezone.now() + timedelta(days=2))
    assert expired["expired_groups"] >= 1
    processed = outbox.process_outbox()
    assert processed.processed >= 1
    order.refresh_from_db()
    assert order.stock_status == "released" and order.financial_status == "unpaid"
    released_count = OrderStatusHistory.objects.filter(
        order=order, field_name="stock_status", to_value="released"
    ).count()
    assert released_count == 1
    # Duplicate event delivery is idempotent and creates no second transition.
    order_services.apply_reservation_expired(order.public_id)
    order.refresh_from_db()
    assert order.stock_status == "released"
    assert OrderStatusHistory.objects.filter(
        order=order, field_name="stock_status", to_value="released"
    ).count() == 1
    with pytest.raises(ConflictError):
        payment_services.initiate(result.intent.public_id, uuid.uuid4())
    # Cancellation after expiry still succeeds and does not double-release stock.
    cancelled = checkout_services.cancel_unpaid_order(
        order.public_id, actor=customer_user, reason="cancel after expiry event"
    )
    assert cancelled.cancelled_at is not None
    result.intent.refresh_from_db()
    assert result.intent.status == "cancelled"


def test_unknown_payment_resolution_requires_evidence_and_elevation(owner_user, customer_user):
    product = _product(owner_user, "SKU-C-EVID", "evid")
    _stock(owner_user, product, 2)
    _, result = _cart_and_order(customer_user, product, 1)
    PaymentProvider.objects.filter(code="test").update(
        config={"create_scenario": "timeout", "verify_scenario": "success"}
    )
    attempt = payment_services.initiate(result.intent.public_id, uuid.uuid4()).attempt
    assert attempt.status == ATTEMPT_UNKNOWN and attempt.provider_reference is None
    with pytest.raises(ValidationError):
        payment_services.resolve_attempt(
            attempt.public_id,
            resolution="resolved_not_paid",
            actor=owner_user,
            reason="missing evidence",
        )
    order_manager = _order_manager(owner_user)
    with pytest.raises(PermissionDeniedError):
        payment_services.resolve_attempt(
            attempt.public_id,
            resolution="resolved_captured",
            actor=order_manager,
            reason="capture without elevated capability",
            evidence_ref="EVID-2",
        )
    # Unknown state remains unknown after rejected attempts.
    attempt.refresh_from_db()
    result.intent.refresh_from_db()
    assert attempt.status == ATTEMPT_UNKNOWN and result.intent.status == "unresolved"
