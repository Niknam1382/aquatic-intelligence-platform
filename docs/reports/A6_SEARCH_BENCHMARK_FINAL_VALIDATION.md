# A6 Search Benchmark Final Validation

Date: 2026-12-19
Branch: `phase/a6-intelligence-2026-12-19`
Artifacts: `docs/reports/artifacts/a6-acceptance/search-benchmark-v2-final.json`, `search-benchmark-v1-rerun.json`, preserved historical `search-quality-benchmark.json`.
Corpus/scripts: `tools/search_quality_corpus.json` (V1, unchanged), `tools/search_quality_corpus_v2.json` (V2), `tools/search_quality_benchmark.py`.
Historical report: `docs/reports/A6_SEARCH_QUALITY_BENCHMARK_REPORT.md` (preserved unchanged).

## Scope and corpus

- Corpus version: V2 (`corpus_version: 2`), 108 judged queries. V1 23-query smoke corpus is preserved and was rerun separately.
- Query count by surface: catalog 32, knowledge 32, species 12, RAG 32 (total 108).
- Query count by language: English 41, Persian 40, mixed 27.
- Positive vs no-result queries: 94 positive, 14 `expect_no_result` (empty relevance list; scored separately).
- Split: `tuning` 71 queries, `held_out` 37 queries (30 positive, 7 no-result).
- Query variants include exact, partial, Persian/Arabic character variants, diacritics, prefix, misspelling, multi-term, ambiguous/shared-vocabulary, category, and mixed-language queries. Queries are not duplicated spelling variants only to inflate the count; each has its own relevance judgment.
- The corpus includes realistic distractors: multiple shrimp/aquarium products where catalogue ranking competes, multiple knowledge articles sharing words such as water/temperature/Betta, multiple species sharing "shrimp" or "algae", and private/public RAG chunks where authorization must filter before retrieval.

## Methodology audit

Verified in `tools/search_quality_benchmark.py` and the corpus JSON:

1. **Independent judgments.** Each query lists its relevant document IDs in `tools/search_quality_corpus_v2.json`, authored before execution. The benchmark validates every ID against the seeded corpus and never derives labels from search output. Unknown IDs, duplicate query IDs, malformed no-result rows, and positive rows with empty relevant lists fail fast.
2. **No self-generated answers.** The script calls the real public query functions/services for each surface and computes metrics against the pre-authored labels only.
3. **Cache isolation.** The Django cache is cleared before every query; no result cache is warmed between queries.
4. **No-result evaluation.** `expect_no_result` queries are scored by whether zero results are returned, separately from precision/recall/MRR/nDCG. They are excluded from positive relevance denominators.
5. **Separate surfaces.** Catalog, Knowledge, Species, and RAG retrieval are exercised through their own functions and reported separately, by language, and by tuning/held-out split.
6. **RAG authorization and publication filters.** `apps/l3/assistant/retrieval.py` builds `KnowledgeChunk` querysets with `source_type`/`language`/visibility/permission scope filters in the SQL `WHERE` clause before ranking; public chunks require `visibility="public"` and `permission_scope="public"`, private owner chunks require the owner scope and allowed source types. Indexing/de-indexing is driven by publication/outbox handlers. The V2 benchmark includes private/public isolation cases and does not bypass these filters.
7. **Latency and SQL counts.** Wall time is measured around the real search call after `cache.clear()` with a warm-up excluded; SQL statements are captured with `CaptureQueriesContext` per query.
8. **Thresholds predeclared.** The corpus declares `precision_at_5 >= 0.80`, `recall_at_5 >= 0.80`, `mrr_at_5 >= 0.70`, `ndcg_at_5 >= 0.75`, `no_result_accuracy >= 0.90`. These were fixed before observing the results.
9. **Metric definitions.** `precision_at_5` = hits in top 5 / min(5, returned results up to 5), 0 for no results (so extra false positives are penalized); `precision_at_5_fixed` = hits / 5 (reported for transparency; low values occur when lists return fewer than 5 documents or judgments contain fewer than 5 relevant items); `recall@5`, `MRR@5`, binary `nDCG@5`, and `no-result accuracy` follow standard definitions recorded in the JSON.

### Methodology limitations

- The held-out 37-query split was authored in the same corpus-authoring pass and marked `held_out` before execution; it was not written by an independent third party and is not a blind external test. It was not used to tune the implementation after results were observed.
- Judgments are binary relevance at document level; graded relevance and per-answer correctness are out of scope.
- The corpus is small (108 queries, synthetic-but-realistic seeded documents), so confidence intervals are wide and metrics should be treated as regression indicators, not production search-quality guarantees.
- Latency is measured on the local disposable PostgreSQL/Redis instance for this acceptance run, not production hardware. `P@5_fixed` is not comparable across corpora with different result-list lengths.
- The benchmark uses deterministic seeded data and local development settings; external AI/GSC providers are not involved in search retrieval.

## Results (V2, final run)

Run at the addendum checkpoint on 2026-12-19 against disposable PostgreSQL 18.7 and Redis 8.2.13 with the seeded V2 corpus and deterministic fake AI adapter where RAG retrieval is exercised.

