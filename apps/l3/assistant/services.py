"""AI assistant orchestration services: providers, conversations, guest limits, claims, RAG."""

from __future__ import annotations

import hashlib
import secrets
import time
import uuid
from datetime import timedelta
from typing import Any
from urllib.parse import urlparse

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.l0.audit import services as audit_services
from apps.l0.core import crypto
from apps.l0.core.errors import NotFoundError, PermissionDeniedError, ValidationError
from apps.l1.identity.capabilities import require_capability
from apps.l3.assistant import gateway as gateway_module
from apps.l3.assistant import retrieval
from apps.l3.assistant.errors import (
    ClaimRejectedError,
    GuestLimitReachedError,
    ProviderUnavailableError,
    QuotaExceededError,
    RateLimitError,
)
from apps.l3.assistant.gateway import DISCLAIMER, WORKFLOW_ALLOWED_SOURCES
from apps.l3.assistant.models import (
    WORKFLOWS,
    AIConversation,
    AIConversationClaimToken,
    AIMessage,
    AIProviderConfig,
    AIProviderStatus,
    AIUsageRecord,
    AIWorkflowConfig,
    KnowledgeChunk,
)

GUEST_MESSAGE_LIMIT = 3
MAX_MESSAGE_LENGTH = 2000


def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _actor_uuid(actor: Any, capability: str) -> uuid.UUID:
    if (
        actor is None
        or not getattr(actor, "is_authenticated", False)
        or not getattr(actor, "is_active", False)
    ):
        raise PermissionDeniedError("An authenticated active staff user is required.")
    require_capability(actor, capability)
    return uuid.UUID(str(actor.public_id))


def _safe_metadata(metadata: dict[str, Any]) -> dict[str, Any]:
    safe: dict[str, Any] = {}
    for key, value in metadata.items():
        if any(token in key.lower() for token in ("key", "secret", "token", "authorization", "password")):
            continue
        safe[key] = value
    return safe


# ---------------------------------------------------------------------------
# Provider & workflow configuration
# ---------------------------------------------------------------------------


def public_provider_config() -> dict[str, Any]:
    config = AIProviderConfig.objects.filter(code="primary").first()
    if config is None:
        return {
            "configured": False,
            "code": "primary",
            "provider_name": "",
            "base_url": "",
            "model": "",
            "enabled": False,
            "kill_switch": False,
            "has_key": False,
            "daily_token_quota": 0,
            "per_conversation_token_limit": 0,
            "timeout_seconds": 20,
        }
    return {
        "configured": True,
        "code": config.code,
        "provider_name": config.provider_name,
        "base_url": config.base_url,
        "model": config.model,
        "enabled": config.enabled,
        "kill_switch": config.kill_switch,
        "has_key": config.has_key,
        "daily_token_quota": config.daily_token_quota,
        "per_conversation_token_limit": config.per_conversation_token_limit,
        "timeout_seconds": config.timeout_seconds,
        "updated_at": config.updated_at.isoformat() if config.updated_at else None,
    }


def configure_provider(
    *,
    actor: Any,
    provider_name: str = "OpenAI-compatible",
    base_url: str = "",
    api_key: str | None = None,
    clear_key: bool = False,
    model: str = "",
    enabled: bool = False,
    kill_switch: bool = False,
    daily_token_quota: int = 200000,
    per_conversation_token_limit: int = 12000,
    timeout_seconds: int = 20,
) -> dict[str, Any]:
    """Owner-only provider configuration. The API key is write-only and encrypted."""
    actor_uuid = _actor_uuid(actor, "assistant.provider.manage")
    clean_url = (base_url or "").strip().rstrip("/")
    if clean_url:
        parsed = urlparse(clean_url)
        allowed = set(getattr(settings, "AIP_AI_ALLOWED_HOSTS", []) or [])
        if parsed.scheme != "https" or not parsed.netloc:
            raise ValidationError("Provider base URL must be HTTPS.")
        if parsed.hostname not in allowed:
            raise ValidationError("Provider host is not in AIP_AI_ALLOWED_HOSTS.")
    if not isinstance(daily_token_quota, int) or daily_token_quota < 0:
        raise ValidationError("daily_token_quota must be a non-negative integer.")
    if not isinstance(per_conversation_token_limit, int) or per_conversation_token_limit < 100:
        raise ValidationError("per_conversation_token_limit must be at least 100.")
    if not isinstance(timeout_seconds, int) or not 1 <= timeout_seconds <= 120:
        raise ValidationError("timeout_seconds must be between 1 and 120.")
    with transaction.atomic():
        config, _ = AIProviderConfig.objects.select_for_update().get_or_create(code="primary")
        config.provider_name = (provider_name or "OpenAI-compatible").strip()[:120]
        config.base_url = clean_url[:300]
        config.model = (model or "").strip()[:120]
        config.enabled = bool(enabled)
        config.kill_switch = bool(kill_switch)
        config.daily_token_quota = daily_token_quota
        config.per_conversation_token_limit = per_conversation_token_limit
        config.timeout_seconds = timeout_seconds
        config.updated_by = actor_uuid
        if clear_key:
            config.key_encrypted = ""
        elif api_key:
            config.key_encrypted = crypto.encrypt_secret(api_key.strip())
        config.save()
        audit_services.record(
            action="assistant.provider.configured",
            actor_id=actor_uuid,
            actor_type="user",
            target_type="AIProviderConfig",
            target_public_id=config.code,
            module="assistant",
            metadata={
                "enabled": config.enabled,
                "has_key": config.has_key,
                "kill_switch": config.kill_switch,
            },
        )
    return public_provider_config()


