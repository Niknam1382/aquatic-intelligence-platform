"""Catalog write services: validated, transactional, audited.

Every important mutation checks a server-side capability, writes an audit
record, and keeps publication state consistent with the outbox in the same
transaction. Database constraints from ADR-009 remain the final guard.
"""

from __future__ import annotations

import re
import uuid
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db import IntegrityError, transaction
from django.db.models import Max
from django.utils import timezone

from apps.l0.audit import services as audit_services
from apps.l0.core.errors import ConflictError, NotFoundError, PermissionDeniedError, ValidationError
from apps.l0.core.money import parse_integer
from apps.l0.jobs import outbox
from apps.l0.media import queries as media_queries
from apps.l0.media import services as media_services
from apps.l0.media.models import MediaAsset
from apps.l1.identity.capabilities import require_capability
from apps.l2.catalog.models import (
    LANGUAGES,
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
    ProductType,
)

DEFAULT_LANGUAGE = "fa"
_LANGUAGE_CODES = {code for code, _label in LANGUAGES}
_SLUG_RE = re.compile(r"^[a-z0-9\u0600-\u06FF]+(?:-[a-z0-9\u0600-\u06FF]+)*$")
_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_NUMERIC_TYPES = {
    AttributeDefinition.DATA_INTEGER,
    AttributeDefinition.DATA_DECIMAL,
    AttributeDefinition.DATA_MEASUREMENT,
}
_UNSET: Any = object()


def _actor_uuid(actor: Any, capability: str) -> uuid.UUID:
    if (
        actor is None
        or not getattr(actor, "is_authenticated", False)
        or not getattr(actor, "is_active", False)
    ):
        raise PermissionDeniedError("An authenticated active staff user is required.")
    require_capability(actor, capability)
    return uuid.UUID(str(actor.public_id))


def _clean_text(value: Any, *, max_length: int | None = None) -> str:
    text = "" if value is None else str(value).strip()
    if max_length is not None and len(text) > max_length:
        text = text[:max_length]
    return text


def _validate_slug(slug: Any) -> str:
    text = _clean_text(slug).lower()
    if not text or len(text) > 200 or not _SLUG_RE.match(text):
        raise ValidationError(
            "Slug must use lowercase ASCII or Persian letters, numbers, and single hyphens."
        )
    return text


def _validate_language(language: str) -> str:
    if language not in _LANGUAGE_CODES:
        raise ValidationError(f"Unsupported language: {language}")
    return language


def _clean_translations(translations: dict[str, dict[str, Any]] | None) -> dict[str, dict[str, Any]]:
    cleaned: dict[str, dict[str, Any]] = {}
    for language, values in (translations or {}).items():
        _validate_language(language)
        cleaned[language] = values
    return cleaned


def _db_integrity_error(exc: IntegrityError) -> ValidationError:
    return ValidationError("The change conflicts with an existing record or integrity rule.")


# ---------------------------------------------------------------------------
# Product types
# ---------------------------------------------------------------------------


def create_product_type(
    *, actor: Any, code: str, name: str, description: str = "", sort_order: int = 0, is_active: bool = True
) -> ProductType:
    actor_uuid = _actor_uuid(actor, "catalog.attributes.manage")
    clean_code = _validate_slug(code)
    clean_name = _clean_text(name, max_length=120)
    if not clean_name:
        raise ValidationError("Product type name is required.")
    if ProductType.objects.filter(code=clean_code).exists():
        raise ConflictError("A product type with this code already exists.")
    with transaction.atomic():
        product_type = ProductType.objects.create(
            code=clean_code,
            name=clean_name,
            description=_clean_text(description),
            sort_order=max(int(sort_order or 0), 0),
            is_active=bool(is_active),
        )
        audit_services.record(
            action="catalog.product_type.created",
            actor_id=actor_uuid,
            actor_type="user",
            target_type="ProductType",
            target_public_id=product_type.code,
            module="catalog",
            metadata={"code": product_type.code},
        )
    return product_type


# ---------------------------------------------------------------------------
# Categories
# ---------------------------------------------------------------------------


def _category_ancestors(category: Category) -> list[Category]:
    ancestors: list[Category] = []
    seen: set[int] = set()
    parent_id = category.parent_id
    while parent_id is not None:
        if parent_id in seen:
            raise ValidationError("Category hierarchy contains a cycle.")
        seen.add(parent_id)
        parent = Category.objects.select_related("parent").filter(pk=parent_id).first()
        if parent is None:
            break
        ancestors.append(parent)
        parent_id = parent.parent_id
    return ancestors


def _validate_category_parent(category: Category | None, parent: Category | None) -> None:
    if parent is None:
        return
    if category is not None and parent.pk == category.pk:
        raise ValidationError("A category cannot be its own parent.")
    current: Category | None = parent
    seen: set[int] = set()
    while current is not None:
        if category is not None and current.pk == category.pk:
            raise ValidationError("Category hierarchy cannot be circular.")
        if current.pk in seen:
            raise ValidationError("Category hierarchy contains a cycle.")
        seen.add(current.pk)
        if current.parent_id is None:
            break
        current = Category.objects.filter(pk=current.parent_id).first()


def _validate_category_product_type(
    category: Category | None,
    parent: Category | None,
    product_type: ProductType | None,
) -> None:
    if (
        parent is not None
        and parent.product_type_id
        and product_type is not None
        and parent.product_type_id != product_type.id
    ):
        raise ValidationError("Child category product type must match its parent category.")
    if category is not None and product_type is not None:
        if Product.objects.filter(category=category).exclude(product_type=product_type).exists():
            raise ValidationError("Category has products of a different product type.")
        if Category.objects.filter(parent=category).exclude(
            product_type__isnull=True
        ).exclude(product_type=product_type).exists():
            raise ValidationError("Child categories use a different product type.")


def _category_translation_values(language: str, data: dict[str, Any]) -> dict[str, Any]:
    _validate_language(language)
    name = _clean_text(data.get("name"), max_length=160)
    if not name:
        raise ValidationError("Category translation name is required.")
    return {
        "language_code": language,
        "name": name,
        "slug": _validate_slug(data.get("slug")),
        "description": _clean_text(data.get("description")),
        "seo_title": _clean_text(data.get("seo_title"), max_length=200),
        "seo_description": _clean_text(data.get("seo_description"), max_length=320),
    }


