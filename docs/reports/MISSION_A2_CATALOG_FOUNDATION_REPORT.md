# Mission A2 — Catalog and Product Experience Foundation Report

**Repository:** `D:/GitHub Desktop/aquatic-intelligence-platform`
**Branch / HEAD:** `main` / `9f685435b9915d6788eb852b43fe45023f438ab1`
**Working tree:** uncommitted local changes preserved; no commit, push, deploy, reset, clean, or branch switch.
**Verdict:** Catalog foundation is implemented and locally verified for independent review. Pricing, inventory, checkout, payments, shipping, livestock/species/breeding/compatibility, accounting, SEO automation, and AI are not implemented. MFA is not implemented and production `/admin/` is blocked. This is not a production-ready application.

---

## 1. Implementation scope and exact files

**New/extended application files**

- `apps/l0/core/hooks.py` — shared audit, capability, health, media-access hook interfaces.
- `apps/l0/media/` — `models.py`, `services.py`, `queries.py`, `storage.py`, `validation.py`, `views.py`, `urls.py`, `apps.py`, `admin.py`, `migrations/0001_initial.py`.
- `apps/l2/catalog/` — `models.py`, `services.py`, `queries.py`, `views.py`, `urls.py`, `handlers.py`, `apps.py`, `admin.py`, `migrations/0001_initial.py`.
- `config/urls.py`, `config/shell.py`, `config/settings/base.py` — routes, home SEO context, installed apps, media settings, catalog capabilities, beat schedule.
- `templates/base.html`, `templates/partials/header.html`, `footer.html`, `templates/404.html`, `templates/shell/language_unavailable.html`, `templates/catalog/` (`catalog_list.html`, `category_list.html`, `product_detail.html`, `_breadcrumbs.html`, `_filters.html`, `_listing.html`, `_pagination.html`, `_product_card.html`, `_results.html`), `templates/admin/` custom form templates.
- `static_src/css/input.css` — catalog/mobile component styles; `static/dist/app.css`, `static/dist/app.js` rebuilt.
- `locale/fa/LC_MESSAGES/django.po`/`.mo` — 90 entries including catalog UI; `locale/en/LC_MESSAGES/django.po` (English source strings) compiled.
- Tests: `tests/helpers.py`, `tests/conftest.py`, `tests/test_catalog_domain.py` (5), `tests/test_catalog_db.py` (7), `tests/test_catalog_media.py` (5), `tests/test_catalog_public.py` (8), `tests/test_catalog_admin.py` (3).
- Verification tools: `tools/catalog_browser_check.mjs`, `tools/seed_catalog_e2e.py`, `tools/redis_outage_throttle_check.py`, `tools/browser_check.mjs` (A1 regression).
- Docs: `docs/catalog/CATALOG_FOUNDATION.md`, updates to `README.md`, `docs/development/DEVELOPMENT.md`, `docs/operations/OPERATIONS.md`, A0 historical validators, `.github/workflows/ci.yml`.
- Browser artifacts: `docs/reports/artifacts/a2-browser/` — 36 screenshots (9 viewports × 2 languages × category/product) + `results-catalog.json`; A1 shell artifacts under `docs/reports/artifacts/a1-browser/`.

**Explicitly excluded:** inventory, stock reservation, livestock identity/health, SpeciesProfile domain, breeding, quarantine/shipping readiness, cart, checkout, payments, shipping provider integration, DOA/refunds, accounting/private ledger, AI/RAG, aquarium planner, compatibility engine, generic CMS, full SEO automation.

---

## 2. Architecture traceability

| A2 feature | Approved source | Implementation |
| --- | --- | --- |
| Catalog module in L2 | A0.5 layer/ownership map | `apps/l2/catalog`; import-linter contract allows only core, audit, jobs, media, identity |
| Categories/products/translations | SYSTEM_ARCHITECTURE catalog ownership; ADR-009 | `Category`, `CategoryTranslation`, `Product`, `ProductTranslation`, services/queries |
| Product types + dynamic attributes | ADR-009 dynamic product attributes | `ProductType`, `AttributeDefinition`, `AttributeOption`, `ProductAttributeValue`, `ProductAttributeChoice`; migration SQL composite FKs, triggers, GIN indexes, typed CHECK |
| Provider-neutral media | A0.5 media ownership; media/CDN open decision | `apps/l0/media` storage interface with local filesystem backend; no provider-specific fields in catalog models |
| Staff management | Existing Django Admin + RBAC/capability boundary | `apps/l2/catalog/admin.py`; every mutation via services; capabilities + audit |
| Bilingual experience | SYSTEM_ARCHITECTURE bilingual requirement | fa/en translation rows, `/fa/` + `/en/` routes, RTL/LTR, English disable preserves data |
| Pricing boundary | SYSTEM_ARCHITECTURE 8.1; ODD-01/04/17/26 open | Canonical nullable columns per ADR-009 exist; price fields excluded from admin/storefront; no currency display |
| Outbox contract | A0.5 transactional outbox | publishes `catalog.product.published/unpublished/updated`; temporary catalog consumer validates payload and audits `catalog.event.delivered` |
| Technical SEO fields | Catalog translation ownership | localized title/description, canonical, robots, hreflang/x-default, OG; future `seo` app owns sitemap/redirects |

