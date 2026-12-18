from __future__ import annotations

import uuid

import pytest
from django.db import DatabaseError, connection, transaction

from apps.l0.audit import services as audit_services
from apps.l0.audit.models import AuditEvent, AuditImmutableError
from apps.l0.core.correlation import correlation_scope


@pytest.mark.django_db
def test_record_creation_with_actor_and_correlation():
    actor = uuid.uuid4()
    with correlation_scope("corr-audit-001"):
        event = audit_services.record(
            action="identity.role.assigned",
            actor_id=actor,
            actor_type="user",
            target_type="User",
            target_public_id=uuid.uuid4(),
            module="identity",
            reason="unit test",
            metadata={"role_code": "support"},
            ip_address="192.0.2.10",
            user_agent="TestAgent/1.0",
        )
    saved = AuditEvent.objects.get(pk=event.pk)
    assert saved.actor_id == actor
    assert saved.actor_type == "user"
    assert saved.action == "identity.role.assigned"
    assert saved.target_type == "User"
    assert saved.module == "identity"
    assert saved.request_correlation_id == "corr-audit-001"
    assert saved.ip_address == "192.0.2.10"
    assert saved.user_agent == "TestAgent/1.0"
    assert saved.metadata == {"role_code": "support"}
    assert saved.event_id is not None
    assert saved.occurred_at is not None


@pytest.mark.django_db
def test_sensitive_fields_are_excluded_from_metadata_and_text():
    event = audit_services.record(
        action="test.secret",
        metadata={
            "password": "plain-password",
            "access_token": "tok_123",
            "api_key": "key_123",
            "nested": {"authorization": "Bearer xyz", "safe": "visible"},
            "notes": "secret=abc123",
        },
        reason="token=abc123 failed",
        user_agent="Bearer abc123",
    )
    raw = str(AuditEvent.objects.filter(pk=event.pk).values().get())
    for leaked in ("plain-password", "tok_123", "key_123", "Bearer xyz", "abc123"):
        assert leaked not in raw
    assert event.metadata["nested"]["safe"] == "visible"
    assert event.metadata["password"] == "[REDACTED]"


@pytest.mark.django_db
def test_audit_is_append_only_in_application_code():
    event = audit_services.record(action="test.append_only")
    event.action = "changed"
    with pytest.raises(AuditImmutableError):
        event.save()
    with pytest.raises(AuditImmutableError):
        event.delete()
    with pytest.raises(AuditImmutableError):
        AuditEvent.objects.filter(pk=event.pk).update(action="changed")
    with pytest.raises(AuditImmutableError):
        AuditEvent.objects.filter(pk=event.pk).delete()


@pytest.mark.django_db(transaction=True)
def test_audit_is_append_only_in_postgresql_trigger():
    event = audit_services.record(action="test.trigger")
    with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("UPDATE audit_auditevent SET action = 'tampered' WHERE id = %s", [event.pk])
    with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("DELETE FROM audit_auditevent WHERE id = %s", [event.pk])
    fresh = AuditEvent.objects.get(pk=event.pk)
    assert fresh.action == "test.trigger"