def _check_translation_slug(
    model: type[CategoryTranslation] | type[ProductTranslation],
    language: str,
    slug: str,
    *,
    exclude_category: Category | None = None,
    exclude_product: Product | None = None,
) -> None:
    qs: Any = model.objects.filter(language_code=language, slug=slug)
    if exclude_category is not None:
        qs = qs.exclude(category=exclude_category)
    if exclude_product is not None:
        qs = qs.exclude(product=exclude_product)
    if qs.exists():
        raise ConflictError("This slug is already used in the selected language.")


def create_category(
    *,
    actor: Any,
    translations: dict[str, dict[str, Any]],
    parent: Category | None = None,
    product_type: ProductType | None = None,
    sort_order: int = 0,
    is_active: bool = True,
) -> Category:
    actor_uuid = _actor_uuid(actor, "catalog.create")
    cleaned = _clean_translations(translations)
    if DEFAULT_LANGUAGE not in cleaned:
        raise ValidationError("A Persian (fa) category translation is required.")
    _validate_category_parent(None, parent)
    if product_type is None and parent is not None and parent.product_type_id:
        product_type = parent.product_type
    _validate_category_product_type(None, parent, product_type)
    values = {lang: _category_translation_values(lang, data) for lang, data in cleaned.items()}
    for language, data in values.items():
        _check_translation_slug(CategoryTranslation, language, data["slug"])
    try:
        with transaction.atomic():
            category = Category.objects.create(
                parent=parent,
                product_type=product_type,
                sort_order=max(int(sort_order or 0), 0),
                is_active=bool(is_active),
                created_by=actor_uuid,
                updated_by=actor_uuid,
            )
            for data in values.values():
                CategoryTranslation.objects.create(category=category, **data)
            audit_services.record(
                action="catalog.category.created",
                actor_id=actor_uuid,
                actor_type="user",
                target_type="Category",
                target_public_id=category.public_id,
                module="catalog",
                metadata={"parent_id": parent.pk if parent else None, "is_active": bool(is_active)},
            )
    except IntegrityError as exc:
        raise _db_integrity_error(exc) from exc
    return category


def update_category(
    *,
    actor: Any,
    category: Category,
    parent: Category | Any | None = _UNSET,
    product_type: ProductType | Any | None = _UNSET,
    sort_order: int | None = None,
    is_active: bool | None = None,
    translations: dict[str, dict[str, Any]] | None = None,
) -> Category:
    actor_uuid = _actor_uuid(actor, "catalog.edit")
    new_parent = category.parent if parent is _UNSET else parent
    new_type = category.product_type if product_type is _UNSET else product_type
    _validate_category_parent(category, new_parent)
    _validate_category_product_type(category, new_parent, new_type)
    cleaned = _clean_translations(translations) if translations else {}
    values = {lang: _category_translation_values(lang, data) for lang, data in cleaned.items()}
    for language, data in values.items():
        _check_translation_slug(
            CategoryTranslation, language, data["slug"], exclude_category=category
        )
    try:
        with transaction.atomic():
            locked = Category.objects.select_for_update().get(pk=category.pk)
            locked.parent = new_parent
            locked.product_type = new_type
            if sort_order is not None:
                locked.sort_order = max(int(sort_order), 0)
            if is_active is not None:
                locked.is_active = bool(is_active)
            locked.updated_by = actor_uuid
            locked.save()
            for language, data in values.items():
                CategoryTranslation.objects.update_or_create(
                    category=locked,
                    language_code=language,
                    defaults={key: value for key, value in data.items() if key != "language_code"},
                )
            audit_services.record(
                action="catalog.category.updated",
                actor_id=actor_uuid,
                actor_type="user",
                target_type="Category",
                target_public_id=locked.public_id,
                module="catalog",
                metadata={
                    "parent_id": locked.parent_id,
                    "is_active": locked.is_active,
                    "languages": sorted(values.keys()),
                },
            )
    except IntegrityError as exc:
        raise _db_integrity_error(exc) from exc
    return locked


# ---------------------------------------------------------------------------
# Products
# ---------------------------------------------------------------------------


def _validate_price(value: Any, field_name: str) -> int | None:
    if value is None or value == "":
        return None
    try:
        amount = parse_integer(value, field_name, minimum=0)
    except ValueError as exc:
        raise ValidationError(f"{field_name} must be a non-negative integer amount.") from exc
    if amount % 10 != 0:
        raise ValidationError(f"{field_name} must be a whole Toman amount (multiple of 10 Rial).")
    return amount


def _product_translation_values(language: str, data: dict[str, Any]) -> dict[str, Any]:
    _validate_language(language)
    name = _clean_text(data.get("name"), max_length=200)
    if not name:
        raise ValidationError("Product translation name is required.")
    return {
        "language_code": language,
        "name": name,
        "slug": _validate_slug(data.get("slug")),
        "short_description": _clean_text(data.get("short_description")),
        "description": _clean_text(data.get("description")),
        "care_summary": _clean_text(data.get("care_summary")),
        "seo_title": _clean_text(data.get("seo_title"), max_length=200),
        "seo_description": _clean_text(data.get("seo_description"), max_length=320),
    }


def _validate_product_category(product_type: ProductType, category: Category) -> None:
    if category.product_type_id and category.product_type_id != product_type.id:
        raise ValidationError("Product type does not match the selected category.")