Import directions remain enforced: `media` imports only core/audit; `catalog` may import core/audit/jobs/media/identity; `observability` imports only core. `lint-imports`: 8 kept, 0 broken.

---

## 3. Data model and ownership

Implemented models: `ProductType`, `Category`, `CategoryTranslation`, `Product`, `ProductTranslation`, `AttributeDefinition`, `AttributeDefinitionTranslation`, `AttributeOption`, `AttributeOptionTranslation`, `ProductAttributeValue`, `ProductAttributeChoice`, `ProductImage`, `RelatedProduct` (catalog); `MediaAsset`, `MediaAssetTranslation`, `MediaVariant`, `MediaUsage` (media L0).

Key design:
- Hierarchical categories with `public_id`, parent, product type, ordering, active flag, actor UUIDs; explicit category-to-attribute binding via `Category.product_type`; child may inherit parent type on create only. No hidden attribute inheritance from parent categories (approved design has none).
- Product lifecycle `draft`/`active`/`archived`; stable UUID public id; unique SKU; version and actor UUIDs; archive semantics retain rows/translations; no physical delete.
- Category/product translation unique per object+language and unique `(language_code, slug)`; localized `seo_title`/`seo_description`.
- Dynamic attributes support text, integer, decimal, boolean, measurement (unit-bearing numeric), choice, multi-choice. Definitions belong to product types; unique key per type; translations localize labels/options.
- `ProductAttributeValue` copies `product_type_id` and `data_type`; values stored in typed columns; `ProductAttributeChoice` stores multi-choice options; no unstructured JSON substitute.
- `ProductImage` links ready media asset UUID with deterministic ordering/one-primary constraint; localized alt/caption live in `MediaAssetTranslation`.
- No inventory quantity, stock, livestock, or species models exist in catalog; `primary_species_ref` is only a nullable future integration UUID.

---

## 4. Database constraints, indexes, triggers (PostgreSQL)

From `catalog/migrations/0001_initial.py` (installed with RunSQL and verified by `tests/test_catalog_db.py` against PostgreSQL 18.7):

- Composite FKs: `catalog_pav_fk_type` `(definition_id, data_type) -> catalog_attributedefinition(id, data_type)`; `catalog_pav_fk_definition_product_type` `(definition_id, product_type_id)`; `catalog_pav_fk_product_product_type` `(product_id, product_type_id) -> catalog_product(id, product_type_id)`; `catalog_pav_fk_option` `(definition_id, option_id) -> catalog_attributeoption(definition_id, id)`; `catalog_pac_fk_value_definition` `(value_id, definition_id) -> catalog_productattributevalue(id, definition_id)`; `catalog_pac_fk_definition_option` `(definition_id, option_id) -> catalog_attributeoption(definition_id, id)`.
- Triggers: `catalog_productattributechoice_multi_choice_guard` (requires parent value data_type `multi_choice`, raises SQLSTATE 23514); `catalog_category_acyclic_guard` (rejects self-parent and cycles using recursive parent walk, SQLSTATE 23514).
- Typed value CHECK `catalog_productattributevalue_typed_value`: exactly one typed column populated matching `text`/`integer`/`decimal`/`boolean`/`measurement`/`choice`/`multi_choice`; scalar/choice/multi option constraints.
- Unique constraints: category `(category, language_code)`, `(language_code, slug)`; product `(product, language_code)`, `(language_code, slug)`; attribute `(product_type, key)`, `(id, data_type)`, `(id, product_type)`; option `(definition, slug)`, `(definition, id)`; value `(product, definition)`, `(id, definition_id)`; image `(product, asset_public_id)`, partial single primary per product; related pair unique and not-self.
- Check constraints: lifecycle statuses, currency `IRR`, non-negative prices, category not-self-parent, attribute bounds `min <= max`, non-empty names/slugs/keys.
- Indexes: slug lookups per language; category parent/order/active; product status/category, status/published_at, type/status; attribute filter index; value definition + typed value indexes (`catalog_pav_def_int_idx`, `_dec_idx`, partial `_text_idx`, partial `_option_idx`, product index, definition/product_type index); choice option/value index; image product/order; GIN full-text indexes `catalog_prodtrans_search_gin` and `catalog_cattrans_search_gin` on `to_tsvector('simple', ...)`.
- Cross-language slug uniqueness is scoped by language (`unique(language_code, slug)`), not global: same slug in fa and en is allowed; duplicate within one language is rejected by DB.
- DB-level tests directly issue ORM/SQL outside forms and assert IntegrityError/DatabaseError, not merely Django validation.

