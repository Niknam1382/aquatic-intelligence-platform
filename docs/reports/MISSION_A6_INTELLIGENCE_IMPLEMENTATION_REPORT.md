# Mission A6 Intelligence Layer Implementation Report

**Date:** 2026-12-19
**Branch:** `phase/a6-intelligence-2026-12-19`
**A5 baseline:** `7ce3586a40ea7b4461e06b24637c912f39784292` (`phase/a5-final-closure-2026-12-19`, remote CI run `50420035898` all green)
**A6 commits:** `b2ca1df` (integration), `add5db6` (test import fix), `d076e6e` (owner-scoped RAG workflow sources + test/CI fixture fixes)
**A6 stash:** `fc1586cb5fcf3333855edc12363fa05244d18cb3` — applied to A6 branch, still present and not dropped at report time.

## 1. Implemented modules

| Area | Files (new or changed) | What is implemented |
|---|---|---|
| Shared helpers | `apps/l0/core/search.py`, `apps/l0/core/crypto.py` | Persian/English text normalization and safe tsquery builder; Fernet encryption for provider/GSC secrets (`AIP_AI_ENCRYPTION_KEY`, fallback `AIP_MFA_ENCRYPTION_KEY`) |
| Species profiles | `apps/l2/species/*` (`models`, `queries`, `services`, `views`, `urls`, `migrations/0001`, `0002`), `templates/species/{list,detail,manage_list,manage_detail}.html` | Scientific/taxonomy fields, fa/en translations, water parameter ranges with DB bounds, references, warnings; draft/suggested → in review → approved → published/archived workflow with capability checks and audit; published-requires-review DB constraint; scientific review gated off by setting |
| Knowledge Center | `apps/l2/knowledge/*`, `migrations/0001`, `0002` (append-only revision trigger + GIN FTS index), `templates/knowledge/{list,detail,manage_list,manage_detail}.html` | 12 fixed domains, fa/en articles with SEO fields, sources with revocation that unpublishes, editorial review records, append-only `ArticleRevision` snapshots, human-approval-required publication |
| Compatibility engine | `apps/l3/compatibility/*`, `migrations/0001`, `0002` (append-only evaluation trigger), `templates/compatibility/{checker,manage_rules}.html` | Versioned rule sets, declarative rule validation against a strict allowlist (no eval/SQL/expressions), rule/source publication requiring at least one rule and source, deterministic evaluation with input hash and exact rule-set version, stored append-only evaluations, public checker and staff rules UI |
| Aquariums | `apps/l3/aquariums/*`, `migrations/0001`, `templates/aquariums/{list,detail,form}.html` | Owner-scoped profiles (dimensions, derived volume, substrate, plants, equipment, parameters), species items, equipment items, parameter logs, deterministic plan evaluation and snapshots; cross-owner access always 404 |
| AI gateway & assistant | `apps/l3/assistant/*` (`__init__`, `apps`, `errors`, `gateway`, `models`, `retrieval`, `services`, `tasks`, `handlers`, `urls`, `views`), `migrations/0001`, `0002` (GIN FTS index), `templates/assistant/{index,claim,manage}.html` | Owner-managed provider config with encrypted key, HTTPS + host allowlist, deterministic fake adapter gated by `AIP_AI_FAKE_ADAPTER_ENABLED` AND TESTING/DEBUG/acceptance; four workflows (`aquatic_expert`, `shopping`, `aquarium_advisor`, `order_assistant`); prompt builder wrapping untrusted context and escaping closing tags; guest token hash, 3-message guest limit, one-time hashed claim token, owner-scoped delete/feedback; quotas, rate limit, circuit breaker, usage records; retention purge skips when `AIP_AI_RETENTION_DAYS` unset (ODD-10) |
| RAG | `apps/l3/assistant/retrieval.py`, `handlers.py`, `tasks.py` | SQL permission filter before ranking (visibility, permission_scope, permission_owner_ref, source_type, language), public citations, owner-scoped private chunks for aquarium/order, outbox handlers for knowledge/species/catalog events, reconcile/orphan-sweep/purge/health Celery tasks |
| SEO growth | `apps/l3/seo/*`, `migrations/0001`, `templates/seo/growth.html` | Deterministic audit findings, five-part explanation contract rejecting ranking promises, human approval then apply through owning module services, redirects, encrypted GSC tokens, OAuth state single-use in cache, paginated idempotent GSC sync with fake adapter only in test/acceptance, revoke, deterministic SEO learning assistant |
| Wiring | `config/settings/{base,test}.py`, `config/urls.py`, `config/celery.py`, `apps/l1/identity/{capabilities,roles}.py`, `pyproject.toml`, `.env.example`, `.github/workflows/ci.yml`, `.gitignore` | Six apps registered, A6 capabilities and role grants, `FOUNDATION_APPS` extended, gated defaults off, Celery Beat schedules, URL includes, two new import-linter contracts, CI A6 browser/seed/a11y steps and ruff tool list |