def get_provider_config() -> dict[str, Any] | None:
    """Internal only: returns decrypted config for the gateway. Never expose to views."""
    config = AIProviderConfig.objects.filter(code="primary", enabled=True, kill_switch=False).first()
    if config is None or not config.key_encrypted or not config.base_url:
        return None
    try:
        api_key = crypto.decrypt_secret(config.key_encrypted)
    except Exception:
        return None
    return {
        "code": config.code,
        "base_url": config.base_url,
        "api_key": api_key,
        "model": config.model,
        "timeout_seconds": config.timeout_seconds,
        "daily_token_quota": config.daily_token_quota,
        "per_conversation_token_limit": config.per_conversation_token_limit,
    }


def workflow_public_configs() -> dict[str, dict[str, Any]]:
    stored = {row.code: row for row in AIWorkflowConfig.objects.all()}
    result: dict[str, dict[str, Any]] = {}
    for code in WORKFLOWS:
        row = stored.get(code)
        result[code] = {
            "code": code,
            "enabled": row.enabled if row else True,
            "allowed_sources": list(row.allowed_sources) if row else list(WORKFLOW_ALLOWED_SOURCES[code]),
            "max_context_chunks": row.max_context_chunks if row else 5,
            "max_output_tokens": row.max_output_tokens if row else 500,
        }
    return result


def configure_workflow(
    *,
    actor: Any,
    code: str,
    enabled: bool = True,
    allowed_sources: list[str] | None = None,
    max_context_chunks: int = 5,
    max_output_tokens: int = 500,
) -> dict[str, Any]:
    actor_uuid = _actor_uuid(actor, "assistant.workflow.manage")
    if code not in WORKFLOWS:
        raise ValidationError("Unknown AI workflow.")
    base = set(WORKFLOW_ALLOWED_SOURCES[code])
    sources = list(WORKFLOW_ALLOWED_SOURCES[code]) if allowed_sources is None else list(allowed_sources)
    if not set(sources).issubset(base):
        raise ValidationError("allowed_sources must be a subset of the workflow allowlist.")
    if not isinstance(max_context_chunks, int) or not 1 <= max_context_chunks <= 12:
        raise ValidationError("max_context_chunks must be between 1 and 12.")
    if not isinstance(max_output_tokens, int) or not 50 <= max_output_tokens <= 2000:
        raise ValidationError("max_output_tokens must be between 50 and 2000.")
    with transaction.atomic():
        config, _ = AIWorkflowConfig.objects.select_for_update().get_or_create(code=code)
        config.enabled = bool(enabled)
        config.allowed_sources = sources
        config.max_context_chunks = max_context_chunks
        config.max_output_tokens = max_output_tokens
        config.updated_by = actor_uuid
        config.save()
        audit_services.record(
            action="assistant.workflow.configured",
            actor_id=actor_uuid,
            actor_type="user",
            target_type="AIWorkflowConfig",
            target_public_id=code,
            module="assistant",
            metadata={"enabled": config.enabled, "allowed_sources": sources},
        )
    return workflow_public_configs()[code]