def create_product(
    *,
    actor: Any,
    sku: str,
    product_type: ProductType,
    category: Category,
    translations: dict[str, dict[str, Any]] | None = None,
    primary_species_ref: uuid.UUID | str | None = None,
    price_amount_rial: Any = None,
    currency_code: str = "IRR",
    sale_price_amount_rial: Any = None,
) -> Product:
    actor_uuid = _actor_uuid(actor, "catalog.create")
    clean_sku = _clean_text(sku, max_length=64)
    if not clean_sku:
        raise ValidationError("SKU is required.")
    if Product.objects.filter(sku=clean_sku).exists():
        raise ConflictError("A product with this SKU already exists.")
    if not product_type.is_active:
        raise ValidationError("Product type is inactive.")
    _validate_product_category(product_type, category)
    if currency_code != "IRR":
        raise ValidationError("Only IRR is supported as the canonical currency code.")
    price = _validate_price(price_amount_rial, "Price")
    sale_price = _validate_price(sale_price_amount_rial, "Sale price")
    species_ref: uuid.UUID | None = None
    if primary_species_ref:
        try:
            species_ref = uuid.UUID(str(primary_species_ref))
        except (ValueError, TypeError) as exc:
            raise ValidationError("Primary species reference must be a UUID.") from exc
    cleaned = _clean_translations(translations)
    values = {lang: _product_translation_values(lang, data) for lang, data in cleaned.items()}
    for language, data in values.items():
        _check_translation_slug(ProductTranslation, language, data["slug"])
    try:
        with transaction.atomic():
            product = Product.objects.create(
                sku=clean_sku,
                product_type=product_type,
                category=category,
                sale_status=Product.SALE_DRAFT,
                primary_species_ref=species_ref,
                price_amount_rial=price,
                currency_code=currency_code,
                sale_price_amount_rial=sale_price,
                created_by=actor_uuid,
                updated_by=actor_uuid,
            )
            for data in values.values():
                ProductTranslation.objects.create(product=product, **data)
            audit_services.record(
                action="catalog.product.created",
                actor_id=actor_uuid,
                actor_type="user",
                target_type="Product",
                target_public_id=product.public_id,
                module="catalog",
                metadata={"sku": product.sku, "product_type": product_type.code},
            )
    except IntegrityError as exc:
        raise _db_integrity_error(exc) from exc
    return product


def update_product(
    *,
    actor: Any,
    product: Product,
    sku: str | None = None,
    product_type: ProductType | None = None,
    category: Category | None = None,
    primary_species_ref: Any = _UNSET,
    price_amount_rial: Any = _UNSET,
    currency_code: str | None = None,
    sale_price_amount_rial: Any = _UNSET,
) -> Product:
    actor_uuid = _actor_uuid(actor, "catalog.edit")
    try:
        with transaction.atomic():
            locked = Product.objects.select_for_update().select_related("product_type", "category").get(
                pk=product.pk
            )
            if locked.sale_status == Product.SALE_ARCHIVED:
                raise ValidationError("Archived products cannot be edited.")
            new_type = product_type or locked.product_type
            new_category = category or locked.category
            if new_type.pk != locked.product_type_id and locked.attribute_values.exists():
                raise ValidationError(
                    "Remove attribute values before changing the product type."
                )
            _validate_product_category(new_type, new_category)
            if sku is not None:
                clean_sku = _clean_text(sku, max_length=64)
                if not clean_sku:
                    raise ValidationError("SKU is required.")
                if Product.objects.filter(sku=clean_sku).exclude(pk=locked.pk).exists():
                    raise ConflictError("A product with this SKU already exists.")
                locked.sku = clean_sku
            locked.product_type = new_type
            locked.category = new_category
            if primary_species_ref is not _UNSET:
                if primary_species_ref:
                    try:
                        locked.primary_species_ref = uuid.UUID(str(primary_species_ref))
                    except (ValueError, TypeError) as exc:
                        raise ValidationError(
                            "Primary species reference must be a UUID."
                        ) from exc
                else:
                    locked.primary_species_ref = None
            if price_amount_rial is not _UNSET:
                locked.price_amount_rial = _validate_price(price_amount_rial, "Price")
            if sale_price_amount_rial is not _UNSET:
                locked.sale_price_amount_rial = _validate_price(
                    sale_price_amount_rial, "Sale price"
                )
            if currency_code is not None:
                if currency_code != "IRR":
                    raise ValidationError("Only IRR is supported as the canonical currency code.")
                locked.currency_code = currency_code
            locked.version += 1
            locked.updated_by = actor_uuid
            locked.save()
            audit_services.record(
                action="catalog.product.updated",
                actor_id=actor_uuid,
                actor_type="user",
                target_type="Product",
                target_public_id=locked.public_id,
                module="catalog",
                metadata={"sku": locked.sku, "version": locked.version},
            )
            if locked.sale_status == Product.SALE_ACTIVE:
                outbox.publish(
                    "catalog.product.updated",
                    aggregate_type="Product",
                    aggregate_id=locked.public_id,
                    payload={"product_id": str(locked.public_id), "version": locked.version},
                )
    except IntegrityError as exc:
        raise _db_integrity_error(exc) from exc
    return locked


def upsert_product_translation(
    *,
    actor: Any,
    product: Product,
    language: str,
    name: str,
    slug: str,
    short_description: str = "",
    description: str = "",
    care_summary: str = "",
    seo_title: str = "",
    seo_description: str = "",
) -> ProductTranslation:
    actor_uuid = _actor_uuid(actor, "catalog.edit")
    data = _product_translation_values(
        language,
        {
            "name": name,
            "slug": slug,
            "short_description": short_description,
            "description": description,
            "care_summary": care_summary,
            "seo_title": seo_title,
            "seo_description": seo_description,
        },
    )
    _check_translation_slug(ProductTranslation, language, data["slug"], exclude_product=product)
    try:
        with transaction.atomic():
            locked = Product.objects.select_for_update().get(pk=product.pk)
            if locked.sale_status == Product.SALE_ARCHIVED:
                raise ValidationError("Archived products cannot be edited.")
            translation, _ = ProductTranslation.objects.update_or_create(
                product=locked,
                language_code=language,
                defaults={key: value for key, value in data.items() if key != "language_code"},
            )
            locked.version += 1
            locked.updated_by = actor_uuid
            locked.save(update_fields=["version", "updated_by", "updated_at"])
            audit_services.record(
                action="catalog.product.translation_updated",
                actor_id=actor_uuid,
                actor_type="user",
                target_type="Product",
                target_public_id=locked.public_id,
                module="catalog",
                metadata={"language": language, "version": locked.version},
            )
            if locked.sale_status == Product.SALE_ACTIVE:
                outbox.publish(
                    "catalog.product.updated",
                    aggregate_type="Product",
                    aggregate_id=locked.public_id,
                    payload={"product_id": str(locked.public_id), "version": locked.version},
                )
    except IntegrityError as exc:
        raise _db_integrity_error(exc) from exc
    return translation


# ---------------------------------------------------------------------------
# Attribute definitions and options
# ---------------------------------------------------------------------------


