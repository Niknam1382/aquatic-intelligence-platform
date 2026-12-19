"""SEO growth services: deterministic audit suggestions, human approval, GSC sync.

AI/audit output is never applied automatically. Every applied change requires an
explicit approval by a user with `seo.approve`, followed by an explicit apply
through the owning module's services. No ranking promises are made anywhere.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import date, datetime, timedelta
from typing import Any

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from apps.l0.audit import services as audit_services
from apps.l0.core import crypto
from apps.l0.core.errors import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    UnavailableError,
    ValidationError,
)
from apps.l1.identity.capabilities import require_capability
from apps.l3.seo.models import (
    GscConnection,
    GscMetric,
    GscSyncRun,
    SeoRedirect,
    SeoSuggestion,
)

FIVE_PART_KEYS = (
    "problem",
    "why_it_matters",
    "recommended_action",
    "where",
    "how_to_verify",
)
FORBIDDEN_PROMISES = ("guarantee", "rank #1", "first page guaranteed", "تضمین رتبه")


def explanation_five_parts(
    *,
    problem: str,
    why_it_matters: str,
    recommended_action: str,
    where: str,
    how_to_verify: str,
) -> dict[str, str]:
    """Fixed five-part explanation contract for every SEO recommendation."""
    parts = {
        "problem": problem.strip(),
        "why_it_matters": why_it_matters.strip(),
        "recommended_action": recommended_action.strip(),
        "where": where.strip(),
        "how_to_verify": how_to_verify.strip(),
    }
    for key in FIVE_PART_KEYS:
        if not parts[key]:
            raise ValidationError(f"SEO explanation is missing required part: {key}")
    lowered = " ".join(parts.values()).lower()
    for phrase in FORBIDDEN_PROMISES:
        if phrase in lowered:
            raise ValidationError("SEO explanations must not promise ranking outcomes.")
    return parts


def _actor_uuid(actor: Any, capability: str) -> uuid.UUID:
    if (
        actor is None
        or not getattr(actor, "is_authenticated", False)
        or not getattr(actor, "is_active", False)
    ):
        raise PermissionDeniedError("An authenticated active staff user is required.")
    require_capability(actor, capability)
    return uuid.UUID(str(actor.public_id))


def _audit(
    actor_uuid: uuid.UUID | None,
    action: str,
    target_type: str,
    target_id: Any,
    metadata: dict[str, Any] | None = None,
) -> None:
    audit_services.record(
        action=action,
        actor_id=actor_uuid,
        actor_type="user" if actor_uuid else "system",
        target_type=target_type,
        target_public_id=target_id,
        module="seo",
        metadata=metadata or {},
    )


def _suggestion_by_id(suggestion: SeoSuggestion | str | uuid.UUID) -> SeoSuggestion:
    if isinstance(suggestion, SeoSuggestion):
        return suggestion
    try:
        public_id = uuid.UUID(str(suggestion))
    except (ValueError, TypeError, AttributeError) as exc:
        raise NotFoundError("Suggestion not found.") from exc
    found = SeoSuggestion.objects.filter(public_id=public_id).first()
    if found is None:
        raise NotFoundError("Suggestion not found.")
    return found


# ---------------------------------------------------------------------------
# Suggestions
# ---------------------------------------------------------------------------


def create_suggestion(
    *,
    entity_type: str,
    entity_id: str,
    language: str,
    category: str,
    issue: str,
    why_it_matters: str,
    proposed_change: dict[str, Any],
    expected_benefit: str,
    evidence: dict[str, Any] | None = None,
    source: str = "audit",
    actor_id: uuid.UUID | str | None = None,
) -> SeoSuggestion:
    explanation_five_parts(
        problem=issue,
        why_it_matters=why_it_matters,
        recommended_action=str(
            proposed_change.get("summary") or "Apply the proposed change to the page metadata."
        ),
        where=str(evidence.get("page_url") if evidence else "/"),
        how_to_verify=(
            "Open the entity in the owning module after approval and confirm the updated fields are public."
        ),
    )
    clean_issue = issue.strip()[:300]
    clean_why = why_it_matters.strip()
    clean_benefit = expected_benefit.strip()
    if not clean_issue or not clean_why or not clean_benefit:
        raise ValidationError("Suggestions require issue, why_it_matters, and expected_benefit.")
    if source not in {"audit", "ai"}:
        raise ValidationError("Unsupported suggestion source.")
    return SeoSuggestion.objects.create(
        entity_type=entity_type[:20],
        entity_id=str(entity_id)[:64],
        language=language if language in {"fa", "en"} else "fa",
        category=category,
        issue=clean_issue,
        why_it_matters=clean_why,
        proposed_change=proposed_change,
        expected_benefit=clean_benefit,
        evidence=evidence or {},
        source=source,
        created_by=uuid.UUID(str(actor_id)) if actor_id else None,
    )


def create_ai_suggestion(
    *,
    actor: Any | None,
    entity_type: str,
    entity_id: str,
    language: str,
    category: str,
    issue: str,
    why_it_matters: str,
    proposed_change: dict[str, Any],
    expected_benefit: str,
    evidence: dict[str, Any] | None = None,
) -> SeoSuggestion:
    """AI-suggested change. Always created in suggested state; never auto-applied."""
    actor_uuid = _actor_uuid(actor, "seo.manage") if actor is not None else None
    evidence = dict(evidence or {})
    evidence["ai_generated"] = True
    suggestion = create_suggestion(
        entity_type=entity_type,
        entity_id=entity_id,
        language=language,
        category=category,
        issue=issue,
        why_it_matters=why_it_matters,
        proposed_change=proposed_change,
        expected_benefit=expected_benefit,
        evidence=evidence,
        source="ai",
        actor_id=actor_uuid,
    )
    _audit(actor_uuid, "seo.suggestion.created", "SeoSuggestion", suggestion.public_id, {"source": "ai"})
    return suggestion


def audit_findings(*, limit: int = 500) -> list[dict[str, Any]]:
    """Deterministic technical audit findings from public catalog/knowledge rows."""
    from apps.l2.catalog import queries as catalog_queries
    from apps.l2.knowledge import queries as knowledge_queries

    findings: list[dict[str, Any]] = []
    for row in catalog_queries.active_product_translation_rows(limit=limit):
        base = f"/{row['language_code']}/catalog/{row['slug']}/"
        if not (row.get("seo_title") or "").strip():
            findings.append(
                {
                    "entity_type": "product",
                    "entity_id": str(row["product_id"]),
                    "language": row["language_code"],
                    "category": "metadata",
                    "issue": "Missing SEO title on product page",
                    "why_it_matters": (
                        "Search engines build the result title from the page; "
                        "a clear title helps shoppers understand the page before clicking."
                    ),
                    "proposed_change": {
                        "field": "seo_title",
                        "value": row["name"][:60],
                        "summary": "Set a descriptive SEO title from the product name.",
                    },
                    "expected_benefit": (
                        "Clearer search snippets may improve click-through quality from organic results."
                    ),
                    "evidence": {"page_url": base, "current": row.get("seo_title") or ""},
                }
            )
        if not (row.get("seo_description") or "").strip():
            findings.append(
                {
                    "entity_type": "product",
                    "entity_id": str(row["product_id"]),
                    "language": row["language_code"],
                    "category": "metadata",
                    "issue": "Missing SEO description on product page",
                    "why_it_matters": (
                        "Without a meta description, search engines pick arbitrary page text for the snippet."
                    ),
                    "proposed_change": {
                        "field": "seo_description",
                        "value": (row.get("short_description") or row.get("description") or row["name"])[
                            :150
                        ],
                        "summary": "Add a concise meta description summarising the product.",
                    },
                    "expected_benefit": "More relevant snippets can improve visitor intent match.",
                    "evidence": {"page_url": base, "current": row.get("seo_description") or ""},
                }
            )
    for row in knowledge_queries.published_article_translation_rows(limit=limit):
        base = f"/{row['language_code']}/knowledge/{row['slug']}/"
        if not (row.get("seo_title") or "").strip():
            findings.append(
                {
                    "entity_type": "knowledge",
                    "entity_id": str(row["article_id"]),
                    "language": row["language_code"],
                    "category": "metadata",
                    "issue": "Missing SEO title on knowledge article",
                    "why_it_matters": (
                        "Knowledge articles are the main organic entry pages; "
                        "titles clarify the topic in search results."
                    ),
                    "proposed_change": {
                        "field": "seo_title",
                        "value": row["title"][:60],
                        "summary": "Set the article SEO title from its title.",
                    },
                    "expected_benefit": "Clearer topic signals in search snippets.",
                    "evidence": {"page_url": base, "current": row.get("seo_title") or ""},
                }
            )
    return findings


def rebuild_audit_suggestions(actor_id: uuid.UUID | str | None = None) -> dict[str, Any]:
    """Deterministically generate suggestions for findings without an existing open one."""
    created = 0
    skipped = 0
    for finding in audit_findings():
        exists = SeoSuggestion.objects.filter(
            entity_type=finding["entity_type"],
            entity_id=finding["entity_id"],
            language=finding["language"],
            category=finding["category"],
            issue=finding["issue"],
            status__in=[SeoSuggestion.STATUS_SUGGESTED, SeoSuggestion.STATUS_APPROVED],
        ).exists()
        if exists:
            skipped += 1
            continue
        create_suggestion(**finding, actor_id=actor_id)
        created += 1
    if actor_id:
        _audit(
            uuid.UUID(str(actor_id)),
            "seo.audit.rebuilt",
            "SeoSuggestion",
            "batch",
            {"created": created, "skipped": skipped},
        )
    return {"created": created, "skipped": skipped}


def approve_suggestion(
    *, actor: Any, suggestion: SeoSuggestion | str | uuid.UUID, approve: bool = True, note: str = ""
) -> SeoSuggestion:
    actor_uuid = _actor_uuid(actor, "seo.approve")
    target = _suggestion_by_id(suggestion)
    with transaction.atomic():
        locked = SeoSuggestion.objects.select_for_update().get(pk=target.pk)
        if locked.status != SeoSuggestion.STATUS_SUGGESTED:
            raise ValidationError("Only suggested items can be approved or rejected.")
        locked.status = SeoSuggestion.STATUS_APPROVED if approve else SeoSuggestion.STATUS_REJECTED
        if approve:
            locked.approver = actor_uuid
            locked.approved_at = timezone.now()
        locked.save(update_fields=["status", "approver", "approved_at", "updated_at"])
        _audit(
            actor_uuid,
            "seo.suggestion.approved" if approve else "seo.suggestion.rejected",
            "SeoSuggestion",
            locked.public_id,
            {"note": note[:300]},
        )
    return locked


def apply_suggestion(*, actor: Any, suggestion: SeoSuggestion | str | uuid.UUID) -> SeoSuggestion:
    """Apply an approved suggestion through the owning module's services only."""
    actor_uuid = _actor_uuid(actor, "seo.apply")
    target = _suggestion_by_id(suggestion)
    with transaction.atomic():
        locked = SeoSuggestion.objects.select_for_update().get(pk=target.pk)
        if locked.status != SeoSuggestion.STATUS_APPROVED or locked.approver is None:
            raise ValidationError("Only human-approved suggestions can be applied.")
        change = locked.proposed_change or {}
        field = change.get("field")
        value = change.get("value")
        result: dict[str, Any] = {}
        if not field or value is None:
            raise ValidationError("This suggestion has no applicable field change.")
        if locked.entity_type == "product":
            from apps.l2.catalog import queries as catalog_queries
            from apps.l2.catalog import services as catalog_services

            row = catalog_queries.product_translation_row(locked.entity_id, locked.language)
            if row is None:
                raise NotFoundError("Target product translation not found.")
            seo_title = value if field == "seo_title" else row.get("seo_title") or ""
            seo_description = value if field == "seo_description" else row.get("seo_description") or ""
            catalog_services.update_product_seo_metadata(
                actor=actor,
                product_public_id=locked.entity_id,
                language=locked.language,
                seo_title=seo_title,
                seo_description=seo_description,
            )
            result = {"entity_type": "product", "language": locked.language, "field": field}
            new_slug = change.get("new_slug")
            if new_slug and new_slug != row.get("slug"):
                _create_redirect(
                    from_path=f"/{locked.language}/catalog/{row['slug']}/",
                    to_path=f"/{locked.language}/catalog/{new_slug}/",
                    entity_type="product",
                    entity_id=locked.entity_id,
                    suggestion=locked,
                    actor_uuid=actor_uuid,
                )
                result["redirect_created"] = True
        elif locked.entity_type == "knowledge":
            from apps.l2.knowledge import queries as knowledge_queries
            from apps.l2.knowledge import services as knowledge_services

            row = knowledge_queries.published_article_translation_row(locked.entity_id, locked.language)
            if row is None:
                raise NotFoundError("Target article translation not found.")
            seo_title = value if field == "seo_title" else row.get("seo_title") or ""
            seo_description = value if field == "seo_description" else row.get("seo_description") or ""
            knowledge_services.update_article_seo_metadata(
                actor=actor,
                article=locked.entity_id,
                language=locked.language,
                seo_title=seo_title,
                seo_description=seo_description,
                reason="SEO suggestion approved and applied",
            )
            result = {"entity_type": "knowledge", "language": locked.language, "field": field}
        else:
            raise ValidationError("This entity type must be updated manually in its owning module.")
        locked.status = SeoSuggestion.STATUS_APPLIED
        locked.applied_at = timezone.now()
        locked.application_result = result
        locked.save(update_fields=["status", "applied_at", "application_result", "updated_at"])
        _audit(actor_uuid, "seo.suggestion.applied", "SeoSuggestion", locked.public_id, result)
    return locked