def _workflow_config(code: str) -> dict[str, Any]:
    row = AIWorkflowConfig.objects.filter(code=code).first()
    if row is None:
        return {
            "code": code,
            "enabled": True,
            "allowed_sources": list(WORKFLOW_ALLOWED_SOURCES[code]),
            "max_context_chunks": 5,
            "max_output_tokens": 500,
        }
    return {
        "code": row.code,
        "enabled": row.enabled,
        "allowed_sources": list(row.allowed_sources),
        "max_context_chunks": row.max_context_chunks,
        "max_output_tokens": row.max_output_tokens,
    }


# ---------------------------------------------------------------------------
# Conversations, guest tokens, claims
# ---------------------------------------------------------------------------


def start_conversation(
    *,
    owner: Any = None,
    workflow: str = "aquatic_expert",
    language: str = "fa",
    guest_token: str | None = None,
) -> tuple[AIConversation, str | None]:
    """Create a conversation. Guests receive a one-time opaque token (stored hashed)."""
    if workflow not in WORKFLOWS:
        raise ValidationError("Unknown AI workflow.")
    if language not in {"fa", "en"}:
        language = "fa"
    is_authenticated = bool(owner is not None and getattr(owner, "is_authenticated", False))
    raw_token: str | None = None
    token_hash = ""
    if not is_authenticated:
        raw_token = guest_token if guest_token and len(guest_token) >= 32 else secrets.token_urlsafe(32)
        token_hash = _hash_token(raw_token)
    conversation = AIConversation.objects.create(
        owner=owner if is_authenticated else None,
        guest_token_hash=token_hash,
        workflow=workflow,
        language=language,
    )
    return conversation, raw_token


def guest_token_hash(raw_token: str) -> str:
    return _hash_token(raw_token or "")


def conversation_for_guest(raw_token: str) -> AIConversation | None:
    if not raw_token:
        return None
    return AIConversation.objects.filter(
        guest_token_hash=_hash_token(raw_token),
        owner__isnull=True,
        status="active",
    ).first()


def conversation_for_owner(owner: Any, conversation_id: Any) -> AIConversation | None:
    if owner is None or not getattr(owner, "is_authenticated", False):
        return None
    try:
        public_id = uuid.UUID(str(conversation_id))
    except ValueError, TypeError, AttributeError:
        return None
    return AIConversation.objects.filter(owner=owner, public_id=public_id).first()


def list_conversations_for_owner(owner: Any, limit: int = 20) -> list[AIConversation]:
    if owner is None or not getattr(owner, "is_authenticated", False):
        return []
    return list(
        AIConversation.objects.filter(owner=owner, status__in=["active", "claimed"]).order_by(
            "-updated_at", "-id"
        )[: max(1, min(int(limit), 50))]
    )


def conversation_messages(conversation: AIConversation, limit: int = 100) -> list[AIMessage]:
    return list(conversation.messages.order_by("id")[: max(1, min(int(limit), 200))])


def delete_conversation(*, actor: Any, conversation_id: Any) -> None:
    if actor is None or not getattr(actor, "is_authenticated", False):
        raise PermissionDeniedError("Authentication is required.")
    conversation = conversation_for_owner(actor, conversation_id)
    if conversation is None:
        raise NotFoundError("Conversation not found.")
    with transaction.atomic():
        conversation.messages.all().delete()
        conversation.status = "deleted"
        conversation.updated_at = timezone.now()
        conversation.save(update_fields=["status", "updated_at"])


def create_claim_token(conversation: AIConversation) -> str:
    """Issue a short-lived one-time claim token for a guest conversation."""
    raw = secrets.token_urlsafe(32)
    ttl = int(getattr(settings, "AIP_AI_CLAIM_TOKEN_TTL_SECONDS", 900))
    AIConversationClaimToken.objects.create(
        conversation=conversation,
        token_hash=_hash_token(raw),
        expires_at=timezone.now() + timedelta(seconds=ttl),
    )
    return raw


