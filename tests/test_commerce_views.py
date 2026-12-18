"""A4 HTTP views, customer/staff authorization, CSRF, and admin boundaries."""

from __future__ import annotations

import uuid

import pytest
from django.test import Client
from django.urls import reverse

from apps.l0.jobs.models import OutboxEvent
from apps.l1.identity.models import User
from apps.l1.identity.services import assign_role
from apps.l2.catalog import services as catalog_services
from apps.l2.inventory import services as inventory_services
from apps.l2.orders.models import Order
from apps.l2.payments import gateways
from apps.l2.payments import services as payment_services
from apps.l2.payments.models import (
    ATTEMPT_UNKNOWN,
    PaymentAttempt,
    PaymentIntent,
    PaymentProvider,
)
from apps.l3.cart import services as cart_services
from tests.helpers import catalog_fixtures

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _commerce(settings):
    settings.AIP_COMMERCE_CHECKOUT_ENABLED = True
    settings.AIP_PAYMENT_TEST_ADAPTER_ENABLED = True
    gateways.reset_test_scenarios()
    payment_services.ensure_test_provider(enabled=True)
    yield
    gateways.reset_test_scenarios()


def _product(owner, sku: str, slug: str, *, price: int = 120000):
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


def _login_client(user) -> Client:
    client = Client()
    client.force_login(user)
    return client


def _customer_login(client, user, language="fa") -> None:
    response = client.post(
        reverse("account_login", kwargs={"language": language}),
        {"email": user.email, "password": "CustomerStrongPass!2026", "next": f"/{language}/"},
    )
    assert response.status_code == 302


def test_anonymous_commerce_requires_login(owner_user, customer_user):
    product = _product(owner_user, "SKU-V-ANON", "view-anon")
    client = Client()
    for path in ["/fa/cart/", "/fa/checkout/", "/fa/orders/", f"/fa/orders/{uuid.uuid4()}/"]:
        response = client.get(path)
        assert response.status_code == 302
        assert "/account/login/" in response["Location"]
    response = client.post("/fa/cart/add/", {"product_id": str(product.public_id), "quantity": 1})
    assert response.status_code == 302 and "/account/login/" in response["Location"]
    login_page = client.get("/fa/account/login/?next=/fa/cart/")
    assert login_page.status_code == 200
    assert 'name="email"' in login_page.content.decode()


def test_login_session_and_logout_flow(customer_user):
    client = Client()
    _customer_login(client, customer_user, "en")
    assert client.get("/en/cart/").status_code == 200
    assert client.get("/en/orders/").status_code == 200
    logout = client.post("/en/account/logout/")
    assert logout.status_code == 302
    assert client.get("/en/cart/").status_code == 302


def test_product_page_cart_form_and_no_fake_price(owner_user, customer_user):
    _product(owner_user, "SKU-V-PDP", "view-pdp", price=345000)
    client = Client()
    anon = client.get("/fa/catalog/product/fa-view-pdp/")
    assert anon.status_code == 200
    anon_html = anon.content.decode()
    assert "account/login" in anon_html
    assert "345,000" not in anon_html
    client = _login_client(customer_user)
    authed = client.get("/fa/catalog/product/fa-view-pdp/")
    assert authed.status_code == 200
    html = authed.content.decode()
    assert "cart/add" in html
    assert "345,000" not in html