---

## 5. Migration evidence

- `manage.py makemigrations --check --dry-run --settings=config.settings.test` -> `No changes detected`.
- Empty disposable DB `aip_mig_test`: `migrate` applied all migrations including `catalog.0001_initial`, `identity.0002_loginattempt`, `jobs.0002_workerheartbeat`, `media.0001_initial`, `observability.0002_delete_workerheartbeat` -> OK.
- Catalog migration reversed with `migrate catalog zero` (`Unapplying catalog.0001_initial... OK`) and reapplied (`Applying catalog.0001_initial... OK`).
- Heartbeat reverse/forward data preservation verified (see A1.1 report): row preserved in `jobs_worker_heartbeat` after reverse to old table and forward reapply.
- Compose dev DB migrated with `docker compose exec -T web python manage.py migrate --settings=config.settings.development --noinput` (additive; existing A1 data preserved); no destructive command was run against the development database.
- Migrations are reversible; no destructive migration required.

---

## 6. Dynamic attribute validation behavior

- Services validate: text non-empty/length; integer not bool, strict integer parse, bounds; decimal/measurement strict finite decimal, bounds, magnitude guard; boolean accepted values true/false/yes/no/1/0; choice must be active option slug of that definition; multi-choice comma/list unique non-empty active options of that definition.
- Definition must belong to product's type; archived products reject edits; category product type must match product type and child categories; values unique per product+definition; option ownership enforced by service and composite FK.
- Required active attributes are checked at publication using `validate_product_for_publication`; missing required attributes block publication with clear error listing keys; publication uses `select_for_update`, validates translation content, category chain active, product type active, SKU, currency/price rule, ready media assets; status change, audit `catalog.product.published`, and outbox `catalog.product.published` happen in one transaction; injected outbox failure test proves full rollback (draft, no audit, no outbox row).
- API/service creation of new product types and definitions works without code changes (test `test_future_product_type_requires_no_schema_change` creates aquarium type, category, required `volume` measurement attribute in litres and publishes validated product).

---

## 7. Staff permissions and audit behavior

- Django Admin only; custom capability checks with `hooks.has_capability`; server-side deny on model views/change/add and actions.
- Owner/administrator: catalog view/create/edit/publish/archive/attributes.manage/media.manage. Content editor: view/create/edit/media.manage (no publish/archive/attribute-definition management). Inventory manager: view only. Support and other roles: no catalog capabilities. Normal authenticated users receive no staff privileges.
- Admin access matrix tested: owner 200 on product/category/product type/attribute definition/media/attribute value routes; content editor 200 on product/category, 403 on attribute definition add/type add and forged POST; staff without capability 403; customer redirected to admin login; anonymous redirected.
- Publication is not a free status field: product admin marks `sale_status` read-only and only validated actions `publish_selected`, `unpublish_selected`, `archive_selected` call services; actions hidden AND server-side blocked without capability. Forged action test does not change active product.
- Admin workflow browser test and test suite prove: create category/attribute definition/product/translations, failed publish due to missing required attribute, add attribute value, upload image, successful publish, `catalog.product.published` audit, archive action, archive retains row.
- Services emit audit actions: `catalog.category.created/updated`, `catalog.attribute_definition.created/updated`, `catalog.attribute_option.created/updated`, `catalog.product.created/updated`, `catalog.product.published/unpublished/archived`, `catalog.product_image.attached/updated/removed`, `catalog.event.delivered`, media `media.asset.uploaded`, `media.asset.text_updated`.
- Admin UX fix: inline formsets are marked handled after service-based save so Django admin change messages work; translation inline `extra=2` provides fa/en forms; Category `__str__` uses Persian name for usable selects.

