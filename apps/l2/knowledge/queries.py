"""Public knowledge read queries. Only published, approved content is ever returned."""

from __future__ import annotations

import uuid
from typing import Any

from django.db.models import QuerySet
from django.db.models.expressions import RawSQL

from apps.l0.core.search import build_or_prefix_query
from apps.l2.knowledge.models import (
    KnowledgeArticle,
    KnowledgeArticleTranslation,
    KnowledgeDomain,
)

PUBLIC_STATUSES = {KnowledgeArticle.STATUS_PUBLISHED}


def public_article_queryset() -> QuerySet[KnowledgeArticle]:
    return KnowledgeArticle.objects.filter(
        status=KnowledgeArticle.STATUS_PUBLISHED,
        approved_by__isnull=False,
        approved_at__isnull=False,
    )


def _public_translation(article: KnowledgeArticle, language: str) -> KnowledgeArticleTranslation | None:
    for translation in article.translations.all():
        if translation.language_code == language:
            return translation
    return None


def list_public_domains(language: str) -> list[KnowledgeDomain]:
    return list(KnowledgeDomain.objects.filter(is_active=True).order_by("sort_order", "code"))


def domain_name(domain: KnowledgeDomain, language: str) -> str:
    return domain.name_fa if language == "fa" else domain.name_en


def list_public_articles(
    *,
    language: str,
    query: str = "",
    domain_code: str = "",
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    qs = public_article_queryset().select_related("domain").prefetch_related("translations")
    if domain_code:
        qs = qs.filter(domain__code=domain_code, domain__is_active=True)
    text = (query or "").strip()[:200]
    tsquery = build_or_prefix_query(text)
    ranked = False
    if text:
        # Normalized search_text is populated by the write services on every save.
        if tsquery:
            qs = qs.annotate(
                rank=RawSQL(
                    "ts_rank(to_tsvector('simple', coalesce(kt.search_text, '')), to_tsquery('simple', %s))",
                    [tsquery],
                )
            ).filter(rank__gt=0)
            ranked = True
        else:
            qs = qs.none()
    order = ["-rank", "-published_at", "-id"] if ranked else ["-published_at", "-id"]
    articles = list(qs.order_by(*order)[offset : offset + max(1, min(int(limit), 100))])
    items: list[dict[str, Any]] = []
    for article in articles:
        translation = _public_translation(article, language)
        if translation is None:
            continue
        items.append(
            {
                "public_id": str(article.public_id),
                "domain_code": article.domain.code,
                "domain_name": domain_name(article.domain, language),
                "title": translation.title,
                "slug": translation.slug,
                "summary": translation.summary,
                "version": article.version,
                "published_at": article.published_at.isoformat() if article.published_at else None,
                "reviewed_at": article.reviewed_at.isoformat() if article.reviewed_at else None,
            }
        )
    return {"items": items, "total": len(items), "query": text, "domain_code": domain_code}


def get_public_article_by_slug(language: str, slug: str, *, domain_code: str = "") -> dict[str, Any] | None:
    qs = public_article_queryset().select_related("domain").prefetch_related("translations", "sources")
    qs = qs.filter(translations__language_code=language, translations__slug=slug)
    if domain_code:
        qs = qs.filter(domain__code=domain_code)
    article = qs.distinct().first()
    if article is None:
        return None
    translation = _public_translation(article, language)
    if translation is None:
        return None
    return {
        "public_id": str(article.public_id),
        "version": article.version,
        "domain_code": article.domain.code,
        "domain_name": domain_name(article.domain, language),
        "title": translation.title,
        "slug": translation.slug,
        "summary": translation.summary,
        "body": translation.body,
        "seo_title": translation.seo_title,
        "seo_description": translation.seo_description,
        "published_at": article.published_at.isoformat() if article.published_at else None,
        "reviewed_at": article.reviewed_at.isoformat() if article.reviewed_at else None,
        "next_review_at": article.next_review_at.isoformat() if article.next_review_at else None,
        "sources": [
            {
                "title": source.title,
                "citation": source.citation,
                "url": source.url,
            }
            for source in article.sources.all()
            if source.revoked_at is None
        ],
    }


def count_published_articles() -> int:
    return public_article_queryset().count()


def get_article_for_indexing(article_id: str | uuid.UUID) -> dict[str, Any] | None:
    """Public, index-eligible article payload for RAG indexing (assistant consumes only this)."""
    try:
        article_uuid = uuid.UUID(str(article_id))
    except ValueError, TypeError, AttributeError:
        return None
    article = (
        public_article_queryset()
        .filter(public_id=article_uuid)
        .prefetch_related("translations", "sources")
        .first()
    )
    if article is None or not article.sources.filter(revoked_at__isnull=True).exists():
        return None
    return {
        "public_id": str(article.public_id),
        "version": article.version,
        "domain_code": article.domain.code,
        "updated_at": article.updated_at.isoformat(),
        "translations": [
            {
                "language_code": t.language_code,
                "title": t.title,
                "slug": t.slug,
                "summary": t.summary,
                "body": t.body,
            }
            for t in article.translations.all()
        ],
    }


def published_article_public_ids(limit: int = 200) -> list[Any]:
    return list(
        public_article_queryset()
        .order_by("id")
        .values_list("public_id", flat=True)[: max(1, min(int(limit), 1000))]
    )


def published_article_translation_rows(limit: int = 500) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    qs = public_article_queryset().prefetch_related("translations")[: max(1, min(int(limit), 1000))]
    for article in qs:
        for t in article.translations.all():
            rows.append(
                {
                    "article_id": article.public_id,
                    "language_code": t.language_code,
                    "title": t.title,
                    "slug": t.slug,
                    "summary": t.summary,
                    "body": t.body,
                    "seo_title": t.seo_title,
                    "seo_description": t.seo_description,
                }
            )
    return rows


def published_article_translation_row(article_id: Any, language: str) -> dict[str, Any] | None:
    try:
        target = uuid.UUID(str(article_id))
    except ValueError, TypeError, AttributeError:
        return None
    article = public_article_queryset().filter(public_id=target).prefetch_related("translations").first()
    if article is None:
        return None
    for t in article.translations.all():
        if t.language_code == language:
            return {
                "article_id": str(article.public_id),
                "language_code": t.language_code,
                "title": t.title,
                "slug": t.slug,
                "summary": t.summary,
                "body": t.body,
                "seo_title": t.seo_title,
                "seo_description": t.seo_description,
            }
    return None