def _validate_attribute_bounds(
    data_type: str,
    unit: str,
    min_value: Any,
    max_value: Any,
) -> tuple[Decimal | None, Decimal | None]:
    if data_type == AttributeDefinition.DATA_MEASUREMENT and not unit.strip():
        raise ValidationError("Measurement attributes require a unit.")
    if min_value in (None, "") and max_value in (None, ""):
        return None, None
    if data_type not in _NUMERIC_TYPES:
        raise ValidationError("Bounds are only allowed for numeric attribute types.")
    parsed: list[Decimal | None] = []
    for raw in (min_value, max_value):
        if raw in (None, ""):
            parsed.append(None)
            continue
        try:
            number = Decimal(str(raw))
        except (InvalidOperation, ValueError) as exc:
            raise ValidationError("Attribute bounds must be numeric.") from exc
        if not number.is_finite():
            raise ValidationError("Attribute bounds must be finite numbers.")
        parsed.append(number)
    lower, upper = parsed
    if lower is not None and upper is not None and lower > upper:
        raise ValidationError("Minimum value cannot be greater than maximum value.")
    return lower, upper


def _definition_translations(
    translations: dict[str, dict[str, Any]] | None,
    *,
    require_default: bool = True,
) -> dict[str, str]:
    cleaned = _clean_translations(translations)
    labels: dict[str, str] = {}
    for language, data in cleaned.items():
        label = _clean_text(data.get("label"), max_length=160)
        if not label:
            raise ValidationError("Attribute label is required for every translation.")
        labels[language] = label
    if require_default and DEFAULT_LANGUAGE not in labels:
        raise ValidationError("A Persian (fa) attribute label is required.")
    return labels


def create_attribute_definition(
    *,
    actor: Any,
    product_type: ProductType,
    key: str,
    data_type: str,
    translations: dict[str, dict[str, Any]],
    unit: str = "",
    min_value: Any = None,
    max_value: Any = None,
    is_required: bool = False,
    is_filterable: bool = False,
    is_searchable: bool = False,
    sort_order: int = 0,
    is_active: bool = True,
) -> AttributeDefinition:
    actor_uuid = _actor_uuid(actor, "catalog.attributes.manage")
    clean_key = _clean_text(key).lower()
    if not _KEY_RE.match(clean_key):
        raise ValidationError(
            "Attribute key must start with a lowercase letter and use a-z, 0-9, or underscore."
        )
    if data_type not in {choice for choice, _label in AttributeDefinition.DATA_TYPE_CHOICES}:
        raise ValidationError("Unsupported attribute data type.")
    clean_unit = _clean_text(unit, max_length=32)
    lower, upper = _validate_attribute_bounds(data_type, clean_unit, min_value, max_value)
    labels = _definition_translations(translations)
    if AttributeDefinition.objects.filter(product_type=product_type, key=clean_key).exists():
        raise ConflictError("An attribute definition with this key already exists for the product type.")
    try:
        with transaction.atomic():
            definition = AttributeDefinition.objects.create(
                product_type=product_type,
                key=clean_key,
                data_type=data_type,
                unit=clean_unit,
                min_value=lower,
                max_value=upper,
                is_required=bool(is_required),
                is_filterable=bool(is_filterable),
                is_searchable=bool(is_searchable),
                sort_order=max(int(sort_order or 0), 0),
                is_active=bool(is_active),
            )
            for language, label in labels.items():
                AttributeDefinitionTranslation.objects.create(
                    definition=definition, language_code=language, label=label
                )
            audit_services.record(
                action="catalog.attribute_definition.created",
                actor_id=actor_uuid,
                actor_type="user",
                target_type="AttributeDefinition",
                target_public_id=f"{product_type.code}:{clean_key}",
                module="catalog",
                metadata={"key": clean_key, "data_type": data_type, "product_type": product_type.code},
            )
    except IntegrityError as exc:
        raise _db_integrity_error(exc) from exc
    return definition


def update_attribute_definition(
    *,
    actor: Any,
    definition: AttributeDefinition,
    key: str | None = None,
    data_type: str | None = None,
    translations: dict[str, dict[str, Any]] | None = None,
    unit: str | None = None,
    min_value: Any = _UNSET,
    max_value: Any = _UNSET,
    is_required: bool | None = None,
    is_filterable: bool | None = None,
    is_searchable: bool | None = None,
    sort_order: int | None = None,
    is_active: bool | None = None,
) -> AttributeDefinition:
    actor_uuid = _actor_uuid(actor, "catalog.attributes.manage")
    new_key = _clean_text(key).lower() if key is not None else definition.key
    if not _KEY_RE.match(new_key):
        raise ValidationError(
            "Attribute key must start with a lowercase letter and use a-z, 0-9, or underscore."
        )
    new_type = data_type or definition.data_type
    if new_type not in {choice for choice, _label in AttributeDefinition.DATA_TYPE_CHOICES}:
        raise ValidationError("Unsupported attribute data type.")
    if new_type != definition.data_type and definition.values.exists():
        raise ValidationError("Cannot change attribute type while values exist.")
    if new_type != definition.data_type and definition.options.exists() and new_type not in {
        AttributeDefinition.DATA_CHOICE,
        AttributeDefinition.DATA_MULTI_CHOICE,
    }:
        raise ValidationError("Cannot change a choice attribute to a scalar type while options exist.")
    new_unit = definition.unit if unit is None else _clean_text(unit, max_length=32)
    lower_raw = definition.min_value if min_value is _UNSET else min_value
    upper_raw = definition.max_value if max_value is _UNSET else max_value
    lower, upper = _validate_attribute_bounds(new_type, new_unit, lower_raw, upper_raw)
    labels = _definition_translations(translations, require_default=False) if translations else {}
    if new_key != definition.key and AttributeDefinition.objects.filter(
        product_type=definition.product_type, key=new_key
    ).exclude(pk=definition.pk).exists():
        raise ConflictError("An attribute definition with this key already exists for the product type.")
    try:
        with transaction.atomic():
            locked = AttributeDefinition.objects.select_for_update().get(pk=definition.pk)
            locked.key = new_key
            locked.data_type = new_type
            locked.unit = new_unit
            locked.min_value = lower
            locked.max_value = upper
            if is_required is not None:
                locked.is_required = bool(is_required)
            if is_filterable is not None:
                locked.is_filterable = bool(is_filterable)
            if is_searchable is not None:
                locked.is_searchable = bool(is_searchable)
            if sort_order is not None:
                locked.sort_order = max(int(sort_order), 0)
            if is_active is not None:
                locked.is_active = bool(is_active)
            locked.save()
            for language, label in labels.items():
                AttributeDefinitionTranslation.objects.update_or_create(
                    definition=locked, language_code=language, defaults={"label": label}
                )
            audit_services.record(
                action="catalog.attribute_definition.updated",
                actor_id=actor_uuid,
                actor_type="user",
                target_type="AttributeDefinition",
                target_public_id=f"{locked.product_type_id}:{locked.key}",
                module="catalog",
                metadata={"key": locked.key, "data_type": locked.data_type, "is_active": locked.is_active},
            )
    except IntegrityError as exc:
        raise _db_integrity_error(exc) from exc
    return locked


