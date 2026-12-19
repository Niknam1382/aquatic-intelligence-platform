"""Assistant pages: guest/owner chat, one-time claim, and owner AI configuration."""

from __future__ import annotations

from urllib.parse import quote

from django.conf import settings
from django.core import signing
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.utils import translation
from django.views.decorators.http import require_http_methods

from apps.l0.core import i18n
from apps.l0.core.errors import AppError, PermissionDeniedError
from apps.l1.identity.capabilities import can
from apps.l3.assistant import services
from apps.l3.assistant.errors import ClaimRejectedError, GuestLimitReachedError
from apps.l3.assistant.models import WORKFLOW_CHOICES, AIConversation, AIMessage

GUEST_COOKIE = "aip_ai_guest"
GUEST_SALT = "aip.ai.guest"


def _language(request: HttpRequest, language: str) -> str:
    if language not in i18n.SUPPORTED_LANGUAGES or not i18n.language_enabled(language):
        return i18n.default_language()
    request.shell_language = language  # type: ignore[attr-defined]
    return language


def _guest_cookie_token(request: HttpRequest) -> str:
    raw = request.COOKIES.get(GUEST_COOKIE, "")
    if not raw:
        return ""
    try:
        value = signing.loads(raw, salt=GUEST_SALT)
        return str(value) if isinstance(value, str) else ""
    except Exception:
        return ""


def _seo(request: HttpRequest, language: str, title: str, path: str) -> dict[str, object]:
    return {
        "title": title,
        "description": "",
        "canonical": request.build_absolute_uri(path),
        "robots": "noindex, nofollow",
        "og_type": "website",
        "alternate_links": [],
    }


def _conversation_for_request(
    request: HttpRequest, user: object, conversation_id: str | None
) -> AIConversation | None:
    if getattr(user, "is_authenticated", False):
        if conversation_id:
            return services.conversation_for_owner(user, conversation_id)
        return None
    token = _guest_cookie_token(request)
    conversation = services.conversation_for_guest(token)
    if conversation is None:
        return None
    if conversation_id and str(conversation.public_id) != str(conversation_id):
        return None
    return conversation


@require_http_methods(["GET", "POST"])
def assistant_home(request: HttpRequest, language: str) -> HttpResponse:
    language = _language(request, language)
    user = getattr(request, "user", None)
    authenticated = bool(getattr(user, "is_authenticated", False))
    error = ""
    status = 200
    workflow = request.POST.get("workflow") if request.method == "POST" else request.GET.get("workflow")
    if workflow not in dict(WORKFLOW_CHOICES):
        workflow = "aquatic_expert"
    conversation = _conversation_for_request(
        request, user, request.POST.get("conversation") or request.GET.get("conversation")
    )
    new_guest_token: str | None = None
    if request.method == "POST":
        action = request.POST.get("action", "")
        try:
            if action == "start":
                conversation, new_guest_token = services.start_conversation(
                    owner=user if authenticated else None,
                    workflow=workflow,
                    language=language,
                )
                response = redirect(f"/{language}/assistant/?conversation={conversation.public_id}")
                if new_guest_token:
                    response.set_cookie(
                        GUEST_COOKIE,
                        signing.dumps(new_guest_token, salt=GUEST_SALT),
                        httponly=True,
                        samesite="Lax",
                        secure=not settings.DEBUG and not settings.TESTING,
                        max_age=60 * 60 * 24,
                    )
                with translation.override(language):
                    response["Content-Language"] = language
                return response
            if action == "send":
                if conversation is None:
                    raise PermissionDeniedError("Conversation not found.")
                actor_key = (
                    f"owner:{getattr(user, 'pk', None)}"
                    if authenticated
                    else f"guest:{str(conversation.public_id)[:16]}"
                )
                services.post_message(
                    conversation=conversation,
                    content=request.POST.get("message", ""),
                    actor=user if authenticated else None,
                    actor_key=actor_key,
                )
            elif action == "delete" and conversation is not None and authenticated:
                services.delete_conversation(actor=user, conversation_id=conversation.public_id)
                conversation = None
            elif action == "feedback" and conversation is not None and authenticated:
                services.set_message_feedback(
                    actor=user,
                    conversation=conversation,
                    message_id=request.POST.get("message_id"),
                    helpful=request.POST.get("helpful") == "1",
                )
        except GuestLimitReachedError as exc:
            error = exc.message
            status = 401
        except AppError as exc:
            error = exc.message
            status = exc.http_status
    # Reload conversation messages after POST (separate name from Django flash messages).
    chat_messages: list[AIMessage] = []
    claim_token = ""
    if conversation is not None:
        chat_messages = services.conversation_messages(conversation)
        if not authenticated and conversation.owner_id is None:
            claim_token = services.create_claim_token(conversation)
    with translation.override(language):
        return render(
            request,
            "assistant/index.html",
            {
                "language": language,
                "is_home": False,
                "workflow": workflow,
                "workflows": WORKFLOW_CHOICES,
                "conversation": conversation,
                "chat_messages": chat_messages,
                "error": error,
                "status": status,
                "claim_token": claim_token,
                "is_guest": not authenticated,
                "seo": _seo(
                    request, language, translation.gettext("AI assistant"), f"/{language}/assistant/"
                ),
            },
            status=status,
        )


