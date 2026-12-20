"""Test settings. Uses real PostgreSQL and Redis; no SQLite fallback."""

from __future__ import annotations

import os

# Test-only defaults. These are not used by development or production.
os.environ.setdefault("DJANGO_SECRET_KEY", "test-only-secret-key-not-for-production-use-0123456789")
os.environ.setdefault("DJANGO_ALLOWED_HOSTS", "testserver,localhost,127.0.0.1")
os.environ.setdefault("POSTGRES_DB", "aip")
os.environ.setdefault("POSTGRES_USER", "aip")
os.environ.setdefault("POSTGRES_PASSWORD", "aip_dev_local_password")
os.environ.setdefault("POSTGRES_HOST", "127.0.0.1")
os.environ.setdefault("POSTGRES_PORT", "55432")
os.environ.setdefault("REDIS_URL", "redis://:aip_dev_redis_password@127.0.0.1:56379/15")
os.environ.setdefault("CELERY_BROKER_URL", "redis://:aip_dev_redis_password@127.0.0.1:56379/14")
os.environ.setdefault("DJANGO_JSON_LOGS", "false")
os.environ.setdefault("DJANGO_LOG_LEVEL", "WARNING")
os.environ.setdefault("CACHE_KEY_PREFIX", "aip-test")

from .base import *

DEBUG = False
TESTING = True
SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]
ALLOWED_HOSTS = ["testserver", "localhost", "127.0.0.1"]
PASSWORD_HASHERS = ["django.contrib.auth.hashers.PBKDF2PasswordHasher"]
SECURE_SSL_REDIRECT = False
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False

# Fast, deterministic retry timing for tests unless a test overrides it.
AIP_OUTBOX_BACKOFF_BASE_SECONDS = 0.01
AIP_OUTBOX_BACKOFF_MAX_SECONDS = 0.05

AIP_COMMERCE_CHECKOUT_ENABLED = True
AIP_PAYMENT_TEST_ADAPTER_ENABLED = True
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True

# Test-only deterministic Fernet key so production-like override tests can
# exercise MFA encryption without production secrets.
AIP_MFA_ENCRYPTION_KEY = "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="
AIP_AI_ENCRYPTION_KEY = "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="

# Deterministic test-only AI and GSC adapters; never real paid providers.
AIP_AI_FAKE_ADAPTER_ENABLED = True
AIP_GSC_ADAPTER = "fake"
AIP_AI_ALLOWED_HOSTS = ["ai.example.test"]

# Disposable private-ledger test database alias (isolated database, same test server).
DATABASES["private_ledger"] = {
    **DATABASES["default"],
    "NAME": os.environ.get("PRIVATE_POSTGRES_DB", "aip_private"),
    "CONN_MAX_AGE": 0,
}
AIP_PRIVATE_LEDGER_ENABLED = True