def create_attribute_option(
    *,
    actor: Any,
    definition: AttributeDefinition,
    slug: str,
    translations: dict[str, dict[str, Any]],
    sort_order: int = 0,
    is_active: bool = True,
) -> AttributeOption:
    actor_uuid = _actor_uuid(actor, "catalog.attributes.manage")
    if definition.data_type not in {
        AttributeDefinition.DATA_CHOICE,
        AttributeDefinition.DATA_MULTI_CHOICE,
    }:
        raise ValidationError("Options are only allowed for choice and multi-choice attributes.")
    clean_slug = _validate_slug(slug)
    if len(clean_slug) > 64:
        raise ValidationError("Option slug is too long.")
    labels = _definition_translations(translations)
    if AttributeOption.objects.filter(definition=definition, slug=clean_slug).exists():
        raise ConflictError("An option with this slug already exists for the attribute.")
    try:
        with transaction.atomic():
            option = AttributeOption.objects.create(
                definition=definition,
                slug=clean_slug,
                sort_order=max(int(sort_order or 0), 0),
                is_active=bool(is_active),
            )
            for language, label in labels.items():
                AttributeOptionTranslation.objects.create(
                    option=option, language_code=language, label=label
                )
            audit_services.record(
                action="catalog.attribute_option.created",
                actor_id=actor_uuid,
                actor_type="user",
                target_type="AttributeOption",
                target_public_id=f"{definition.pk}:{clean_slug}",
                module="catalog",
                metadata={"definition": definition.key, "slug": clean_slug},
            )
    except IntegrityError as exc:
        raise _db_integrity_error(exc) from exc
    return option


def update_attribute_option(
    *,
    actor: Any,
    option: AttributeOption,
    translations: dict[str, dict[str, Any]] | None = None,
    sort_order: int | None = None,
    is_active: bool | None = None,
) -> AttributeOption:
    actor_uuid = _actor_uuid(actor, "catalog.attributes.manage")
    labels = _definition_translations(translations, require_default=False) if translations else {}
    with transaction.atomic():
        locked = AttributeOption.objects.select_for_update().get(pk=option.pk)
        if sort_order is not None:
            locked.sort_order = max(int(sort_order), 0)
        if is_active is not None:
            locked.is_active = bool(is_active)
        locked.save()
        for language, label in labels.items():
            AttributeOptionTranslation.objects.update_or_create(
                option=locked, language_code=language, defaults={"label": label}
            )
        audit_services.record(
            action="catalog.attribute_option.updated",
            actor_id=actor_uuid,
            actor_type="user",
            target_type="AttributeOption",
            target_public_id=f"{locked.definition_id}:{locked.slug}",
            module="catalog",
            metadata={"slug": locked.slug, "is_active": locked.is_active},
        )
    return locked


# ---------------------------------------------------------------------------
# Product attribute values
# ---------------------------------------------------------------------------


def _bound_check(definition: AttributeDefinition, number: Decimal) -> None:
    if definition.min_value is not None and number < definition.min_value:
        raise ValidationError(f"Value is below the minimum for {definition.key}.")
    if definition.max_value is not None and number > definition.max_value:
        raise ValidationError(f"Value is above the maximum for {definition.key}.")


def _parse_attribute_value(definition: AttributeDefinition, raw: Any) -> dict[str, Any]:
    data_type = definition.data_type
    if data_type == AttributeDefinition.DATA_TEXT:
        if not isinstance(raw, str) or not raw.strip():
            raise ValidationError(f"A non-empty text value is required for {definition.key}.")
        if len(raw.strip()) > 5000:
            raise ValidationError("Text attribute value is too long.")
        return {"value_text": raw.strip()}
    if data_type == AttributeDefinition.DATA_INTEGER:
        if isinstance(raw, bool):
            raise ValidationError(f"An integer value is required for {definition.key}.")
        try:
            integer_value = int(str(raw).strip())
        except (TypeError, ValueError) as exc:
            raise ValidationError(f"An integer value is required for {definition.key}.") from exc
        _bound_check(definition, Decimal(integer_value))
        return {"value_int": integer_value}
    if data_type in {
        AttributeDefinition.DATA_DECIMAL,
        AttributeDefinition.DATA_MEASUREMENT,
    }:
        if isinstance(raw, bool):
            raise ValidationError(f"A numeric value is required for {definition.key}.")
        try:
            number = Decimal(str(raw).strip())
        except (InvalidOperation, ValueError) as exc:
            raise ValidationError(f"A numeric value is required for {definition.key}.") from exc
        if not number.is_finite():
            raise ValidationError(f"A finite numeric value is required for {definition.key}.")
        if abs(number) >= Decimal("100000000000000"):
            raise ValidationError("Numeric value is too large.")
        _bound_check(definition, number)
        return {"value_decimal": number}
    if data_type == AttributeDefinition.DATA_BOOLEAN:
        if isinstance(raw, bool):
            return {"value_bool": raw}
        text = str(raw).strip().lower()
        if text in {"true", "1", "yes"}:
            return {"value_bool": True}
        if text in {"false", "0", "no"}:
            return {"value_bool": False}
        raise ValidationError(f"A boolean value is required for {definition.key}.")
    if data_type == AttributeDefinition.DATA_CHOICE:
        slug = str(raw).strip().lower()
        option = AttributeOption.objects.filter(
            definition=definition, slug=slug, is_active=True
        ).first()
        if option is None:
            raise ValidationError(
                f"Choice value for {definition.key} must be an active option slug of this attribute."
            )
        return {"option_id": option.id, "_option": option}
    if data_type == AttributeDefinition.DATA_MULTI_CHOICE:
        if isinstance(raw, str):
            slugs = [item.strip().lower() for item in raw.split(",") if item.strip()]
        elif isinstance(raw, (list, tuple, set)):
            slugs = [str(item).strip().lower() for item in raw if str(item).strip()]
        else:
            raise ValidationError(f"A list of option slugs is required for {definition.key}.")
        unique_slugs = list(dict.fromkeys(slugs))
        if not unique_slugs:
            raise ValidationError(f"At least one option is required for {definition.key}.")
        options = list(
            AttributeOption.objects.filter(
                definition=definition, slug__in=unique_slugs, is_active=True
            ).order_by("sort_order", "id")
        )
        if len(options) != len(unique_slugs):
            raise ValidationError(
                f"All values for {definition.key} must be active option slugs of this attribute."
            )
        return {"_options": options}
    raise ValidationError("Unsupported attribute data type.")


