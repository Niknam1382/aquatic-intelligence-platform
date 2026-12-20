"""Production settings. Fails closed when required configuration is missing."""

from __future__ import annotations

import os

from django.core.exceptions import ImproperlyConfigured

from .base import *
from .base import env_bool, env_list, env_str

DEBUG = False
if env_bool("DJANGO_DEBUG", False):
    raise ImproperlyConfigured("DJANGO_DEBUG must not be enabled in production settings.")

if len(SECRET_KEY) < 50 or SECRET_KEY.startswith("replace-"):
    raise ImproperlyConfigured("DJANGO_SECRET_KEY must be a unique secret of at least 50 characters.")

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS")
if not ALLOWED_HOSTS or "*" in ALLOWED_HOSTS:
    raise ImproperlyConfigured("DJANGO_ALLOWED_HOSTS must list explicit hosts in production.")

if not os.environ.get("POSTGRES_PASSWORD"):
    raise ImproperlyConfigured("POSTGRES_PASSWORD is required in production.")

AIP_MFA_ENFORCED = True
_mfa_key = env_str("AIP_MFA_ENCRYPTION_KEY")
try:
    from cryptography.fernet import Fernet as _Fernet

    _Fernet(_mfa_key.encode("ascii"))
except Exception as exc:
    raise ImproperlyConfigured(
        "AIP_MFA_ENCRYPTION_KEY must be a valid Fernet key in production."
    ) from exc

SECURE_SSL_REDIRECT = True
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_CSP_REPORT_ONLY: dict[str, list[str]] = {}

# The application container serves static assets for the controlled staging
# profile; media stays behind the application's access-checked route.
STATIC_ROOT = BASE_DIR / "staticfiles"

# Commerce gates stay closed in production until policy/provider decisions close.
AIP_COMMERCE_CHECKOUT_ENABLED = False
AIP_PAYMENT_TEST_ADAPTER_ENABLED = False
AIP_ACCOUNTING_AP_POSTING_ENABLED = False
AIP_ACCOUNTING_ARCHIVE_ENABLED = False
AIP_LIVESTOCK_LIVE_SALES_ENABLED = False
AIP_PRIVATE_LEDGER_ENABLED = False

MIDDLEWARE = list(MIDDLEWARE)
MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")
CONN_MAX_AGE = 60
DATABASES["default"]["CONN_MAX_AGE"] = CONN_MAX_AGE
DATABASES["default"]["OPTIONS"] = {
    "connect_timeout": int(os.environ.get("POSTGRES_CONNECT_TIMEOUT_SECONDS", "5")),
    "options": (
        "-c statement_timeout="
        + os.environ.get("POSTGRES_STATEMENT_TIMEOUT_MS", "30000")
        + " -c lock_timeout="
        + os.environ.get("POSTGRES_LOCK_TIMEOUT_MS", "5000")
    ),
}
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}
WHITENOISE_MAX_AGE = 31536000
MEDIA_ROOT = BASE_DIR / "mediafiles"
