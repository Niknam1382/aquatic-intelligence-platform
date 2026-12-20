"""Shared settings for every environment.

Secrets and environment-specific values come from environment variables.
No secret has a usable production default.
"""

from __future__ import annotations

import os
from pathlib import Path

from django.utils.csp import CSP

BASE_DIR = Path(__file__).resolve().parent.parent.parent


def env_str(name: str, default: str | None = None) -> str:
    value = os.environ.get(name, default)
    if value is None or value == "":
        raise RuntimeError(f"Required environment variable is missing: {name}")
    return value


def env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: list[str] | None = None) -> list[str]:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return list(default or [])
    return [item.strip() for item in raw.split(",") if item.strip()]


def env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return int(raw)


SECRET_KEY = env_str("DJANGO_SECRET_KEY")
DEBUG = False
TESTING = False
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "apps.l0.core",
    "apps.l0.audit",
    "apps.l0.jobs",
    "apps.l0.observability",
    "apps.l0.media",
    "apps.l1.identity",
    "apps.l2.catalog",
    "apps.l2.inventory",
    "apps.l2.orders",
    "apps.l2.payments",
    "apps.l3.cart",
    "apps.l3.checkout",
    "apps.l2.species",
    "apps.l2.knowledge",
    "apps.l3.compatibility",
    "apps.l3.aquariums",
    "apps.l3.assistant",
    "apps.l3.seo",
    "apps.l2.livestock",
    "apps.l2.breeding",
    "apps.l3.support",
    "apps.l4.accounting",
    "apps.l4.reporting",
    "apps.l4.private_ledger",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "apps.l0.observability.middleware.CorrelationIdMiddleware",
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "apps.l0.core.middleware.LanguageCookieMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.l1.identity.middleware.ProductionAdminMfaGateMiddleware",
    "apps.l1.identity.middleware.MFARequiredMiddleware",
    "apps.l1.identity.middleware.AdminLoginThrottleMiddleware",
    "apps.l1.identity.middleware.IdleSessionMiddleware",
    "apps.l4.private_ledger.middleware.PrivateLedgerAccessMiddleware",
    "apps.l0.observability.middleware.RequestLogMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.l0.core.context_processors.shell_context",
            ],
        },
    },
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env_str("POSTGRES_DB", "aip"),
        "USER": (
            os.environ.get("POSTGRES_APP_USER")
            or env_str("POSTGRES_USER", "aip")
        ),
        "PASSWORD": env_str("POSTGRES_PASSWORD"),
        "HOST": env_str("POSTGRES_HOST", "127.0.0.1"),
        "PORT": env_str("POSTGRES_PORT", "5432"),
        "CONN_MAX_AGE": env_int("POSTGRES_CONN_MAX_AGE", 60),
        "CONN_HEALTH_CHECKS": True,
        "OPTIONS": {},
    }
}

# Owner private ledger foundation (ADR-013): only configured when a separate
# database name is supplied. Never silently fall back to the business DB.
_private_db_name = os.environ.get("PRIVATE_POSTGRES_DB", "").strip()
_private_db_user = os.environ.get("PRIVATE_POSTGRES_USER", "").strip()
_business_db_user = os.environ.get("POSTGRES_APP_USER", os.environ.get("POSTGRES_USER", "aip"))
if _private_db_name and _private_db_user and _private_db_user != _business_db_user:
    DATABASES["private_ledger"] = {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": _private_db_name,
        "USER": _private_db_user,
        "PASSWORD": os.environ.get("PRIVATE_POSTGRES_PASSWORD", ""),
        "HOST": env_str("POSTGRES_HOST", "127.0.0.1"),
        "PORT": env_str("POSTGRES_PORT", "5432"),
        "CONN_MAX_AGE": 0,
        "OPTIONS": {},
    }

DATABASE_ROUTERS = ["apps.l4.private_ledger.router.PrivateLedgerRouter"]