def set_attribute_value(
    *, actor: Any, product: Product, definition: AttributeDefinition, value: Any
) -> ProductAttributeValue:
    actor_uuid = _actor_uuid(actor, "catalog.edit")
    if definition.product_type_id != product.product_type_id:
        raise ValidationError("Attribute definition does not apply to this product's product type.")
    if not definition.is_active:
        raise ValidationError("Inactive attribute definitions cannot receive new values.")
    parsed = _parse_attribute_value(definition, value)
    option = parsed.pop("_option", None)
    options = parsed.pop("_options", None)
    try:
        with transaction.atomic():
            locked = Product.objects.select_for_update().get(pk=product.pk)
            if locked.sale_status == Product.SALE_ARCHIVED:
                raise ValidationError("Archived products cannot be edited.")
            if definition.product_type_id != locked.product_type_id:
                raise ValidationError("Attribute definition does not apply to this product.")
            defaults: dict[str, Any] = {
                "product_type_id": locked.product_type_id,
                "data_type": definition.data_type,
                "value_text": None,
                "value_int": None,
                "value_decimal": None,
                "value_bool": None,
                "option_id": None,
            }
            defaults.update(parsed)
            row, _created = ProductAttributeValue.objects.update_or_create(
                product=locked, definition=definition, defaults=defaults
            )
            ProductAttributeChoice.objects.filter(value=row).delete()
            if definition.data_type == AttributeDefinition.DATA_CHOICE and option is not None:
                row.option_id = option.id
                row.save(update_fields=["option_id", "updated_at"])
            if definition.data_type == AttributeDefinition.DATA_MULTI_CHOICE and options:
                ProductAttributeChoice.objects.bulk_create(
                    [
                        ProductAttributeChoice(
                            value=row, definition_id=definition.id, option_id=item.id
                        )
                        for item in options
                    ]
                )
            locked.version += 1
            locked.updated_by = actor_uuid
            locked.save(update_fields=["version", "updated_by", "updated_at"])
            audit_services.record(
                action="catalog.attribute_value.set",
                actor_id=actor_uuid,
                actor_type="user",
                target_type="Product",
                target_public_id=locked.public_id,
                module="catalog",
                metadata={
                    "definition": definition.key,
                    "data_type": definition.data_type,
                    "version": locked.version,
                },
            )
            if locked.sale_status == Product.SALE_ACTIVE:
                outbox.publish(
                    "catalog.product.updated",
                    aggregate_type="Product",
                    aggregate_id=locked.public_id,
                    payload={"product_id": str(locked.public_id), "version": locked.version},
                )
    except IntegrityError as exc:
        raise _db_integrity_error(exc) from exc
    return row


def remove_attribute_value(
    *, actor: Any, product: Product, definition: AttributeDefinition
) -> None:
    actor_uuid = _actor_uuid(actor, "catalog.edit")
    try:
        with transaction.atomic():
            locked = Product.objects.select_for_update().get(pk=product.pk)
            if locked.sale_status == Product.SALE_ARCHIVED:
                raise ValidationError("Archived products cannot be edited.")
            deleted, _ = ProductAttributeValue.objects.filter(
                product=locked, definition=definition
            ).delete()
            if deleted:
                locked.version += 1
                locked.updated_by = actor_uuid
                locked.save(update_fields=["version", "updated_by", "updated_at"])
                audit_services.record(
                    action="catalog.attribute_value.removed",
                    actor_id=actor_uuid,
                    actor_type="user",
                    target_type="Product",
                    target_public_id=locked.public_id,
                    module="catalog",
                    metadata={"definition": definition.key, "version": locked.version},
                )
                if locked.sale_status == Product.SALE_ACTIVE:
                    outbox.publish(
                        "catalog.product.updated",
                        aggregate_type="Product",
                        aggregate_id=locked.public_id,
                        payload={"product_id": str(locked.public_id), "version": locked.version},
                    )
    except IntegrityError as exc:
        raise _db_integrity_error(exc) from exc


# ---------------------------------------------------------------------------
# Product media
# ---------------------------------------------------------------------------


def _require_product_editable(product: Product) -> None:
    if product.sale_status == Product.SALE_ARCHIVED:
        raise ValidationError("Archived products cannot be edited.")


def attach_product_image(
    *,
    actor: Any,
    product: Product,
    uploaded_file: Any,
    alt_fa: str = "",
    alt_en: str = "",
    caption_fa: str = "",
    caption_en: str = "",
    sort_order: int | None = None,
    is_primary: bool = False,
) -> ProductImage:
    actor_uuid = _actor_uuid(actor, "catalog.media.manage")
    _require_product_editable(product)
    alt_texts: dict[str, dict[str, str]] = {}
    if alt_fa or caption_fa:
        alt_texts["fa"] = {
            "alt_text": _clean_text(alt_fa, max_length=255),
            "caption": _clean_text(caption_fa, max_length=500),
        }
    if alt_en or caption_en:
        alt_texts["en"] = {
            "alt_text": _clean_text(alt_en, max_length=255),
            "caption": _clean_text(caption_en, max_length=500),
        }
    try:
        with transaction.atomic():
            locked = Product.objects.select_for_update().get(pk=product.pk)
            _require_product_editable(locked)
            asset = media_services.store_upload(
                uploaded_file=uploaded_file,
                owner_module="catalog",
                kind=MediaAsset.KIND_IMAGE,
                uploaded_by=actor_uuid,
                alt_texts=alt_texts,
            )
            order = sort_order
            if order is None:
                current_max = ProductImage.objects.filter(product=locked).aggregate(
                    highest=Max("sort_order")
                )["highest"]
                order = 0 if current_max is None else int(current_max) + 1
            make_primary = bool(is_primary) or not ProductImage.objects.filter(product=locked).exists()
            if make_primary:
                ProductImage.objects.filter(product=locked, is_primary=True).update(is_primary=False)
            image = ProductImage.objects.create(
                product=locked,
                asset_public_id=asset.public_id,
                sort_order=max(int(order), 0),
                is_primary=make_primary,
                created_by=actor_uuid,
            )
            media_services.attach_usage(
                asset,
                module="catalog",
                object_type="Product",
                object_id=locked.public_id,
                field="image",
            )
            locked.version += 1
            locked.updated_by = actor_uuid
            locked.save(update_fields=["version", "updated_by", "updated_at"])
            audit_services.record(
                action="catalog.product_image.attached",
                actor_id=actor_uuid,
                actor_type="user",
                target_type="Product",
                target_public_id=locked.public_id,
                module="catalog",
                metadata={
                    "asset_public_id": str(asset.public_id),
                    "sort_order": image.sort_order,
                    "is_primary": image.is_primary,
                },
            )
            if locked.sale_status == Product.SALE_ACTIVE:
                outbox.publish(
                    "catalog.product.updated",
                    aggregate_type="Product",
                    aggregate_id=locked.public_id,
                    payload={"product_id": str(locked.public_id), "version": locked.version},
                )
    except IntegrityError as exc:
        raise _db_integrity_error(exc) from exc
    return image