def _create_redirect(
    *,
    from_path: str,
    to_path: str,
    entity_type: str,
    entity_id: str,
    suggestion: SeoSuggestion | None,
    actor_uuid: uuid.UUID,
) -> SeoRedirect:
    if not from_path.startswith("/") or not to_path.startswith("/") or from_path == to_path:
        raise ValidationError("Redirect paths must be distinct internal paths.")
    if SeoRedirect.objects.filter(from_path=from_path).exists():
        raise ConflictError("A redirect already exists for this path.")
    redirect = SeoRedirect.objects.create(
        from_path=from_path[:400],
        to_path=to_path[:400],
        status_code=301,
        entity_type=entity_type,
        entity_id=str(entity_id)[:64],
        suggestion=suggestion,
        created_by=actor_uuid,
    )
    _audit(
        actor_uuid,
        "seo.redirect.created",
        "SeoRedirect",
        redirect.public_id,
        {"from": from_path, "to": to_path},
    )
    return redirect


def redirect_target(path: str) -> SeoRedirect | None:
    return SeoRedirect.objects.filter(from_path=path, is_active=True).first()


# ---------------------------------------------------------------------------
# Google Search Console integration (fake adapter only in tests/acceptance)
# ---------------------------------------------------------------------------


class GscAdapterError(Exception):
    pass