def claim_conversation(*, actor: Any, raw_token: str) -> AIConversation:
    """Claim a guest conversation with a one-time token.

    - Same owner replay returns the conversation (idempotent).
    - Another account or expired/used token is rejected.
    """
    if (
        actor is None
        or not getattr(actor, "is_authenticated", False)
        or not getattr(actor, "is_active", False)
    ):
        raise ClaimRejectedError("Authentication is required to claim a conversation.")
    if not raw_token:
        raise ClaimRejectedError("A claim token is required.")
    token_hash = _hash_token(raw_token)
    now = timezone.now()
    with transaction.atomic():
        token = (
            AIConversationClaimToken.objects.select_for_update()
            .select_related("conversation")
            .filter(token_hash=token_hash)
            .first()
        )
        if token is None:
            raise ClaimRejectedError("Claim token is invalid.")
        conversation = AIConversation.objects.select_for_update().get(pk=token.conversation_id)
        if token.used_at is not None:
            if conversation.owner_id == actor.pk:
                return conversation
            raise ClaimRejectedError("Claim token was already used.")
        if token.expires_at < now:
            raise ClaimRejectedError("Claim token has expired.")
        if conversation.status == "deleted":
            raise ClaimRejectedError("Conversation is no longer available.")
        if conversation.owner_id is not None and conversation.owner_id != actor.pk:
            raise ClaimRejectedError("Conversation is owned by another account.")
        conversation.owner = actor
        conversation.status = "claimed"
        conversation.claimed_at = now
        conversation.guest_token_hash = ""
        conversation.save(update_fields=["owner", "status", "claimed_at", "guest_token_hash", "updated_at"])
        token.used_at = now
        token.used_by = uuid.UUID(str(actor.public_id))
        token.save(update_fields=["used_at", "used_by"])
        audit_services.record(
            action="assistant.conversation.claimed",
            actor_id=token.used_by,
            actor_type="user",
            target_type="AIConversation",
            target_public_id=conversation.public_id,
            module="assistant",
            metadata={"workflow": conversation.workflow},
        )
    return conversation


# ---------------------------------------------------------------------------
# Messaging
# ---------------------------------------------------------------------------


def _check_rate_limit(actor_key: str) -> None:
    limit = int(getattr(settings, "AIP_AI_RATE_LIMIT_PER_MINUTE", 20))
    if limit <= 0:
        return
    key = f"assistant:rate:{actor_key}:{int(time.time() // 60)}"
    count = cache.get(key, 0)
    if int(count) >= limit:
        raise RateLimitError("Too many assistant messages. Try again shortly.")
    try:
        cache.add(key, 1, timeout=120)
        cache.incr(key)
    except Exception:  # noqa: S110
        pass


def _provider_circuit_open(provider_code: str) -> bool:
    status = AIProviderStatus.objects.filter(provider_code=provider_code).first()
    return bool(status and status.circuit_open_until and status.circuit_open_until > timezone.now())


def _record_provider_success(provider_code: str) -> None:
    AIProviderStatus.objects.update_or_create(
        provider_code=provider_code,
        defaults={
            "healthy": True,
            "consecutive_failures": 0,
            "circuit_open_until": None,
            "last_success_at": timezone.now(),
        },
    )


def _record_provider_failure(provider_code: str) -> None:
    threshold = int(getattr(settings, "AIP_AI_CIRCUIT_FAILURE_THRESHOLD", 3))
    open_seconds = int(getattr(settings, "AIP_AI_CIRCUIT_OPEN_SECONDS", 60))
    status, _ = AIProviderStatus.objects.get_or_create(provider_code=provider_code)
    status.consecutive_failures += 1
    status.healthy = False
    status.last_failure_at = timezone.now()
    if status.consecutive_failures >= threshold:
        status.circuit_open_until = timezone.now() + timedelta(seconds=open_seconds)
    status.save()


def _enforce_quotas(conversation: AIConversation, config: dict[str, Any]) -> None:
    per_conv = int(config.get("per_conversation_token_limit") or 12000)
    used_conv = (
        AIUsageRecord.objects.filter(conversation=conversation, success=True).aggregate(
            total=Sum("input_tokens")
        )["total"]
        or 0
    ) + (
        AIUsageRecord.objects.filter(conversation=conversation, success=True).aggregate(
            total=Sum("output_tokens")
        )["total"]
        or 0
    )
    if used_conv >= per_conv:
        raise QuotaExceededError("Conversation token quota reached.")
    daily = int(config.get("daily_token_quota") or 0)
    start_of_day = timezone.now().replace(hour=0, minute=0, second=0, microsecond=0)
    daily_used = (
        AIUsageRecord.objects.filter(created_at__gte=start_of_day, success=True).aggregate(
            total=Sum("input_tokens")
        )["total"]
        or 0
    ) + (
        AIUsageRecord.objects.filter(created_at__gte=start_of_day, success=True).aggregate(
            total=Sum("output_tokens")
        )["total"]
        or 0
    )
    if daily > 0 and daily_used >= daily:
        raise QuotaExceededError("Daily AI token quota reached.")


