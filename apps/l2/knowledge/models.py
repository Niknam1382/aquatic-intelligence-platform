"""Knowledge Center: structured domains, sourced articles, review workflow, revisions."""

from __future__ import annotations

import uuid

from django.core.validators import RegexValidator
from django.db import models

LANGUAGES = [("fa", "Persian"), ("en", "English")]
slug_validator = RegexValidator(
    regex=r"^[a-z0-9\u0600-\u06FF]+(?:-[a-z0-9\u0600-\u06FF]+)*$",
    message="Slug must contain lowercase letters, numbers, or single hyphens.",
)

DOMAIN_DEFINITIONS = [
    ("betta", "Betta", "بتا"),
    ("caridina", "Caridina", "کاردینا"),
    ("neocaridina", "Neocaridina", "نئوکاردینا"),
    ("water-parameters", "Water parameters", "پارامترهای آب"),
    ("nutrition", "Nutrition", "تغذیه"),
    ("diseases-prevention", "Diseases and prevention", "بیماری‌ها و پیشگیری"),
    ("breeding", "Breeding", "تکثیر"),
    ("substrates", "Substrates", "بسترها"),
    ("aquatic-plants", "Aquatic plants", "گیاهان آبی"),
    ("compatibility", "Compatibility", "سازگاری"),
    ("aquarium-setup", "Aquarium setup", "راه‌اندازی آکواریوم"),
    ("common-mistakes", "Common mistakes", "اشتباهات رایج"),
]


class KnowledgeDomain(models.Model):
    code = models.SlugField(max_length=64, unique=True)
    name_fa = models.CharField(max_length=160)
    name_en = models.CharField(max_length=160)
    description_fa = models.TextField(blank=True)
    description_en = models.TextField(blank=True)
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "knowledge_domain"
        ordering = ["sort_order", "code"]
        constraints = [
            models.CheckConstraint(condition=~models.Q(code=""), name="knowledge_domain_code_nonempty"),
        ]

    def __str__(self) -> str:
        return self.code


class KnowledgeArticle(models.Model):
    STATUS_SUGGESTED = "suggested"
    STATUS_DRAFT = "draft"
    STATUS_IN_REVIEW = "in_review"
    STATUS_APPROVED = "approved"
    STATUS_PUBLISHED = "published"
    STATUS_ARCHIVED = "archived"
    STATUS_CHOICES = [
        (STATUS_SUGGESTED, "AI suggestion"),
        (STATUS_DRAFT, "Draft"),
        (STATUS_IN_REVIEW, "In review"),
        (STATUS_APPROVED, "Approved"),
        (STATUS_PUBLISHED, "Published"),
        (STATUS_ARCHIVED, "Archived"),
    ]

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    domain = models.ForeignKey(KnowledgeDomain, on_delete=models.PROTECT, related_name="articles")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_DRAFT, db_index=True)
    is_ai_assisted = models.BooleanField(default=False)
    approved_by = models.UUIDField(null=True, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    published_by = models.UUIDField(null=True, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    next_review_at = models.DateTimeField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)
    created_by = models.UUIDField(null=True, blank=True)
    updated_by = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "knowledge_article"
        ordering = ["-published_at", "-id"]
        indexes = [
            models.Index(fields=["status", "published_at"], name="knowledge_article_status_idx"),
            models.Index(fields=["domain", "status"], name="knowledge_article_domain_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(
                    status__in=["suggested", "draft", "in_review", "approved", "published", "archived"]
                ),
                name="knowledge_article_status_valid",
            ),
            models.CheckConstraint(
                condition=~models.Q(status="published")
                | (
                    models.Q(approved_by__isnull=False)
                    & models.Q(approved_at__isnull=False)
                    & models.Q(published_by__isnull=False)
                    & models.Q(published_at__isnull=False)
                ),
                name="knowledge_article_published_requires_approval",
            ),
        ]

    def __str__(self) -> str:
        return f"Article {self.public_id} [{self.status}]"