def update_product_image(
    *,
    actor: Any,
    image: ProductImage,
    alt_fa: str | None = None,
    alt_en: str | None = None,
    caption_fa: str | None = None,
    caption_en: str | None = None,
    sort_order: int | None = None,
    is_primary: bool | None = None,
) -> ProductImage:
    actor_uuid = _actor_uuid(actor, "catalog.media.manage")
    try:
        with transaction.atomic():
            locked_image = ProductImage.objects.select_for_update().select_related("product").get(
                pk=image.pk
            )
            product = Product.objects.select_for_update().get(pk=locked_image.product_id)
            _require_product_editable(product)
            asset = media_queries.get_asset(locked_image.asset_public_id)
            if asset is None:
                raise NotFoundError("Linked media asset was not found.")
            texts: dict[str, dict[str, str]] = {}
            if alt_fa is not None or caption_fa is not None:
                current = media_queries.translations_for(asset).get("fa")
                texts["fa"] = {
                    "alt_text": _clean_text(
                        alt_fa if alt_fa is not None else (current.alt_text if current else ""),
                        max_length=255,
                    ),
                    "caption": _clean_text(
                        caption_fa if caption_fa is not None else (current.caption if current else ""),
                        max_length=500,
                    ),
                }
            if alt_en is not None or caption_en is not None:
                current = media_queries.translations_for(asset).get("en")
                texts["en"] = {
                    "alt_text": _clean_text(
                        alt_en if alt_en is not None else (current.alt_text if current else ""),
                        max_length=255,
                    ),
                    "caption": _clean_text(
                        caption_en if caption_en is not None else (current.caption if current else ""),
                        max_length=500,
                    ),
                }
            if texts:
                media_services.set_alt_texts(asset, texts, actor_id=actor_uuid)
            if sort_order is not None:
                locked_image.sort_order = max(int(sort_order), 0)
            if is_primary:
                ProductImage.objects.filter(product=product, is_primary=True).exclude(
                    pk=locked_image.pk
                ).update(is_primary=False)
                locked_image.is_primary = True
            elif is_primary is False and locked_image.is_primary:
                locked_image.is_primary = False
            locked_image.save()
            product.version += 1
            product.updated_by = actor_uuid
            product.save(update_fields=["version", "updated_by", "updated_at"])
            audit_services.record(
                action="catalog.product_image.updated",
                actor_id=actor_uuid,
                actor_type="user",
                target_type="Product",
                target_public_id=product.public_id,
                module="catalog",
                metadata={
                    "asset_public_id": str(locked_image.asset_public_id),
                    "sort_order": locked_image.sort_order,
                    "is_primary": locked_image.is_primary,
                },
            )
    except IntegrityError as exc:
        raise _db_integrity_error(exc) from exc
    return locked_image


def remove_product_image(*, actor: Any, image: ProductImage) -> None:
    actor_uuid = _actor_uuid(actor, "catalog.media.manage")
    with transaction.atomic():
        locked_image = ProductImage.objects.select_for_update().select_related("product").get(
            pk=image.pk
        )
        product = Product.objects.select_for_update().get(pk=locked_image.product_id)
        _require_product_editable(product)
        asset = media_queries.get_asset(locked_image.asset_public_id)
        was_primary = locked_image.is_primary
        product_public_id = product.public_id
        asset_public_id = locked_image.asset_public_id
        locked_image.delete()
        if asset is not None:
            media_services.detach_usage(
                asset,
                module="catalog",
                object_type="Product",
                object_id=product.public_id,
                field="image",
            )
        if was_primary:
            replacement = ProductImage.objects.filter(product=product).order_by("sort_order", "id").first()
            if replacement is not None:
                replacement.is_primary = True
                replacement.save(update_fields=["is_primary"])
        product.version += 1
        product.updated_by = actor_uuid
        product.save(update_fields=["version", "updated_by", "updated_at"])
        audit_services.record(
            action="catalog.product_image.removed",
            actor_id=actor_uuid,
            actor_type="user",
            target_type="Product",
            target_public_id=product_public_id,
            module="catalog",
            metadata={"asset_public_id": str(asset_public_id)},
        )


# ---------------------------------------------------------------------------
# Publication lifecycle
# ---------------------------------------------------------------------------


def _category_chain_active(category: Category) -> bool:
    current: Category | None = category
    seen: set[int] = set()
    while current is not None:
        if current.pk in seen:
            return False
        seen.add(current.pk)
        if not current.is_active:
            return False
        if current.parent_id is None:
            return True
        current = Category.objects.filter(pk=current.parent_id).first()
    return False