AUTH_USER_MODEL = "identity.User"
AUTHENTICATION_BACKENDS = ["django.contrib.auth.backends.ModelBackend"]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 12},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Sessions live in PostgreSQL, never Redis. The idle timeout is enforced by
# identity.middleware.IdleSessionMiddleware; SESSION_COOKIE_AGE is the
# absolute upper bound.
SESSION_ENGINE = "django.contrib.sessions.backends.db"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = env_int("SESSION_ABSOLUTE_TIMEOUT_SECONDS", 12 * 60 * 60)
SESSION_SAVE_EVERY_REQUEST = True
SESSION_EXPIRE_AT_BROWSER_CLOSE = False
IDLE_SESSION_TIMEOUT_SECONDS = env_int("IDLE_SESSION_TIMEOUT_SECONDS", 30 * 60)
SESSION_ABSOLUTE_TIMEOUT_SECONDS = env_int("SESSION_ABSOLUTE_TIMEOUT_SECONDS", 12 * 60 * 60)

CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = False  # HTMX reads the token; CSRF remains enforced.
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS")

# Redis is used for cache, login-throttle counters, and the Celery broker.
# It is an accelerator, never a source of truth.
REDIS_URL = env_str("REDIS_URL")
CACHE_KEY_PREFIX = env_str("CACHE_KEY_PREFIX", "aip")
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": REDIS_URL,
        "KEY_PREFIX": CACHE_KEY_PREFIX,
        "TIMEOUT": 300,
        "OPTIONS": {
            "socket_connect_timeout": 2,
            "socket_timeout": 2,
        },
    }
}

CELERY_BROKER_URL = env_str("CELERY_BROKER_URL", REDIS_URL)
CELERY_RESULT_BACKEND = None
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = "UTC"
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TASK_TRACK_STARTED = True
CELERY_TASK_ALWAYS_EAGER = False
CELERY_TASK_DEFAULT_QUEUE = "default"
CELERY_TASK_ROUTES = {
    "jobs.tasks.process_outbox": {"queue": "outbox"},
}
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_BROKER_TRANSPORT_OPTIONS = {"socket_connect_timeout": 5, "socket_timeout": 10}
CELERY_TASK_DEFAULT_SOFT_TIME_LIMIT = env_int("AIP_CELERY_SOFT_TIME_LIMIT_SECONDS", 60)
CELERY_TASK_DEFAULT_TIME_LIMIT = env_int("AIP_CELERY_TIME_LIMIT_SECONDS", 90)
CELERY_TASK_PUBLISH_RETRY = True
CELERY_TASK_PUBLISH_RETRY_POLICY = {
    "max_retries": 3,
    "interval_start": 0,
    "interval_step": 2,
    "interval_max": 10,
}