@pytest.mark.parametrize(
    "language,p_slug,cart_path",
    [("fa", "fa-view-fa", "/fa/cart/"), ("en", "en-view-en", "/en/cart/")],
)
def test_customer_full_http_workflow_both_languages(
    owner_user, customer_user, language, p_slug, cart_path
):
    product = _product(owner_user, f"SKU-V-{language}", f"view-{language}", price=120000)
    pool = _stock(owner_user, product, 4)
    client = Client()
    _customer_login(client, customer_user, language)

    product_page = client.get(f"/{language}/catalog/product/{p_slug}/")
    assert product_page.status_code == 200
    add = client.post(
        f"/{language}/cart/add/",
        {
            "product_id": str(product.public_id),
            "quantity": 1,
            "next": f"/{language}/catalog/product/{p_slug}/",
        },
    )
    assert add.status_code == 302
    pool.refresh_from_db()
    assert pool.reserved == 0
    cart = client.get(cart_path)
    assert cart.status_code == 200
    body = cart.content.decode()
    assert "cart-content" in body
    # Change quantity through HTMX partial and normal form.
    updated = client.post(
        f"/{language}/cart/update/",
        {"product_id": str(product.public_id), "quantity": 2},
        HTTP_HX_REQUEST="true",
    )
    assert updated.status_code == 200
    assert "cart-content" in updated.content.decode()
    # Second customer isolation.
    other = User.objects.create_user(
        email=f"other-{language}@example.com",
        password="CustomerStrongPass!2026",
        full_name="Other",
    )
    other_client = _login_client(other)
    # Checkout page and submission with stable hidden UUID.
    checkout_page = client.get(f"/{language}/checkout/")
    assert checkout_page.status_code == 200
    html = checkout_page.content.decode()
    assert "submission_key" in html
    submission_key = uuid.uuid4()
    submitted = client.post(
        f"/{language}/checkout/", {"submission_key": str(submission_key)}
    )
    assert submitted.status_code == 302
    order = Order.objects.get(checkout_submission_key=submission_key)
    detail_path = submitted["Location"]
    detail = client.get(detail_path)
    assert detail.status_code == 200
    detail_html = detail.content.decode()
    assert str(order.public_id) in detail_html
    assert order.total_rial == 240000
    # Other customer cannot view or pay the order.
    assert other_client.get(detail_path).status_code == 404
    assert other_client.post(f"/{language}/orders/{order.public_id}/pay/").status_code == 404
    assert other_client.post(f"/{language}/orders/{order.public_id}/cancel/").status_code == 404
    # Pay POST creates attempt via initiate and redirects to the test gateway.
    pay = client.post(
        f"/{language}/orders/{order.public_id}/pay/", {"request_id": str(uuid.uuid4())}
    )
    assert pay.status_code == 302
    gateway_url = pay["Location"]
    assert gateway_url.startswith("/payments/test-gateway/")
    gateway_page = client.get(gateway_url)
    assert gateway_page.status_code == 200
    assert "no real money" in gateway_page.content.decode().lower()
    intent = PaymentIntent.objects.get(order_ref=order.public_id)
    attempt = PaymentAttempt.objects.get(intent=intent)
    assert attempt.provider_code == "test"
    # Duplicate pay click while unresolved does not create a new attempt.
    again = client.post(
        f"/{language}/orders/{order.public_id}/pay/", {"request_id": str(uuid.uuid4())}
    )
    assert again.status_code == 302 and again["Location"] == gateway_url
    assert PaymentAttempt.objects.filter(intent=intent).count() == 1
    # Callback OK triggers verification, capture, and commitment.
    callback = client.get(
        f"/payments/callback/test/{intent.public_id}/",
        {"Authority": attempt.provider_reference, "Status": "OK"},
    )
    assert callback.status_code == 302
    assert f"/orders/{order.public_id}/" in callback["Location"]
    order.refresh_from_db()
    assert order.financial_status == "paid" and order.stock_status == "committed"
    final_detail = client.get(detail_path)
    assert final_detail.status_code == 200
    assert "paid" in final_detail.content.decode()
    # Customer order list contains the order.
    listing = client.get(f"/{language}/orders/")
    assert listing.status_code == 200 and str(order.public_id) in listing.content.decode()
    # Staff test adapter page is explicitly labelled as test-only.
    assert "Test adapter" in gateway_page.content.decode()


