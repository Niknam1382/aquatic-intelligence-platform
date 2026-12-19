"""Public catalog read queries: listings, search, filters, detail pages."""

from __future__ import annotations

import uuid
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urlencode

from django.contrib.postgres.search import SearchQuery, SearchRank, SearchVector
from django.core.paginator import Paginator
from django.db import connection
from django.db.models import F, Prefetch
from django.utils.translation import gettext

from apps.l0.core.search import build_and_prefix_query, build_or_prefix_query, normalize_text
from apps.l0.media import queries as media_queries
from apps.l2.catalog.models import (
    AttributeDefinition,
    AttributeDefinitionTranslation,
    AttributeOption,
    AttributeOptionTranslation,
    Category,
    CategoryTranslation,
    Product,
    ProductAttributeChoice,
    ProductAttributeValue,
    ProductImage,
    ProductTranslation,
)

PAGE_SIZE = 12
ALLOWED_SORTS = {"newest", "oldest", "name"}
DEFAULT_SORT = "newest"
MAX_QUERY_LENGTH = 100
MAX_FILTER_VALUE_LENGTH = 100


def _home_url(language: str) -> str:
    return f"/{language}/"


def _catalog_url(language: str) -> str:
    return f"/{language}/catalog/"


def _category_url(language: str, slug: str) -> str:
    from django.urls import reverse

    return reverse("catalog:category", kwargs={"language": language, "slug": slug})


def _product_url(language: str, slug: str) -> str:
    from django.urls import reverse

    return reverse("catalog:product", kwargs={"language": language, "slug": slug})


def active_category_ids() -> set[int]:
    """Return category ids where the category and every ancestor are active."""
    with connection.cursor() as cursor:
        cursor.execute(
            """
            WITH RECURSIVE cat AS (
                SELECT c.id, c.is_active AS chain_ok
                FROM catalog_category c
                WHERE c.parent_id IS NULL
                UNION ALL
                SELECT c.id, cat.chain_ok AND c.is_active
                FROM catalog_category c
                JOIN cat ON c.parent_id = cat.id
            )
            SELECT id FROM cat WHERE chain_ok
            """
        )
        return {row[0] for row in cursor.fetchall()}


def public_category_ids(language: str | None) -> set[int]:
    """Public categories for a language: active chain and every name translated."""
    with connection.cursor() as cursor:
        if language is None:
            cursor.execute(
                """
                WITH RECURSIVE cat AS (
                    SELECT c.id, c.is_active AS public_ok
                    FROM catalog_category c
                    WHERE c.parent_id IS NULL
                    UNION ALL
                    SELECT c.id, cat.public_ok AND c.is_active
                    FROM catalog_category c
                    JOIN cat ON c.parent_id = cat.id
                )
                SELECT id FROM cat WHERE public_ok
                """
            )
        else:
            cursor.execute(
                """
                WITH RECURSIVE cat AS (
                    SELECT
                        c.id,
                        c.is_active AND EXISTS (
                            SELECT 1 FROM catalog_categorytranslation t
                            WHERE t.category_id = c.id AND t.language_code = %s
                        ) AS public_ok
                    FROM catalog_category c
                    WHERE c.parent_id IS NULL
                    UNION ALL
                    SELECT
                        c.id,
                        cat.public_ok AND c.is_active AND EXISTS (
                            SELECT 1 FROM catalog_categorytranslation t
                            WHERE t.category_id = c.id AND t.language_code = %s
                        )
                    FROM catalog_category c
                    JOIN cat ON c.parent_id = cat.id
                )
                SELECT id FROM cat WHERE public_ok
                """,
                [language, language],
            )
        return {row[0] for row in cursor.fetchall()}


def category_descendant_ids(category_id: int) -> set[int]:
    rows = list(Category.objects.values_list("id", "parent_id"))
    children: dict[int, list[int]] = {}
    for child_id, parent_id in rows:
        if parent_id is not None:
            children.setdefault(parent_id, []).append(child_id)
    result: set[int] = set()
    frontier = [category_id]
    while frontier:
        current = frontier.pop()
        if current in result:
            continue
        result.add(current)
        frontier.extend(children.get(current, []))
    return result