CELERY_BEAT_SCHEDULE = {
    "drain-outbox": {
        "task": "jobs.tasks.process_outbox",
        "schedule": float(os.environ.get("AIP_OUTBOX_POLL_INTERVAL_SECONDS", "2")),
        "options": {"queue": "outbox"},
    },
    "scheduler-heartbeat": {
        "task": "jobs.tasks.scheduler_heartbeat",
        "schedule": float(os.environ.get("AIP_HEARTBEAT_INTERVAL_SECONDS", "15")),
        "options": {"queue": "default"},
    },
    "worker-heartbeat": {
        "task": "jobs.tasks.worker_heartbeat",
        "schedule": float(os.environ.get("AIP_WORKER_HEARTBEAT_INTERVAL_SECONDS", "30")),
        "options": {"queue": "default"},
    },
    "archive-outbox": {
        "task": "jobs.tasks.archive_outbox",
        "schedule": float(os.environ.get("AIP_OUTBOX_ARCHIVE_INTERVAL_SECONDS", "86400")),
        "options": {"queue": "default"},
    },
    "login-attempt-cleanup": {
        "task": "identity.tasks.cleanup_login_attempts",
        "schedule": float(
            os.environ.get("AIP_LOGIN_ATTEMPT_CLEANUP_INTERVAL_SECONDS", "3600")
        ),
        "options": {"queue": "default"},
    },
    "expire-reservations": {
        "task": "inventory.tasks.expire_reservations",
        "schedule": float(os.environ.get("AIP_INVENTORY_EXPIRY_INTERVAL_SECONDS", "60")),
        "options": {"queue": "default"},
    },
    "reconcile-payments": {
        "task": "payments.tasks.reconcile_payments",
        "schedule": float(os.environ.get("AIP_PAYMENT_RECONCILE_INTERVAL_SECONDS", "60")),
        "options": {"queue": "default"},
    },
    "assistant-rag-reconcile": {
        "task": "assistant.tasks.reconcile_rag",
        "schedule": float(os.environ.get("AIP_AI_RAG_RECONCILE_INTERVAL_SECONDS", "86400")),
        "options": {"queue": "default"},
    },
    "assistant-rag-orphans": {
        "task": "assistant.tasks.sweep_rag_orphans",
        "schedule": float(os.environ.get("AIP_AI_RAG_ORPHAN_INTERVAL_SECONDS", "3600")),
        "options": {"queue": "default"},
    },
    "assistant-purge-conversations": {
        "task": "assistant.tasks.purge_ai_conversations",
        "schedule": float(os.environ.get("AIP_AI_PURGE_INTERVAL_SECONDS", "86400")),
        "options": {"queue": "default"},
    },
    "assistant-provider-health": {
        "task": "assistant.tasks.ai_provider_health",
        "schedule": float(os.environ.get("AIP_AI_HEALTH_INTERVAL_SECONDS", "300")),
        "options": {"queue": "default"},
    },
    "seo-rebuild-audit": {
        "task": "seo.tasks.rebuild_audit_suggestions",
        "schedule": float(os.environ.get("AIP_SEO_AUDIT_INTERVAL_SECONDS", "86400")),
        "options": {"queue": "default"},
    },
    "seo-sync-gsc": {
        "task": "seo.tasks.sync_gsc_metrics",
        "schedule": float(os.environ.get("AIP_SEO_GSC_SYNC_INTERVAL_SECONDS", "86400")),
        "options": {"queue": "default"},
    },
}

# Commerce gates. Checkout and the live payment path stay disabled until the
# open policy/provider decisions (ODD-02/04/17/26/28) are resolved. The
# deterministic test adapter is isolated to tests or explicit local DEBUG runs.
AIP_COMMERCE_CHECKOUT_ENABLED = env_bool("AIP_COMMERCE_CHECKOUT_ENABLED", False)
AIP_PAYMENT_TEST_ADAPTER_ENABLED = env_bool("AIP_PAYMENT_TEST_ADAPTER_ENABLED", False)
AIP_PAYMENT_RECONCILE_INTERVAL_SECONDS = float(
    os.environ.get("AIP_PAYMENT_RECONCILE_INTERVAL_SECONDS", "60")
)
LOGIN_URL = "/fa/account/login/"

# Outbox runtime configuration.
AIP_OUTBOX_MAX_ATTEMPTS = env_int("AIP_OUTBOX_MAX_ATTEMPTS", 8)
AIP_OUTBOX_LEASE_SECONDS = env_int("AIP_OUTBOX_LEASE_SECONDS", 60)
AIP_OUTBOX_BATCH_SIZE = env_int("AIP_OUTBOX_BATCH_SIZE", 50)
AIP_OUTBOX_BACKOFF_BASE_SECONDS = float(os.environ.get("AIP_OUTBOX_BACKOFF_BASE_SECONDS", "5"))
AIP_OUTBOX_BACKOFF_MAX_SECONDS = float(os.environ.get("AIP_OUTBOX_BACKOFF_MAX_SECONDS", "1800"))
AIP_OUTBOX_PROCESSED_RETENTION_DAYS = env_int("AIP_OUTBOX_PROCESSED_RETENTION_DAYS", 30)
AIP_OUTBOX_ARCHIVE_BATCH_SIZE = env_int("AIP_OUTBOX_ARCHIVE_BATCH_SIZE", 500)

AIP_WORKER_HEARTBEAT_MAX_AGE_SECONDS = env_int("AIP_WORKER_HEARTBEAT_MAX_AGE_SECONDS", 120)
AIP_WORKER_HEARTBEAT_INTERVAL_SECONDS = float(
    os.environ.get("AIP_WORKER_HEARTBEAT_INTERVAL_SECONDS", "30")
)
AIP_HEALTHCHECK_TIMEOUT_SECONDS = 2