| Metric | Overall | Catalog | Knowledge | Species | RAG |
| --- | ---: | ---: | ---: | ---: | ---: |
| Queries | 108 | 32 | 32 | 12 | 32 |
| Positive queries | 94 | 28 | 28 | 10 | 28 |
| Precision@5 | 0.9500 | 0.9625 | 0.9321 | 0.9250 | 0.9643 |
| Precision@5 fixed | 0.2702 | 0.3714 | 0.2071 | 0.3200 | 0.2143 |
| Recall@5 | 0.9594 | 0.9673 | 0.9500 | 0.9500 | 0.9643 |
| MRR@5 | 0.9663 | 0.9583 | 0.9643 | 1.0000 | 0.9643 |
| nDCG@5 | 0.9600 | 0.9632 | 0.9520 | 0.9613 | 0.9643 |
| No-result queries | 14 | 4 | 4 | 2 | 4 |
| No-result correct / accuracy | 13 / 0.9286 | 3 / 0.7500 | 4 / 1.0000 | 2 / 1.0000 | 4 / 1.0000 |
| Latency mean / p50 / p95 (ms) | 11.065 / 8.472 / 21.888 | 20.158 / 19.803 / 25.033 | 8.375 / 8.297 / 10.460 | 10.586 / 11.911 / 13.154 | 4.840 / 4.672 / 7.070 |
| SQL queries mean / max | 3.95 / 7 | 6.72 / 7 | 2.84 / 3 | 4.33 / 5 | 2.16 / 3 |

By language (overall):

| Language | Queries | Precision@5 | Recall@5 | MRR@5 | nDCG@5 | No-result accuracy |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| English (`en`) | 41 | 0.9357 | 0.9286 | 0.9429 | 0.9318 | 1.0000 (6/6) |
| Persian (`fa`) | 40 | 0.9371 | 0.9624 | 0.9810 | 0.9683 | 0.8000 (4/5) |
| Mixed | 27 | 0.9896 | 1.0000 | 0.9792 | 0.9889 | 1.0000 (3/3) |

By split:

| Split | Queries | Precision@5 | Recall@5 | MRR@5 | nDCG@5 | No-result accuracy |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Tuning | 71 | 0.9383 | 0.9404 | 0.9583 | 0.9454 | 1.0000 (7/7) |
| Held-out | 37 | 0.9750 | 1.0000 | 0.9833 | 0.9911 | 0.8571 (6/7) |

All predeclared aggregate thresholds are met; per-surface no-result accuracy for catalog is below the 0.90 threshold (3/4 = 0.75) and is reported as a residual limitation rather than hidden.

### V1 23-query comparison and historical results

- V1 corpus/script remain preserved: `tools/search_quality_corpus.json` and the historical result `docs/reports/artifacts/a6-acceptance/search-quality-benchmark.json` are unchanged.
- Earlier V1 run reported 23 queries with P@5, R@5, MRR@5, nDCG@5 all `1.000` under the original metric calculation.
- V1 rerun with the current benchmark code on the same V1 corpus: 23 positive queries, P@5 `0.9565`, P@5 fixed `0.2609`, R@5 `1.0000`, MRR@5 `1.0000`, nDCG@5 `1.0000`, mean latency `12.174 ms`, p95 `19.680 ms`, mean SQL `4.35`, max 7.
- The V1 rerun P@5 difference from the historical `1.000` is caused by the corrected precision denominator that penalizes extra false positives / variable result-list length; the historical artifact is preserved to avoid overwriting prior evidence. V2 metrics above use the corrected definition consistently.

## Ranking errors and limitations observed

The benchmark was not tuned after observing V2 results; the following defects/limitations remain documented:

1. **Catalog OR-fallback on no-result query.** `درخت آکواریوم` (aquarium tree/plant query with no planted-tree document) returns unrelated products `ph-kit`, `heater-100`, `sponge-filter`, `canister-filter`, `betta-female`, `betta-plakat`, `blue-bolt` because the OR fallback matches generic aquarium tokens after AND fails. Catalog no-result accuracy is 3/4.
2. **Catalog ranking of accessories above target shrimp.** For `میگو` (shrimp), `cherry-food` and `sponge-filter` rank above shrimp products, producing P@5 0.60 and recall 0.75. For `میگو Neocaridina`, `cherry-food` ranks first (P@5 0.75).
3. **Missing spelling correction.** English misspellings `temprature` (knowledge) and `tempreature` (RAG) return zero results; no fuzzy/spell-correction layer is implemented.
4. **Multi-term species coverage.** `algae snail` returns only `nerite`, missing `amano` (recall 0.50). `بتا آب گرم` (warm-water Betta) returns both `betta-care` and a related `betta-fin-rot` article (P@5 0.50) because shared Betta/water terms match.
5. **Ambiguous queries.** Broad queries `آب` (water) and `آب شیرین` (freshwater) cover only part of the relevant sets (P@5 0.60 / recall 0.50–0.60) because single-token lexical search has no intent disambiguation.
6. **Prefix/character variants.** `shrim` and Persian diacritics produce P@5 0.75 due additional near-matches; acceptable but not perfect.

## Database/index and code changes in this acceptance continuation

- No search ranking/query code changes were made in the A6 final acceptance addendum; V2 benchmark validates the existing implementation after adding the new judged corpus and metric-corrected benchmark script.
- Existing search foundations from the A6 implementation remain: normalized `search_text` fields/migrations for catalog/species, PostgreSQL full-text matching with AND-first/OR fallback prefix queries, and `@@` match filtering (previously fixed `ts_rank` epsilon issue). RAG retrieval keeps permission/publication filters in SQL before ranking.
- Addendum changes to the benchmark tool: V2 corpus loading/validation, surface/language/split breakdowns, no-result separate scoring, fixed-cutoff precision reporting, cache clearing per query, per-query latency and SQL query capture.

## Reproduction

Run against a disposable migrated database with test adapters (no paid providers):

```bash
source <disposable-db-env>
.venv/Scripts/python.exe tools/search_quality_benchmark.py --corpus tools/search_quality_corpus_v2.json --output tmp/search-benchmark-v2.json
```

The complete per-query ranked lists, relevance labels, latencies, SQL counts, and metric definitions are in `docs/reports/artifacts/a6-acceptance/search-benchmark-v2-final.json`.
