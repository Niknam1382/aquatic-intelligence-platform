# ADR-009 — Dynamic product attributes

- **Status:** Proposed (revised in Mission A0.2: valid composite foreign keys, product-type applicability, single authoritative multi-choice mechanism)
- **Date:** 2026-12-15
- **Verified on:** 2026-12-15 (PostgreSQL constraint behavior is documented behavior; no database was run in this mission)

## Context

Products have type-specific structured attributes (shrimp grade, color, size; betta tail type; aquarium volume, dimensions, glass thickness; equipment wattage, flow rate). Commercial fields (price, SKU, status, stock) must stay first-class.

The Mission A0 draft used a `CHECK` constraint that read the attribute data type from the `AttributeDefinition` row. A normal PostgreSQL `CHECK` constraint cannot read rows in another table. That design was not implementable and was replaced in Mission A0.1.

The Mission A0.1 text left three gaps that Mission A0.2 closes:

1. The composite foreign key `(value_id, definition_id) REFERENCES ProductAttributeValue (id, definition_id)` had no matching `UNIQUE` or primary key on `ProductAttributeValue (id, definition_id)`. A primary key on `id` alone is not a valid target for that composite foreign key.
2. Multi-choice integrity was ambiguous between "service rule" and "small trigger"; one authoritative mechanism is required.
3. Product-type applicability (a value must belong to a definition of the product's type) was not enforced, and the integrity model was not stated rule by rule with exact mechanisms.

## Decision

Use **one `ProductAttributeValue` table with copied discriminators, typed columns, declarative constraints that only read columns in the same row, and composite foreign keys whose target columns carry matching unique constraints**, plus **one trigger for the multi-choice parent rule**. All tables are owned by `catalog`.

### Identifier type

`Product.id`, `AttributeDefinition.id`, `AttributeOption.id`, and `ProductAttributeValue.id` are internal big integers (Django `BigAutoField`). No cross-module reference is stored in these tables except `Product.primary_species_ref`, which is a UUID (section "Product fields outside attributes").

### Tables, columns, and constraints

- **`AttributeDefinition`**: `id`, `product_type_id` (FK `ProductType`), `key` (validated identifier), `data_type` in `{text, integer, decimal, boolean, measurement, choice, multi_choice}`, `unit` (for measurement, for example cm, L, W, ppm), `min_value`, `max_value` (nullable validation bounds), `is_filterable`, `is_required`, `sort_order`, `is_active`.
  - `UNIQUE (product_type_id, key)`.
  - `UNIQUE (id, data_type)` — target of the value discriminator composite FK.
  - `UNIQUE (id, product_type_id)` — target of the value product-type composite FK.
  - `data_type` is immutable while any value row references the definition (enforced by the composite FK `ON UPDATE RESTRICT`).
  - `product_type_id` is immutable while any value row references the definition (same composite FK `ON UPDATE RESTRICT`).

- **`AttributeOption`**: `id`, `definition_id` (FK `AttributeDefinition`), `slug`, `sort_order`, `is_active`.
  - `UNIQUE (definition_id, slug)`.
  - `UNIQUE (definition_id, id)` — target of the value and multi-choice option composite FKs.
  - Translations live in `AttributeOptionTranslation` (`option_id`, `language_code`, `label`), unique `(option_id, language_code)`.

- **`Product`** (existing catalog table): `id`, `product_type_id` (FK `ProductType`), and the commercial fields listed below.
  - `UNIQUE (id, product_type_id)` — target of the value product-type composite FK.
  - The product's `product_type_id` is immutable while it has attribute value rows (enforced by the value composite FK `ON UPDATE RESTRICT`). Changing a product's type requires removing or migrating values first through the catalog service.

- **`ProductAttributeValue`**: `id`, `product_id` (FK `Product`), `definition_id` (FK `AttributeDefinition`), `product_type_id` (copied discriminator from the product), `data_type` (copied discriminator from the definition), `value_text`, `value_int`, `value_decimal`, `value_bool`, `option_id` (nullable), `created_at`, `updated_at`.
  - **`UNIQUE (id, definition_id)`** — required target for the `ProductAttributeChoice -> ProductAttributeValue` composite foreign key. (This is the rule that was missing in Mission A0.1.)
  - `UNIQUE (product_id, definition_id)` — one value row per product and definition.
  - **Composite FK 1 (type):** `(definition_id, data_type) REFERENCES AttributeDefinition (id, data_type) ON UPDATE RESTRICT ON DELETE RESTRICT`. Guarantees the copied `data_type` equals the definition's type; a value cannot contradict its definition's type. Also blocks changing a definition's `data_type` while values exist.
  - **Composite FK 2 (product-type applicability):** `(definition_id, product_type_id) REFERENCES AttributeDefinition (id, product_type_id) ON UPDATE RESTRICT ON DELETE RESTRICT`. Guarantees the value's copied `product_type_id` equals the definition's product type.
  - **Composite FK 3 (product owns that type):** `(product_id, product_type_id) REFERENCES Product (id, product_type_id) ON UPDATE RESTRICT ON DELETE RESTRICT`. Guarantees the product has the same product type as the definition. Together, FK 2 and FK 3 guarantee that a value can only reference a definition that applies to the product's type.
  - **Composite FK 4 (option ownership):** `(definition_id, option_id) REFERENCES AttributeOption (definition_id, id) ON UPDATE RESTRICT ON DELETE RESTRICT` with standard `MATCH SIMPLE` (enforced only when `option_id` is not null). Guarantees a selected option belongs to the same attribute definition.
  - **Row-local CHECK 1 (typed value):** one `CHECK` constraint that inspects only columns of this row (block below).
  - `product_type_id` and `data_type` copied columns are written by the catalog service from the product row and the definition row inside the same transaction; they are not client inputs. A direct write with a wrong copy fails FK 1, 2, or 3.

- **`ProductAttributeChoice`**: `id`, `value_id`, `definition_id` (copied discriminator), `option_id`.
  - **Composite FK A:** `(value_id, definition_id) REFERENCES ProductAttributeValue (id, definition_id) ON UPDATE RESTRICT ON DELETE CASCADE`. This FK is valid because `ProductAttributeValue` declares `UNIQUE (id, definition_id)`. `ON UPDATE RESTRICT` protects the discriminator; `ON DELETE CASCADE` removes choices when the parent value is deleted through the catalog service.
  - **Composite FK B:** `(definition_id, option_id) REFERENCES AttributeOption (definition_id, id) ON UPDATE RESTRICT ON DELETE RESTRICT`. Guarantees the option belongs to the same definition as the value row.
  - `UNIQUE (value_id, option_id)` — no duplicate option on the same value row.
  - **Trigger `catalog_assert_multi_choice_parent`** (authoritative mechanism for the parent-type rule; see below) rejects a choice row unless its parent value row has `data_type = 'multi_choice'`.

### Type validation (row-local CHECK constraints)

`ProductAttributeValue` has one `CHECK` constraint (`catalog_productattributevalue_typed_value`) that inspects only its own columns:

| `data_type` | Required value column | Other value columns | `option_id` |
| --- | --- | --- | --- |
| `text` | `value_text IS NOT NULL` | `value_int`, `value_decimal`, `value_bool` null | null |
| `integer` | `value_int IS NOT NULL` | `value_text`, `value_decimal`, `value_bool` null | null |
| `decimal` | `value_decimal IS NOT NULL` | `value_text`, `value_int`, `value_bool` null | null |
| `boolean` | `value_bool IS NOT NULL` | `value_text`, `value_int`, `value_decimal` null | null |
| `measurement` | `value_decimal IS NOT NULL` | `value_text`, `value_int`, `value_bool` null | null |
| `choice` | `option_id IS NOT NULL` | all scalar value columns null | not null |
| `multi_choice` | all scalar value columns and `option_id` null | choices live in `ProductAttributeChoice` | null |

The constraint is written as an OR of one branch per allowed `data_type`. Because the copied `data_type` is tied to the definition by Composite FK 1, a value cannot contradict its declared type. An ordinary `CHECK` constraint is never used to read `AttributeDefinition`.

`min_value` and `max_value` bounds stay on `AttributeDefinition` and are validated by the catalog service on write, because a row-local `CHECK` cannot read them (see the integrity model table). The service errors are surfaced in admin forms.

### Authoritative multi-choice enforcement (one mechanism)

The rule "`ProductAttributeChoice` may reference only a parent `ProductAttributeValue` whose `data_type = 'multi_choice'`" is enforced by **one database trigger**. The catalog service also checks it and returns a friendly form error, but the trigger is the authoritative guard and the only mechanism relied on for integrity. The composite FKs cover definition and option ownership and are not replaced by the trigger.

- **Trigger name:** `catalog_productattributechoice_multi_choice_guard`.
- **Table:** `catalog_productattributechoice`.
- **Timing and event:** `BEFORE INSERT OR UPDATE OF value_id, definition_id ON catalog_productattributechoice FOR EACH ROW EXECUTE FUNCTION catalog_assert_multi_choice_parent()`.
- **Required parent lookup:** `SELECT v.data_type INTO v_type FROM catalog_productattributevalue v WHERE v.id = NEW.value_id AND v.definition_id = NEW.definition_id`. If no row is found, raise `check_violation` (SQLSTATE `23514`). Composite FK A also rejects that case; the trigger fails first with a clear message.
- **Behavior on insert:** if no parent row or `v_type <> 'multi_choice'`, raise `check_violation` with message `attribute choice requires a multi_choice parent value`. The insert fails and the transaction rolls back.
- **Behavior on update:** if `value_id` or `definition_id` changes, the same lookup runs against the new parent and rejects a non-multi-choice parent. Updates to `option_id` alone still pass through Composite FK B and `UNIQUE (value_id, option_id)`.
- **Parent type change:** the parent's `data_type` cannot change while it has value rows (Composite FK 1 `ON UPDATE RESTRICT`). A change to `ProductAttributeValue.data_type` alone fails Composite FK 1 because the referenced definition's type is unchanged. Therefore a value row that currently has choices cannot become a scalar row without deleting its choices first, which the catalog service does explicitly.
- **Concurrency:** the trigger runs in the inserting or updating transaction under PostgreSQL MVCC and reads the parent row as of that transaction. The parent row's type is protected by Composite FK 1 from concurrent change. Two concurrent inserts of choices against the same parent are serialized by the unique constraint `(value_id, option_id)` where applicable; different options may insert concurrently and both see the same immutable parent type.
- **Migration implementation:** the function and trigger are created in the first `catalog` migration with `migrations.RunSQL` inside `SeparateDatabaseAndState`, in the same migration that creates the tables and composite FKs. The reverse SQL drops the trigger and function. A migration comment states that Django does not model the trigger in `Meta`, so schema introspection includes it and restore/load tooling must not drop it.
- **Failure behavior:** PostgreSQL raises SQLSTATE `23514`. Django wraps it in `IntegrityError`. The admin form catches it and shows a field error; API/service callers receive a domain validation error. The transaction rolls back; no partial choice set is stored.

### Complete integrity model (rule → exact enforcement mechanism)

| # | Rule | Enforcement mechanism | Class |
| --- | --- | --- | --- |
| 1 | A value row's copied type equals its definition's type; a value cannot contradict the definition | Composite FK 1 `(definition_id, data_type) -> AttributeDefinition(id, data_type)` | Database constraint (FK) |
| 2 | A definition's `data_type` is immutable while values exist | Same Composite FK 1 with `ON UPDATE RESTRICT` (target `AttributeDefinition(id, data_type)` cannot change) | Database constraint (FK) |
| 3 | A definition's `product_type_id` is immutable while values exist | Composite FK 2 with `ON UPDATE RESTRICT` | Database constraint (FK) |
| 4 | A value's definition applies to the product's product type | Copied `product_type_id` + Composite FK 2 `(definition_id, product_type_id) -> AttributeDefinition(id, product_type_id)` + Composite FK 3 `(product_id, product_type_id) -> Product(id, product_type_id)` | Database constraint (FKs) |
| 5 | A product's product type cannot change while it has attribute values | Composite FK 3 with `ON UPDATE RESTRICT` | Database constraint (FK) |
| 6 | Exactly one scalar column, or `option_id`, is populated according to `data_type`; multi-choice rows contain no scalar value and no `option_id`; single-choice requires `option_id` | Row-local `CHECK` `catalog_productattributevalue_typed_value` on columns of the same row | Database constraint (CHECK) |
| 7 | Single-choice option belongs to the same definition | Composite FK 4 `(definition_id, option_id) -> AttributeOption(definition_id, id)` | Database constraint (FK) |
| 8 | Multi-choice parent row exists and has `data_type = 'multi_choice'` | Trigger `catalog_assert_multi_choice_parent` (authoritative) | Database trigger |
| 9 | Multi-choice link definition matches the parent value row's definition | Composite FK A `(value_id, definition_id) -> ProductAttributeValue(id, definition_id)` (target declared `UNIQUE (id, definition_id)`) | Database constraint (FK) |
| 10 | Multi-choice option belongs to the same definition | Composite FK B `(definition_id, option_id) -> AttributeOption(definition_id, id)` | Database constraint (FK) |
| 11 | No duplicate option on one multi-choice value | `UNIQUE (value_id, option_id)` | Database constraint (UNIQUE) |
| 12 | One value row per product and definition | `UNIQUE (product_id, definition_id)` | Database constraint (UNIQUE) |
| 13 | Referenced definition cannot be deleted; referenced option cannot be deleted; referenced option's definition cannot change | `ON DELETE RESTRICT` / `ON UPDATE RESTRICT` on FKs 1, 2, 4, A, B | Database constraint (FK actions) |
| 14 | Option deactivation does not destroy historical meaning | `AttributeOption.is_active = false`; rows and translations are kept; FK rows remain valid; queries hide inactive options from new selections | Service rule + data retention (no delete path in service) |
| 15 | A product cannot publish without its required attributes | `catalog.services.publish` checks that every active `AttributeDefinition` with `is_required = true` for the product's type has a value row; fails with a list of missing keys | Service validation (not a DB constraint) |
| 16 | Value is within `min_value`/`max_value` and uses the definition's unit | `catalog.services.set_attribute_value` compares the typed value with the definition bounds read in the same transaction; unit is copied from the definition at display time and is never a client field | Service validation (a row-local CHECK cannot read bounds from another table) |
| 17 | `key` is a valid identifier; labels are safe text | Form/model validator for `key`; translations rendered with Django autoescaping | Service/application validation |
| 18 | Attribute key unique per product type | `UNIQUE (product_type_id, key)` | Database constraint (UNIQUE) |

Notes:

- Service validation is never described as a database constraint. Rules 1–13 are enforced by PostgreSQL for every writer, including bulk tools that bypass the ORM. Rules 14–17 are service or application validation; a direct SQL insert that violates rule 16 can write an out-of-range value, so bulk imports and data migrations must call the service or run the validation report.
- Required-attribute validation happens at publish time, not at row insert time, because a draft product may be incomplete. The database guarantees the stored values are structurally valid; the service guarantees a published product is complete.

### Django implementation

- Models declare the columns, simple foreign keys, and the `CHECK` and `UNIQUE` constraints with normal Django `Meta.constraints`.
- Django's model layer does not model composite foreign keys or triggers directly. The composite foreign keys and the multi-choice trigger function/trigger are added in the same initial `catalog` migration with `RunSQL` inside `SeparateDatabaseAndState`, and their state is documented in the migration. The required `UNIQUE (id, definition_id)` on `ProductAttributeValue` is declared in `Meta.constraints` so Django state and the database agree.
- Normal ORM writes go through the catalog service, which sets `data_type` and `product_type_id` from the definition and product and fills the correct value column.
- The admin form is generated per product type from the definitions. Saving a value re-reads the definition and product type inside the transaction and refuses a mismatch.
- A schema test during implementation asserts that `UNIQUE (id, definition_id)` exists and that the composite FKs and trigger exist (`INV-22`).

### Query and index implications

- Indexes: `(definition_id, value_int)`, `(definition_id, value_decimal)`, `(definition_id, value_text) WHERE value_text IS NOT NULL`, `(definition_id, option_id) WHERE option_id IS NOT NULL`, `(product_id)`, `(definition_id, product_type_id)`, and `ProductAttributeChoice (option_id, value_id)`.
- Filtering by a definition key joins `AttributeDefinition` on `(product_type_id, key)` and the value table on `(definition_id, value_*)`. `is_filterable` keeps filter indexes selective.
- Facet counts per category and language are computed from the same indexed columns and cached; cache invalidation follows product publish and attribute change events.
- Filtering never needs a cast of text to number, because typed columns are separate.

### Update behavior when a definition changes

- Changing `data_type` while values exist is rejected by Composite FK 1 (`ON UPDATE RESTRICT`). A type change is a new definition plus a data migration; the old definition is archived.
- Changing `min_value`/`max_value` or `unit` does not rewrite existing values. The service runs a validation report over existing values and flags out-of-range values for review; the admin shows the count before saving.
- Adding a definition is data, not a migration. Removing a definition with values is rejected (`ON DELETE RESTRICT`); it is archived with `is_active = false`.
- Deleting an option that is referenced is rejected; it is deactivated. Deactivated options stay valid for historical values and are hidden from new selections.

### Data migration implications

- Definitions and options are seeded by a management command, not by hardcoded migration constants.
- A type change or option merge is a management-command-style data migration: create the replacement definition, backfill `ProductAttributeValue` rows in batches, verify counts, then archive the old definition. Existing wrong-type values are not silently dropped; they go to a review list.

### Concurrency implications

- Foreign keys, `CHECK` constraints, and the trigger are evaluated by PostgreSQL on every insert/update, so concurrent writes cannot bypass them.
- Only one value row per `(product_id, definition_id)` exists (unique constraint); concurrent admin saves on the same product and definition serialize on the unique index and one gets a clear conflict error.
- A definition type change is restricted while value rows exist; there is no window where a value row and its definition disagree.

### Product fields outside attributes

- Products keep first-class columns: `sku` (unique), `price_amount_rial` + `currency_code` (canonical money, SYSTEM_ARCHITECTURE section 8.1), `sale_price_amount_rial`, `sale_status` (draft, active, archived), `product_type_id`, `category_id`.
- **Shipping classification is owned by `shipping`.** `catalog` stores no `shipping_class` field and does not import `shipping`. `shipping` owns `ProductShippingClass` and `ProductShippingAssignment (product_id UUID, shipping_class_id)` keyed by the catalog product's UUID public identifier. `shipping.queries.classification(product_ids)` returns the class; checkout and order creation copy the classification code into the order-line snapshot as an opaque value. See the cross-module reference rules in SYSTEM_ARCHITECTURE section 5.3.
- **Species reference is an opaque external reference.** `catalog` stores `primary_species_ref` (a UUID value, no foreign key, no import of `species`) on `Product`. The product page is composed by the presentation layer (storefront views, L5), which calls `catalog.queries` and `species.queries` and passes the profile to the template. `catalog` never copies biological ranges.
- Display title, body, short description, care summary text, and localized slug live in `ProductTranslation` (owned by `catalog`).
- SEO metadata (meta title, meta description, canonical, robots) is owned by `seo` as `SeoMetadata` keyed by object type, object UUID, and language; `catalog` does not store SEO fields directly.
- No commercial field is stored in JSON. JSON is allowed only for raw imported provider data or non-commercial metadata.

## Alternatives considered

1. **Typed discriminator copied into the value row with constraints (selected).** The discriminator is tied to the definition by a composite FK; a row-local `CHECK` validates the typed columns; option ownership uses a composite FK; product-type applicability uses copied `product_type_id` with two composite FKs. Implementable in PostgreSQL, queryable with simple indexes, and compatible with Django (composite FKs added by migration SQL).
2. **Separate typed value tables** (`ProductAttributeText`, `ProductAttributeInt`, `ProductAttributeDecimal`, `ProductAttributeBool`, `ProductAttributeChoice`, ...). Rejected as the primary design: seven tables plus search/filter queries that union them; the rule "one value per product and definition across all types" needs cross-table enforcement or a uniqueness guard row; admin and reporting code gets larger. It would be a valid choice if the attribute count grew very large.
3. **Trigger-only validation with a copied discriminator.** Rejected as the sole mechanism: constraints are hidden from Django migrations and schema introspection, easier to forget when a table is restored or loaded by bulk tools, and harder to test. A trigger is kept only for the one rule that needs a parent lookup (rule 8).
4. **Child references only the primary key of `ProductAttributeValue` with a separate service check for definition ownership.** Rejected: a composite foreign key with `UNIQUE (id, definition_id)` gives declarative database integrity at no extra table and removes a class of bugs. The unique constraint on `(id, definition_id)` is cheap because `id` is already unique.

## Advantages

- Admin can add attributes without schema migrations.
- Database-level typing, product-type applicability, and option ownership; no value can contradict its type or use another type's definition or option.
- One authoritative, documented mechanism for multi-choice parent integrity.
- Fast indexed filtering for catalog facets.
- No `CHECK` constraint reads another table.

## Disadvantages

- Composite foreign keys and the multi-choice trigger are added by migration SQL because Django does not model them directly.
- More complex admin forms; needs per-type form generation.
- Range bounds, required-at-publish, and immutability of key/unit changes remain service-validated, not database-enforced.

## Consequences

- `catalog` owns `ProductType`, `Category`, `Product`, `AttributeDefinition`, `AttributeOption`, `ProductAttributeValue`, `ProductAttributeChoice`, `ProductImage`, `RelatedProduct`.
- `species` biology data does not live in attributes; livestock attributes refer to `species.SpeciesProfile` by opaque UUID for biological facts (ADR-019).
- `shipping` owns product shipping classification; `catalog` has no dependency on `shipping`.

## Security implications

- Admin attribute editing requires catalog permission. Attribute keys are validated identifiers; labels are auto-escaped text and cannot inject templates.
- Composite FKs, CHECK constraints, and the multi-choice trigger are database controls; the admin service is not the only guard.

## Performance implications

- Indexes on filterable definitions. Facet counts cached per category and language.
- No JSON extraction or text-to-number casts on hot filter queries.
- The trigger performs one indexed primary-key lookup per `ProductAttributeChoice` write; writes are low-volume admin operations.

## Operational implications

- Deleting a definition with existing values is restricted (archive instead of delete).
- Type changes are planned data migrations with verification counts.
- Bulk restore/load tools must preserve the migration-created trigger; a schema test asserts it exists.

## Migration implications

- Attribute definitions are data, seeded by a management command per product type at setup, not hardcoded in migrations.
- The composite FKs, `UNIQUE (id, definition_id)`, and the trigger are created together with the tables in the first catalog migration.

## Conditions that justify revisiting

- A product type grows a large set of type-only fields and a concrete table is simpler.
- A database-level range check becomes mandatory; that needs a trigger or a per-type table, not a cross-table `CHECK`.
- External PIM integration is required.
