# Catalog Foundation Guide (Mission A2)

This document describes the implemented catalog foundation. It is written for developers and staff operators. It does not claim that pricing, inventory, checkout, payments, shipping, livestock identity, species profiles, breeding, compatibility, accounting, or AI features are implemented.

## Ownership and architecture traceability

The catalog module lives at `apps/l2/catalog` (L2 application layer). It follows the A0.5 module boundaries:

| A2 feature | Approved architectural source | Implementation |
| --- | --- | --- |
| L2 catalog module | A0.5 layer map and ownership map | `apps/l2/catalog` |
| Categories, products, translations | SYSTEM_ARCHITECTURE catalog ownership; ADR-009 | `models.py`, `services.py`, `queries.py` |
| Dynamic typed attributes | ADR-009 dynamic product attributes | `AttributeDefinition`, `AttributeOption`, `ProductAttributeValue`, `ProductAttributeChoice`; composite FKs, triggers, typed CHECK in migration `0001_initial` |
| Provider-neutral media | A0.5 media ownership and future CDN open decision | `apps/l0/media` storage abstraction; local filesystem backend only |
| Staff administration | Existing Django Admin + RBAC/capability boundary | `apps/l2/catalog/admin.py`, capability checks, audit records |
| Bilingual experience | SYSTEM_ARCHITECTURE bilingual requirement | `fa`/`en` translations, `/fa/` and `/en/` routes, English disable preserves data |
| Pricing boundary | SYSTEM_ARCHITECTURE section 8.1; ODD-01/04/17/26 open | Canonical nullable `price_amount_rial`/`sale_price_amount_rial`/`currency_code` columns exist per ADR-009; storefront and admin do not expose prices or purchase actions |
| Catalog events | Outbox contract in A0.5 | `catalog.product.published`, `catalog.product.unpublished`, `catalog.product.updated`; catalog-owned temporary consumer validates payload and records `catalog.event.delivered` audit receipt until SEO/assistant/reporting modules exist |
| Technical SEO fields | Catalog translation ownership | `seo_title`, `seo_description`, canonical, robots, hreflang/x-default, Open Graph rendered by catalog views. Future `seo` module owns sitemaps/redirects |

Import directions are enforced by import-linter contracts in `pyproject.toml`: `catalog` may import only `core`, `audit`, `jobs`, `media`, and `identity`; `observability` imports only `core`; `media` imports only `core` and `audit`.

## Data model

- `ProductType`: stable `code`, name, active flag, ordering. Product types are not rigid per-species tables.
- `Category`: `public_id` UUID, optional `parent`, optional `product_type`, `sort_order`, `is_active`, timestamps, actor UUIDs. Category-to-attribute binding is explicit through `product_type`; a child category may inherit the parent type on create only. A cycle-prevention PostgreSQL trigger and a not-self-parent CHECK protect the hierarchy. A category is public only when every ancestor is active and each category has a translation in the requested language.
- `CategoryTranslation`: one row per category and language, with unique `(language_code, slug)`, localized name, slug, description, SEO fields.
- `Product`: `public_id` UUID, unique SKU, product type, category, lifecycle `sale_status` (`draft`, `active`, `archived`), version, `published_at`, timestamps, actor UUIDs, optional `primary_species_ref` UUID (future integration reference only), and canonical nullable money columns (`IRR` constraint, whole-Toman validation only when price is present).
- `ProductTranslation`: one row per product and language, unique `(language_code, slug)`, name, slug, short description, description, care summary, SEO fields.
- `AttributeDefinition`: belongs to a product type; unique `key` per product type; types `text`, `integer`, `decimal`, `boolean`, `measurement`, `choice`, `multi_choice`; optional unit, min/max bounds, required, filterable, searchable, active, ordering. Translations hold localized labels.
- `AttributeOption`: belongs to a definition; unique slug per definition; translations hold localized labels.
- `ProductAttributeValue`: copied discriminators `product_type_id` and `data_type` with PostgreSQL composite FKs to definition type, definition/product type, product/product type, and option/definition; typed CHECK permits exactly one value column for the declared type; unique `(product, definition)`. Reconciliation validates values and stores options in `ProductAttributeChoice`.
- `ProductAttributeChoice`: multi-choice values only; composite FK to `(value_id, definition_id)` and `(definition_id, option_id)`, plus a trigger that requires the parent value to be `multi_choice`.
- `ProductImage`: links a product to a ready media asset UUID with deterministic `sort_order`, one-primary partial unique constraint, unique asset per product, and actor/audit fields.
- `RelatedProduct`: ordered unique product pairs with a not-self CHECK (storage only; public related-product UI is not part of A2).

