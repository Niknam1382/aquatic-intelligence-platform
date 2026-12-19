"""Knowledge Center write services and approval workflow (ADR-020)."""

from __future__ import annotations

import re
import uuid
from datetime import date
from typing import Any

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.l0.audit import services as audit_services
from apps.l0.core.errors import ConflictError, NotFoundError, PermissionDeniedError, ValidationError
from apps.l0.core.search import normalize_text
from apps.l0.jobs import outbox
from apps.l1.identity.capabilities import require_capability
from apps.l2.knowledge.models import (
    DOMAIN_DEFINITIONS,
    ArticleRevision,
    ArticleSource,
    KnowledgeArticle,
    KnowledgeArticleTranslation,
    KnowledgeDomain,
    ReviewRecord,
)

_SLUG_RE = re.compile(r"^[a-z0-9\u0600-\u06FF]+(?:-[a-z0-9\u0600-\u06FF]+)*$")


def _actor_uuid(actor: Any, capability: str) -> uuid.UUID:
    if (
        actor is None
        or not getattr(actor, "is_authenticated", False)
        or not getattr(actor, "is_active", False)
    ):
        raise PermissionDeniedError("An authenticated active staff user is required.")
    require_capability(actor, capability)
    return uuid.UUID(str(actor.public_id))


def _clean(value: Any, *, max_length: int | None = None) -> str:
    text = "" if value is None else str(value).strip()
    if max_length is not None:
        text = text[:max_length]
    return text


def _validate_slug(value: Any) -> str:
    text = _clean(value).lower()
    if not text or len(text) > 240 or not _SLUG_RE.match(text):
        raise ValidationError(
            "Slug must use lowercase ASCII or Persian letters, numbers, and single hyphens."
        )
    return text


def ensure_domains() -> list[KnowledgeDomain]:
    """Create the fixed PRD domain set (structural, not scientific content)."""
    domains: list[KnowledgeDomain] = []
    with transaction.atomic():
        for order, (code, name_en, name_fa) in enumerate(DOMAIN_DEFINITIONS):
            domain, _ = KnowledgeDomain.objects.get_or_create(
                code=code,
                defaults={
                    "name_en": name_en,
                    "name_fa": name_fa,
                    "sort_order": order,
                    "is_active": True,
                },
            )
            domains.append(domain)
    return domains


def _article_by_id(article: KnowledgeArticle | str | uuid.UUID) -> KnowledgeArticle:
    if isinstance(article, KnowledgeArticle):
        return article
    try:
        article_uuid = uuid.UUID(str(article))
    except (ValueError, TypeError, AttributeError) as exc:
        raise NotFoundError("Article not found.") from exc
    found = KnowledgeArticle.objects.filter(public_id=article_uuid).first()
    if found is None:
        raise NotFoundError("Article not found.")
    return found


def _audit(
    actor_uuid: uuid.UUID, action: str, article: KnowledgeArticle, metadata: dict[str, Any] | None = None
) -> None:
    audit_services.record(
        action=action,
        actor_id=actor_uuid,
        actor_type="user",
        target_type="KnowledgeArticle",
        target_public_id=article.public_id,
        module="knowledge",
        metadata=metadata or {},
    )


def create_article(
    *,
    actor: Any,
    domain_code: str,
    translations: dict[str, dict[str, Any]],
    ai_suggested: bool = False,
    reason: str = "",
) -> KnowledgeArticle:
    capability = "knowledge.create"
    actor_uuid = _actor_uuid(actor, capability)
    domain = KnowledgeDomain.objects.filter(code=domain_code, is_active=True).first()
    if domain is None:
        raise ValidationError("A valid active knowledge domain is required.")
    if not translations or "fa" not in translations:
        raise ValidationError("A Persian translation is required to create a knowledge article.")
    cleaned = _clean_translations(translations)
    try:
        with transaction.atomic():
            article = KnowledgeArticle.objects.create(
                domain=domain,
                status=KnowledgeArticle.STATUS_SUGGESTED if ai_suggested else KnowledgeArticle.STATUS_DRAFT,
                is_ai_assisted=bool(ai_suggested),
                created_by=actor_uuid,
                updated_by=actor_uuid,
            )
            for language, data in cleaned.items():
                _upsert_translation_row(article, language, data)
            _snapshot_revision(article, actor_uuid, reason or "initial draft")
            _audit(
                actor_uuid,
                "knowledge.article.created",
                article,
                {"domain": domain.code, "ai_suggested": bool(ai_suggested)},
            )
    except IntegrityError as exc:
        raise ValidationError("The article conflicts with an existing record.") from exc
    return article


