"""A4 PostgreSQL concurrency evidence with independent connections."""

from __future__ import annotations

import threading
import uuid

import pytest
from django.db import connections

from apps.l0.core.errors import ConflictError
from apps.l1.identity.models import User
from apps.l2.catalog import services as catalog_services
from apps.l2.inventory import services as inventory_services
from apps.l2.inventory.models import StockReservationGroup
from apps.l2.orders.models import Order
from apps.l2.payments import gateways
from apps.l2.payments import services as payment_services
from apps.l2.payments.models import PaymentAttempt, PaymentIntent
from apps.l3.cart import services as cart_services
from apps.l3.checkout import services as checkout_services
from tests.helpers import catalog_fixtures

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def _commerce_settings(settings):
    settings.AIP_COMMERCE_CHECKOUT_ENABLED = True
    settings.AIP_PAYMENT_TEST_ADAPTER_ENABLED = True
    gateways.reset_test_scenarios()
    payment_services.ensure_test_provider(enabled=True)
    yield
    gateways.reset_test_scenarios()


def _product(owner, sku: str, slug: str, *, price: int = 150000):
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


def _stock(owner, product, quantity=5):
    return inventory_services.receive_pool_stock(
        actor=owner,
        product_public_id=product.public_id,
        readiness_class="ready_for_sale",
        quantity=quantity,
        reason="seed",
        idempotency_key=str(uuid.uuid4()),
    )


def _customer(email: str) -> User:
    return User.objects.create_user(
        email=email, password="CustomerStrongPass!2026", full_name="Customer"
    )


def _run_two(target):
    barrier = threading.Barrier(2)
    results: dict[str, object] = {}

    def worker(name: str) -> None:
        try:
            connections.close_all()
            barrier.wait(timeout=10)
            results[name] = target(name)
        except Exception as exc:  # collected and asserted by the caller
            import traceback

            results[name] = ("worker_error", f"{type(exc).__name__}: {exc}", traceback.format_exc())
        finally:
            connections.close_all()

    threads = [threading.Thread(target=worker, args=(name,)) for name in ("a", "b")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=40)
    assert not any(t.is_alive() for t in threads)
    return results


def test_concurrent_checkout_cannot_oversell_pool(owner_user):
    product = _product(owner_user, "SKU-CC-P1", "cc-pool")
    pool = _stock(owner_user, product, 3)
    customer_a = _customer("cca@example.com")
    customer_b = _customer("ccb@example.com")
    cart_services.add_item(customer_a.public_id, product.public_id, 2)
    cart_services.add_item(customer_b.public_id, product.public_id, 2)
    keys = {"a": uuid.uuid4(), "b": uuid.uuid4()}

    def submit(name):
        try:
            result = checkout_services.submit(
                customer_a if name == "a" else customer_b, keys[name]
            )
            return ("ok", str(result.order.public_id))
        except ConflictError as exc:
            return ("conflict", str(exc))
        except Exception as exc:
            import traceback

            return ("error", f"{type(exc).__name__}: {exc}", traceback.format_exc())

    results = _run_two(submit)
    outcomes = [results["a"], results["b"]]
    assert sorted(item[0] for item in outcomes) == ["conflict", "ok"], outcomes
    pool.refresh_from_db()
    assert pool.reserved == 2 and pool.on_hand == 3 and pool.available == 1
    assert Order.objects.count() == 1
    assert StockReservationGroup.objects.count() == 1
    assert PaymentIntent.objects.count() == 1
    assert PaymentAttempt.objects.count() == 0


def test_concurrent_duplicate_checkout_submission_creates_one_order(owner_user):
    product = _product(owner_user, "SKU-CC-DUP", "cc-dup")
    _stock(owner_user, product, 5)
    customer = _customer("ccdup@example.com")
    cart_services.add_item(customer.public_id, product.public_id, 2)
    key = uuid.uuid4()

    def submit(_name):
        try:
            result = checkout_services.submit(customer, key)
            return ("ok", str(result.order.public_id), result.created)
        except ConflictError as exc:
            # A concurrent retry can see a lock conflict only if the winner rolls back;
            # in that case the retry is safe to repeat and the final state stays single.
            return ("conflict", str(exc), False)

    results = _run_two(submit)
    outcomes = [results["a"], results["b"]]
    ok = [item for item in outcomes if item[0] == "ok"]
    assert len(ok) == 2, outcomes
    assert ok[0][1] == ok[1][1]
    assert Order.objects.count() == 1
    assert StockReservationGroup.objects.count() == 1
    assert PaymentIntent.objects.count() == 1
    assert PaymentAttempt.objects.count() == 0
    assert sum(1 for item in ok if item[2]) == 1


