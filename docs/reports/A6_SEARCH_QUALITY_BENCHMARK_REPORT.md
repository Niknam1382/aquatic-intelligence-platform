# A6 Search Quality Benchmark Report (Persian / English)

**Date:** 2026-12-19
**Branch:** `phase/a6-intelligence-2026-12-19`
**Scope:** Reproducible search quality benchmark and normalization/ranking fixes for A6 public search and RAG retrieval (ODD-21).

## 1. What was tested

- Versioned corpus: `tools/search_quality_corpus.json` (version 1), 4 catalog products, 4 knowledge articles, 4 species profiles, 4 RAG chunks, each with Persian (`fa`) and English (`en`) content. It contains 23 labelled queries across catalog, knowledge, species, and RAG.
- Query variants cover: Arabic/Persian character variants (`ي`/`ى`→`ی`, `ك`→`ک`), ZWNJ (`نیم‌فاصله`), Persian diacritics, Persian digits (`۲۰`→`20`), English prefixes, and multi-token Persian/English queries.
- Benchmark script: `tools/search_quality_benchmark.py` seeds the corpus through normal domain services (catalog, knowledge, species, assistant RAG), then calls the real public query functions and permission-filtered retrieval. Run against a disposable migrated database, for example:

```bash
.venv/Scripts/python.exe tools/search_quality_benchmark.py \
  --output docs/reports/artifacts/a6-acceptance/search-quality-benchmark.json
```

- Reproducible test: `tests/test_search_quality.py` runs the same corpus inside a rolled-back pytest transaction, asserts thresholds, and asserts that no-match queries return empty results on all four surfaces.

## 2. Implementation changes made from benchmark findings

1. **Catalog and species normalized search text**:
   - Added `search_text` fields to `ProductTranslation` and `SpeciesProfileTranslation`, populated on save with `normalize_text`.
   - Migrations `catalog 0002_search_text_normalization` and `species 0002_search_text_normalization` add fields, backfill existing rows, and create/rebuild GIN FTS indexes on normalized `search_text`.
2. **AND-first, OR fallback**:
   - `apps/l0/core/search.py` adds `build_and_prefix_query` alongside `build_or_prefix_query`; duplicate query tokens are removed.
   - Catalog, knowledge, and RAG try an all-token prefix query first and fall back to OR prefix only when it finds no matches.
3. **Correct full-text match filtering**:
   - PostgreSQL `ts_rank` can return a tiny positive value (observed `1e-20`) for non-matching rows. Knowledge, RAG, and catalog now filter with the `@@` match operator (`SearchQuery` or `RawSQL` with boolean output) and use rank only for ordering. This fixed a real defect where a no-match catalog query returned all products; it is covered by `test_search_quality_corpus_meets_thresholds_transactionally`.
4. **Species search and ranking**:
   - Species search now tokenizes the normalized query, matches across `search_text` (common name, description, care summary) and scientific name with `EXISTS`, and ranks exact/prefix common-name matches above description-only or scientific-only matches.
5. **Knowledge ranking**:
   - Knowledge search now computes rank in the requested language translation via a subquery, filters with `@@`, and uses AND-first fallback without relying on a hard-coded SQL alias.

## 3. Final measured results

Source of numbers: `docs/reports/artifacts/a6-acceptance/search-quality-benchmark.json`, generated on a fresh disposable PostgreSQL database on 2026-12-19 after the final code changes.

| Scope | Queries | Precision@5 | Recall@5 | MRR@5 | nDCG@5 |
|---|---:|---:|---:|---:|---:|
| Overall | 23 | 1.000 | 1.000 | 1.000 | 1.000 |
| Catalog | 6 | 1.000 | 1.000 | 1.000 | 1.000 |
| Knowledge | 6 | 1.000 | 1.000 | 1.000 | 1.000 |
| Species | 6 | 1.000 | 1.000 | 1.000 | 1.000 |
| RAG retrieval | 5 | 1.000 | 1.000 | 1.000 | 1.000 |
| Persian (`fa`) | 14 | 1.000 | 1.000 | 1.000 | 1.000 |
| English (`en`) | 9 | 1.000 | 1.000 | 1.000 | 1.000 |

Metric definitions: precision@5 uses the cutoff `min(5, number of relevant items)` so single-relevant queries are not artificially low; recall@5, MRR@5, and binary nDCG@5 use top 5 results.

## 4. Tests and verification

- `tests/test_search_quality.py`: normalization unit checks, full corpus threshold test (`recall@5 >= 0.95`, `precision@5 >= 0.95`, `MRR@5 >= 0.90`, `nDCG@5 >= 0.90`), plus no-match assertions for catalog, knowledge, species, and RAG.
- Full local pytest suite passed on 2026-12-19 against disposable PostgreSQL and Redis containers (222 tests). The new test also runs in CI's Foundation quality checks.
- `ruff`, `mypy` (232 files), migration drift check (`No changes detected`), Django check, production deploy check, import-linter, frontend validation, secret scan, and docs validators passed after the changes.
- Remote CI run `50504031445` on commit `d42527d`: all 4 jobs success, including Foundation quality checks and Catalog browser workflow (GitHub Actions API job conclusions).
- Limitations: corpus is small and synthetic; it measures deterministic lexical matching, not semantic search or live LLM answers. Real user query logs are not available.