class FakeGscAdapter:
    """Deterministic GSC provider for tests and explicit acceptance runs."""

    name = "fake"

    def fetch_metrics(
        self,
        connection: GscConnection,
        start_date: date,
        end_date: date,
        start_row: int = 0,
        page_size: int = 2,
    ) -> dict[str, Any]:
        all_rows: list[dict[str, Any]] = []
        day = start_date
        index = 0
        while day <= end_date and index < 10:
            all_rows.append(
                {
                    "date": day,
                    "query": "shrimp care" if index % 2 == 0 else "neocaridina water",
                    "page": f"/fa/knowledge/sample-{index % 2}/",
                    "country": "irn",
                    "device": "DESKTOP",
                    "clicks": (index + 1) * 3,
                    "impressions": (index + 1) * 20,
                    "ctr": 0.15,
                    "position": 8.5 + index,
                }
            )
            day += timedelta(days=1)
            index += 1
        page_rows = all_rows[start_row : start_row + page_size]
        next_row = start_row + page_size if start_row + page_size < len(all_rows) else None
        return {"rows": page_rows, "next_start_row": next_row}


class UnavailableGscAdapter:
    name = "unavailable"

    def fetch_metrics(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        raise GscAdapterError("No live GSC adapter is configured; real Google API calls are disabled.")


def gsc_adapter() -> Any:
    configured = getattr(settings, "AIP_GSC_ADAPTER", "unavailable")
    allowed_environment = bool(
        getattr(settings, "TESTING", False)
        or getattr(settings, "DEBUG", False)
        or getattr(settings, "AIP_ACCEPTANCE_MODE", False)
    )
    if configured == "fake" and allowed_environment:
        return FakeGscAdapter()
    return UnavailableGscAdapter()


def create_oauth_state() -> str:
    """Create a one-time OAuth state value; only its hash is stored in cache."""
    import secrets

    raw = secrets.token_urlsafe(24)
    state_hash = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    cache.add(f"seo:gsc:state:{state_hash}", True, timeout=600)
    return raw


def consume_oauth_state(raw_state: str) -> bool:
    """Validate and consume an OAuth state exactly once."""
    if not raw_state:
        return False
    state_hash = hashlib.sha256(raw_state.encode("utf-8")).hexdigest()
    key = f"seo:gsc:state:{state_hash}"
    if not cache.get(key):
        return False
    cache.delete(key)
    return True


def connect_gsc(
    *,
    actor: Any,
    site_url: str,
    access_token: str,
    refresh_token: str,
    scopes: list[str] | None = None,
    token_expires_at: datetime | None = None,
    oauth_state: str = "",
) -> GscConnection:
    actor_uuid = _actor_uuid(actor, "seo.gsc.manage")
    clean_site = (site_url or "").strip()[:300]
    if not clean_site:
        raise ValidationError("GSC site URL is required.")
    if not consume_oauth_state(oauth_state):
        raise ValidationError("OAuth state is invalid or was already used.")
    if not access_token and not refresh_token:
        raise ValidationError("A GSC access or refresh token is required.")
    connection = GscConnection.objects.create(
        site_url=clean_site,
        access_token_encrypted=crypto.encrypt_secret(access_token) if access_token else "",
        refresh_token_encrypted=crypto.encrypt_secret(refresh_token) if refresh_token else "",
        scopes=list(scopes or ["https://www.googleapis.com/auth/webmasters.readonly"]),
        status=GscConnection.STATUS_CONNECTED,
        token_expires_at=token_expires_at,
        connected_by=actor_uuid,
    )
    _audit(actor_uuid, "seo.gsc.connected", "GscConnection", connection.public_id, {"site_url": clean_site})
    return connection


def public_gsc_connections() -> list[dict[str, Any]]:
    return [
        {
            "public_id": str(row.public_id),
            "site_url": row.site_url,
            "status": row.status,
            "scopes": row.scopes,
            "has_tokens": row.has_tokens,
            "last_sync_at": row.last_sync_at.isoformat() if row.last_sync_at else None,
            "revoked_at": row.revoked_at.isoformat() if row.revoked_at else None,
        }
        for row in GscConnection.objects.order_by("-created_at")[:10]
    ]


def refresh_gsc_tokens(*, actor: Any, connection_public_id: Any, new_access_token: str) -> GscConnection:
    actor_uuid = _actor_uuid(actor, "seo.gsc.manage")
    connection = _connection_by_id(connection_public_id)
    if connection.status == GscConnection.STATUS_REVOKED:
        raise ValidationError("Revoked connections cannot be refreshed.")
    if not new_access_token:
        raise ValidationError("A new access token is required.")
    connection.access_token_encrypted = crypto.encrypt_secret(new_access_token)
    connection.status = GscConnection.STATUS_CONNECTED
    connection.save(update_fields=["access_token_encrypted", "status", "updated_at"])
    _audit(actor_uuid, "seo.gsc.tokens_refreshed", "GscConnection", connection.public_id)
    return connection


def revoke_gsc_connection(*, actor: Any, connection_public_id: Any) -> GscConnection:
    actor_uuid = _actor_uuid(actor, "seo.gsc.manage")
    connection = _connection_by_id(connection_public_id)
    connection.access_token_encrypted = ""
    connection.refresh_token_encrypted = ""
    connection.status = GscConnection.STATUS_REVOKED
    connection.revoked_at = timezone.now()
    connection.save(
        update_fields=[
            "access_token_encrypted",
            "refresh_token_encrypted",
            "status",
            "revoked_at",
            "updated_at",
        ]
    )
    _audit(actor_uuid, "seo.gsc.revoked", "GscConnection", connection.public_id)
    return connection


def _connection_by_id(connection_public_id: Any) -> GscConnection:
    try:
        public_id = uuid.UUID(str(connection_public_id))
    except (ValueError, TypeError, AttributeError) as exc:
        raise NotFoundError("GSC connection not found.") from exc
    connection = GscConnection.objects.filter(public_id=public_id).first()
    if connection is None:
        raise NotFoundError("GSC connection not found.")
    return connection


def sync_gsc(
    *,
    connection_public_id: Any,
    start_date: date,
    end_date: date,
    idempotency_key: str,
    actor: Any | None = None,
) -> dict[str, Any]:
    """Idempotent paginated GSC sync. Never logs or returns tokens."""
    if end_date < start_date:
        raise ValidationError("end_date must not be before start_date.")
    connection = _connection_by_id(connection_public_id)
    if connection.status != GscConnection.STATUS_CONNECTED:
        raise ValidationError("GSC connection is not active.")
    key = (idempotency_key or "").strip()[:120]
    if not key:
        raise ValidationError("idempotency_key is required.")
    existing = GscSyncRun.objects.filter(idempotency_key=key, connection=connection).first()
    if existing is not None:
        return {
            "sync_run_id": str(existing.public_id),
            "status": existing.status,
            "rows_fetched": existing.rows_fetched,
            "idempotent_replay": True,
        }
    run = GscSyncRun.objects.create(
        connection=connection, idempotency_key=key, start_date=start_date, end_date=end_date
    )
    adapter = gsc_adapter()
    rows_total = 0
    pages = 0
    try:
        if connection.token_expires_at is not None and connection.token_expires_at <= timezone.now():
            raise GscAdapterError(
                "GSC access token has expired; refresh tokens or reconnect the connection."
            )
        start_row: int | None = 0
        max_pages = 50
        while start_row is not None and pages < max_pages:
            page = adapter.fetch_metrics(connection, start_date, end_date, start_row=start_row, page_size=2)
            pages += 1
            for row in page.get("rows", []):
                GscMetric.objects.update_or_create(
                    connection=connection,
                    date=row["date"],
                    query=row.get("query", "")[:400],
                    page=row.get("page", "")[:400],
                    country=row.get("country", "")[:8],
                    device=row.get("device", "")[:16],
                    defaults={
                        "clicks": int(row.get("clicks", 0)),
                        "impressions": int(row.get("impressions", 0)),
                        "ctr": float(row.get("ctr", 0.0)),
                        "position": float(row.get("position", 0.0)),
                    },
                )
                rows_total += 1
            start_row = page.get("next_start_row")
        run.status = GscSyncRun.STATUS_SUCCEEDED
        run.pages_fetched = pages
        run.rows_fetched = rows_total
        run.finished_at = timezone.now()
        run.save(update_fields=["status", "pages_fetched", "rows_fetched", "finished_at"])
        connection.last_sync_at = run.finished_at
        connection.save(update_fields=["last_sync_at", "updated_at"])
        result = {
            "sync_run_id": str(run.public_id),
            "status": run.status,
            "rows_fetched": rows_total,
            "idempotent_replay": False,
        }
        _audit(
            uuid.UUID(str(actor.public_id)) if actor is not None else None,
            "seo.gsc.synced",
            "GscSyncRun",
            run.public_id,
            {"rows": rows_total, "pages": pages},
        )
        return result
    except (GscAdapterError, KeyError, TypeError, ValueError) as exc:
        run.status = GscSyncRun.STATUS_FAILED
        run.error_message = str(exc)[:300]
        run.finished_at = timezone.now()
        run.save(update_fields=["status", "error_message", "finished_at"])
        if isinstance(exc, GscAdapterError):
            raise UnavailableError("GSC provider is unavailable.") from exc
        raise ValidationError("GSC sync failed due to invalid provider data.") from exc


def latest_sync_runs(limit: int = 10) -> list[dict[str, Any]]:
    return [
        {
            "public_id": str(run.public_id),
            "status": run.status,
            "rows_fetched": run.rows_fetched,
            "pages_fetched": run.pages_fetched,
            "started_at": run.started_at.isoformat() if run.started_at else None,
            "finished_at": run.finished_at.isoformat() if run.finished_at else None,
            "error_message": run.error_message,
        }
        for run in GscSyncRun.objects.order_by("-started_at", "-id")[:limit]
    ]


# ---------------------------------------------------------------------------
# SEO learning assistant (deterministic, no paid AI)
# ---------------------------------------------------------------------------

LEARNING_TOPICS: dict[str, dict[str, dict[str, str]]] = {
    "fa": {
        "titles": {
            "problem": "عنوان صفحه در نتایج جستجو ممکن است نامفهوم باشد.",
            "why_it_matters": "عنوان واضح به کاربر کمک می‌کند پیش از کلیک بفهمد صفحه درباره چیست.",
            "recommended_action": "برای هر صفحه محصول یا مقاله یک عنوان توصیفی و یکتا بنویسید.",
            "where": "صفحه مدیریت رشد ← پیشنهادها ← فیلد عنوان سئو",
            "how_to_verify": "پس از اعمال، صفحه عمومی را باز کنید و عنوان مرورگر را ببینید.",
        },
        "descriptions": {
            "problem": "صفحه توضیح متا ندارد و موتور جستجو متن دلخواه انتخاب می‌کند.",
            "why_it_matters": "توضیح متا شانس تطابق نتیجه با قصد کاربر را بیشتر می‌کند.",
            "recommended_action": "یک توضیح کوتاه ۱۲۰ تا ۱۵۵ نویسه‌ای درباره محتوای صفحه بنویسید.",
            "where": "صفحه مدیریت رشد ← پیشنهادها ← فیلد توضیح سئو",
            "how_to_verify": "تغییر را در فایل ترجمه یا صفحه عمومی بررسی کنید.",
        },
    },
    "en": {
        "titles": {
            "problem": "The page title in search results may be unclear.",
            "why_it_matters": "A clear title helps a searcher understand the page before clicking.",
            "recommended_action": "Write one unique, descriptive title for every product or article page.",
            "where": "Growth management page → suggestions → SEO title field",
            "how_to_verify": "After applying, open the public page and check the browser title.",
        },
        "descriptions": {
            "problem": "The page has no meta description, so search engines pick arbitrary text.",
            "why_it_matters": "A meta description helps the snippet match the searcher's intent.",
            "recommended_action": "Write a 120-155 character summary of the page content.",
            "where": "Growth management page → suggestions → SEO description field",
            "how_to_verify": "Confirm the change in the translation data or the public page.",
        },
    },
}


def learning_answer(topic: str, language: str = "fa") -> dict[str, str]:
    lang = language if language in LEARNING_TOPICS else "fa"
    chosen = LEARNING_TOPICS[lang].get(topic) or LEARNING_TOPICS[lang]["titles"]
    return explanation_five_parts(**chosen)
