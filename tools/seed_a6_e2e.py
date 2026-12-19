"""Seed an isolated database for the A6 intelligence browser E2E run.

Runs against the disposable browser verification database only. Writes slugs
and identifiers to a JSON file consumed by tools/a6_browser_check.mjs.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")

import django  # noqa: E402

django.setup()

from apps.l1.identity.models import User  # noqa: E402
from apps.l1.identity.services import assign_role  # noqa: E402
from apps.l2.knowledge import services as knowledge_services  # noqa: E402
from apps.l2.species import queries as species_queries  # noqa: E402
from apps.l2.species import services as species_services  # noqa: E402
from apps.l2.species.models import SpeciesProfile  # noqa: E402
from apps.l3.assistant import retrieval  # noqa: E402
from apps.l3.compatibility import services as compatibility_services  # noqa: E402
from apps.l3.compatibility.models import RuleSet  # noqa: E402


def ensure_owner() -> User:
    owner, created = User.objects.get_or_create(
        email="owner@example.com",
        defaults={"full_name": "Owner", "is_staff": True, "is_superuser": True},
    )
    if created or not owner.check_password("OwnerStrongPass!2026"):
        owner.set_password("OwnerStrongPass!2026")
        owner.is_staff = True
        owner.is_superuser = True
        owner.is_active = True
        owner.save()
    if not owner.role_memberships.filter(role__code="owner").exists():
        assign_role(actor_id=None, user=owner, role_code="owner", reason="A6 e2e seed")
    return owner


def ensure_species(owner: User, scientific: str, fa_slug: str, en_slug: str, temp: tuple[str, str]) -> dict:
    existing = SpeciesProfile.objects.filter(scientific_name=scientific).first()
    if existing is not None and existing.status == "published":
        return species_queries.get_profile(existing.public_id)
    profile = species_services.create_profile(actor=owner, scientific_name=scientific)
    species_services.upsert_translation(
        actor=owner,
        profile=profile.public_id,
        language="fa",
        common_name="میگوی آزمایشی" if "davidi" in scientific else "بتای آزمایشی",
        slug=fa_slug,
        description="پروفایل آزمایشی برای بررسی رابط کاربری",
        care_summary="نگهداری ساده",
    )
    species_services.upsert_translation(
        actor=owner,
        profile=profile.public_id,
        language="en",
        common_name="Test shrimp" if "davidi" in scientific else "Test betta",
        slug=en_slug,
        description="Test species profile for the browser check",
        care_summary="Easy care",
    )
    species_services.set_parameter_range(
        actor=owner,
        profile=profile.public_id,
        parameter="temperature",
        min_value=temp[0],
        max_value=temp[1],
    )
    species_services.add_reference(
        actor=owner,
        profile=profile.public_id,
        title="A6 E2E reference",
        url="https://example.test/a6-reference",
    )
    species_services.submit_for_review(actor=owner, profile=profile.public_id)
    species_services.review_approve(actor=owner, profile=profile.public_id, approve=True)
    species_services.publish_profile(actor=owner, profile=profile.public_id)
    return species_queries.get_profile(profile.public_id)


def ensure_article(owner: User) -> dict:
    knowledge_services.ensure_domains()
    from apps.l2.knowledge.models import KnowledgeArticle

    existing = KnowledgeArticle.objects.filter(
        translations__language_code="fa", translations__slug="a6-water-guide"
    ).first()
    if existing is not None and existing.status == "published":
        return {"fa_slug": "a6-water-guide", "en_slug": "a6-water-guide-en"}
    article = knowledge_services.create_article(
        actor=owner,
        domain_code="water-parameters",
        translations={
            "fa": {
                "title": "راهنمای آزمایشی پارامترهای آب",
                "slug": "a6-water-guide",
                "summary": "خلاصه آزمایشی برای بررسی رابط کاربری",
                "body": "دمای مناسب میگو در این مقاله توضیح داده شده است.",
            },
            "en": {
                "title": "Test water parameters guide",
                "slug": "a6-water-guide-en",
                "summary": "Test summary for the browser check",
                "body": "Suitable shrimp temperature is described in this article.",
            },
        },
    )
    knowledge_services.add_source(
        actor=owner,
        article=article.public_id,
        title="A6 E2E source",
        url="https://example.test/a6-source",
    )
    knowledge_services.submit_for_review(actor=owner, article=article.public_id)
    knowledge_services.record_review(
        actor=owner,
        article=article.public_id,
        decision="approved",
        reviewer_name="E2E Editor",
    )
    knowledge_services.publish_article(actor=owner, article=article.public_id)
    return {"fa_slug": "a6-water-guide", "en_slug": "a6-water-guide-en"}


def ensure_ruleset(owner: User, first: dict, second: dict) -> int:
    existing = RuleSet.objects.filter(status=RuleSet.STATUS_PUBLISHED).order_by("-version").first()
    if existing is not None:
        return existing.version
    rule_set = compatibility_services.create_rule_set(actor=owner, notes="A6 E2E rules")
    compatibility_services.add_rule_source(
        actor=owner,
        rule_set=rule_set,
        title="A6 E2E handbook",
        citation="E2E reference 2026",
    )
    compatibility_services.add_rule(
        actor=owner,
        rule_set=rule_set,
        code="temperature-overlap",
        rule_type="parameter_overlap",
        severity="incompatible",
        message_fa="محدوده دمای دو گونه هم‌پوشانی ندارد.",
        message_en="Temperature ranges do not overlap.",
        params={"parameter": "temperature"},
        subject_species=first["public_id"],
        object_species=second["public_id"],
    )
    compatibility_services.publish_rule_set(actor=owner, rule_set=rule_set)
    return rule_set.version


def main() -> None:
    owner = ensure_owner()
    first = ensure_species(
        owner, "Neocaridina davidi", "a6-neocaridina-fa", "a6-neocaridina-en", ("18", "26")
    )
    second = ensure_species(
        owner, "Betta splendens", "a6-betta-fa", "a6-betta-en", ("28", "34")
    )
    article = ensure_article(owner)
    version = ensure_ruleset(owner, first, second)
    # Index public content for permission-filtered RAG (also done by the outbox worker).
    retrieval.index_species_profile(first["public_id"])
    retrieval.index_species_profile(second["public_id"])
    from apps.l2.knowledge.models import KnowledgeArticle

    published_article = KnowledgeArticle.objects.filter(
        translations__language_code="fa", translations__slug=article["fa_slug"]
    ).first()
    if published_article is not None:
        retrieval.index_knowledge_article(published_article.public_id)
    payload = {
        "species_fa_slug": "a6-neocaridina-fa",
        "species_en_slug": "a6-neocaridina-en",
        "species_ids": [first["public_id"], second["public_id"]],
        "article_fa_slug": article["fa_slug"],
        "article_en_slug": article["en_slug"],
        "ruleset_version": version,
        "owner_email": owner.email,
    }
    output = Path(sys.argv[1] if len(sys.argv) > 1 else "a6-e2e-seed.json")
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote A6 e2e seed to {output}")


if __name__ == "__main__":
    main()