def _category_translation_map(category_ids: list[int], language: str) -> dict[int, CategoryTranslation]:
    return {
        item.category_id: item
        for item in CategoryTranslation.objects.filter(
            category_id__in=category_ids, language_code=language
        )
    }


def _category_chain(category: Category) -> list[Category]:
    chain: list[Category] = []
    seen: set[int] = set()
    current: Category | None = category
    while current is not None and current.pk not in seen:
        seen.add(current.pk)
        chain.append(current)
        if current.parent_id is None:
            break
        current = Category.objects.filter(pk=current.parent_id).first()
    chain.reverse()
    return chain


def _category_breadcrumbs(
    category: Category, language: str, *, include_current: bool = True
) -> list[dict[str, str]]:
    chain = _category_chain(category)
    translations = _category_translation_map([item.pk for item in chain], language)
    breadcrumbs: list[dict[str, str]] = [
        {"label": gettext("Home"), "url": _home_url(language)},
        {"label": gettext("Catalog"), "url": _catalog_url(language)},
    ]
    for index, item in enumerate(chain):
        item_translation = translations.get(item.pk)
        if item_translation is None:
            continue
        is_current = index == len(chain) - 1
        if is_current and not include_current:
            continue
        breadcrumbs.append(
            {
                "label": item_translation.name,
                "url": _category_url(language, item_translation.slug),
                "current": "true" if is_current else "false",
            }
        )
    return breadcrumbs


def get_catalog_navigation(language: str) -> list[dict[str, Any]]:
    public_ids = public_category_ids(language)
    if not public_ids:
        return []
    categories = list(
        Category.objects.filter(pk__in=public_ids, parent__isnull=True).order_by("sort_order", "id")
    )
    translations = _category_translation_map([item.pk for item in categories], language)
    result = []
    for item in categories:
        item_translation = translations.get(item.pk)
        if item_translation is None:
            continue
        result.append(
            {
                "id": item.pk,
                "name": item_translation.name,
                "url": _category_url(language, item_translation.slug),
            }
        )
    return result


def _filterable_definitions(language: str, category: Category | None) -> list[AttributeDefinition]:
    qs = AttributeDefinition.objects.filter(is_active=True, is_filterable=True)
    if category is not None and category.product_type_id:
        qs = qs.filter(product_type_id=category.product_type_id)
    qs = qs.filter(
        product_type__is_active=True,
        translations__language_code=language,
    ).order_by("sort_order", "id")
    return list(
        qs.distinct().prefetch_related(
            Prefetch(
                "translations",
                queryset=AttributeDefinitionTranslation.objects.filter(language_code=language),
                to_attr="localized_translations",
            ),
            Prefetch(
                "options",
                queryset=AttributeOption.objects.filter(is_active=True).prefetch_related(
                    Prefetch(
                        "translations",
                        queryset=AttributeOptionTranslation.objects.filter(
                            language_code=language
                        ),
                        to_attr="localized_translations",
                    )
                ),
                to_attr="active_options",
            ),
        )
    )