## Staff management

Use Django Admin (`/admin/`) with an owner/administrator or content-editor account as appropriate:

1. **Product types**: `/admin/catalog/producttype/` (requires `catalog.attributes.manage`). Create a class of product such as shrimp, betta, or aquarium.
2. **Categories**: `/admin/catalog/category/`. Select the parent and product type, ordering, active flag, and fill at least a complete Persian (`fa`) translation inline row; add the English row too. Slugs are lowercase letters/numbers/Persian letters with single hyphens and unique per language.
3. **Attribute definitions**: `/admin/catalog/attributedefinition/` (requires `catalog.attributes.manage`). Choose the product type, key, data type, bounds/unit, required/filterable flags, and localized labels. Definitions apply to products of that type; categories using that type are the explicit assignment boundary.
4. **Attribute options**: `/admin/catalog/attributeoption/` for choice and multi-choice options with localized labels.
5. **Products**: `/admin/catalog/product/`. Create a draft with SKU, product type, category, and translation inline rows. Product status is read-only in the form; publication happens only through the validated admin actions.
6. **Attribute values**: `/admin/catalog/productattributevalue/`. Choose the product and definition and enter a value: choice uses an option slug, multi-choice uses comma-separated slugs, boolean uses `true`/`false`. Server-side service code validates type, bounds, option ownership, and active status.
7. **Product images**: `/admin/catalog/productimage/`. Upload a PNG, JPEG, GIF, or WebP file (SVG/markup/executables are rejected), set ordering/primary flag, and localized alt text/caption. Image mutations require `catalog.media.manage`.
8. **Publish/unpublish/archive**: select products in the product changelist and use the validated actions. `publish_selected` requires `catalog.publish`; `archive_selected` requires `catalog.archive`. Archives keep the database record and translations; they never delete history.

Capabilities: owner/administrator have catalog view/create/edit/publish/archive/attributes.manage/media.manage; content_editor has view/create/edit/media.manage but cannot publish, archive, or manage attribute definitions/types; inventory_manager has view only; support and other roles have no catalog capabilities. Every service mutation writes an audit record through the existing audit foundation.

## Bilingual content and routing

- Public routes:
  - `/{fa|en}/catalog/` — catalog index with search, filters, sort, pagination.
  - `/{fa|en}/catalog/category/<slug>/` — category listing including public descendants.
  - `/{fa|en}/catalog/product/<slug>/` — product detail.
  - `/media/assets/<uuid>/` — public media only when the asset is attached to a published, active product in a publicly visible category with a Persian translation.
- Persian is always enabled and RTL. English can be disabled at platform level with `python manage.py toggle_language en --disable --actor <user-public-uuid>`; stored English translation rows remain, `/en/...` returns the language-unavailable 404 page, and Persian pages omit English alternates until re-enabled.
- A product without an English translation is still publishable with Persian content; its English detail URL returns 404 rather than leaking Persian content. Public English queries require English translations for language-specific pages and filtering definitions.
- Storefront pages do not show prices, stock, delivery promises, or add-to-cart buttons. The product detail page states clearly that online purchase is not available yet.

## Public behavior

