"""Bilingual search quality and normalization checks using the versioned corpus."""

from __future__ import annotations

import pytest
from django.db import transaction

from apps.l0.core.search import build_and_prefix_query, build_or_prefix_query, normalize_text, tokenize
from tools.search_quality_benchmark import (
    ensure_owner,
    evaluate_corpus,
    load_corpus,
    seed_corpus,
)

pytestmark = pytest.mark.django_db


def test_persian_and_english_normalization_variants():
    assert normalize_text("ميگو آبي") == "میگو ابی"
    assert normalize_text("می‌گو") == "می گو"
    assert normalize_text("مِیگو") == "میگو"
    assert normalize_text("۲۰ تا ۲۴") == "20 تا 24"
    assert normalize_text("  Electric   BLUE  ") == "electric blue"
    assert tokenize("آب شیرین") == ["اب", "شیرین"]
    # Queries are safe tsquery strings; punctuation never becomes operators.
    assert build_and_prefix_query("blue shrim") == "blue:* & shrim:*"
    assert build_or_prefix_query("blue shrim") == "blue:* | shrim:*"
    assert build_and_prefix_query("'; DROP TABLE x; --") == "drop:* & table:* & x:*"


def test_search_quality_corpus_meets_thresholds_transactionally():
    corpus = load_corpus()
    owner = ensure_owner()
    # pytest's django_db wrapper rolls this transaction back at test end.
    with transaction.atomic():
        lookups = seed_corpus(corpus, owner)
        report = evaluate_corpus(corpus, lookups)
    overall = report["overall"]
    assert overall["queries"] == len(corpus["queries"])
    assert overall["recall_at_5"] >= 0.95, report
    assert overall["precision_at_5"] >= 0.95, report
    assert overall["mrr_at_5"] >= 0.90, report
    assert overall["ndcg_at_5"] >= 0.90, report
    from apps.l2.catalog import queries as catalog_queries
    from apps.l2.knowledge import queries as knowledge_queries
    from apps.l2.species import queries as species_queries
    from apps.l3.assistant import retrieval

    assert catalog_queries.list_products(language="fa", query="no-such-term-xyz")["cards"] == []
    assert knowledge_queries.list_public_articles(language="fa", query="no-such-term-xyz")["items"] == []
    assert species_queries.list_published_profiles(language="fa", query="no-such-term-xyz") == []
    assert retrieval.retrieve(workflow="aquatic_expert", language="fa", query="no-such-term-xyz") == []
    for surface in ("catalog", "knowledge", "species", "rag"):
        assert report["by_surface"][surface]["recall_at_5"] >= 0.95, report["by_surface"][surface]
    for language in ("fa", "en"):
        assert report["by_language"][language]["recall_at_5"] >= 0.95, report["by_language"][language]