def _parse_filter_value(
    definition: AttributeDefinition, raw: str
) -> tuple[dict[str, Any] | None, Any]:
    value = raw.strip()
    if not value or len(value) > MAX_FILTER_VALUE_LENGTH:
        return None, None
    data_type = definition.data_type
    base = "attribute_values__definition_id"
    if data_type == AttributeDefinition.DATA_TEXT:
        return {base: definition.id, "attribute_values__value_text": value}, value
    if data_type == AttributeDefinition.DATA_INTEGER:
        try:
            number = int(value)
        except ValueError:
            return None, None
        return {base: definition.id, "attribute_values__value_int": number}, value
    if data_type in {AttributeDefinition.DATA_DECIMAL, AttributeDefinition.DATA_MEASUREMENT}:
        try:
            number_dec = Decimal(value)
        except (InvalidOperation, ValueError):
            return None, None
        if not number_dec.is_finite():
            return None, None
        return {base: definition.id, "attribute_values__value_decimal": number_dec}, value
    if data_type == AttributeDefinition.DATA_BOOLEAN:
        lowered = value.lower()
        if lowered in {"true", "1", "yes"}:
            return {base: definition.id, "attribute_values__value_bool": True}, "true"
        if lowered in {"false", "0", "no"}:
            return {base: definition.id, "attribute_values__value_bool": False}, "false"
        return None, None
    if data_type in {AttributeDefinition.DATA_CHOICE, AttributeDefinition.DATA_MULTI_CHOICE}:
        option = AttributeOption.objects.filter(
            definition=definition, slug=value.lower(), is_active=True
        ).first()
        if option is None:
            return None, None
        if data_type == AttributeDefinition.DATA_CHOICE:
            condition = {
                "attribute_values__definition_id": definition.id,
                "attribute_values__option_id": option.id,
            }
        else:
            condition = {
                "attribute_values__definition_id": definition.id,
                "attribute_values__choices__option_id": option.id,
            }
        return condition, option.slug
    return None, None


def _filter_groups(
    definitions: list[AttributeDefinition],
    selected: dict[str, list[str]],
) -> list[dict[str, Any]]:
    groups: list[dict[str, Any]] = []
    for definition in definitions:
        translations = getattr(definition, "localized_translations", [])
        label = translations[0].label if translations else definition.key
        options = []
        for option in getattr(definition, "active_options", []):
            option_translations = getattr(option, "localized_translations", [])
            option_label = option_translations[0].label if option_translations else option.slug
            options.append({"slug": option.slug, "label": option_label})
        selected_values = selected.get(definition.key, [])
        groups.append(
            {
                "key": definition.key,
                "field_name": f"attr_{definition.key}",
                "label": label,
                "data_type": definition.data_type,
                "unit": definition.unit,
                "options": options,
                "selected": selected_values[0] if selected_values else "",
            }
        )
    return groups


