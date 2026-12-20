from __future__ import annotations

from django.contrib import admin
from django.urls import include, path, re_path

from apps.l0.core import views as core_views
from apps.l1.identity import views as identity_views
from apps.l3.cart import views as cart_views
from apps.l3.checkout import views as checkout_views
from config import shell

urlpatterns = [
    path("", core_views.root_redirect, name="root"),
    path("admin/", admin.site.urls),
    path("", include("apps.l0.observability.urls")),
    path("media/", include("apps.l0.media.urls")),
    path("", include("apps.l2.payments.urls")),
    path("", include("apps.l2.catalog.urls")),
    path("", include("apps.l2.species.urls")),
    path("", include("apps.l2.knowledge.urls")),
    path("", include("apps.l3.compatibility.urls")),
    path("", include("apps.l3.aquariums.urls")),
    path("", include("apps.l3.assistant.urls")),
    path("", include("apps.l3.seo.urls")),
    path("", include("apps.l2.livestock.urls")),
    path("", include("apps.l2.breeding.urls")),
    path("", include("apps.l3.support.urls")),
    path("", include("apps.l4.accounting.urls")),
    path("", include("apps.l4.reporting.urls")),
    path("", include("apps.l4.private_ledger.urls")),
    path(
        "<str:language>/account/login/",
        identity_views.login_view,
        name="account_login",
    ),
    path(
        "<str:language>/account/logout/",
        identity_views.logout_view,
        name="account_logout",
    ),
    path(
        "<str:language>/account/mfa/setup/",
        identity_views.mfa_setup,
        name="account_mfa_setup",
    ),
    path(
        "<str:language>/account/mfa/verify/",
        identity_views.mfa_verify,
        name="account_mfa_verify",
    ),
    path(
        "<str:language>/account/mfa/recovery-codes/",
        identity_views.mfa_recovery_codes,
        name="account_mfa_recovery_codes",
    ),
    path("<str:language>/cart/", cart_views.cart_detail, name="cart_detail"),
    path("<str:language>/cart/add/", cart_views.cart_add, name="cart_add"),
    path("<str:language>/cart/update/", cart_views.cart_update, name="cart_update"),
    path("<str:language>/cart/remove/", cart_views.cart_remove, name="cart_remove"),
    path("<str:language>/cart/clear/", cart_views.cart_clear, name="cart_clear"),
    path("<str:language>/checkout/", checkout_views.checkout_page, name="checkout"),
    path("<str:language>/orders/", checkout_views.order_list, name="order_list"),
    path(
        "<str:language>/orders/<uuid:order_ref>/",
        checkout_views.order_detail,
        name="order_detail",
    ),
    path(
        "<str:language>/orders/<uuid:order_ref>/pay/",
        checkout_views.order_pay,
        name="order_pay",
    ),
    path(
        "<str:language>/orders/<uuid:order_ref>/cancel/",
        checkout_views.order_cancel,
        name="order_cancel",
    ),
    path("preferences/theme/<str:theme>/", core_views.set_theme, name="set_theme"),
    path("fa/", shell.home, {"language": "fa"}, name="home_fa"),
    path("en/", shell.home, {"language": "en"}, name="home_en"),
    re_path(r"^(?P<language>[a-z]{2})/$", shell.home, name="home"),
    re_path(r"^(?P<language>[a-z]{2})/status/$", shell.status_fragment, name="status_fragment"),
]

handler404 = "config.shell.not_found"