def test_concurrent_initiate_creates_one_active_attempt(owner_user):
    product = _product(owner_user, "SKU-CC-INIT", "cc-init")
    _stock(owner_user, product, 4)
    customer = _customer("ccinit@example.com")
    cart_services.add_item(customer.public_id, product.public_id, 1)
    result = checkout_services.submit(customer, uuid.uuid4())
    intent_id = result.intent.public_id

    def initiate(_name):
        try:
            outcome = payment_services.initiate(intent_id, uuid.uuid4())
            return ("ok", str(outcome.attempt.public_id), outcome.created)
        except Exception as exc:
            return ("error", type(exc).__name__, str(exc))

    results = _run_two(initiate)
    outcomes = [results["a"], results["b"]]
    assert all(item[0] == "ok" for item in outcomes), outcomes
    assert outcomes[0][1] == outcomes[1][1]
    assert sum(1 for item in outcomes if item[2]) == 1
    assert PaymentAttempt.objects.filter(intent=result.intent).count() == 1
    attempt = PaymentAttempt.objects.get(intent=result.intent)
    assert attempt.status == "redirected"


def test_concurrent_duplicate_callbacks_capture_once(owner_user):
    product = _product(owner_user, "SKU-CC-CB", "cc-cb")
    pool = _stock(owner_user, product, 5)
    customer = _customer("cccb@example.com")
    cart_services.add_item(customer.public_id, product.public_id, 2)
    result = checkout_services.submit(customer, uuid.uuid4())
    attempt = payment_services.initiate(result.intent.public_id, uuid.uuid4()).attempt
    intent_id = result.intent.public_id
    authority = attempt.provider_reference

    def callback(_name):
        try:
            outcome = payment_services.handle_callback(
                "test", intent_id, {"Authority": authority, "Status": "OK"}
            )
            return ("ok", outcome.get("outcome"), bool(outcome.get("duplicate")))
        except Exception as exc:
            return ("error", type(exc).__name__, str(exc))

    results = _run_two(callback)
    outcomes = [results["a"], results["b"]]
    assert all(item[0] == "ok" for item in outcomes), outcomes
    assert all(item[1] in {"captured", "processing"} for item in outcomes), outcomes
    assert any(item[1] == "captured" for item in outcomes), outcomes
    result.order.refresh_from_db()
    attempt.refresh_from_db()
    result.intent.refresh_from_db()
    pool.refresh_from_db()
    assert result.order.financial_status == "paid"
    assert result.order.stock_status == "committed"
    assert attempt.status == "captured"
    assert result.intent.status == "captured"
    assert (pool.on_hand, pool.reserved, pool.committed) == (5, 0, 2)
    from apps.l0.jobs.models import OutboxEvent

    assert OutboxEvent.objects.filter(event_type="payment.captured").count() == 1
    assert OutboxEvent.objects.filter(event_type="order.paid").count() == 1
    assert PaymentAttempt.objects.filter(intent=result.intent, status="captured").count() == 1


def test_concurrent_conflicting_checkout_key_reuse_one_wins(owner_user):
    product = _product(owner_user, "SKU-CC-CONF", "cc-conf")
    _stock(owner_user, product, 6)
    customer = _customer("ccconf@example.com")
    key = uuid.uuid4()
    cart_services.add_item(customer.public_id, product.public_id, 1)
    # First submission establishes ownership of the key for 1 item.
    first = checkout_services.submit(customer, key)
    cart_services.add_item(customer.public_id, product.public_id, 3)

    def reuse(_name):
        try:
            result = checkout_services.submit(customer, key)
            return ("ok", str(result.order.public_id), result.created)
        except ConflictError:
            return ("conflict", "", False)

    results = _run_two(reuse)
    assert all(item[0] == "conflict" for item in results.values()), results
    assert Order.objects.count() == 1
    assert Order.objects.get().pk == first.order.pk
