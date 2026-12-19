"""Reproducible Persian/English/mixed search quality benchmark.

Runs against a disposable migrated database (development settings by default).
The corpus is versioned in tools/search_quality_corpus.json (v1 smoke suite)
and tools/search_quality_corpus_v2.json (expanded judged benchmark). The script
seeds the corpus through the normal domain services, runs the real public query
functions and retrieval, computes relevance, latency, and database-query
metrics, and prints a JSON report.

Methodology guarantees:
- Relevance judgments come from the corpus JSON and are validated before the run.
  The script never derives relevant document IDs from search output.
- The cache is cleared before every query so no warmed result can leak between
  queries.
- No-result queries are scored separately from positive relevance metrics.
- Latency and database query counts are measured per query with
  CaptureQueriesContext around the real search call.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import sys
import time
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")

import django  # noqa: E402

django.setup()

from django.core.cache import cache  # noqa: E402
from django.db import connection  # noqa: E402
from django.test.utils import CaptureQueriesContext  # noqa: E402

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
CORPUS_V2_PATH = ROOT / "tools" / "search_quality_corpus_v2.json"
RAG_NAMESPACE = uuid.UUID("f41e1f70-3d17-4a9f-a8a7-6f6f5b0b6c11")
SURFACE_COLLECTIONS = {
    "catalog": "catalog",
    "knowledge": "knowledge",
    "species": "species",
    "rag": "rag",
}


def load_corpus(path: Path = CORPUS_PATH) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def validate_corpus(corpus: dict[str, Any]) -> None:
    """Fail fast if judgments are missing, duplicated, or refer to unknown documents."""
    known: dict[str, set[str]] = {}
    for surface, collection in SURFACE_COLLECTIONS.items():
        known[surface] = {str(item["id"]) for item in corpus.get(collection, [])}
    seen_ids: set[str] = set()
    for spec in corpus.get("queries", []):
        query_id = spec.get("id")
        if not query_id or query_id in seen_ids:
            raise ValueError(f"Query id missing or duplicated: {query_id!r}")
        seen_ids.add(query_id)
        surface = spec.get("surface")
        if surface not in known:
            raise ValueError(f"Query {query_id} has unknown surface {surface!r}")
        expect_no_result = bool(spec.get("expect_no_result"))
        relevant = spec.get("relevant")
        if not isinstance(relevant, list):
            raise ValueError(f"Query {query_id} must list relevant ids (use [] for no-result)")
        if expect_no_result and relevant:
            raise ValueError(f"No-result query {query_id} must have empty relevant list")
        if not expect_no_result and not relevant:
            raise ValueError(f"Positive query {query_id} must have at least one relevant id")
        unknown = [item for item in relevant if item not in known[surface]]
        if unknown:
            raise ValueError(f"Query {query_id} has unknown relevant ids: {unknown}")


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
    """Precision over the returned result list up to k (FP-aware denominator)."""
    if not relevant:
        return 0.0
    if not ranked:
        return 0.0
    hits = sum(1 for item in ranked[:k] if item in relevant)
    return hits / min(k, len(ranked))


def precision_at_k_fixed(ranked: list[str], relevant: list[str], k: int = 5) -> float:
    """Standard fixed-cutoff P@k: hits / k."""
    if not relevant:
        return 0.0
    hits = sum(1 for item in ranked[:k] if item in relevant)
    return hits / k


def recall_at_k(ranked: list[str], relevant: list[str], k: int = 5) -> float:
    if not relevant:
        return 0.0
    hits = sum(1 for item in ranked[:k] if item in relevant)
    return hits / len(relevant)


def reciprocal_rank(ranked: list[str], relevant: list[str], k: int = 5) -> float:
    for index, item in enumerate(ranked[:k], start=1):
        if item in relevant:
            return 1.0 / index
    return 0.0


def ndcg_at_k(ranked: list[str], relevant: list[str], k: int = 5) -> float:
    if not relevant:
        return 0.0
    dcg = 0.0
    for index, item in enumerate(ranked[:k], start=1):
        if item in relevant:
            dcg += 1.0 / math.log2(index + 1)
    ideal = sum(1.0 / math.log2(index + 1) for index in range(1, min(len(relevant), k) + 1))
    return dcg / ideal if ideal else 0.0


def _percentile(values: list[float], percentile: int) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, math.ceil(percentile / 100 * len(ordered)))
    return ordered[min(rank, len(ordered)) - 1]


def _mean(values: list[float]) -> float:
    return round(sum(values) / len(values), 4) if values else 0.0


def evaluate_corpus(
    corpus: dict[str, Any], lookups: dict[str, dict[str, str]]
) -> dict[str, Any]:
    validate_corpus(corpus)
    # Warm up the connection and search path before measuring per-query latency.
    cache.clear()
    ranked_ids(surface="catalog", language="fa", query="", lookups=lookups, limit=5)

    query_rows: list[dict[str, Any]] = []
    for spec in corpus["queries"]:
        surface = spec["surface"]
        search_language = spec.get("search_language", spec["language"])
        expect_no_result = bool(spec.get("expect_no_result"))
        relevant = list(spec["relevant"])
        cache.clear()
        started = time.perf_counter()
        with CaptureQueriesContext(connection) as query_log:
            ranked = ranked_ids(
                surface=surface,
                language=search_language,
                query=spec["query"],
                lookups=lookups,
            )
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        row: dict[str, Any] = {
            "id": spec["id"],
            "surface": surface,
            "language": spec["language"],
            "search_language": search_language,
            "query": spec["query"],
            "variant": spec.get("variant", ""),
            "held_out": bool(spec.get("held_out", False)),
            "expect_no_result": expect_no_result,
            "relevant": relevant,
            "ranked": ranked,
            "latency_ms": round(elapsed_ms, 3),
            "db_queries": len(query_log.captured_queries),
        }
        if expect_no_result:
            row.update(
                {
                    "precision_at_5": None,
                    "precision_at_5_fixed": None,
                    "recall_at_5": None,
                    "mrr_at_5": None,
                    "ndcg_at_5": None,
                    "no_result_correct": len(ranked) == 0,
                }
            )
        else:
            row.update(
                {
                    "precision_at_5": round(precision_at_k(ranked, relevant), 4),
                    "precision_at_5_fixed": round(precision_at_k_fixed(ranked, relevant), 4),
                    "recall_at_5": round(recall_at_k(ranked, relevant), 4),
                    "mrr_at_5": round(reciprocal_rank(ranked, relevant), 4),
                    "ndcg_at_5": round(ndcg_at_k(ranked, relevant), 4),
                    "no_result_correct": None,
                }
            )
        query_rows.append(row)

    def _summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
        positive = [row for row in rows if not row["expect_no_result"]]
        negative = [row for row in rows if row["expect_no_result"]]
        latencies = [row["latency_ms"] for row in rows]
        db_counts = [row["db_queries"] for row in rows]
        no_result_correct = sum(1 for row in negative if row["no_result_correct"])
        return {
            "queries": len(rows),
            "positive_queries": len(positive),
            "precision_at_5": _mean([row["precision_at_5"] for row in positive]),
            "precision_at_5_fixed": _mean([row["precision_at_5_fixed"] for row in positive]),
            "recall_at_5": _mean([row["recall_at_5"] for row in positive]),
            "mrr_at_5": _mean([row["mrr_at_5"] for row in positive]),
            "ndcg_at_5": _mean([row["ndcg_at_5"] for row in positive]),
            "no_result_queries": len(negative),
            "no_result_correct": no_result_correct,
            "no_result_accuracy": (
                round(no_result_correct / len(negative), 4) if negative else None
            ),
            "latency_ms": {
                "mean": round(statistics.fmean(latencies), 3) if latencies else 0.0,
                "p50": round(_percentile(latencies, 50), 3),
                "p95": round(_percentile(latencies, 95), 3),
                "max": round(max(latencies), 3) if latencies else 0.0,
            },
            "db_queries": {
                "mean": round(statistics.fmean(db_counts), 2) if db_counts else 0.0,
                "max": max(db_counts) if db_counts else 0,
            },
        }

    surfaces = [s for s in ("catalog", "knowledge", "species", "rag") if corpus.get(s)]
    languages = sorted({row["language"] for row in query_rows})
    return {
        "corpus_version": corpus.get("version"),
        "benchmark_version": 2,
        "judgment_method": corpus.get("judgment_method", ""),
        "thresholds_predeclared": corpus.get("thresholds_predeclared", {}),
        "metric_definitions": {
            "precision_at_5": (
                "hits in top 5 / min(5, returned results up to 5); 0 if no results. "
                "False positives are penalized."
            ),
            "precision_at_5_fixed": "standard fixed-cutoff hits / 5.",
            "recall_at_5": "hits in top 5 / total relevant judgments.",
            "mrr_at_5": "1 / rank of first relevant result in top 5, else 0.",
            "ndcg_at_5": "binary nDCG@5 with ideal ordering of judged relevant documents.",
            "no_result_accuracy": (
                "share of expect_no_result queries returning zero results; scored separately."
            ),
            "latency_ms": "wall time around the real search call after cache.clear(); warm-up excluded.",
            "db_queries": "SQL statements captured by CaptureQueriesContext during the search call.",
        },
        "overall": _summary(query_rows),
        "by_surface": {
            surface: _summary([row for row in query_rows if row["surface"] == surface])
            for surface in surfaces
        },
        "by_language": {
            language: _summary([row for row in query_rows if row["language"] == language])
            for language in languages
        },
        "by_split": {
            "tuning": _summary([row for row in query_rows if not row["held_out"]]),
            "held_out": _summary([row for row in query_rows if row["held_out"]]),
        },
        "by_surface_language": {
            surface: {
                language: _summary(
                    [
                        row
                        for row in query_rows
                        if row["surface"] == surface and row["language"] == language
                    ]
                )
                for language in languages
            }
            for surface in surfaces
        },
        "queries": query_rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", default=str(CORPUS_V2_PATH))
    parser.add_argument("--output", default="")
    args = parser.parse_args()
    corpus = load_corpus(Path(args.corpus))
    validate_corpus(corpus)
    owner = ensure_owner()
    lookups = seed_corpus(corpus, owner)
    report = evaluate_corpus(corpus, lookups)
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).write_text(rendered + "\n", encoding="utf-8")
    print(rendered)


if __name__ == "__main__":
    main()