---

## 8. Bilingual experience

- Public URLs: `/fa/catalog/`, `/en/catalog/`; `/fa|en/catalog/category/<slug>/`; `/fa|en/catalog/product/<slug>/`.
- Persisted translations for category, product, attribute label, option label, media alt/caption, SEO fields. Translation rows unique per object+language; DB unique `(language, slug)`.
- Missing translation: English product URL returns 404 rather than leaking Persian; language-specific public queries require translation in that language.
- English disabled (`i18n.set_language_enabled` / `toggle_language` command): `/en/catalog/...` returns language-unavailable 404, `ProductTranslation` rows remain in DB, Persian pages omit English hreflang alternates, re-enabling restores routes. Tested in `test_english_disable_preserves_data_and_blocks_en_routes`.
- Persian RTL and English LTR rendered with `html lang/dir`; catalog UI strings translated in `locale/fa/LC_MESSAGES/django.po` (90 compiled entries), English source strings compiled. Product detail purchase note is localized and states online purchase is not available yet.

---

## 9. Product media security

- Real decoding and normalization with pinned Pillow `13.0.0`: complete-container/trailer checks, format allowlist (PNG/JPEG/GIF/WebP), dimension limit 12000/side, pixel limit 12,000,000, animation limits 100 frames / 24,000,000 total pixels, decompression-bomb protection, `verify()` plus full frame decode. Accepted bytes are re-encoded from decoded pixels, removing EXIF/XMP/text chunks and trailing payloads; stored bytes/checksum/size reflect normalized output. Rejects empty, SVG/markup/HTML/XML, executables (MZ), malformed/truncated files, polyglots/trailing payloads, unsupported formats, and oversized dimensions.
- Size limit `AIP_MEDIA_MAX_UPLOAD_BYTES` default 5 MiB configurable; tested with override limit 64 bytes.
- Filenames sanitized to display base name (traversal path reduced to safe name); storage keys generated `catalog/<uuid>.<ext>`; no path traversal.
- Unauthorized upload/update/remove rejected with `PermissionDeniedError`; archived products reject media mutation; customer/staff without capability rejected.
- Public `/media/assets/<uuid>/` returns 404 for draft products, archived products, inactive ancestor categories, unknown UUID, malformed UUID; returns 200 with valid Content-Type, `X-Content-Type-Options: nosniff`, inline Content-Disposition for published visible product media.
- Local storage abstraction is provider-neutral; no CDN/external provider configured (media/CDN decision open).
- Ordering deterministic by `(sort_order, id)`; one primary per product partial unique constraint; removing primary promotes next deterministically; localized alt/caption update preserves other language.
- Tests: `tests/test_catalog_media.py` 7 passed; media decode/truncation/polyglot/decompression-bomb rejection, metadata stripping, media bytes/limit/HTML/SVG/executable uploads rejected; `tests/test_catalog_db.py` image constraints.

---

## 10. Public storefront behavior

- Pages render with Django Templates + HTMX (results fragment for listing filtering/search; `HX-Request: true` returns `_results.html` only) + Alpine CSP build + Tailwind; no SPA or second framework; no inline `<script>`/unsafe CSP (frontend validator passed).
- Catalog index/category: category navigation, active category chips/subcategories, breadcrumbs, filters from active filterable attributes of matching product type translated in active language, search, sort, pagination, empty state, 404 for unknown/inactive/unsupported language.
- Product detail: localized title, localized short/long description, care summary if present, category link/breadcrumb, primary image/gallery with localized alt, structured attribute `<dl>` with localized labels/option labels/units/boolean translations, canonical/SEO/OG, explicit no-purchase note. No add-to-cart button, no price, no currency amount (Toman/Rial), no stock/availability/delivery claims.
- Only `sale_status=active` products in publicly visible active ancestor chain with language translation appear; drafts/archived/unpublished hidden; inactive ancestor hides category, products, media.
- XSS: product/category names, descriptions, SEO fields containing `<script>`/`<img onerror>` are autoescaped in HTML/meta/search input; tests assert no raw script/onerror and escaped output. No `|safe` used in templates.
- Security tests cover unknown/invalid filters, SQL-like filter values, oversized queries (5000 chars capped at 100), sort allowlist (`newest`/`oldest`/`name`, unknown falls back), malformed slugs, unsupported language, CSRF-protected admin actions (Django admin), unauthorized access, draft leakage, media access. CSP not disabled.

