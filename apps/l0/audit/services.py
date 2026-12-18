"""Audit recording service. Only insertion is allowed."""

from __future__ import annotations

import ipaddress
import uuid
from typing import Any

from apps.l0.audit.models import AuditEvent
from apps.l0.core.correlation import get_correlation_id
from apps.l0.core.redaction import redact_text, sanitize_metadata

ACTOR_TYPES = {AuditEvent.ACTOR_USER, AuditEvent.ACTOR_SYSTEM, AuditEvent.ACTOR_GUEST, AuditEvent.ACTOR_JOB}
SOURCES = {
    AuditEvent.SOURCE_WEB,
    AuditEvent.SOURCE_WORKER,
    AuditEvent.SOURCE_SCHEDULER,
    AuditEvent.SOURCE_COMMAND,
    AuditEvent.SOURCE_SYSTEM,
}


def _clean_ip(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        return None


def record(
    *,
    action: str,
    actor_id: uuid.UUID | str | None = None,
    actor_type: str = AuditEvent.ACTOR_SYSTEM,
    target_type: str = "",
    target_public_id: str | uuid.UUID = "",
    module: str = "",
    source: str = AuditEvent.SOURCE_WEB,
    request_correlation_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str = "",
    reason: str = "",
    metadata: dict[str, Any] | None = None,
) -> AuditEvent:
    if not action or not isinstance(action, str):
        raise ValueError("Audit action is required")
    if actor_type not in ACTOR_TYPES:
        raise ValueError(f"Invalid actor_type: {actor_type}")
    if source not in SOURCES:
        raise ValueError(f"Invalid audit source: {source}")
    actor_uuid: uuid.UUID | None = None
    if actor_id:
        actor_uuid = uuid.UUID(str(actor_id))
    clean_metadata = sanitize_metadata(metadata or {})
    if not isinstance(clean_metadata, dict):
        clean_metadata = {"value": clean_metadata}
    return AuditEvent.objects.create(
        actor_type=actor_type,
        actor_id=actor_uuid,
        action=action[:128],
        target_type=str(target_type)[:128],
        target_public_id=str(target_public_id)[:128] if target_public_id else "",
        module=str(module)[:64],
        source=source,
        request_correlation_id=(request_correlation_id or get_correlation_id())[:64],
        ip_address=_clean_ip(ip_address),
        user_agent=redact_text(user_agent, limit=255),
        reason=redact_text(reason, limit=2000),
        metadata=clean_metadata,
    )


def record_for_request(request: Any, *, action: str, **kwargs: Any) -> AuditEvent:
    actor_id = kwargs.pop("actor_id", None)
    actor_type = kwargs.pop("actor_type", None)
    user = getattr(request, "user", None)
    if actor_id is None and user is not None and getattr(user, "is_authenticated", False):
        actor_id = getattr(user, "public_id", None)
        actor_type = actor_type or AuditEvent.ACTOR_USER
    if actor_type is None:
        actor_type = AuditEvent.ACTOR_GUEST
    meta = request.META
    return record(
        action=action,
        actor_id=actor_id,
        actor_type=actor_type,
        ip_address=meta.get("REMOTE_ADDR"),
        user_agent=meta.get("HTTP_USER_AGENT", "")[:255],
        request_correlation_id=getattr(request, "correlation_id", None) or get_correlation_id(),
        source=AuditEvent.SOURCE_WEB,
        **kwargs,
    )