def post_message(
    *,
    conversation: AIConversation,
    content: str,
    actor: Any = None,
    actor_key: str = "",
) -> dict[str, Any]:
    """Post a user message and get a grounded assistant answer.

    Guest limit (3 messages) and quotas are enforced server-side before any
    provider call. Provider failures create a safe fallback assistant message.
    """
    text = (content or "").strip()
    if not text:
        raise ValidationError("Message cannot be empty.")
    if len(text) > MAX_MESSAGE_LENGTH:
        raise ValidationError("Message is too long.")
    is_guest = conversation.owner_id is None
    if is_guest and conversation.guest_message_count >= GUEST_MESSAGE_LIMIT:
        raise GuestLimitReachedError("Guest limit reached. Sign in to continue the conversation.")
    workflow_cfg = _workflow_config(conversation.workflow)
    if not workflow_cfg["enabled"]:
        raise ProviderUnavailableError("This assistant workflow is disabled.")
    rate_key = actor_key or (
        f"owner:{conversation.owner_id}" if conversation.owner_id else f"guest:{conversation.pk}"
    )
    _check_rate_limit(rate_key)
    config = get_provider_config()
    if config is not None:
        _enforce_quotas(conversation, config)
    owner_public_id: str | None = None
    if conversation.owner_id is not None:
        owner = getattr(conversation, "owner", None)
        owner_public_id = str(owner.public_id) if owner is not None else None
    if owner_public_id is None and conversation.owner_id is not None:
        owner_public_id = str(conversation.owner.public_id if conversation.owner else "") or None

    citations = retrieval.retrieve(
        workflow=conversation.workflow,
        language=conversation.language,
        query=text,
        owner_public_id=owner_public_id,
        configured_sources=workflow_cfg["allowed_sources"],
        limit=workflow_cfg["max_context_chunks"],
    )
    history = [
        {"role": item.role, "content": item.content}
        for item in conversation.messages.order_by("-id")[:6][::-1]
    ]
    messages = gateway_module.build_prompt(
        workflow=conversation.workflow,
        language=conversation.language,
        question=text,
        context_blocks=citations,
        history=history,
    )
    fallback_text = (
        "The assistant is temporarily unavailable. Please try again later."
        if conversation.language == "en"
        else "دستیار هوش مصنوعی موقتاً در دسترس نیست. لطفاً بعداً دوباره تلاش کنید."
    )
    fake_allowed = gateway_module.fake_adapter_allowed()
    provider_code = "primary"
    started = time.monotonic()
    result: gateway_module.GatewayResult | None = None
    error_code = ""
    if not fake_allowed:
        if config is None:
            error_code = "provider_not_configured"
        elif _provider_circuit_open(provider_code):
            error_code = "circuit_open"
        else:
            provider_cfg = gateway_module.ProviderConfig(
                code=provider_code,
                base_url=config["base_url"],
                api_key=config["api_key"],
                model=config["model"],
                timeout_seconds=config["timeout_seconds"],
            )
            try:
                provider_result = gateway_module.get_gateway(provider_cfg).complete(messages, provider_cfg)
                result = provider_result
                _record_provider_success(provider_code)
            except gateway_module.GatewayError as exc:
                error_code = exc.code
                _record_provider_failure(provider_code)
            except Exception:
                error_code = "provider_error"
                _record_provider_failure(provider_code)
    else:
        provider_cfg = gateway_module.ProviderConfig(
            code="fake",
            base_url="",
            api_key="",
            model="deterministic-fake",
            timeout_seconds=5,
        )
        result = gateway_module.DeterministicFakeGateway().complete(messages, provider_cfg)
    latency_ms = int((time.monotonic() - started) * 1000)
    with transaction.atomic():
        locked = AIConversation.objects.select_for_update().get(pk=conversation.pk)
        if is_guest and locked.guest_message_count >= GUEST_MESSAGE_LIMIT:
            raise GuestLimitReachedError("Guest limit reached. Sign in to continue the conversation.")
        user_message = AIMessage.objects.create(conversation=locked, role="user", content=text)
        locked.message_count += 1
        if is_guest:
            locked.guest_message_count += 1
        if result is not None:
            assistant_message = AIMessage.objects.create(
                conversation=locked,
                role="assistant",
                content=result.content,
                citations=citations,
                provider_metadata=_safe_metadata(
                    {**result.provider_metadata, "latency_ms": latency_ms, "citation_count": len(citations)}
                ),
            )
            AIUsageRecord.objects.create(
                conversation=locked,
                provider_code=str(result.provider_metadata.get("adapter", "fake"))[:32],
                workflow=locked.workflow,
                input_tokens=result.input_tokens,
                output_tokens=result.output_tokens,
                latency_ms=latency_ms,
                success=True,
            )
        else:
            assistant_message = AIMessage.objects.create(
                conversation=locked,
                role="assistant",
                content=fallback_text,
                citations=[],
                provider_metadata=_safe_metadata({"latency_ms": latency_ms}),
                error_state=error_code or "provider_unavailable",
            )
            AIUsageRecord.objects.create(
                conversation=locked,
                provider_code=provider_code,
                workflow=locked.workflow,
                latency_ms=latency_ms,
                success=False,
                error_code=error_code or "provider_unavailable",
            )
        locked.updated_at = timezone.now()
        locked.save(update_fields=["message_count", "guest_message_count", "updated_at"])
    conversation.message_count = locked.message_count
    conversation.guest_message_count = locked.guest_message_count
    return {
        "user_message": user_message,
        "assistant_message": assistant_message,
        "citations": citations,
        "error_state": assistant_message.error_state,
        "guest_remaining": (
            max(GUEST_MESSAGE_LIMIT - conversation.guest_message_count, 0) if is_guest else None
        ),
        "disclaimer": DISCLAIMER[conversation.language],
    }