---

## 11. Search, filtering, sorting, pagination evidence

- Search: PostgreSQL `SearchVector` over localized product name/short_description/description with `simple` config and `plain` `SearchQuery`; restricted to public active products in active language. Tests prove fa and en searches return matching published products only, hidden/draft products excluded, empty/whitespace query lists all, long query safely truncated, SQL/operator-like inputs treated as plain text.
- Filters: text exact, integer, decimal/measurement, boolean, choice, multi-choice via option choices; only active filterable definitions with translations for category type; unknown/non-filterable/invalid values ignored; combined filters work; pagination query string uses encoded `base_query` preserving filter/sort (asserted in test and template renders `?sort=name&page=2`).
- Sorting: allowlisted `newest`, `oldest`, `name`; name sort orders A before S tested; invalid sort falls back.
- Pagination: 15 products -> page 1 has 12, page 2 has 3, union 15 unique stable sorted; out-of-range/invalid/negative page values return 200 safely; HTMX partial omits full `<html>`.
- Query quality: `CaptureQueriesContext` on 6 published products with 2 images each -> listing 31 SQL queries; detail product with 2 images -> 36; listing with 1 product after unpublishing one -> 31 (delta 0/≤3 asserted). Bulk prefetch/select_related/media display map prevent N+1 growth; absolute bound asserted ≤40. These counts include settings/session/navigation queries in the test client; no claim of minimal possible count, but independence from product count is proven.

---

## 12. SEO behavior

- Catalog translation fields `seo_title`, `seo_description`; fallback to localized name/description. `<title>`, meta description, canonical absolute URL, `robots` (`index, follow` normally; `noindex, follow` when search/filter/sort active), `hreflang` alternates for active languages with public translations, `x-default` to Persian, Open Graph type/title/description/url/image, Twitter card; `html lang/dir`.
- Draft/unpublished/archived objects return 404 and are excluded from alternates; English-disabled routes 404 and are omitted from alternates.
- No fabricated Product JSON-LD price/availability/review markup; sitemap/redirects not implemented (future `seo` module ownership preserved).

---

## 13. Browser end-to-end results and screenshots

Command against isolated `aip_e2e` database + seeded users + local server (8010) using real PostgreSQL/Redis containers and Playwright Edge/Chromium:

```
node tools/catalog_browser_check.mjs --base-url http://127.0.0.1:8010
```

Result: `{"passed": true, "workflowSteps": 13, "viewportCases": 18, "failures": []}`; machine results: `docs/reports/artifacts/a2-browser/results-catalog.json`.

Workflow steps executed through real admin UI and HTTP:
1. Staff login owner; 2. create product type; 3. create category with fa/en translations; 4. create dynamic attribute definition (required + filterable, fa/en labels); 5. attribute definition bound to category product type; 6. create product with fa/en content; 7. publication fails when required attribute missing (draft remains); 8. add required attribute value `Large`; 9. upload and order product image with localized alt text; 10. publication succeeds (active, audit/outbox); 11. content editor without publish/archive/attribute-management permission blocked (403 on attribute definition add and no publish action); 12. non-staff customer cannot enter admin; 13. language switching on product page shows correct English translation without Persian leak.

