from __future__ import annotations

import uuid

import pytest
from django.core.cache import cache

from apps.l0.audit.models import AuditEvent
from apps.l0.core import flags, i18n, redaction
from apps.l0.core.correlation import clean_correlation_id, correlation_scope, get_correlation_id
from apps.l0.core.services import get_setting, set_setting


@pytest.mark.django_db
def test_feature_flag_defaults_false_and_set_records_audit():
    actor = uuid.uuid4()
    assert flags.is_enabled("checkout.demo") is False

    flag = flags.set_flag(
        key="checkout.demo",
        enabled=True,
        actor_id=actor,
        description="Demo flag",
        config={"percentage": 10},
    )
    assert flag.enabled is True
    assert flag.config == {"percentage": 10}
    assert flag.updated_by == actor
    assert flags.is_enabled("checkout.demo") is True

    cache.clear()
    assert flags.is_enabled("checkout.demo") is True

    audit = AuditEvent.objects.get(action="core.feature_flag.updated")
    assert audit.actor_id == actor
    assert audit.actor_type == "user"
    assert audit.module == "core"
    assert audit.target_public_id == "checkout.demo"
    assert audit.metadata["enabled"] is True


@pytest.mark.django_db
def test_feature_flag_disables_and_invalidates_cache():
    flags.set_flag(key="checkout.demo", enabled=True)
    assert flags.is_enabled("checkout.demo") is True
    flags.set_flag(key="checkout.demo", enabled=False)
    assert flags.is_enabled("checkout.demo") is False


@pytest.mark.django_db
def test_feature_flag_rejects_bad_key_and_config():
    with pytest.raises(ValueError):
        flags.set_flag(key="Bad Key!", enabled=True)
    with pytest.raises(ValueError):
        flags.set_flag(key="valid.key", enabled=True, config=["not", "a", "dict"])


@pytest.mark.django_db
def test_platform_setting_roundtrip_and_audit():
    actor = uuid.uuid4()
    assert get_setting("core.store_name", "default") == "default"
    set_setting(key="core.store_name", value="Aquatic Store", actor_id=actor)
    assert get_setting("core.store_name") == "Aquatic Store"
    audit = AuditEvent.objects.get(action="core.setting.changed")
    assert audit.actor_id == actor
    assert audit.metadata["key"] == "core.store_name"
    with pytest.raises(ValueError):
        set_setting(key="Invalid Key", value=1, actor_id=None)


@pytest.mark.django_db
def test_language_defaults_and_toggle_preserves_data():
    assert i18n.active_languages() == ["fa", "en"]
    assert i18n.default_language() == "fa"
    # Simulate uploaded content translation data stored elsewhere.
    set_setting(key="catalog.fixture_translation", value={"en": "Shrimp"}, actor_id=None)
    updated = i18n.set_language_enabled(actor_id=None, code="en", enabled=False)
    assert updated == ["fa"]
    assert i18n.language_enabled("en") is False
    assert get_setting("catalog.fixture_translation") == {"en": "Shrimp"}
    # Translation catalog files remain on disk.
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    assert (root / "locale" / "en" / "LC_MESSAGES" / "django.mo").exists()
    updated = i18n.set_language_enabled(actor_id=None, code="en", enabled=True)
    assert updated == ["fa", "en"]
    with pytest.raises(ValueError):
        i18n.set_language_enabled(actor_id=None, code="fa", enabled=False)
    with pytest.raises(ValueError):
        i18n.set_language_enabled(actor_id=None, code="de", enabled=True)


def test_correlation_scope_and_clean():
    assert get_correlation_id() == ""
    with correlation_scope("req-123") as value:
        assert value == "req-123"
        assert get_correlation_id() == "req-123"
    assert get_correlation_id() == ""
    assert clean_correlation_id("abc_DEF-123.4:5") == "abc_DEF-123.4:5"
    assert clean_correlation_id("bad value!") is None
    assert clean_correlation_id("x" * 65) is None


def test_redaction_rules():
    payload = {
        "password": "hunter2",
        "nested": {"api_key": "abc", "safe": "value"},
        "authorization": "Bearer secret-token",
        "note": "token=super-secret-value",
    }
    cleaned = redaction.sanitize_metadata(payload)
    assert cleaned["password"] == redaction.REDACTED
    assert cleaned["nested"]["api_key"] == redaction.REDACTED
    assert cleaned["nested"]["safe"] == "value"
    assert cleaned["authorization"] == redaction.REDACTED
    assert "super-secret-value" not in str(cleaned)
    assert "hunter2" not in str(cleaned)
    assert redaction.contains_sensitive_key({"user": {"password_hash": "x"}}) is True
    assert redaction.contains_sensitive_key({"user": {"name": "ok"}}) is False
