"""Isolated staging settings. Production-like security without public deployment.

Staging must use its own database, Redis namespace/credentials, secrets, and
media volume. Real payment providers and the test payment adapter stay disabled
while business/provider decisions remain open.
"""

from __future__ import annotations

from .production import *

DEBUG = False
TESTING = False
AIP_MFA_ENFORCED = True
AIP_COMMERCE_CHECKOUT_ENABLED = False
AIP_PAYMENT_TEST_ADAPTER_ENABLED = False

# Explicit staging host/proxy origins come from environment; no wildcard is allowed.
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS")
if not CSRF_TRUSTED_ORIGINS:
    from django.core.exceptions import ImproperlyConfigured

    raise ImproperlyConfigured("DJANGO_CSRF_TRUSTED_ORIGINS is required for staging.")