def validate_product_for_publication(product: Product) -> list[str]:
    errors: list[str] = []
    if product.sale_status == Product.SALE_ARCHIVED:
        errors.append("Archived products cannot be published.")
    if not product.sku.strip():
        errors.append("SKU is required.")
    if not product.product_type.is_active:
        errors.append("Product type is inactive.")
    category = product.category
    if category is None:
        errors.append("Category is required.")
    else:
        if category.product_type_id and category.product_type_id != product.product_type_id:
            errors.append("Product type does not match the category.")
        if not _category_chain_active(category):
            errors.append("Category or one of its parents is inactive.")
    translations = list(product.translations.all())
    by_language = {item.language_code: item for item in translations}
    default = by_language.get(DEFAULT_LANGUAGE)
    if default is None:
        errors.append("Persian (fa) translation is required.")
    elif not default.name.strip() or not default.slug.strip():
        errors.append("Persian translation needs a name and slug.")
    elif not (default.short_description.strip() or default.description.strip()):
        errors.append("Persian translation needs a short or long description.")
    for item in translations:
        if not item.name.strip() or not item.slug.strip():
            errors.append(f"Translation {item.language_code} needs a name and slug.")
    required_definitions = AttributeDefinition.objects.filter(
        product_type=product.product_type, is_required=True, is_active=True
    )
    present_definition_ids = set(
        product.attribute_values.values_list("definition_id", flat=True)
    )
    missing = [
        definition.key
        for definition in required_definitions
        if definition.id not in present_definition_ids
    ]
    if missing:
        errors.append("Missing required attributes: " + ", ".join(sorted(missing)))
    for image in product.images.all():
        asset = media_queries.get_asset(image.asset_public_id)
        if asset is None or asset.status != MediaAsset.STATUS_READY:
            errors.append("Product image asset is missing or not ready.")
    if product.currency_code != "IRR":
        errors.append("Currency code must be IRR.")
    if product.price_amount_rial is not None and product.price_amount_rial % 10 != 0:
        errors.append("Price must be a whole Toman amount.")
    if product.sale_price_amount_rial is not None and product.sale_price_amount_rial % 10 != 0:
        errors.append("Sale price must be a whole Toman amount.")
    return errors


def publish_product(*, actor: Any, product: Product, reason: str = "") -> Product:
    actor_uuid = _actor_uuid(actor, "catalog.publish")
    with transaction.atomic():
        locked = (
            Product.objects.select_for_update()
            .select_related("product_type", "category")
            .prefetch_related("translations", "attribute_values", "images")
            .get(pk=product.pk)
        )
        if locked.sale_status == Product.SALE_ACTIVE:
            raise ConflictError("Product is already published.")
        errors = validate_product_for_publication(locked)
        if errors:
            raise ValidationError("Product cannot be published: " + "; ".join(errors))
        locked.sale_status = Product.SALE_ACTIVE
        locked.published_at = timezone.now()
        locked.version += 1
        locked.updated_by = actor_uuid
        locked.save(
            update_fields=["sale_status", "published_at", "version", "updated_by", "updated_at"]
        )
        audit_services.record(
            action="catalog.product.published",
            actor_id=actor_uuid,
            actor_type="user",
            target_type="Product",
            target_public_id=locked.public_id,
            module="catalog",
            reason=reason,
            metadata={"sku": locked.sku, "version": locked.version},
        )
        outbox.publish(
            "catalog.product.published",
            aggregate_type="Product",
            aggregate_id=locked.public_id,
            payload={"product_id": str(locked.public_id), "version": locked.version},
        )
    return locked


def unpublish_product(*, actor: Any, product: Product, reason: str = "") -> Product:
    actor_uuid = _actor_uuid(actor, "catalog.publish")
    with transaction.atomic():
        locked = Product.objects.select_for_update().get(pk=product.pk)
        if locked.sale_status == Product.SALE_ARCHIVED:
            raise ValidationError("Archived products cannot be unpublished.")
        if locked.sale_status != Product.SALE_ACTIVE:
            raise ConflictError("Product is not published.")
        locked.sale_status = Product.SALE_DRAFT
        locked.published_at = None
        locked.version += 1
        locked.updated_by = actor_uuid
        locked.save(
            update_fields=["sale_status", "published_at", "version", "updated_by", "updated_at"]
        )
        audit_services.record(
            action="catalog.product.unpublished",
            actor_id=actor_uuid,
            actor_type="user",
            target_type="Product",
            target_public_id=locked.public_id,
            module="catalog",
            reason=reason,
            metadata={"sku": locked.sku, "version": locked.version},
        )
        outbox.publish(
            "catalog.product.unpublished",
            aggregate_type="Product",
            aggregate_id=locked.public_id,
            payload={"product_id": str(locked.public_id), "version": locked.version},
        )
    return locked


def archive_product(*, actor: Any, product: Product, reason: str = "") -> Product:
    actor_uuid = _actor_uuid(actor, "catalog.archive")
    with transaction.atomic():
        locked = Product.objects.select_for_update().get(pk=product.pk)
        was_active = locked.sale_status == Product.SALE_ACTIVE
        if locked.sale_status == Product.SALE_ARCHIVED:
            raise ConflictError("Product is already archived.")
        locked.sale_status = Product.SALE_ARCHIVED
        locked.published_at = None
        locked.version += 1
        locked.updated_by = actor_uuid
        locked.save(
            update_fields=["sale_status", "published_at", "version", "updated_by", "updated_at"]
        )
        audit_services.record(
            action="catalog.product.archived",
            actor_id=actor_uuid,
            actor_type="user",
            target_type="Product",
            target_public_id=locked.public_id,
            module="catalog",
            reason=reason,
            metadata={"sku": locked.sku, "version": locked.version},
        )
        if was_active:
            outbox.publish(
                "catalog.product.unpublished",
                aggregate_type="Product",
                aggregate_id=locked.public_id,
                payload={"product_id": str(locked.public_id), "version": locked.version},
            )
    return locked


def update_product_seo_metadata(
    *,
    actor: Any,
    product_public_id: Any,
    language: str,
    seo_title: str,
    seo_description: str,
) -> ProductTranslation:
    """Approval-gated SEO metadata update through the owning catalog service."""
    from apps.l2.catalog.models import Product as CatalogProduct

    try:
        target = uuid.UUID(str(product_public_id))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValidationError("Product identifier must be a UUID.") from exc
    product = CatalogProduct.objects.filter(public_id=target).first()
    if product is None:
        raise ValidationError("Product not found.")
    translation = product.translations.filter(language_code=language).first()
    if translation is None:
        raise ValidationError("Product translation not found for the target language.")
    return upsert_product_translation(
        actor=actor,
        product=product,
        language=language,
        name=translation.name,
        slug=translation.slug,
        short_description=translation.short_description,
        description=translation.description,
        care_summary=translation.care_summary,
        seo_title=seo_title,
        seo_description=seo_description,
    )