- Only products with `sale_status=active` in a publicly visible category chain appear in listings, search, category pages, detail pages, and media delivery.
- Search uses PostgreSQL full-text search (`simple` configuration, `plain` query parsing) over translated name/short description/description, limited to the active language and public products, with query length capped at 100 characters.
- Filters only use active, filterable attribute definitions whose product type matches the category and are translated in the active language. Filter values are parsed strictly by type (integer, decimal/measurement, boolean, choice, multi-choice) and applied through parameterized ORM lookups; unknown or invalid filters are ignored safely. Filter/sort parameters are carried in pagination links.
- Sorting allows only `newest`, `oldest`, and `name`; unknown values fall back to `newest`. Pagination is 12 products per page and stable with an `id` tie-breaker.
- SEO: localized title/description, canonical URL, robots (`noindex, follow` when search/filter/sort is active), hreflang alternates for active languages with available public translations, x-default to Persian, and Open Graph tags. No fabricated Product JSON-LD price/availability/review markup is emitted. Sitemap/redirect ownership remains with the future `seo` module.

## Product media security

`apps/l0/media` validates and decodes bytes with pinned Pillow `13.0.0`, not extensions or client MIME headers. It checks complete containers, format (PNG/JPEG/GIF/WebP), dimensions (max 12000 per side), pixel count (max 12M; animated total 24M across at most 100 frames), and full decode integrity. Accepted images are re-encoded from decoded pixels so EXIF, XMP, text chunks, and trailing payloads are removed. Markup, SVG, HTML, executables, empty files, malformed/truncated files, decompression bombs, and unknown formats are rejected. Uploads are capped by `AIP_MEDIA_MAX_UPLOAD_BYTES` (default 5 MiB), filenames are reduced to a safe display name, and stored keys are generated as `catalog/<asset-uuid>.<ext>` under the local media storage root. Draft, archived, and hidden-category media returns 404. No CDN or external provider is configured; the storage interface (`apps/l0/media/storage.py`) is the future provider seam.

## Tests and verification commands

See `docs/reports/MISSION_A2_CATALOG_FOUNDATION_REPORT.md` for exact commands and results. Key commands:

```bash
.venv/Scripts/python.exe -m pytest -ra
npm run build && npm run validate
.venv/Scripts/ruff.exe check apps config tests tools/compile_messages.py tools/scan_secrets.py
.venv/Scripts/mypy.exe apps config
.venv/Scripts/lint-imports.exe --no-cache --no-logo
.venv/Scripts/python.exe tools/compile_messages.py
.venv/Scripts/python.exe tools/scan_secrets.py
```

Browser workflow (disposable `aip_e2e` database + seeded users + running server):

```bash
POSTGRES_DB=aip_e2e python manage.py migrate --settings=config.settings.development --noinput
POSTGRES_DB=aip_e2e python tools/seed_catalog_e2e.py
POSTGRES_DB=aip_e2e python manage.py runserver 127.0.0.1:8010 --noreload --settings=config.settings.development
node tools/catalog_browser_check.mjs --base-url http://127.0.0.1:8010
```

The browser script creates a product type, category, dynamic attribute definition, product with fa/en content, adds the required attribute value and an image, verifies failed and successful publication, verifies unauthorized access, and checks visitor category/search/filter/product/language flows at viewports 320, 360, 375, 390, 430, 768, 1024, 1280, and 1440 in both RTL and LTR. Screenshots and JSON results are saved under `docs/reports/artifacts/a2-browser/`. Viewport simulation is not physical-device testing; mobile LCP/INP/CLS budgets are not claimed as measured.

## Deferred integrations and open decisions

- **Pricing/currency display**: ODD-01/04/17/26 remain open. Canonical nullable columns exist, no price UI, no Toman/Rial display.
- **Inventory/stock/availability**: outside A2; publication is not an availability claim.
- **Media/CDN provider**: ODD media/storage decision unresolved; local storage only.
- **Search provider**: PostgreSQL search only; no Elasticsearch/external service.
- **SEO app**: sitemap/redirect automation owned by the future `seo` module.
- **Event consumers**: `seo`, `assistant`, `media`, and reporting consumers are future modules; the catalog-owned receipt handler prevents dead-letter noise without pretending those consumers exist.
- **Species/livestock/breeding/compatibility**: not implemented in catalog; `primary_species_ref` is only a future UUID reference.
- **MFA**: not implemented; production `/admin/` exposure is blocked by middleware and `observability.E003` until an approved MFA implementation exists.
