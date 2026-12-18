# ADR-008 — Bilingual content and URL strategy

- **Status:** Proposed
- **Date:** 2026-12-15

## Context

Persian and English are first-class. Persian is RTL, English is LTR. Content includes products, categories, knowledge articles, static pages, metadata, slugs, and SEO tags. English can be disabled and re-enabled without data loss. The mission proposes `/fa/...` and `/en/...`.

## Decision

**URL structure:** Use explicit, always-prefixed language segments: `/fa/...` and `/en/...`. The root `/` redirects (302 or 301 per configuration) to the default active language. Persian is the default. Each URL belongs to exactly one language; there is no un-prefixed content URL.

**URL resolution rules:**
- Active languages are stored in platform config (`core`). Persian is always enabled. English can be disabled by the owner.
- When English is disabled: `/en/...` returns **404** (with a friendly not-found page), the language selector is hidden, hreflang for English is omitted, English sitemaps are excluded, and stored English translations are retained unchanged. Re-enabling English restores all English URLs immediately because routing depends on the active-language setting, not on deleted data.
- When English is enabled but a translation is missing: temporary assumption A-02 applies until ODD-19 is decided. Default behavior is to hide items that have no translation in the requested language on listing pages, and to return 404 on a direct missing-translation URL. This avoids mixed-language duplicate content.

**Translation data model:** Use **explicit translation tables** per translatable entity: `ProductTranslation(product FK, language_code, name, description, slug, seo_title, seo_description, ...)`, `CategoryTranslation`, `KnowledgeArticleTranslation`, `PageTranslation`, `SpeciesProfileTranslation`, `AttributeOptionTranslation`. Constraints: unique `(parent, language_code)`; unique `(language_code, slug)` per entity type for routing. No generic JSON translation blob for user-facing content. Slugs are per-language and history is kept in a `SlugRedirect` table in `seo` (language-scoped) to 301 old URLs.

**Routing ownership:** The `core.i18n` module resolves the active language from the URL prefix and sets Django's `LANGUAGE_CODE`/`LocaleMiddleware` state. Models declare `translatable = True` with their own translation table and a `get_translation(language, fallback=False)` query helper. Template strings use Django gettext catalogs (`fa`, `en`) while database content uses the translation tables.

**SEO rules:** Each language version has a self-referencing canonical. hreflang alternates include `fa`, `en` (if enabled), and `x-default` pointing to Persian. Sitemaps are split by language and segment (products, categories, knowledge, pages).

## Alternatives considered

1. **`django-modeltranslation`.** Mature and simple (columns per language on the same table). Rejected as the baseline because adding a language adds columns and migrations, and per-language slug uniqueness and per-translation workflow fields (status, reviewer) are awkward. Acceptable fallback if team prefers it.
2. **`django-parler`.** Provides explicit translation tables, matching this decision. Rejected as a required dependency because a small internal translation-table pattern is straightforward and avoids dependency lock-in for custom fields.
3. **JSON-based translations (`name_fa`, `name_en` or JSONB).** Rejected for primary content: weak constraints, poor slug uniqueness, hard to index and to add translation-specific workflow fields.
4. **No language prefix on default language (`/products/x` and `/en/products/x`).** Rejected: switching default language causes URL churn and hreflang mistakes. Always-prefixed strings are simpler and more explicit.

## Advantages

- Clean per-language URLs and SEO signals.
- Disabling English is a configuration change with no data loss.
- Translation tables support per-language workflow and review dates.

## Disadvantages

- More tables and joins than single-table translations.
- Every translatable model needs translation-aware query helpers and admin inline editing.

## Consequences

- A reusable abstract pattern (`TranslatedModel` mixin plus translation query helpers) is part of `core`.
- Sitemaps, hreflang, canonical, and redirect logic are driven from the active-language setting.

## Security implications

- Language prefix is validated against the active-language list before use; no open redirect through the prefix.
- Admin editing of translations respects module permissions.

## Performance implications

- Listing queries use `prefetch_related` on translations filtered to the active language to avoid N+1 queries.
- Cache keys include the language code.

## Operational implications

- Adding a third language later is a content and catalog task, not an architecture rewrite.

## Migration implications

- Translation tables are created together with their parent models in each module's first migration.

## Conditions that justify revisiting

- A third or more languages are planned.
- ODD-19 chooses a different missing-translation fallback.
- Team decides to adopt django-parler for less custom code.
