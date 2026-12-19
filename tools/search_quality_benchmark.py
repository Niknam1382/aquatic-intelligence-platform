"""Reproducible Persian/English search quality benchmark.

Runs against a disposable migrated database (development settings by default).
The corpus is versioned in tools/search_quality_corpus.json. The script seeds
the corpus through the normal domain services, runs the real public query
functions and retrieval, computes relevance metrics, and prints a JSON report.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")

import django  # noqa: E402

django.setup()

from apps.l1.identity.models import User  # noqa: E402
from apps.l1.identity.services import assign_role  # noqa: E402
from apps.l2.catalog import queries as catalog_queries  # noqa: E402
from apps.l2.catalog import services as catalog_services  # noqa: E402
from apps.l2.catalog.models import Category, ProductType  # noqa: E402
from apps.l2.knowledge import queries as knowledge_queries  # noqa: E402
from apps.l2.knowledge import services as knowledge_services  # noqa: E402
from apps.l2.species import queries as species_queries  # noqa: E402
from apps.l2.species import services as species_services  # noqa: E402
from apps.l3.assistant import retrieval  # noqa: E402

CORPUS_PATH = ROOT / "tools" / "search_quality_corpus.json"
RAG_NAMESPACE = uuid.UUID("f41e1f70-3d17-4a9f-a8a7-6f6f5b0b6c11")


def load_corpus(path: Path = CORPUS_PATH) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def ensure_owner() -> User:
    owner = User.objects.filter(email="owner@example.com").first()
    if owner is None:
        owner = User.objects.create_user(
            email="owner@example.com",
            password="OwnerStrongPass!2026",
            full_name="Benchmark Owner",
            is_staff=True,
            is_superuser=True,
        )
    if not owner.role_memberships.filter(role__code="owner").exists():
        assign_role(actor_id=None, user=owner, role_code="owner", reason="search benchmark")
    return owner


def _ensure_catalog_category(owner: User) -> tuple[ProductType, Category]:
    product_type = ProductType.objects.filter(code="benchmark-shrimp").first()
    if product_type is None:
        product_type = catalog_services.create_product_type(
            actor=owner, code="benchmark-shrimp", name="Benchmark Shrimp"
        )
    category = (
        Category.objects.filter(product_type=product_type, translations__slug="bench-category-fa")
        .first()
    )
    if category is None:
        category = catalog_services.create_category(
            actor=owner,
            product_type=product_type,
            translations={
                "fa": {"name": "دسته بنچمارک", "slug": "bench-category-fa"},
                "en": {"name": "Benchmark Category", "slug": "bench-category-en"},
            },
        )
    return product_type, category


def seed_corpus(corpus: dict[str, Any], owner: User) -> dict[str, dict[str, str]]:
    lookups: dict[str, dict[str, str]] = {"catalog": {}, "knowledge": {}, "species": {}, "rag": {}}
    product_type, category = _ensure_catalog_category(owner)
    for item in corpus["catalog"]:
        product = catalog_services.create_product(
            actor=owner,
            sku=item["sku"],
            product_type=product_type,
            category=category,
            translations=item["translations"],
        )
        catalog_services.publish_product(actor=owner, product=product)
        lookups["catalog"][str(product.public_id)] = item["id"]

    knowledge_services.ensure_domains()
    for item in corpus["knowledge"]:
        article = knowledge_services.create_article(
            actor=owner,
            domain_code=item["domain_code"],
            translations=item["translations"],
        )
        knowledge_services.add_source(
            actor=owner,
            article=article.public_id,
            title=f"Benchmark source {item['id']}",
            url=f"https://example.test/benchmark/{item['id']}",
        )
        knowledge_services.submit_for_review(actor=owner, article=article.public_id)
        knowledge_services.record_review(
            actor=owner,
            article=article.public_id,
            decision="approved",
            reviewer_name="Benchmark Reviewer",
        )
        knowledge_services.publish_article(actor=owner, article=article.public_id)
        lookups["knowledge"][str(article.public_id)] = item["id"]

    for item in corpus["species"]:
        profile = species_services.create_profile(
            actor=owner, scientific_name=item["scientific_name"]
        )
        for language, data in item["translations"].items():
            species_services.upsert_translation(
                actor=owner,
                profile=profile.public_id,
                language=language,
                common_name=data["common_name"],
                slug=data["slug"],
                description=data["description"],
                care_summary=data["care_summary"],
            )
        species_services.set_parameter_range(
            actor=owner,
            profile=profile.public_id,
            parameter="temperature",
            min_value="20",
            max_value="24",
        )
        species_services.add_reference(
            actor=owner,
            profile=profile.public_id,
            title=f"Benchmark reference {item['id']}",
            url=f"https://example.test/benchmark/species/{item['id']}",
        )
        species_services.submit_for_review(actor=owner, profile=profile.public_id)
        species_services.review_approve(actor=owner, profile=profile.public_id, approve=True)
        species_services.publish_profile(actor=owner, profile=profile.public_id)
        lookups["species"][str(profile.public_id)] = item["id"]

    for item in corpus["rag"]:
        source_id = uuid.uuid5(RAG_NAMESPACE, item["id"])
        retrieval.index_public_chunks(
            source_type=item["source_type"],
            source_id=source_id,
            language=item["language"],
            title=item["title"],
            content=item["content"],
            url=item["url"],
        )
        lookups["rag"][str(source_id)] = item["id"]
    return lookups


def ranked_ids(
    *, surface: str, language: str, query: str, lookups: dict[str, dict[str, str]], limit: int = 10
) -> list[str]:
    if surface == "catalog":
        listing = catalog_queries.list_products(language=language, query=query, page_size=limit)
        ids = [str(card["product"].public_id) for card in listing["cards"]]
        return [lookups["catalog"][key] for key in ids if key in lookups["catalog"]]
    if surface == "knowledge":
        result = knowledge_queries.list_public_articles(language=language, query=query, limit=limit)
        ids = [str(item["public_id"]) for item in result["items"]]
        return [lookups["knowledge"][key] for key in ids if key in lookups["knowledge"]]
    if surface == "species":
        items = species_queries.list_published_profiles(language=language, query=query, limit=limit)
        ids = [str(item["public_id"]) for item in items]
        return [lookups["species"][key] for key in ids if key in lookups["species"]]
    if surface == "rag":
        citations = retrieval.retrieve(
            workflow="aquatic_expert", language=language, query=query, limit=limit
        )
        ids = [str(item["source_id"]) for item in citations]
        return [lookups["rag"][key] for key in ids if key in lookups["rag"]]
    raise ValueError(f"Unknown surface: {surface}")


def precision_at_k(ranked: list[str], relevant: list[str], k: int = 5) -> float:
    if not relevant:
        return 1.0
    cutoff = min(k, len(relevant))
    hits = sum(1 for item in ranked[:k] if item in relevant)
    return hits / cutoff


def recall_at_k(ranked: list[str], relevant: list[str], k: int = 5) -> float:
    if not relevant:
        return 1.0
    hits = sum(1 for item in ranked[:k] if item in relevant)
    return hits / len(relevant)


def reciprocal_rank(ranked: list[str], relevant: list[str], k: int = 5) -> float:
    for index, item in enumerate(ranked[:k], start=1):
        if item in relevant:
            return 1.0 / index
    return 0.0


def ndcg_at_k(ranked: list[str], relevant: list[str], k: int = 5) -> float:
    if not relevant:
        return 1.0
    dcg = 0.0
    for index, item in enumerate(ranked[:k], start=1):
        if item in relevant:
            dcg += 1.0 / math.log2(index + 1)
    ideal = sum(1.0 / math.log2(index + 1) for index in range(1, min(len(relevant), k) + 1))
    return dcg / ideal if ideal else 0.0


def evaluate_corpus(
    corpus: dict[str, Any], lookups: dict[str, dict[str, str]]
) -> dict[str, Any]:
    query_rows = []
    for spec in corpus["queries"]:
        ranked = ranked_ids(
            surface=spec["surface"],
            language=spec["language"],
            query=spec["query"],
            lookups=lookups,
        )
        query_rows.append(
            {
                "id": spec["id"],
                "surface": spec["surface"],
                "language": spec["language"],
                "query": spec["query"],
                "variant": spec.get("variant", ""),
                "relevant": spec["relevant"],
                "ranked": ranked,
                "precision_at_5": precision_at_k(ranked, spec["relevant"]),
                "recall_at_5": recall_at_k(ranked, spec["relevant"]),
                "mrr_at_5": reciprocal_rank(ranked, spec["relevant"]),
                "ndcg_at_5": ndcg_at_k(ranked, spec["relevant"]),
            }
        )

    def _summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
        if not rows:
            return {
                "queries": 0,
                "precision_at_5": 0.0,
                "recall_at_5": 0.0,
                "mrr_at_5": 0.0,
                "ndcg_at_5": 0.0,
            }
        return {
            "queries": len(rows),
            "precision_at_5": round(sum(r["precision_at_5"] for r in rows) / len(rows), 4),
            "recall_at_5": round(sum(r["recall_at_5"] for r in rows) / len(rows), 4),
            "mrr_at_5": round(sum(r["mrr_at_5"] for r in rows) / len(rows), 4),
            "ndcg_at_5": round(sum(r["ndcg_at_5"] for r in rows) / len(rows), 4),
        }

    return {
        "corpus_version": corpus.get("version"),
        "overall": _summary(query_rows),
        "by_surface": {
            surface: _summary([r for r in query_rows if r["surface"] == surface])
            for surface in ("catalog", "knowledge", "species", "rag")
        },
        "by_language": {
            language: _summary([r for r in query_rows if r["language"] == language])
            for language in ("fa", "en")
        },
        "queries": query_rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", default=str(CORPUS_PATH))
    parser.add_argument("--output", default="")
    args = parser.parse_args()
    corpus = load_corpus(Path(args.corpus))
    owner = ensure_owner()
    lookups = seed_corpus(corpus, owner)
    report = evaluate_corpus(corpus, lookups)
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).write_text(rendered + "\n", encoding="utf-8")
    print(rendered)


if __name__ == "__main__":
    main()