def _card_from_product(
    product: Product,
    language: str,
    media_by_asset: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    translations = getattr(product, "localized_translations", [])
    if not translations:
        return None
    item_translation = translations[0]
    images = list(getattr(product, "ordered_images", []))
    chosen = next((image for image in images if image.is_primary), None)
    if chosen is None and images:
        chosen = images[0]
    image_info = None
    if chosen is not None:
        asset = media_by_asset.get(str(chosen.asset_public_id))
        if asset is not None:
            image_info = dict(asset)
            if not image_info.get("alt_text"):
                image_info["alt_text"] = item_translation.name
    summary = item_translation.short_description.strip()
    if not summary and item_translation.description:
        words = item_translation.description.strip().split()
        summary = " ".join(words[:28])
        if len(words) > 28:
            summary += "…"
    return {
        "product": product,
        "translation": item_translation,
        "name": item_translation.name,
        "summary": summary,
        "url": _product_url(language, item_translation.slug),
        "image": image_info,
    }


def list_products(
    *,
    language: str,
    category: Category | None = None,
    query: str = "",
    raw_filters: dict[str, str] | None = None,
    sort: str = DEFAULT_SORT,
    page: int | str = 1,
    page_size: int = PAGE_SIZE,
) -> dict[str, Any]:
    public_ids = public_category_ids(language)
    qs = (
        Product.objects.filter(sale_status=Product.SALE_ACTIVE, category_id__in=public_ids)
        .filter(translations__language_code=language)
        .select_related("product_type", "category")
        .prefetch_related(
            Prefetch(
                "translations",
                queryset=ProductTranslation.objects.filter(language_code=language),
                to_attr="localized_translations",
            ),
            Prefetch(
                "images",
                queryset=ProductImage.objects.order_by("sort_order", "id"),
                to_attr="ordered_images",
            ),
        )
    )
    if category is not None:
        allowed_categories = category_descendant_ids(category.pk) & public_ids
        qs = qs.filter(category_id__in=allowed_categories)
    definitions = _filterable_definitions(language, category)
    definitions_by_key = {definition.key: definition for definition in definitions}
    selected: dict[str, list[str]] = {}
    normalized_filters: dict[str, str] = {}
    for raw_key, raw_value in (raw_filters or {}).items():
        if not isinstance(raw_key, str) or not raw_key.startswith("attr_"):
            continue
        key = raw_key[5:]
        definition = definitions_by_key.get(key)
        if definition is None:
            continue
        condition, parsed_value = _parse_filter_value(definition, str(raw_value))
        if condition is None:
            continue
        qs = qs.filter(**condition)
        normalized_filters[key] = str(parsed_value)
        selected.setdefault(key, []).append(str(parsed_value))
    raw_query = str(query or "").strip()[:MAX_QUERY_LENGTH]
    normalized_query = normalize_text(raw_query)
    ranked = False
    if normalized_query:
        vector = SearchVector("translations__search_text", config="simple")

        def _matched(tsquery: str):
            search_query = SearchQuery(tsquery, config="simple", search_type="raw")
            return (
                qs.annotate(search=vector)
                .filter(search=search_query)
                .annotate(rank=SearchRank(F("search"), search_query))
            )

        and_tsquery = build_and_prefix_query(normalized_query)
        matched = _matched(and_tsquery)
        if not matched.exists():
            or_tsquery = build_or_prefix_query(normalized_query)
            if or_tsquery and or_tsquery != and_tsquery:
                matched = _matched(or_tsquery)
        qs = matched
        ranked = True
    elif raw_query:
        qs = qs.none()
    sort_key = sort if sort in ALLOWED_SORTS else DEFAULT_SORT
    if sort_key == "name":
        qs = qs.order_by("translations__name", "id")
    elif sort_key == "oldest":
        qs = qs.order_by("published_at", "id")
    elif ranked:
        qs = qs.order_by("-rank", "-published_at", "-id")  # type: ignore[misc]
    else:
        qs = qs.order_by("-published_at", "-id")
    paginator = Paginator(qs, page_size)
    page_obj = paginator.get_page(page)
    products = list(page_obj.object_list)
    asset_ids = []
    for product in products:
        for image in getattr(product, "ordered_images", []):
            asset_ids.append(image.asset_public_id)
    media_map = media_queries.display_map(asset_ids, language)
    cards = [
        card
        for card in (
            _card_from_product(product, language, media_map) for product in products
        )
        if card is not None
    ]
    query_params: dict[str, str] = {}
    if raw_query:
        query_params["q"] = raw_query
    for key, value in normalized_filters.items():
        query_params[f"attr_{key}"] = value
    if sort_key != DEFAULT_SORT:
        query_params["sort"] = sort_key
    base_query = urlencode(query_params)
    return {
        "cards": cards,
        "page_obj": page_obj,
        "paginator": paginator,
        "total_count": paginator.count,
        "query": raw_query,
        "sort": sort_key,
        "sort_options": [
            {"value": "newest", "label": gettext("Newest")},
            {"value": "oldest", "label": gettext("Oldest")},
            {"value": "name", "label": gettext("Name")},
        ],
        "filter_groups": _filter_groups(definitions, selected),
        "has_active_filters": bool(normalized_query or normalized_filters or sort_key != DEFAULT_SORT),
        "base_query": base_query,
    }


def get_category_page(*, language: str, slug: str) -> dict[str, Any] | None:
    translation_row = (
        CategoryTranslation.objects.filter(language_code=language, slug=slug)
        .select_related("category")
        .first()
    )
    if translation_row is None:
        return None
    category = translation_row.category
    public_ids = public_category_ids(language)
    if category.pk not in public_ids:
        return None
    children = list(
        Category.objects.filter(parent=category, pk__in=public_ids).order_by("sort_order", "id")
    )
    child_translations = _category_translation_map([child.pk for child in children], language)
    child_items = [
        {
            "id": child.pk,
            "name": child_translations[child.pk].name,
            "url": _category_url(language, child_translations[child.pk].slug),
        }
        for child in children
        if child.pk in child_translations
    ]
    return {
        "category": category,
        "translation": translation_row,
        "breadcrumbs": _category_breadcrumbs(category, language),
        "children": child_items,
        "canonical_path": _category_url(language, translation_row.slug),
    }


def _attribute_rows(product: Product, language: str) -> list[dict[str, Any]]:
    values = list(
        ProductAttributeValue.objects.filter(product=product)
        .select_related("definition")
        .order_by("definition__sort_order", "definition_id")
    )
    if not values:
        return []
    definition_ids = [value.definition_id for value in values]
    label_map = {
        item.definition_id: item.label
        for item in AttributeDefinitionTranslation.objects.filter(
            definition_id__in=definition_ids, language_code=language
        )
    }
    option_ids = {value.option_id for value in values if value.option_id}
    choice_map: dict[int, list[int]] = {}
    for choice in ProductAttributeChoice.objects.filter(value__product=product):
        choice_map.setdefault(choice.value_id, []).append(choice.option_id)
        option_ids.add(choice.option_id)
    option_labels = {
        item.option_id: item.label
        for item in AttributeOptionTranslation.objects.filter(
            option_id__in=list(option_ids), language_code=language
        )
    } if option_ids else {}
    option_slugs = {
        option.id: option.slug
        for option in AttributeOption.objects.filter(id__in=list(option_ids))
    } if option_ids else {}
    rows: list[dict[str, Any]] = []
    for value in values:
        definition = value.definition
        label = label_map.get(definition.id, definition.key)
        display: str
        if definition.data_type == AttributeDefinition.DATA_TEXT:
            display = value.value_text or ""
        elif definition.data_type == AttributeDefinition.DATA_INTEGER:
            display = str(value.value_int) if value.value_int is not None else ""
        elif definition.data_type in {
            AttributeDefinition.DATA_DECIMAL,
            AttributeDefinition.DATA_MEASUREMENT,
        }:
            if value.value_decimal is None:
                display = ""
            else:
                number = value.value_decimal.normalize()
                rendered = format(number, "f")
                if "." in rendered:
                    rendered = rendered.rstrip("0").rstrip(".")
                display = f"{rendered} {definition.unit}".strip()
        elif definition.data_type == AttributeDefinition.DATA_BOOLEAN:
            display = gettext("Yes") if value.value_bool else gettext("No")
        elif definition.data_type == AttributeDefinition.DATA_CHOICE:
            display = option_labels.get(value.option_id or 0) or option_slugs.get(
                value.option_id or 0, ""
            )
        else:
            option_ids_for_value = choice_map.get(value.id, [])
            labels = [
                option_labels.get(option_id) or option_slugs.get(option_id, "")
                for option_id in option_ids_for_value
            ]
            separator = "، " if language == "fa" else ", "
            display = separator.join(label for label in labels if label)
        rows.append(
            {
                "key": definition.key,
                "label": label,
                "data_type": definition.data_type,
                "unit": definition.unit,
                "value": display,
            }
        )
    return rows


def get_product_detail(*, language: str, slug: str) -> dict[str, Any] | None:
    translation_row = (
        ProductTranslation.objects.filter(language_code=language, slug=slug)
        .select_related("product", "product__category", "product__product_type")
        .first()
    )
    if translation_row is None:
        return None
    product = translation_row.product
    if product.sale_status != Product.SALE_ACTIVE:
        return None
    public_ids = public_category_ids(language)
    if product.category_id not in public_ids:
        return None
    category = product.category
    category_translation = CategoryTranslation.objects.filter(
        category=category, language_code=language
    ).first()
    if category_translation is None:
        return None
    images = list(
        ProductImage.objects.filter(product=product).order_by("sort_order", "id")
    )
    media_map = media_queries.display_map([image.asset_public_id for image in images], language)
    gallery: list[dict[str, Any]] = []
    for image in images:
        asset = media_map.get(str(image.asset_public_id))
        if asset is None:
            continue
        item = dict(asset)
        if not item.get("alt_text"):
            item["alt_text"] = translation_row.name
        item["is_primary"] = image.is_primary
        gallery.append(item)
    primary_image = next((item for item in gallery if item["is_primary"]), None)
    if primary_image is None and gallery:
        primary_image = gallery[0]
    breadcrumbs = _category_breadcrumbs(category, language, include_current=True)
    breadcrumbs.append(
        {
            "label": translation_row.name,
            "url": _product_url(language, translation_row.slug),
            "current": "true",
        }
    )
    return {
        "product": product,
        "translation": translation_row,
        "category_translation": category_translation,
        "category": category,
        "gallery": gallery,
        "primary_image": primary_image,
        "attributes": _attribute_rows(product, language),
        "breadcrumbs": breadcrumbs,
        "canonical_path": _product_url(language, translation_row.slug),
    }


def alternate_translations(
    *, object_type: str, object_id: int, active_languages: list[str]
) -> dict[str, str]:
    """Return language_code -> URL for translated public alternatives."""
    result: dict[str, str] = {}
    if object_type == "product":
        product_rows = ProductTranslation.objects.filter(product_id=object_id)
        for row in product_rows:
            if row.language_code not in active_languages:
                continue
            if not Product.objects.filter(
                pk=row.product_id, sale_status=Product.SALE_ACTIVE
            ).exists():
                continue
            detail = get_product_detail(language=row.language_code, slug=row.slug)
            if detail is not None:
                result[row.language_code] = _product_url(row.language_code, row.slug)
    elif object_type == "category":
        category_rows = CategoryTranslation.objects.filter(category_id=object_id)
        for category_row in category_rows:
            if category_row.language_code not in active_languages:
                continue
            if (
                get_category_page(
                    language=category_row.language_code, slug=category_row.slug
                )
                is not None
            ):
                result[category_row.language_code] = _category_url(
                    category_row.language_code, category_row.slug
                )
    return result


def asset_is_public(asset_public_id: str) -> bool:
    try:
        asset_uuid = uuid.UUID(str(asset_public_id))
    except (ValueError, TypeError):
        return False
    active_ids = active_category_ids()
    return ProductImage.objects.filter(
        asset_public_id=asset_uuid,
        product__sale_status=Product.SALE_ACTIVE,
        product__category_id__in=active_ids,
    ).filter(
        product__translations__language_code="fa"
    ).exists()


def catalog_product_exists(product_public_id: object) -> bool:
    """Inventory integration boundary: validate a product UUID without model import."""
    try:
        product_uuid = uuid.UUID(str(product_public_id))
    except (ValueError, TypeError):
        return False
    return Product.objects.filter(public_id=product_uuid).exists()


def catalog_product_labels(product_ids: list[object]) -> dict[uuid.UUID, str]:
    """Read product SKU labels by public UUID for staff inventory presentation."""
    uuids = []
    for value in product_ids:
        try:
            uuids.append(uuid.UUID(str(value)))
        except (ValueError, TypeError):
            continue
    return {
        row.public_id: row.sku
        for row in Product.objects.filter(public_id__in=uuids).only("public_id", "sku")
    }



def purchasable_product(product_public_id: object, language: str = "fa") -> dict[str, Any] | None:
    """Authoritative purchase snapshot for cart/checkout (server-derived, never client prices).

    A product is purchasable only when it is active, its category chain is public
    in the requested language, and it has a translation in that language. The
    unit price is the catalog canonical integer-Rial field; sale_price_amount_rial
    is used when present. Tax, discount, and shipping rules are not invented here.
    """
    product_uuid = uuid.UUID(str(product_public_id))
    product = (
        Product.objects.select_related("category", "product_type")
        .filter(public_id=product_uuid)
        .first()
    )
    if product is None or product.sale_status != Product.SALE_ACTIVE:
        return None
    if product.category_id not in public_category_ids(language):
        return None
    translation = ProductTranslation.objects.filter(
        product=product, language_code=language
    ).first()
    if translation is None:
        return None
    price: int | None = (
        product.sale_price_amount_rial
        if product.sale_price_amount_rial is not None
        else product.price_amount_rial
    )
    attributes = [
        {"label": row["label"], "value": row["value"]} for row in _attribute_rows(product, language)
    ]
    price_configured = (
        price is not None and price >= 1 and product.currency_code == "IRR" and price % 10 == 0
    )
    return {
        "product_id": product.public_id,
        "sku": product.sku,
        "name": translation.name,
        "slug": translation.slug,
        "description": translation.short_description or translation.description,
        "attributes": attributes,
        "unit_price_rial": price if price_configured else None,
        "list_price_rial": product.price_amount_rial,
        "sale_price_rial": product.sale_price_amount_rial,
        "currency_code": product.currency_code,
        "price_configured": price_configured,
    }


def products_for_species(
    species_public_id: object, *, language: str = "fa", limit: int = 5
) -> list[dict[str, Any]]:
    """Public active catalog products linked to a species profile UUID (read-only boundary)."""
    try:
        species_uuid = uuid.UUID(str(species_public_id))
    except (ValueError, TypeError, AttributeError):
        return []
    products = (
        Product.objects.filter(
            sale_status=Product.SALE_ACTIVE,
            primary_species_ref=species_uuid,
            translations__language_code=language,
        )
        .prefetch_related("translations")
        .distinct()
        .order_by("sku")[: max(1, min(int(limit), 20))]
    )
    rows: list[dict[str, Any]] = []
    for product in products:
        translation = next(
            (t for t in product.translations.all() if t.language_code == language), None
        )
        if translation is None:
            continue
        rows.append(
            {
                "public_id": str(product.public_id),
                "sku": product.sku,
                "name": translation.name,
                "slug": translation.slug,
            }
        )
    return rows


def active_products_for_indexing(product_id: object = None) -> list[dict[str, Any]]:
    """Public active products for RAG indexing (read-only boundary for assistant)."""
    qs = Product.objects.filter(sale_status=Product.SALE_ACTIVE).prefetch_related("translations")
    if product_id is not None:
        try:
            target = uuid.UUID(str(product_id))
        except (ValueError, TypeError, AttributeError):
            return []
        qs = qs.filter(public_id=target)
    rows: list[dict[str, Any]] = []
    for product in qs.order_by("sku")[:200]:
        translations = [
            {
                "language_code": t.language_code,
                "name": t.name,
                "slug": t.slug,
                "description": t.short_description or t.description,
            }
            for t in product.translations.all()
        ]
        rows.append(
            {
                "public_id": str(product.public_id),
                "sku": product.sku,
                "version": product.version,
                "primary_species_ref": str(product.primary_species_ref)
                if product.primary_species_ref
                else "",
                "translations": translations,
            }
        )
    return rows


def active_product_translation_rows(limit: int = 500) -> list[dict[str, Any]]:
    """Active product translations for the deterministic SEO audit (read-only)."""
    rows: list[dict[str, Any]] = []
    qs = Product.objects.filter(sale_status=Product.SALE_ACTIVE).prefetch_related("translations")
    for product in qs.order_by("sku")[: max(1, min(int(limit), 1000))]:
        for t in product.translations.all():
            rows.append(
                {
                    "product_id": product.public_id,
                    "sku": product.sku,
                    "language_code": t.language_code,
                    "name": t.name,
                    "slug": t.slug,
                    "short_description": t.short_description,
                    "description": t.description,
                    "seo_title": t.seo_title,
                    "seo_description": t.seo_description,
                }
            )
    return rows


def product_translation_row(product_id: object, language: str) -> dict[str, Any] | None:
    try:
        target = uuid.UUID(str(product_id))
    except (ValueError, TypeError, AttributeError):
        return None
    product = Product.objects.filter(public_id=target).prefetch_related("translations").first()
    if product is None:
        return None
    for t in product.translations.all():
        if t.language_code == language:
            return {
                "product_id": str(product.public_id),
                "language_code": t.language_code,
                "name": t.name,
                "slug": t.slug,
                "short_description": t.short_description,
                "description": t.description,
                "seo_title": t.seo_title,
                "seo_description": t.seo_description,
            }
    return None
