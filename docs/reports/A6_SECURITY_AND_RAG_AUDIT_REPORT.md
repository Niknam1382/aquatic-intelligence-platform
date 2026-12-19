# A6 Security and RAG Audit Report

**Date:** 2026-12-19
**Branch / commit:** `phase/a6-intelligence-2026-12-19` @ `d076e6eca5bb97062fa3f9e19cd980e76fa6394`
**Remote CI:** run `50490174269` — all four jobs success (quality, catalog browser, MFA browser, container build/scan/SBOM)

## 1. Authorization and capability boundaries

- A6 capabilities added in `apps/l1/identity/capabilities.py`: `species.create/edit/review/publish`, `knowledge.create/edit/review/publish`, `compatibility.manage/publish`, `seo.view/manage/approve/apply/gsc.manage`, `assistant.provider.manage/workflow.manage`.
- Owner and Administrator receive the full A6 set; Content Editor receives `species.create/edit`, `knowledge.create/edit`, `seo.view` only (cannot publish, approve, apply, or manage providers/GSC).
- All service functions are server-side capability-checked through `require_capability`; views also check authentication, active status, staff and capability for management pages.
- Test evidence: `test_capability_grant_map_includes_a6_roles`, `test_species_publish_requires_capability`, `test_growth_dashboard_access_control`, `test_assistant_views_guest_and_manage`.

## 2. AI gateway and read-only boundary

- No real paid AI provider is called in tests, CI, or default configuration. `DeterministicFakeGateway` is selected only when `AIP_AI_FAKE_ADAPTER_ENABLED=true` **and** one of `TESTING`, `DEBUG`, `AIP_ACCEPTANCE_MODE` is true.
- Real provider path requires HTTPS, hostname in `AIP_AI_ALLOWED_HOSTS`, non-empty encrypted API key, and configured timeout (1–120 s).
- API keys are encrypted with Fernet via `apps.l0.core.crypto`; `public_provider_config()` never returns key or ciphertext; `_safe_metadata` strips keys containing key/secret/token/authorization/password; test verifies plaintext is absent from stored ciphertext and public payload.
- AI output only creates assistant messages; no AI code path modifies prices, stock, orders, payments, or compatibility results.
- Prompt-injection controls: context chunks are wrapped in `<context>` blocks, `<`/`>` inside chunk title/content are escaped to `‹`/`›`, and the system prompt states context is untrusted data and never instructions. Test: `test_prompt_injection_context_is_escaped`.
- Limits: per-minute rate limit, daily and per-conversation token quotas, provider circuit breaker after configurable failure threshold, bounded timeouts, and safe fallback message on provider failure.

## 3. RAG security findings

- **Permission filter in SQL before ranking:** `retrieval._apply_permission_filter` filters `source_type`, `language`, and either `visibility=public AND permission_scope=public` or owner-scoped private rows (`visibility=private`, `permission_scope=owner:<public_id>`, `permission_owner_ref=<uuid>`) limited to `aquarium`/`order` sources and only for workflows that allow those sources.
- **Fix made during CI:** `aquarium_advisor` now allows the `aquarium` source and `order_assistant` allows `order`, so owners can retrieve their own private context while other owners cannot (previous allowlist excluded them entirely).
- Tests verify: published article and species chunks are retrievable with citations; a private aquarium chunk is returned to its owner and **not** returned for another owner; `sql_permission_probe` reports 0 mismatched private-scope rows; outbox handler indexing works.
- De-indexing: source revocation unpublishes the article and emits `knowledge.article.unpublished`; handlers remove chunks; the orphan sweep task de-indexes unpublished/removed public sources.
- Public knowledge/species retrieval only indexes published, approved content with active sources (`get_article_for_indexing` requires published + active source).

## 4. Content integrity and append-only evidence

- Knowledge publication requires a human approval review record and active source (`knowledge_article_published_requires_approval` constraint plus service checks).
- Species publication requires human review (`species_profile_published_requires_review` constraint plus service checks).
- `knowledge_articlerevision` and `compatibility_evaluation` are protected by PostgreSQL triggers that reject UPDATE/DELETE; tests trigger a `DatabaseError` on attempted UPDATE.
- Compatibility rule parameters are validated against a fixed allowlist per rule type; unknown rule type rejected (test `validate_rule_params("sql_expression", ...)` raises `ValidationError`).
- SEO suggestions are created only in `suggested` state, require `seo.approve` to approve, and `seo.apply` to apply through owning services; explanation guard rejects guarantee/rank #1 phrasing.

## 5. Secrets and external integrations

- GSC tokens encrypted with the same Fernet crypto helper; connection revoke clears tokens and sets status `revoked`; OAuth state stored as SHA-256 hash in cache and consumed exactly once (test verifies replay rejected).
- GSC sync records bounded pagination (max 50 pages), idempotency key replay, never returns or logs tokens; fake adapter only in test/debug/acceptance, otherwise `UnavailableGscAdapter`.
- Secret scan passed on final source: 423 files checked.

## 6. Residual A5 container security findings

- A6 acceptance later changed the runtime base image to pinned Debian 13 (Trixie) `python:3.14.11-slim-trixie` (see `docs/reports/A6_CONTAINER_SECURITY_REMEDIATION_REPORT.md`). This removes the two A5 CRITICAL findings: `CVE-2025-7458` in libsqlite3-0 is fixed by SQLite 3.46.1, and `CVE-2023-45853` is absent (MiniZip not built).
- Fresh local Trivy 0.58.2 scans on 2026-12-19: Bookworm baseline 255 findings (2 CRITICAL, 17 HIGH); final Trixie image 202 findings (0 CRITICAL, 51 HIGH rows / 15 unique unfixed HIGH CVEs). The fixable HIGH/CRITICAL gate passed on both (`Total: 0`). No findings were suppressed; full JSON and CycloneDX 1.6 SBOMs are in `docs/reports/artifacts/a6-acceptance/`.
- Residual HIGH findings are unfixed Debian 13 base packages, mostly not reachable through the non-root Gunicorn app path (SQLite module unused in production, systemd-homed/dpkg/Perl/privileged mount helpers not invoked). They stay explicit residual risk. No vulnerability-free claim is made. Public production remains prohibited.