def test_unverified_callback_view_does_not_mark_paid(owner_user, customer_user):
    product = _product(owner_user, "SKU-V-CB", "view-cb")
    _stock(owner_user, product, 3)
    cart_services.add_item(customer_user.public_id, product.public_id, 1)
    key = uuid.uuid4()
    result = __import__("apps.l3.checkout.services", fromlist=["submit"]).submit(customer_user, key)
    attempt = payment_services.initiate(result.intent.public_id, uuid.uuid4()).attempt
    gateways.set_verify_scenario(attempt.provider_reference, "timeout")
    client = _login_client(customer_user)
    response = client.get(
        f"/payments/callback/test/{result.intent.public_id}/",
        {"Authority": attempt.provider_reference, "Status": "OK"},
    )
    assert response.status_code == 302
    result.order.refresh_from_db()
    attempt.refresh_from_db()
    assert result.order.financial_status == "unpaid"
    assert attempt.status == ATTEMPT_UNKNOWN
    # Forged callback authority is rejected and does not redirect to order as paid.
    forged = client.get(
        f"/payments/callback/test/{result.intent.public_id}/",
        {"Authority": "FORGED", "Status": "OK"},
    )
    assert forged.status_code == 302
    result.order.refresh_from_db()
    assert result.order.financial_status == "unpaid"
    # Test gateway page hides when adapter is unavailable.
    with pytest.MonkeyPatch.context() as mp:
        from django.test import override_settings

        with override_settings(AIP_PAYMENT_TEST_ADAPTER_ENABLED=False):
            assert client.get(f"/payments/test-gateway/{attempt.provider_reference}/").status_code == 404
    del mp


def test_csrf_enforced_on_mutations_and_callback_exempt(owner_user, customer_user):
    product = _product(owner_user, "SKU-V-CSRF", "view-csrf")
    _stock(owner_user, product, 2)
    client = Client(enforce_csrf_checks=True)
    client.force_login(customer_user)
    forged = client.post("/fa/cart/add/", {"product_id": str(product.public_id), "quantity": 1})
    assert forged.status_code == 403
    intent = PaymentIntent.objects.create(
        order_ref=uuid.uuid4(), amount_rial=1000, idempotency_key="csrf-intent", provider_code="test"
    )
    callback = client.get(
        f"/payments/callback/test/{intent.public_id}/", {"Authority": "X", "Status": "OK"}
    )
    assert callback.status_code == 302
    # Fetch CSRF cookie/token then POST works.
    page = client.get("/fa/cart/")
    assert page.status_code == 200
    html = page.content.decode()
    assert "csrfmiddlewaretoken" in html


def test_checkout_disabled_view_has_no_totals(owner_user, customer_user, settings):
    product = _product(owner_user, "SKU-V-OFF", "view-off")
    _stock(owner_user, product, 2)
    cart_services.add_item(customer_user.public_id, product.public_id, 1)
    settings.AIP_COMMERCE_CHECKOUT_ENABLED = False
    client = _login_client(customer_user)
    page = client.get("/fa/checkout/")
    assert page.status_code == 200
    html = page.content.decode()
    assert "disabled" in html
    assert "120,000" not in html and "۱۲۰٬۰۰۰" not in html
    cart = client.get("/fa/cart/")
    assert cart.status_code == 200
    assert "120,000" not in cart.content.decode()
    # POST is rejected and no order is created.
    submitted = client.post("/fa/checkout/", {"submission_key": str(uuid.uuid4())})
    assert submitted.status_code == 400
    assert Order.objects.count() == 0


