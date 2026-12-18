"""Payment callback and isolated test-adapter page views.

The callback endpoint is a trigger only: handle_callback correlates the stored
provider reference, claims verification, calls server-side verify outside
transactions, then applies the verified result. Callback query parameters are
never trusted as proof of payment.
"""

from __future__ import annotations

import hashlib
import uuid

from django.conf import settings
from django.core.cache import cache
from django.http import HttpRequest, HttpResponse, HttpResponseNotFound
from django.shortcuts import redirect, render
from django.utils import translation
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from apps.l0.core import i18n
from apps.l2.payments import gateways, services
from apps.l2.payments.models import PaymentAttempt, PaymentIntent

CALLBACK_RATE_LIMIT = 120
CALLBACK_RATE_WINDOW = 60


def _rate_limited(request: HttpRequest) -> bool:
    ip = request.META.get("REMOTE_ADDR", "unknown")
    digest = hashlib.sha256(ip.encode("utf-8")).hexdigest()[:24]
    key = f"payment_callback:{digest}"
    try:
        cache.add(key, 0, timeout=CALLBACK_RATE_WINDOW)
        count = cache.incr(key)
        return int(count) > CALLBACK_RATE_LIMIT
    except Exception:
        # Redis is an accelerator; callbacks remain protected by correlation and idempotency.
        return False


@csrf_exempt
@require_http_methods(["GET", "POST"])
def callback(request: HttpRequest, provider: str, intent_public_id: uuid.UUID) -> HttpResponse:
    if _rate_limited(request):
        return HttpResponse("Too many requests.", status=429, content_type="text/plain; charset=utf-8")
    params = dict(request.GET.items()) if request.method == "GET" else dict(request.POST.items())
    try:
        result = services.handle_callback(provider, intent_public_id, params)
    except Exception:
        return HttpResponse("Callback could not be processed.", status=400, content_type="text/plain")
    order_ref = result.get("order_ref")
    language = translation.get_language() or i18n.default_language()
    if language not in i18n.SUPPORTED_LANGUAGES or not i18n.language_enabled(language):
        language = i18n.default_language()
    if order_ref:
        return redirect(f"/{language}/orders/{order_ref}/?payment=return")
    return redirect(f"/{language}/")


@require_http_methods(["GET"])
def test_gateway(request: HttpRequest, authority: str) -> HttpResponse:
    """Local deterministic test adapter page. Not registered in production runtime."""
    if not gateways.test_adapter_available():
        return HttpResponseNotFound("Not found.")
    attempt = (
        PaymentAttempt.objects.select_related("intent")
        .filter(provider_code="test", provider_reference=authority)
        .first()
    )
    if attempt is None:
        return HttpResponseNotFound("Not found.")
    intent = attempt.intent
    if not isinstance(intent, PaymentIntent):
        return HttpResponseNotFound("Not found.")
    callback_base = f"/payments/callback/test/{intent.public_id}/"
    return render(
        request,
        "payments/test_gateway.html",
        {
            "attempt": attempt,
            "intent": intent,
            "authority": authority,
            "ok_url": f"{callback_base}?Authority={authority}&Status=OK",
            "nok_url": f"{callback_base}?Authority={authority}&Status=NOK",
            "is_test_adapter": True,
            "language": "fa",
            "is_home": False,
            "seo": {
                "title": "Test payment adapter",
                "description": "",
                "canonical": "",
                "robots": "noindex, nofollow",
                "og_type": "website",
                "og_title": "Test payment adapter",
                "og_description": "",
                "og_url": "",
                "og_image": "",
                "alternate_links": [],
                "x_default": "",
                "language_links": [],
            },
            "test_mode_label": (
                "Test adapter — no real money moves here. "
                if getattr(settings, "AIP_PAYMENT_TEST_ADAPTER_ENABLED", False)
                else ""
            ),
        },
    )