@require_http_methods(["GET", "POST"])
def assistant_claim(request: HttpRequest, language: str) -> HttpResponse:
    language = _language(request, language)
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        next_path = quote(request.get_full_path())
        return redirect(f"/{language}/account/login/?next={next_path}")
    token = request.POST.get("token") or request.GET.get("token") or ""
    error = ""
    status = 200
    if request.method == "POST":
        try:
            conversation = services.claim_conversation(actor=user, raw_token=token)
            return redirect(f"/{language}/assistant/?conversation={conversation.public_id}")
        except ClaimRejectedError as exc:
            error = exc.message
            status = 409
    with translation.override(language):
        return render(
            request,
            "assistant/claim.html",
            {
                "language": language,
                "is_home": False,
                "token": token,
                "error": error,
                "seo": _seo(
                    request,
                    language,
                    translation.gettext("Claim conversation"),
                    f"/{language}/assistant/claim/",
                ),
            },
            status=status,
        )


@require_http_methods(["GET", "POST"])
def assistant_manage(request: HttpRequest, language: str) -> HttpResponse:
    language = _language(request, language)
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return redirect(f"/{language}/account/login/?next={quote(request.get_full_path())}")
    if not (can(user, "assistant.provider.manage") or can(user, "assistant.workflow.manage")):
        with translation.override(language):
            return render(request, "404.html", {"language": language}, status=404)
    error = ""
    message = ""
    status = 200
    if request.method == "POST":
        action = request.POST.get("action", "")
        try:
            if action == "provider":
                services.configure_provider(
                    actor=user,
                    provider_name=request.POST.get("provider_name", "OpenAI-compatible"),
                    base_url=request.POST.get("base_url", ""),
                    api_key=request.POST.get("api_key") or None,
                    clear_key=request.POST.get("clear_key") == "1",
                    model=request.POST.get("model", ""),
                    enabled=request.POST.get("enabled") == "1",
                    kill_switch=request.POST.get("kill_switch") == "1",
                    daily_token_quota=int(request.POST.get("daily_token_quota") or 200000),
                    per_conversation_token_limit=int(
                        request.POST.get("per_conversation_token_limit") or 12000
                    ),
                    timeout_seconds=int(request.POST.get("timeout_seconds") or 20),
                )
                message = translation.gettext("Provider configuration saved.")
            elif action == "workflow":
                sources = [s for s in request.POST.getlist("allowed_sources") if s]
                services.configure_workflow(
                    actor=user,
                    code=request.POST.get("code", ""),
                    enabled=request.POST.get("enabled") == "1",
                    allowed_sources=sources,
                    max_context_chunks=int(request.POST.get("max_context_chunks") or 5),
                    max_output_tokens=int(request.POST.get("max_output_tokens") or 500),
                )
                message = translation.gettext("Workflow configuration saved.")
        except AppError as exc:
            error = exc.message
            status = exc.http_status
    provider = services.public_provider_config()
    with translation.override(language):
        return render(
            request,
            "assistant/manage.html",
            {
                "language": language,
                "is_home": False,
                "provider": provider,
                "workflows": services.workflow_public_configs(),
                "error": error,
                "message": message,
                "has_more": False,
                "seo": _seo(
                    request, language, translation.gettext("AI configuration"), f"/{language}/manage/ai/"
                ),
            },
            status=status,
        )