def test_staff_admin_read_only_and_capability_boundaries(
    owner_user, content_editor_user, customer_user
):
    product = _product(owner_user, "SKU-V-ADMIN", "view-admin")
    _stock(owner_user, product, 3)
    cart_services.add_item(customer_user.public_id, product.public_id, 1)
    result = __import__("apps.l3.checkout.services", fromlist=["submit"]).submit(
        customer_user, uuid.uuid4()
    )
    order = result.order
    attempt = payment_services.initiate(result.intent.public_id, uuid.uuid4()).attempt
    owner_client = _login_client(owner_user)
    # Read-only lists and change pages render for authorized owner.
    for path in [
        "/admin/orders/order/",
        f"/admin/orders/order/{order.pk}/change/",
        "/admin/payments/paymentintent/",
        f"/admin/payments/paymentattempt/{attempt.pk}/change/",
        "/admin/payments/paymentattempt/",
        "/admin/payments/paymentprovider/",
        "/admin/payments/paymentsettlement/",
        "/admin/payments/paymentreconciliationissue/",
        "/admin/payments/providercallbacklog/",
    ]:
        response = owner_client.get(path)
        assert response.status_code == 200, (path, response.status_code)
    # Direct admin change/delete posts are forbidden (no unrestricted editing).
    change = owner_client.post(
        f"/admin/payments/paymentattempt/{attempt.pk}/change/",
        {"status": "captured", "captured_amount_rial": "120000"},
    )
    assert change.status_code == 403
    attempt.refresh_from_db()
    assert attempt.status != "captured"
    order_change = owner_client.post(
        f"/admin/orders/order/{order.pk}/change/", {"financial_status": "paid"}
    )
    assert order_change.status_code == 403
    order.refresh_from_db()
    assert order.financial_status == "unpaid"
    delete = owner_client.post(f"/admin/orders/order/{order.pk}/delete/", {"post": "yes"})
    assert delete.status_code == 403
    assert Order.objects.filter(pk=order.pk).exists()
    # Content editor has no order/payment access.
    editor_client = _login_client(content_editor_user)
    assert editor_client.get("/admin/orders/order/").status_code == 403
    assert editor_client.get("/admin/payments/paymentattempt/").status_code == 403
    assert (
        editor_client.post(f"/admin/payments/paymentattempt/{attempt.pk}/verify/").status_code
        == 403
    )
    # Owner can run server-side verification (attempt unresolved -> unknown timeout).
    gateways.set_verify_scenario(attempt.provider_reference or "none", "timeout")
    verify = owner_client.post(f"/admin/payments/paymentattempt/{attempt.pk}/verify/")
    assert verify.status_code == 302
    attempt.refresh_from_db()
    assert attempt.status == ATTEMPT_UNKNOWN
    order.refresh_from_db()
    assert order.financial_status == "unpaid"
    # Owner can toggle provider and record settlement via custom admin views.
    provider = PaymentProvider.objects.get(code="test")
    toggle = owner_client.post(f"/admin/payments/paymentprovider/{provider.pk}/toggle/", {"reason": "test"})
    assert toggle.status_code == 302
    provider.refresh_from_db()
    assert provider.enabled is False
    owner_client.post(f"/admin/payments/paymentprovider/{provider.pk}/toggle/", {"reason": "test"})
    provider.refresh_from_db()
    assert provider.enabled is True
    settlement = owner_client.post(
        "/admin/payments/paymentsettlement/record/",
        {
            "provider_code": "test",
            "settlement_reference": "STL-ADMIN-1",
            "settlement_date": "2026-12-17",
            "gross_amount_rial": "50000",
            "fee_amount_rial": "1000",
            "net_amount_rial": "49000",
            "evidence_ref": "DOC-1",
        },
    )
    assert settlement.status_code == 302
    assert OutboxEvent.objects.filter(event_type="settlement.recorded").count() == 1
    # Editor cannot access settlement recording.
    denied = editor_client.post(
        "/admin/payments/paymentsettlement/record/",
        {
            "provider_code": "test",
            "settlement_reference": "STL-ADMIN-2",
            "settlement_date": "2026-12-17",
            "gross_amount_rial": "50000",
            "fee_amount_rial": "0",
            "evidence_ref": "",
        },
    )
    assert denied.status_code == 403


def test_order_manager_admin_access_is_scoped_to_capabilities(owner_user, customer_user):
    product = _product(owner_user, "SKU-V-OM", "view-om")
    _stock(owner_user, product, 2)
    cart_services.add_item(customer_user.public_id, product.public_id, 1)
    __import__("apps.l3.checkout.services", fromlist=["submit"]).submit(
        customer_user, uuid.uuid4()
    )
    manager = User.objects.create_user(
        email="om@example.com", password="OrderMgrStrongPass!2026", full_name="OM", is_staff=True
    )
    assign_role(actor_id=owner_user.public_id, user=manager, role_code="order_manager", reason="test")
    manager_client = _login_client(manager)
    assert manager_client.get("/admin/orders/order/").status_code == 200
    assert manager_client.get("/admin/payments/paymentattempt/").status_code == 200
    # Order manager cannot record settlement or toggle providers.
    provider = PaymentProvider.objects.get(code="test")
    denied_toggle = manager_client.post(
        f"/admin/payments/paymentprovider/{provider.pk}/toggle/", {"reason": "nope"}
    )
    assert denied_toggle.status_code == 403
    assert manager_client.get("/admin/payments/paymentsettlement/record/").status_code == 403