# Login throttling. Redis is primary; PostgreSQL is the bounded fallback.
AIP_LOGIN_MAX_FAILURES = env_int("AIP_LOGIN_MAX_FAILURES", 5)
AIP_LOGIN_ATTEMPT_RETENTION_SECONDS = env_int("AIP_LOGIN_ATTEMPT_RETENTION_SECONDS", 86400)
AIP_LOGIN_ATTEMPT_CLEANUP_BATCH_SIZE = env_int("AIP_LOGIN_ATTEMPT_CLEANUP_BATCH_SIZE", 1000)

# TOTP MFA (ADR-007). Production/staging force this True; development keeps
# the legacy admin workflow usable unless explicitly enabled.
AIP_MFA_ENFORCED = env_bool("AIP_MFA_ENFORCED", False)
AIP_MFA_ENCRYPTION_KEY = os.environ.get("AIP_MFA_ENCRYPTION_KEY", "")
AIP_MFA_SESSION_MAX_AGE_SECONDS = env_int("AIP_MFA_SESSION_MAX_AGE_SECONDS", 12 * 60 * 60)

# Media upload limits and local storage boundary (provider-neutral interface).
# Inventory reservation TTL/grace/max-hold defaults from A0.5 assumption A-03.
AIP_INVENTORY_RESERVATION_TTL_SECONDS = env_int("AIP_INVENTORY_RESERVATION_TTL_SECONDS", 1200)
AIP_INVENTORY_RESERVATION_GRACE_SECONDS = env_int("AIP_INVENTORY_RESERVATION_GRACE_SECONDS", 1800)
AIP_INVENTORY_RESERVATION_MAX_HOLD_SECONDS = env_int(
    "AIP_INVENTORY_RESERVATION_MAX_HOLD_SECONDS", 3600
)
AIP_INVENTORY_EXPIRY_BATCH_SIZE = env_int("AIP_INVENTORY_EXPIRY_BATCH_SIZE", 100)
AIP_MEDIA_MAX_UPLOAD_BYTES = env_int("AIP_MEDIA_MAX_UPLOAD_BYTES", 5 * 1024 * 1024)
AIP_MEDIA_STORAGE_BACKEND = env_str("AIP_MEDIA_STORAGE_BACKEND", "local")
AIP_BOOTSTRAP_OWNER_PASSWORD = os.environ.get("AIP_BOOTSTRAP_OWNER_PASSWORD", "")

# A6 intelligence layer. Scientific review claims and live AI/GSC providers stay
# disabled until ODD-09/ODD-10 and provider decisions are resolved.
AIP_SPECIES_SCIENTIFIC_REVIEW_ENABLED = env_bool("AIP_SPECIES_SCIENTIFIC_REVIEW_ENABLED", False)
AIP_KNOWLEDGE_SCIENTIFIC_REVIEW_ENABLED = env_bool(
    "AIP_KNOWLEDGE_SCIENTIFIC_REVIEW_ENABLED", False
)
AIP_AI_FAKE_ADAPTER_ENABLED = env_bool("AIP_AI_FAKE_ADAPTER_ENABLED", False)
AIP_AI_ALLOWED_HOSTS = env_list("AIP_AI_ALLOWED_HOSTS", [])
AIP_AI_CIRCUIT_FAILURE_THRESHOLD = env_int("AIP_AI_CIRCUIT_FAILURE_THRESHOLD", 3)
AIP_AI_CIRCUIT_OPEN_SECONDS = env_int("AIP_AI_CIRCUIT_OPEN_SECONDS", 60)
AIP_AI_CLAIM_TOKEN_TTL_SECONDS = env_int("AIP_AI_CLAIM_TOKEN_TTL_SECONDS", 900)
AIP_AI_RATE_LIMIT_PER_MINUTE = env_int("AIP_AI_RATE_LIMIT_PER_MINUTE", 20)
_ai_retention_raw = os.environ.get("AIP_AI_RETENTION_DAYS", "").strip()
AIP_AI_RETENTION_DAYS = int(_ai_retention_raw) if _ai_retention_raw else None
AIP_AI_ENCRYPTION_KEY = os.environ.get("AIP_AI_ENCRYPTION_KEY", "")
AIP_GSC_ADAPTER = env_str("AIP_GSC_ADAPTER", "unavailable")
AIP_ACCEPTANCE_MODE = env_bool("AIP_ACCEPTANCE_MODE", False)