Species scientific review claims stay disabled by setting gating (`AIP_SPECIES_SCIENTIFIC_REVIEW_ENABLED=false`); the `0001` migration contains the published-requires-review and scientific-review constraints.

## 2. Databases and migrations

Generated with `manage.py makemigrations species knowledge compatibility aquariums assistant seo` (Django 6.1.4). `manage.py makemigrations --check --dry-run` reported **No changes detected**. CI applied all migrations to PostgreSQL 18.7 and passed the reverse/reapply migration steps for identity/inventory/commerce. PostgreSQL-specific SQL:

- `knowledge_articlerevision`: trigger rejects UPDATE/DELETE (append-only).
- `compatibility_evaluation`: trigger rejects UPDATE/DELETE (append-only).
- GIN index on `to_tsvector('simple', coalesce(search_text,''))` for `knowledge_articletranslation` and `assistant_knowledgechunk`.

## 3. Tests

`tests/test_a6_intelligence.py` adds 25 tests (import-level error in first CI run fixed in `add5db6`). Coverage: species lifecycle, capability denial, scientific review gate, public/management views; knowledge workflow, source revocation, revision trigger, views; compatibility rules/evaluation determinism, unknown-rule rejection, evaluation trigger, checker page; aquarium isolation/plan/views; provider validation/encryption, guest limit/claim/idempotency, RAG permission isolation/citations/indexing, prompt-injection escaping, assistant views/quota/retention; SEO approval/apply/learning assistant, GSC connect/state/sync/revoke, dashboard access; capability map.

**Remote CI (run `50490174269`, SHA `d076e6e`):** Foundation quality checks **success**, Pytest **`220 passed in 100.18s (0:01:40)`**; Ruff, MyPy, Django checks, production deploy check, migration drift, docs validators, migration apply/reverse/reapply, import-linter (19 kept, 0 broken), pip-audit, npm audit passed; Container build/scan/SBOM success (fixable HIGH/CRITICAL gate: `Total: 0 (HIGH: 0, CRITICAL: 0)`); Catalog browser workflow success; MFA browser workflow success.

Local checks on exact source: Ruff pass, MyPy success (230 files), import-linter 19 kept/0 broken, Django check pass, production deploy check pass, migration drift none, frontend validation pass (61 templates), secret scan pass (423 files), docs validators pass, compileall pass. Local Pytest could not run because the host Docker engine is unreachable (containerised PostgreSQL inaccessible); remote CI is the executed test evidence.

## 4. Open decisions and disabled features

- Scientific review claims for species and knowledge remain disabled (`AIP_SPECIES_SCIENTIFIC_REVIEW_ENABLED=false`, `AIP_KNOWLEDGE_SCIENTIFIC_REVIEW_ENABLED=false`) until ODD-09.
- AI conversation retention remains unset (`AIP_AI_RETENTION_DAYS` unset) until ODD-10; purge skips with `retention_policy_unset`.
- Real AI providers and live GSC API are not configured or called; fake adapters require explicit test/acceptance gating.
- Commerce/payment gates unchanged; all ODD-02/03/04/17/18/26/28 gates remain closed.
- No Priority C image analysis, no A7 work.