def _clean_translations(translations: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    cleaned: dict[str, dict[str, Any]] = {}
    for language, data in translations.items():
        if language not in {"fa", "en"}:
            raise ValidationError("Unsupported language.")
        title = _clean(data.get("title"), max_length=240)
        if not title:
            raise ValidationError("Article title is required.")
        cleaned[language] = {
            "title": title,
            "slug": _validate_slug(data.get("slug")),
            "summary": _clean(data.get("summary")),
            "body": _clean(data.get("body")),
            "seo_title": _clean(data.get("seo_title"), max_length=200),
            "seo_description": _clean(data.get("seo_description"), max_length=320),
        }
    return cleaned


def _upsert_translation_row(
    article: KnowledgeArticle, language: str, data: dict[str, Any]
) -> KnowledgeArticleTranslation:
    if (
        KnowledgeArticleTranslation.objects.filter(language_code=language, slug=data["slug"])
        .exclude(article=article)
        .exists()
    ):
        raise ConflictError("This slug is already used in the selected language.")
    search_text = normalize_text(" ".join([data["title"], data["summary"], data["body"]]))
    translation, _ = KnowledgeArticleTranslation.objects.update_or_create(
        article=article,
        language_code=language,
        defaults={
            "title": data["title"],
            "slug": data["slug"],
            "summary": data["summary"],
            "body": data["body"],
            "seo_title": data["seo_title"],
            "seo_description": data["seo_description"],
            "search_text": search_text,
        },
    )
    return translation


def _snapshot_revision(article: KnowledgeArticle, actor_uuid: uuid.UUID, reason: str) -> None:
    for translation in article.translations.all():
        ArticleRevision.objects.get_or_create(
            article=article,
            version=article.version,
            language_code=translation.language_code,
            defaults={
                "title": translation.title,
                "slug": translation.slug,
                "summary": translation.summary,
                "body": translation.body,
                "editor_id": actor_uuid,
                "reason": _clean(reason, max_length=300),
            },
        )


def update_article_translation(
    *,
    actor: Any,
    article: KnowledgeArticle | str | uuid.UUID,
    language: str,
    title: str,
    slug: str,
    summary: str = "",
    body: str = "",
    seo_title: str = "",
    seo_description: str = "",
    reason: str = "",
) -> KnowledgeArticleTranslation:
    actor_uuid = _actor_uuid(actor, "knowledge.edit")
    if language not in {"fa", "en"}:
        raise ValidationError("Unsupported language.")
    target = _article_by_id(article)
    data = _clean_translations(
        {
            language: {
                "title": title,
                "slug": slug,
                "summary": summary,
                "body": body,
                "seo_title": seo_title,
                "seo_description": seo_description,
            }
        }
    )[language]
    try:
        with transaction.atomic():
            locked = KnowledgeArticle.objects.select_for_update().get(pk=target.pk)
            if locked.status in {KnowledgeArticle.STATUS_PUBLISHED, KnowledgeArticle.STATUS_ARCHIVED}:
                raise ValidationError("Published or archived articles cannot be edited directly.")
            if locked.status == KnowledgeArticle.STATUS_SUGGESTED:
                raise ValidationError("A human must adopt an AI suggestion before editing it as an article.")
            translation = _upsert_translation_row(locked, language, data)
            locked.version += 1
            locked.updated_by = actor_uuid
            locked.save(update_fields=["version", "updated_by", "updated_at"])
            _snapshot_revision(locked, actor_uuid, reason or "translation updated")
            _audit(actor_uuid, "knowledge.translation.updated", locked, {"language": language})
    except IntegrityError as exc:
        raise ValidationError("The article conflicts with an existing record.") from exc
    return translation


def update_article_seo_metadata(
    *,
    actor: Any,
    article: KnowledgeArticle | str | uuid.UUID,
    language: str,
    seo_title: str,
    seo_description: str,
    reason: str = "",
) -> KnowledgeArticleTranslation:
    """Approval-gated SEO metadata update for a published article through this module."""
    actor_uuid = _actor_uuid(actor, "knowledge.edit")
    if language not in {"fa", "en"}:
        raise ValidationError("Unsupported language.")
    target = _article_by_id(article)
    clean_title = _clean(seo_title, max_length=200)
    clean_description = _clean(seo_description, max_length=320)
    with transaction.atomic():
        locked = KnowledgeArticle.objects.select_for_update().get(pk=target.pk)
        if locked.status != KnowledgeArticle.STATUS_PUBLISHED:
            raise ValidationError(
                "Only published articles can receive approved SEO metadata updates."
            )
        translation = locked.translations.filter(language_code=language).first()
        if translation is None:
            raise ValidationError("Article translation not found for the target language.")
        translation.seo_title = clean_title
        translation.seo_description = clean_description
        translation.save(update_fields=["seo_title", "seo_description"])
        locked.version += 1
        locked.updated_by = actor_uuid
        locked.save(update_fields=["version", "updated_by", "updated_at"])
        _snapshot_revision(locked, actor_uuid, reason or "SEO metadata updated")
        _audit(
            actor_uuid,
            "knowledge.seo_metadata.updated",
            locked,
            {"language": language},
        )
    return translation


def adopt_ai_suggestion(*, actor: Any, article: KnowledgeArticle | str | uuid.UUID) -> KnowledgeArticle:
    actor_uuid = _actor_uuid(actor, "knowledge.edit")
    target = _article_by_id(article)
    with transaction.atomic():
        locked = KnowledgeArticle.objects.select_for_update().get(pk=target.pk)
        if locked.status != KnowledgeArticle.STATUS_SUGGESTED:
            raise ValidationError("Only suggested articles can be adopted.")
        locked.status = KnowledgeArticle.STATUS_DRAFT
        locked.updated_by = actor_uuid
        locked.save(update_fields=["status", "updated_by", "updated_at"])
        _audit(actor_uuid, "knowledge.ai_suggestion.adopted", locked)
    return locked


def add_source(
    *,
    actor: Any,
    article: KnowledgeArticle | str | uuid.UUID,
    title: str,
    citation: str = "",
    url: str = "",
    accessed_date: date | None = None,
    reliability_note: str = "",
    is_ai_suggested: bool = False,
) -> ArticleSource:
    actor_uuid = _actor_uuid(actor, "knowledge.edit")
    target = _article_by_id(article)
    clean_title = _clean(title, max_length=300)
    if not clean_title:
        raise ValidationError("Source title is required.")
    if not _clean(citation) and not _clean(url):
        raise ValidationError("A source must include a citation or URL.")
    with transaction.atomic():
        locked = KnowledgeArticle.objects.select_for_update().get(pk=target.pk)
        if locked.status in {KnowledgeArticle.STATUS_PUBLISHED, KnowledgeArticle.STATUS_ARCHIVED}:
            raise ValidationError("Sources cannot be added to published or archived articles.")
        source = ArticleSource.objects.create(
            article=locked,
            title=clean_title,
            citation=_clean(citation),
            url=_clean(url),
            accessed_date=accessed_date,
            reliability_note=_clean(reliability_note, max_length=300),
            is_ai_suggested=bool(is_ai_suggested),
            created_by=actor_uuid,
        )
        _audit(actor_uuid, "knowledge.source.added", locked, {"title": clean_title})
    return source


def revoke_source(*, actor: Any, source_id: int) -> ArticleSource:
    """Revoking a source invalidates published eligibility and triggers de-indexing."""
    actor_uuid = _actor_uuid(actor, "knowledge.review")
    source = ArticleSource.objects.select_related("article").filter(pk=source_id).first()
    if source is None:
        raise NotFoundError("Source not found.")
    if source.revoked_at is not None:
        return source
    with transaction.atomic():
        locked_source = ArticleSource.objects.select_for_update().get(pk=source.pk)
        article = KnowledgeArticle.objects.select_for_update().get(pk=locked_source.article_id)
        locked_source.revoked_at = timezone.now()
        locked_source.revoked_by = actor_uuid
        locked_source.save(update_fields=["revoked_at", "revoked_by"])
        _audit(actor_uuid, "knowledge.source.revoked", article, {"source_id": source.pk})
        if (
            article.status == KnowledgeArticle.STATUS_PUBLISHED
            and not article.sources.filter(revoked_at__isnull=True).exists()
        ):
            article.status = KnowledgeArticle.STATUS_IN_REVIEW
            article.published_at = None
            article.published_by = None
            article.updated_by = actor_uuid
            article.save(update_fields=["status", "published_at", "published_by", "updated_by", "updated_at"])
            outbox.publish(
                "knowledge.article.unpublished",
                aggregate_type="KnowledgeArticle",
                aggregate_id=article.public_id,
                payload={
                    "article_id": str(article.public_id),
                    "version": article.version,
                    "reason": "source_revoked",
                },
            )
            _audit(actor_uuid, "knowledge.article.unpublished", article, {"reason": "source_revoked"})
    return locked_source


def submit_for_review(*, actor: Any, article: KnowledgeArticle | str | uuid.UUID) -> KnowledgeArticle:
    actor_uuid = _actor_uuid(actor, "knowledge.edit")
    target = _article_by_id(article)
    with transaction.atomic():
        locked = KnowledgeArticle.objects.select_for_update().get(pk=target.pk)
        if locked.status not in {KnowledgeArticle.STATUS_DRAFT}:
            raise ValidationError("Only draft articles can be submitted for review.")
        if not locked.translations.filter(language_code="fa").exists():
            raise ValidationError("A Persian translation is required before review.")
        if not locked.sources.filter(revoked_at__isnull=True).exists():
            raise ValidationError("At least one active source is required before review.")
        locked.status = KnowledgeArticle.STATUS_IN_REVIEW
        locked.version += 1
        locked.updated_by = actor_uuid
        locked.save(update_fields=["status", "version", "updated_by", "updated_at"])
        _snapshot_revision(locked, actor_uuid, "submitted for review")
        _audit(actor_uuid, "knowledge.article.submitted", locked)
    return locked


def record_review(
    *,
    actor: Any,
    article: KnowledgeArticle | str | uuid.UUID,
    decision: str,
    reviewer_name: str,
    notes: str = "",
    review_type: str = "editorial",
    next_review_at: Any = None,
) -> ReviewRecord:
    actor_uuid = _actor_uuid(actor, "knowledge.review")
    target = _article_by_id(article)
    if decision not in {"approved", "rejected", "changes_requested"}:
        raise ValidationError("Unsupported review decision.")
    if review_type not in {"editorial", "scientific"}:
        raise ValidationError("Unsupported review type.")
    if review_type == "scientific" and not getattr(
        settings, "AIP_KNOWLEDGE_SCIENTIFIC_REVIEW_ENABLED", False
    ):
        raise ValidationError(
            "Scientific review claims are disabled until ODD-09 defines the reviewer and accepted sources."
        )
    reviewer = _clean(reviewer_name, max_length=200)
    if not reviewer:
        raise ValidationError("Reviewer name is required.")
    with transaction.atomic():
        locked = KnowledgeArticle.objects.select_for_update().get(pk=target.pk)
        if locked.status != KnowledgeArticle.STATUS_IN_REVIEW:
            raise ValidationError("Only articles in review can receive a review record.")
        if not locked.sources.filter(revoked_at__isnull=True).exists():
            raise ValidationError("At least one active source is required for review.")
        now = timezone.now()
        record = ReviewRecord.objects.create(
            article=locked,
            review_type=review_type,
            reviewed_by=actor_uuid,
            reviewer_name=reviewer,
            decision=decision,
            notes=_clean(notes),
            reviewed_at=now,
            next_review_at=next_review_at,
        )
        if decision == "approved":
            locked.status = KnowledgeArticle.STATUS_APPROVED
            locked.approved_by = actor_uuid
            locked.approved_at = now
            locked.reviewed_at = now
            locked.next_review_at = next_review_at
        else:
            locked.status = KnowledgeArticle.STATUS_DRAFT
        locked.updated_by = actor_uuid
        locked.save(
            update_fields=[
                "status",
                "approved_by",
                "approved_at",
                "reviewed_at",
                "next_review_at",
                "updated_by",
                "updated_at",
            ]
        )
        _audit(actor_uuid, "knowledge.article.reviewed", locked, {"decision": decision, "type": review_type})
    return record


def publish_article(
    *,
    actor: Any,
    article: KnowledgeArticle | str | uuid.UUID,
    reason: str = "",
) -> KnowledgeArticle:
    actor_uuid = _actor_uuid(actor, "knowledge.publish")
    target = _article_by_id(article)
    with transaction.atomic():
        locked = KnowledgeArticle.objects.select_for_update().get(pk=target.pk)
        if locked.status != KnowledgeArticle.STATUS_APPROVED:
            raise ValidationError("Only approved articles can be published.")
        latest_review = locked.reviews.order_by("-id").first()
        if (
            latest_review is None
            or latest_review.decision != ReviewRecord.DECISION_APPROVED
            or not locked.approved_by
            or not locked.approved_at
        ):
            raise ValidationError("A human approval review record is required before publication.")
        if not locked.sources.filter(revoked_at__isnull=True).exists():
            raise ValidationError("At least one active source is required before publication.")
        if not locked.translations.filter(language_code="fa").exists():
            raise ValidationError("A Persian translation is required before publication.")
        locked.status = KnowledgeArticle.STATUS_PUBLISHED
        locked.published_by = actor_uuid
        locked.published_at = timezone.now()
        locked.updated_by = actor_uuid
        locked.save(update_fields=["status", "published_by", "published_at", "updated_by", "updated_at"])
        _snapshot_revision(locked, actor_uuid, reason or "published")
        outbox.publish(
            "knowledge.article.published",
            aggregate_type="KnowledgeArticle",
            aggregate_id=locked.public_id,
            payload={"article_id": str(locked.public_id), "version": locked.version},
        )
        _audit(actor_uuid, "knowledge.article.published", locked, {"version": locked.version})
    return locked


def unpublish_article(
    *, actor: Any, article: KnowledgeArticle | str | uuid.UUID, reason: str = ""
) -> KnowledgeArticle:
    actor_uuid = _actor_uuid(actor, "knowledge.publish")
    target = _article_by_id(article)
    with transaction.atomic():
        locked = KnowledgeArticle.objects.select_for_update().get(pk=target.pk)
        if locked.status != KnowledgeArticle.STATUS_PUBLISHED:
            raise ValidationError("Only published articles can be unpublished.")
        locked.status = KnowledgeArticle.STATUS_ARCHIVED
        locked.published_at = None
        locked.published_by = None
        locked.updated_by = actor_uuid
        locked.save(update_fields=["status", "published_at", "published_by", "updated_by", "updated_at"])
        outbox.publish(
            "knowledge.article.unpublished",
            aggregate_type="KnowledgeArticle",
            aggregate_id=locked.public_id,
            payload={"article_id": str(locked.public_id), "version": locked.version, "reason": reason},
        )
        _audit(actor_uuid, "knowledge.article.unpublished", locked, {"reason": reason})
    return locked