# A7 Business OS gates. Policy decisions (ODD-03, ODD-04, ODD-11, ODD-14,
# ODD-23..27) remain open; all policy-dependent automation is disabled.
AIP_ACCOUNTING_AP_POSTING_ENABLED = env_bool("AIP_ACCOUNTING_AP_POSTING_ENABLED", False)
AIP_ACCOUNTING_REVENUE_POLICY = os.environ.get("AIP_ACCOUNTING_REVENUE_POLICY", "").strip()
AIP_ACCOUNTING_ARCHIVE_ENABLED = env_bool("AIP_ACCOUNTING_ARCHIVE_ENABLED", False)
AIP_ACCOUNTING_RECONCILE_INTERVAL_SECONDS = float(
    os.environ.get("AIP_ACCOUNTING_RECONCILE_INTERVAL_SECONDS", "86400")
)
AIP_LIVESTOCK_LIVE_SALES_ENABLED = env_bool("AIP_LIVESTOCK_LIVE_SALES_ENABLED", False)
AIP_PRIVATE_LEDGER_ENABLED = env_bool("AIP_PRIVATE_LEDGER_ENABLED", False)
AIP_PRIVATE_LEDGER_REAUTH_SECONDS = env_int("AIP_PRIVATE_LEDGER_REAUTH_SECONDS", 900)

# A7 periodic reconciliation / snapshot jobs.
CELERY_BEAT_SCHEDULE.setdefault(
    "accounting-reconcile",
    {
        "task": "apps.l4.accounting.tasks.run_reconciliation_task",
        "schedule": float(os.environ.get("AIP_ACCOUNTING_RECONCILE_INTERVAL_SECONDS", "86400")),
    },
)

TIME_ZONE = "Asia/Tehran"
USE_I18N = True
USE_TZ = True
LANGUAGE_CODE = "fa"
LANGUAGES = [("fa", "Persian"), ("en", "English")]
LOCALE_PATHS = [BASE_DIR / "locale"]

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "mediafiles"

DATA_UPLOAD_MAX_MEMORY_SIZE = 2 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 2 * 1024 * 1024
FILE_UPLOAD_PERMISSIONS = 0o640
FILE_UPLOAD_DIRECTORY_PERMISSIONS = 0o750

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Security baseline (production settings tighten cookies, HSTS, SSL redirect).
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
SECURE_CSP = {
    "default-src": [CSP.SELF],
    "script-src": [CSP.SELF],
    "style-src": [CSP.SELF],
    "img-src": [CSP.SELF, "data:"],
    "font-src": [CSP.SELF],
    "connect-src": [CSP.SELF],
    "object-src": [CSP.NONE],
    "base-uri": [CSP.SELF],
    "frame-ancestors": [CSP.NONE],
    "form-action": [CSP.SELF],
}

# Structured JSON logging with redaction. Never log secrets or credentials.
LOG_LEVEL = os.environ.get("DJANGO_LOG_LEVEL", "INFO")
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {
        "correlation": {"()": "apps.l0.observability.logging.CorrelationFilter"},
    },
    "formatters": {
        "json": {
            "()": "apps.l0.observability.logging.JsonFormatter",
        },
        "console": {
            "format": "%(asctime)s %(levelname)s %(name)s %(message)s",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "json" if env_bool("DJANGO_JSON_LOGS", True) else "console",
            "filters": ["correlation"],
        },
    },
    "root": {"handlers": ["console"], "level": LOG_LEVEL},
    "loggers": {
        "django.server": {"handlers": ["console"], "level": "INFO", "propagate": False},
        "django.request": {"handlers": ["console"], "level": "WARNING", "propagate": False},
        "django.security": {"handlers": ["console"], "level": "WARNING", "propagate": False},
    },
}