class KnowledgeArticleTranslation(models.Model):
    article = models.ForeignKey(KnowledgeArticle, on_delete=models.CASCADE, related_name="translations")
    language_code = models.CharField(max_length=2, choices=LANGUAGES)
    title = models.CharField(max_length=240)
    slug = models.CharField(max_length=240, validators=[slug_validator])
    summary = models.TextField(blank=True)
    body = models.TextField(blank=True)
    seo_title = models.CharField(max_length=200, blank=True)
    seo_description = models.CharField(max_length=320, blank=True)
    search_text = models.TextField(blank=True)

    class Meta:
        db_table = "knowledge_articletranslation"
        ordering = ["article_id", "language_code"]
        indexes = [models.Index(fields=["language_code", "slug"], name="knowledge_trans_slug_idx")]
        constraints = [
            models.UniqueConstraint(
                fields=["article", "language_code"], name="knowledge_trans_article_lang_unique"
            ),
            models.UniqueConstraint(
                fields=["language_code", "slug"], name="knowledge_trans_language_slug_unique"
            ),
            models.CheckConstraint(
                condition=models.Q(language_code__in=["fa", "en"]),
                name="knowledge_trans_language_valid",
            ),
            models.CheckConstraint(
                condition=~models.Q(slug="") & ~models.Q(title=""),
                name="knowledge_trans_required_fields",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.language_code}:{self.slug}"


class ArticleRevision(models.Model):
    """Append-only published/edited snapshot. A PostgreSQL trigger blocks edits."""

    article = models.ForeignKey(KnowledgeArticle, on_delete=models.CASCADE, related_name="revisions")
    version = models.PositiveIntegerField()
    language_code = models.CharField(max_length=2, choices=LANGUAGES)
    title = models.CharField(max_length=240)
    slug = models.CharField(max_length=240)
    summary = models.TextField(blank=True)
    body = models.TextField(blank=True)
    editor_id = models.UUIDField(null=True, blank=True)
    reason = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"ArticleRevision {self.pk}"

    class Meta:
        db_table = "knowledge_articlerevision"
        ordering = ["article_id", "-version", "language_code"]
        constraints = [
            models.UniqueConstraint(
                fields=["article", "version", "language_code"],
                name="knowledge_revision_article_version_lang_unique",
            ),
            models.CheckConstraint(
                condition=models.Q(language_code__in=["fa", "en"]),
                name="knowledge_revision_language_valid",
            ),
        ]


class ArticleSource(models.Model):
    article = models.ForeignKey(KnowledgeArticle, on_delete=models.CASCADE, related_name="sources")
    title = models.CharField(max_length=300)
    citation = models.TextField(blank=True)
    url = models.TextField(blank=True)
    accessed_date = models.DateField(null=True, blank=True)
    reliability_note = models.CharField(max_length=300, blank=True)
    is_ai_suggested = models.BooleanField(default=False)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.UUIDField(null=True, blank=True)
    created_by = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"ArticleSource {self.pk}"

    class Meta:
        db_table = "knowledge_articlesource"
        ordering = ["article_id", "id"]
        constraints = [
            models.CheckConstraint(condition=~models.Q(title=""), name="knowledge_source_title_nonempty"),
        ]


class ReviewRecord(models.Model):
    REVIEW_EDITORIAL = "editorial"
    REVIEW_SCIENTIFIC = "scientific"
    DECISION_APPROVED = "approved"
    DECISION_REJECTED = "rejected"
    DECISION_CHANGES = "changes_requested"

    article = models.ForeignKey(KnowledgeArticle, on_delete=models.CASCADE, related_name="reviews")
    review_type = models.CharField(max_length=16, default=REVIEW_EDITORIAL)
    reviewed_by = models.UUIDField()
    reviewer_name = models.CharField(max_length=200)
    decision = models.CharField(max_length=20)
    notes = models.TextField(blank=True)
    reviewed_at = models.DateTimeField()
    next_review_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"ReviewRecord {self.pk}"

    class Meta:
        db_table = "knowledge_reviewrecord"
        ordering = ["article_id", "id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(review_type__in=["editorial", "scientific"]),
                name="knowledge_review_type_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(decision__in=["approved", "rejected", "changes_requested"]),
                name="knowledge_review_decision_valid",
            ),
            models.CheckConstraint(
                condition=~models.Q(reviewer_name=""),
                name="knowledge_review_reviewer_nonempty",
            ),
        ]