Visitor checks per viewport/language: category page 200, product card link, search discovers product (`q=مرورگر`/`q=browser`), filter `attr_browser_size=Large` returns product, filter `Small` shows localized empty state, product detail 200 with localized title/attribute label/alt, no overflow, structure/accessibility checks (html lang/dir, one h1, main#main, skip link, unique ids, images all have alt, buttons named, labels bound, controls height ≥32px, canonical present, robots index), forbidden commerce claims absent, no console/page errors, no failed assets, no CSP violations.

Viewport coverage (CSS px): **320, 360, 375, 390, 430, 768, 1024, 1280, 1440** × **fa (RTL), en (LTR)** = 18 viewport cases; 36 screenshots saved (`<lang>-<width>-category.png`, `<lang>-<width>-product.png`). Reduced motion at 390px matched `prefers-reduced-motion: reduce` with transition/animation duration `1e-06s`. A1 shell browser regression (`node tools/browser_check.mjs --base-url http://127.0.0.1:8000`) passed 9 checks.

Physical-device testing was not performed; viewport simulation is not physical mobile-device verification. LCP ≤2.5s, INP ≤200ms, CLS ≤0.1 were **not measured** and are not claimed.

---

## 14. Accessibility findings

- Verified programmatically across all 18 browser cases: correct `lang`/`dir`, single `h1`, skip link to `main#main`, unique IDs, accessible names on buttons, labels bound to controls, image alt text present/localized, focus-visible keyboard skip link behavior (A1 browser check passed), reduced-motion duration collapsed, touch controls height ≥32px check passed, RTL/LTR reading order from `dir`, no horizontal overflow at any viewport.
- Keyboard and screen-reader usability checked structurally; no claim of full WCAG certification from automated checks. Screen-reader manual testing remains recommended.

---

## 15. Test counts and commands

Final combined run: `.venv/Scripts/python.exe -m pytest -ra` -> **117 passed, 0 failed, 0 skipped, 0 errors** (66.02s in hardening final run). Per file: `test_audit.py` 4, `test_catalog_admin.py` 3, `test_catalog_db.py` 7, `test_catalog_domain.py` 5, `test_catalog_media.py` 7, `test_catalog_public.py` 8, `test_concurrency.py` 6, `test_core.py` 7, `test_frontend.py` 10, `test_identity.py` 12, `test_import_rules.py` 2, `test_infra.py` 16, `test_mfa_boundary.py` 3, `test_outbox.py` 15, `test_retention.py` 4, `test_throttle.py` 7, `test_worker_integration.py` 1.

- A2-specific catalog tests: 30 passed (domain 5, DB 7, media 7, public 8, admin 3).
- A1.1-specific tests: 17 passed (throttle 7, concurrency 6, MFA 3, worker integration 1).
- Hardening retention tests: 4 passed (real PostgreSQL login/outbox retention in `tests/test_retention.py`).
- Quality: Ruff `All checks passed!`; MyPy `Success: no issues found in 112 source files`; import-linter `8 kept, 0 broken`; secret scan `217 files checked` pass; pip-audit no known vulnerabilities; npm audit 0 vulnerabilities; `npm run build`/`npm run validate` pass (16 templates); Django check test settings no issues; `makemigrations --check` no changes; docs validators `validate_docs_a02/a04/a05` structural errors 0; CI YAML parsed with `npx yaml` exit 0; `docker compose config --quiet` exit 0.
- Compose: `docker compose up -d --build` exit 0; all services healthy; `/healthz` 200; `/fa/catalog/` 200; `/readyz` all ok; migrations applied including `jobs.0003_outboxarchive`.

**CI status distinction:** GitHub Actions workflow updated with quality job and `catalog-browser` job; YAML syntax validated locally; **remote GitHub Actions was not executed**. Local checks passed locally only.

---

## 16. Known limitations and unresolved decisions

- **MFA (ADR-007):** not implemented. Production `/admin/` is blocked with 403 by middleware and `observability.E003` fails production checks; development remains usable. No false MFA claim.
- **Pricing/currency:** ODD-01/04/17/26 remain open. Nullable canonical `price_amount_rial`/`sale_price_amount_rial`/`currency_code` columns exist per ADR-009, but no price UI, no Toman/Rial display, no purchase action. Pricing/order modules must implement approved policy.
- **Inventory/stock/availability:** out of A2. Publication is not stock. No stock/availability claims rendered.
- **Media/CDN provider:** unresolved; local filesystem storage only; storage interface ready for future provider.
- **Search provider:** PostgreSQL only; no external search.
- **SEO app:** sitemap/redirect automation not implemented; catalog only owns SEO metadata/canonical/robots/alternates/OG. No Product JSON-LD price/availability/reviews.
- **Event consumers:** `seo`, `assistant`, `media`, and reporting consumers are future modules; catalog-owned temporary consumer records `catalog.event.delivered` audit receipts. Real catalog event outbox handler is registered at app ready; production does not register test-only handler.
- **Species/livestock/breeding/compatibility:** excluded; catalog only holds future `primary_species_ref` UUID reference.
- **Mobile performance budgets:** LCP/INP/CLS not measurably verified; physical devices not tested.
- **Images:** JPEG/PNG/GIF/WebP are decoded and re-encoded with pinned Pillow `13.0.0`; metadata and trailing payloads are removed. No image resizing/variant generation (variant model exists, generation deferred). SVG is rejected by design.
- **Query counts:** 31 listing / 36 detail include framework/session/navigation overhead; no claim of optimality, only bounded independence from product count.
- **CI:** remote execution not done; browser job depends on Ubuntu runner having a Chromium/Chrome executable at a candidate path.
- **Outbox archive retention** is implemented (added in the hardening addendum below): processed rows are archived to `jobs_outbox_archive` then removed from the live outbox; dedup markers and dead-letter/pending rows are preserved, and durable archive rows have no automatic deletion policy yet (ODD-29).

---

## 17. Acceptance verdict

The approved A2 catalog foundation is implemented in its approved module, with tested PostgreSQL invariants, validated publication, secure media, staff RBAC/audit, bilingual Persian RTL/English LTR storefront, search/filter/sort/pagination/SEO, responsive browser verification at all required viewports, and no fake inventory/pricing/purchase claims. Combined A1.1+A2 regression passes 117/117 tests with green quality checks after targeted hardening. **Ready for independent architectural and engineering review**; production launch is blocked by missing approved MFA and unresolved business decisions. Mission A3 has not been started.

---

## 18. Hardening addendum (2026-12-17)

Targeted closure only for the review gaps; no architecture or phase scope change and A3 not started.

- **Media pipeline:** `Pillow==13.0.0` pinned in `pyproject.toml`/`uv.lock`. `apps/l0/media/validation.py` performs real decode validation (complete containers, format allowlist, dimensions ≤12000, pixels ≤12,000,000, animation ≤100 frames and ≤24,000,000 total pixels, decompression-bomb rejection), then re-encodes from decoded pixels to strip metadata and trailing payloads. `normalize_image_bytes` is used by `store_upload`, so stored `MediaAsset` checksum/size/width/height describe the normalized output. Negative tests cover truncated, malformed, polyglot, decompression-bomb, and metadata cases.
- **Browser check:** `tools/catalog_browser_check.mjs` now uploads a valid Pillow-generated 64x48 PNG (sha256 `d1c3df61dd2b6f92bcfaebf42da56dec342be658fc47dff2ce5e1eb482c32cf0`), fails if upload does not redirect away from the add page, and verifies the product page contains a `/media/assets/` image that decodes in-browser (`naturalWidth/naturalHeight > 0`). Final Playwright run on disposable `aip_e2e`: `{"passed": true, "workflowSteps": 13, "viewportCases": 18, "failures": []}`; stored record `browser-shrimp.png` `image/png` 64x48, normalized 125 bytes, `ready`. Regenerated results/screenshots are in `docs/reports/artifacts/a2-browser/`.
- **LoginAttempt retention:** bounded cleanup task `identity.tasks.cleanup_login_attempts` scheduled by Beat (`login-attempt-cleanup`, default 3600s); preserves open windows and active lockouts even with old timestamps or short retention; env/compose settings added.
- **Outbox retention:** `OutboxArchive`/`jobs_outbox_archive` (migration `jobs.0003_outboxarchive`, apply/reverse/reapply checked), bounded task `jobs.tasks.archive_outbox` scheduled by Beat (`archive-outbox`, default 86400s), archives processed rows older than 30 days (batch 500 defaults) in-transaction before deleting only the live row. Pending/processing/dead-letter rows, archive rows, and all `ProcessedEvent` dedup markers (including financial/stock) are preserved; duplicate delivery after archive remains idempotent (real PostgreSQL `tests/test_retention.py`, 4 passed).
- **Scheduled proof:** real local Beat + solo worker against disposable `aip_e2e` (2-second intervals, isolated Redis DB 13/14) removed seeded expired `LoginAttempt` id 1, archived old processed event `ec577698-f19d-4da4-9876-03ea741d0ebd` with payload intact, and kept `ProcessedEvent` marker `retention.scheduled.handler` (`LOGIN_EXPIRED_REMAINING 0`, `OUTBOX_LIVE 0`, `OUTBOX_ARCHIVED` row present, `DEDUP_REMAINING 1`); Beat/worker logs confirm both tasks ran. Temporary processes stopped and Beat schedule file removed.
- **Final checks:** `pytest -ra` **117 passed, 0 failed, 0 skipped, 0 errors** (66.02s); Ruff pass; MyPy 112 source files; import-linter 8/8; secret scan 217 files; pip-audit/npm audit clean; frontend build+validate pass; Django check/makemigrations clean; docs validators pass; CI YAML and Compose config parse; Compose rebuilt, all services healthy, `/readyz` all ok, and Compose Beat schedule contains both retention tasks.
- **Remaining limitations:** archive table auto-deletion policy is open (ODD-29); Pillow covers allowed raster formats only; no resizing/variants; SVG rejected; local storage only; remote CI, physical devices, and performance budgets still not verified; MFA/pricing/inventory remain open as listed above.

---

## 19. A3 regression preservation addendum (2026-12-17)

Mission A3 adds the inventory module without regressing the A2 catalog foundation.

- Full suite after A3: `.venv/Scripts/python.exe -m pytest -ra` -> **149 passed, 0 failed, 0 skipped, 0 errors** (100.48s). All A2 catalog tests remain in the passing set: domain 5, DB 7, media 7, public 8, admin 3.
- Catalog ownership boundary preserved: `catalog` never imports `inventory` (import-linter contract `L2 catalog never imports inventory` KEPT; inventory may only use `catalog.queries` for opaque UUID existence/labels). Catalog publication still creates no inventory record and public catalog pages still expose no stock/quantity/availability.
- Dynamic attributes, publication workflow, bilingual catalog, media decode/re-encode security, and query quality tests all passed unchanged.
- Catalog browser workflow re-run on disposable `aip_e2e`: `{"passed": true, "workflowSteps": 13, "viewportCases": 18, "failures": []}` (results/screenshots refreshed in `docs/reports/artifacts/a2-browser/`).
- A3 admin language switching added Django `LocaleMiddleware` so the standard `django_language` cookie works; catalog URL-prefix language override behavior was re-verified by the catalog browser workflow in Persian RTL and English LTR.
- Frontend validation passed for 27 templates including the new inventory admin templates; CSS bundle build unchanged. `static/admin_inventory.css` is admin-only.
- Quality gates: Ruff pass; MyPy 122 source files; import-linter 10 kept / 0 broken; secret scan 249 files; pip-audit and npm audit clean; docs validators pass with 32 open decisions; Compose rebuilt and healthy; production MFA blocker `observability.E003` unchanged.
- CI workflow now also runs inventory migration reverse/reapply, inventory browser workflow, and supports 32 open decisions. Remote GitHub Actions was still not executed.
- See `docs/reports/MISSION_A3_INVENTORY_FOUNDATION_REPORT.md` for full A3 evidence and unresolved decisions (ODD-29..32).

---

## 20. A4 regression preservation addendum (2026-12-18)

Mission A4 did not regress the A2 catalog foundation. Verified after the final source change:

- Full suite passed with zero failures/skips/errors; all A2 catalog tests (domain, DB, media, public, admin) and prior A2 browser workflow remain green.
- Catalog browser workflow re-run on disposable `aip_a1a3_e2e`: `{"passed": true, "workflowSteps": 13, "viewportCases": 18, "failures": []}` (fresh screenshots/results in `docs/reports/artifacts/a2-browser/`).
- Catalog ownership preserved: product detail templates now show an authenticated add-to-cart form and an anonymous sign-in note (no stock promise, no price change); public catalog pages still expose no inventory/stock data; catalog never imports cart/orders/payments/inventory.
- Persian translations were extended and recompiled; catalog public tests were updated only for the truthful A4 sign-in message on the anonymous product page.
- Shared shell fix restored `lang`, `dir`, theme attributes, SEO guards, skip link, and CSP-safe navigation; A1/A2/A3/A4 browser checks all pass.
- Media decode/re-encode, publication workflow, dynamic attributes, query limits, and 40-template frontend validation all remain green.
- A4 adds `LanguageCookieMiddleware` (`django_language` cookie on language-prefixed routes), compiler `tools/compile_messages.py` unchanged; browser workflow verified Persian RTL and English LTR after payment redirects too.

## Independent Audit Addendum (2026-12-18)

See `docs/reports/MASTER_A1_A4_INDEPENDENT_AUDIT_REPORT.md`. Catalog audit found AUD-03 (fractional price inputs silently truncated) and corrected it with strict integer parsing (`AUD-03`, regression test in `tests/test_commerce_domain.py`); publication validation now also rejects non-multiple-of-10 sale prices as defense in depth. Catalog browser regression rerun on fresh disposable PostgreSQL database via `tools/catalog_browser_check.mjs`: passed, 13 workflow steps, 18 viewport cases, zero failures. Full pytest 182 passed; import-linter 17 contracts kept.