def set_message_feedback(
    *, actor: Any, conversation: AIConversation, message_id: Any, helpful: bool
) -> AIMessage:
    if conversation.owner_id is None or actor is None or conversation.owner_id != getattr(actor, "pk", None):
        raise PermissionDeniedError("Only the conversation owner can rate messages.")
    message = conversation.messages.filter(pk=message_id, role="assistant").first()
    if message is None:
        raise NotFoundError("Message not found.")
    metadata = dict(message.provider_metadata or {})
    metadata["feedback"] = {"helpful": bool(helpful), "at": timezone.now().isoformat()}
    message.provider_metadata = metadata
    message.save(update_fields=["provider_metadata"])
    return message


def record_guest_turn_limit_state(conversation: AIConversation) -> int:
    return max(GUEST_MESSAGE_LIMIT - conversation.guest_message_count, 0)


# ---------------------------------------------------------------------------
# Background jobs
# ---------------------------------------------------------------------------


def purge_expired_conversations(*, now: Any = None, retention_days: int | None = None) -> dict[str, Any]:
    """Delete conversations older than the configured retention period.

    ODD-10: retention is configurable. If AIP_AI_RETENTION_DAYS is unset,
    nothing is purged (no invented policy).
    """
    days = retention_days
    if days is None:
        raw = getattr(settings, "AIP_AI_RETENTION_DAYS", None)
        if raw in (None, ""):
            return {"deleted": 0, "skipped": True, "reason": "retention_policy_unset"}
        days = int(raw)
    if days < 0:
        raise ValueError("retention_days must be >= 0")
    current = now or timezone.now()
    cutoff = current - timedelta(days=days)
    with transaction.atomic():
        stale = list(AIConversation.objects.filter(updated_at__lt=cutoff).values_list("pk", flat=True)[:500])
        if not stale:
            return {"deleted": 0, "skipped": False, "cutoff": cutoff.isoformat()}
        AIMessage.objects.filter(conversation_id__in=stale).delete()
        AIConversationClaimToken.objects.filter(conversation_id__in=stale).delete()
        AIConversation.objects.filter(pk__in=stale).delete()
    return {"deleted": len(stale), "skipped": False, "cutoff": cutoff.isoformat()}


def provider_health_check() -> dict[str, Any]:
    """Bounded health probe: fake adapter always healthy; real provider uses config presence."""
    if gateway_module.fake_adapter_allowed():
        _record_provider_success("fake")
        return {"provider": "fake", "healthy": True}
    config = get_provider_config()
    if config is None:
        return {"provider": "primary", "healthy": False, "reason": "not_configured"}
    healthy = not _provider_circuit_open("primary")
    return {"provider": "primary", "healthy": healthy}


def chunk_scope_counts() -> dict[str, int]:
    from django.db.models import Count

    rows = (
        KnowledgeChunk.objects.values("visibility", "source_type")
        .annotate(count=Count("id"))
        .order_by("visibility", "source_type")
    )
    return {f"{row['visibility']}:{row['source_type']}": row["count"] for row in rows}
