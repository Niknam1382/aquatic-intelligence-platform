from __future__ import annotations

import uuid

from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models

from apps.l0.core.search import normalize_text

LANGUAGES = [("fa", "Persian"), ("en", "English")]

slug_validator = RegexValidator(
    regex=r"^[a-z0-9\u0600-\u06FF]+(?:-[a-z0-9\u0600-\u06FF]+)*$",
    message="Slug must contain lowercase letters, numbers, or single hyphens.",
)
key_validator = RegexValidator(
    regex=r"^[a-z][a-z0-9_]{0,63}$",
    message="Attribute key must start with a lowercase letter and use a-z, 0-9, or underscore.",
)


class ProductType(models.Model):
    code = models.SlugField(max_length=64, unique=True)
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "catalog_producttype"
        ordering = ["sort_order", "code"]
        constraints = [
            models.CheckConstraint(condition=~models.Q(code=""), name="catalog_producttype_code_nonempty"),
        ]

    def __str__(self) -> str:
        return self.code


class Category(models.Model):
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    parent = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="children"
    )
    product_type = models.ForeignKey(
        ProductType, null=True, blank=True, on_delete=models.PROTECT, related_name="categories"
    )
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.UUIDField(null=True, blank=True)
    updated_by = models.UUIDField(null=True, blank=True)

    class Meta:
        db_table = "catalog_category"
        ordering = ["sort_order", "id"]
        indexes = [
            models.Index(fields=["parent", "sort_order"], name="catalog_category_parent_idx"),
            models.Index(fields=["is_active", "parent"], name="catalog_category_active_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(parent__isnull=True) | ~models.Q(pk=models.F("parent_id")),
                name="catalog_category_not_self_parent",
            ),
        ]

    def __str__(self) -> str:
        translation = (
            self.translations.filter(language_code="fa").only("name").first()
            if self.pk
            else None
        )
        if translation is not None:
            return translation.name
        return f"Category {self.pk} [{self.public_id}]"


class CategoryTranslation(models.Model):
    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name="translations")
    language_code = models.CharField(max_length=2, choices=LANGUAGES)
    name = models.CharField(max_length=160)
    slug = models.CharField(max_length=160, validators=[slug_validator])
    description = models.TextField(blank=True)
    seo_title = models.CharField(max_length=200, blank=True)
    seo_description = models.CharField(max_length=320, blank=True)

    class Meta:
        db_table = "catalog_categorytranslation"
        ordering = ["category_id", "language_code"]
        indexes = [
            models.Index(fields=["language_code", "slug"], name="catalog_cattrans_slug_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["category", "language_code"], name="catalog_cattrans_category_lang_unique"
            ),
            models.UniqueConstraint(
                fields=["language_code", "slug"], name="catalog_cattrans_language_slug_unique"
            ),
            models.CheckConstraint(
                condition=models.Q(language_code__in=["fa", "en"]),
                name="catalog_cattrans_language_valid",
            ),
            models.CheckConstraint(
                condition=~models.Q(slug="") & ~models.Q(name=""),
                name="catalog_cattrans_required_fields",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.language_code}:{self.slug}"


class Product(models.Model):
    SALE_DRAFT = "draft"
    SALE_ACTIVE = "active"
    SALE_ARCHIVED = "archived"
    SALE_STATUS_CHOICES = [
        (SALE_DRAFT, "Draft"),
        (SALE_ACTIVE, "Active"),
        (SALE_ARCHIVED, "Archived"),
    ]

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    sku = models.CharField(max_length=64, unique=True)
    product_type = models.ForeignKey(ProductType, on_delete=models.PROTECT, related_name="products")
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="products")
    sale_status = models.CharField(
        max_length=16, choices=SALE_STATUS_CHOICES, default=SALE_DRAFT, db_index=True
    )
    primary_species_ref = models.UUIDField(null=True, blank=True)
    # Canonical money contract (SYSTEM_ARCHITECTURE 8.1); not displayed in A2
    # because pricing decisions ODD-01/04/17/26 remain open.
    price_amount_rial = models.PositiveBigIntegerField(null=True, blank=True)
    currency_code = models.CharField(max_length=3, default="IRR")
    sale_price_amount_rial = models.PositiveBigIntegerField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)
    published_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.UUIDField(null=True, blank=True)
    updated_by = models.UUIDField(null=True, blank=True)

    class Meta:
        db_table = "catalog_product"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["sale_status", "category"], name="catalog_product_status_cat_idx"),
            models.Index(fields=["sale_status", "published_at"], name="catalog_product_pub_idx"),
            models.Index(fields=["product_type", "sale_status"], name="catalog_product_type_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["id", "product_type"], name="catalog_product_id_type_unique"
            ),
            models.CheckConstraint(
                condition=models.Q(sale_status__in=["draft", "active", "archived"]),
                name="catalog_product_sale_status_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(currency_code="IRR"), name="catalog_product_currency_irr"
            ),
            models.CheckConstraint(
                condition=models.Q(price_amount_rial__isnull=True)
                | models.Q(price_amount_rial__gte=0),
                name="catalog_product_price_nonnegative",
            ),
            models.CheckConstraint(
                condition=models.Q(sale_price_amount_rial__isnull=True)
                | models.Q(sale_price_amount_rial__gte=0),
                name="catalog_product_sale_price_nonnegative",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.sku} [{self.public_id}]"


class ProductTranslation(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="translations")
    language_code = models.CharField(max_length=2, choices=LANGUAGES)
    name = models.CharField(max_length=200)
    slug = models.CharField(max_length=200, validators=[slug_validator])
    short_description = models.TextField(blank=True)
    description = models.TextField(blank=True)
    care_summary = models.TextField(blank=True)
    seo_title = models.CharField(max_length=200, blank=True)
    seo_description = models.CharField(max_length=320, blank=True)
    search_text = models.TextField(blank=True, editable=False)

    def save(self, *args, **kwargs):
        self.search_text = normalize_text(
            " ".join([self.name or "", self.short_description or "", self.description or ""])
        )
        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            kwargs["update_fields"] = set(update_fields) | {"search_text"}
        super().save(*args, **kwargs)

    class Meta:
        db_table = "catalog_producttranslation"
        ordering = ["product_id", "language_code"]
        indexes = [
            models.Index(fields=["language_code", "slug"], name="catalog_prodtrans_slug_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["product", "language_code"], name="catalog_prodtrans_product_lang_unique"
            ),
            models.UniqueConstraint(
                fields=["language_code", "slug"], name="catalog_prodtrans_language_slug_unique"
            ),
            models.CheckConstraint(
                condition=models.Q(language_code__in=["fa", "en"]),
                name="catalog_prodtrans_language_valid",
            ),
            models.CheckConstraint(
                condition=~models.Q(slug="") & ~models.Q(name=""),
                name="catalog_prodtrans_required_fields",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.language_code}:{self.slug}"


class AttributeDefinition(models.Model):
    DATA_TEXT = "text"
    DATA_INTEGER = "integer"
    DATA_DECIMAL = "decimal"
    DATA_BOOLEAN = "boolean"
    DATA_MEASUREMENT = "measurement"
    DATA_CHOICE = "choice"
    DATA_MULTI_CHOICE = "multi_choice"
    DATA_TYPE_CHOICES = [
        (DATA_TEXT, "Text"),
        (DATA_INTEGER, "Integer"),
        (DATA_DECIMAL, "Decimal"),
        (DATA_BOOLEAN, "Boolean"),
        (DATA_MEASUREMENT, "Measurement"),
        (DATA_CHOICE, "Choice"),
        (DATA_MULTI_CHOICE, "Multi-choice"),
    ]

    product_type = models.ForeignKey(
        ProductType, on_delete=models.PROTECT, related_name="attribute_definitions"
    )
    key = models.CharField(max_length=64, validators=[key_validator])
    data_type = models.CharField(max_length=16, choices=DATA_TYPE_CHOICES)
    unit = models.CharField(max_length=32, blank=True)
    min_value = models.DecimalField(max_digits=18, decimal_places=4, null=True, blank=True)
    max_value = models.DecimalField(max_digits=18, decimal_places=4, null=True, blank=True)
    is_required = models.BooleanField(default=False)
    is_filterable = models.BooleanField(default=False)
    is_searchable = models.BooleanField(default=False)
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "catalog_attributedefinition"
        ordering = ["sort_order", "id"]
        indexes = [
            models.Index(
                fields=["product_type", "is_filterable", "is_active"],
                name="catalog_attrdef_filter_idx",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["product_type", "key"], name="catalog_attrdef_type_key_unique"
            ),
            models.UniqueConstraint(
                fields=["id", "data_type"], name="catalog_attrdef_id_type_unique"
            ),
            models.UniqueConstraint(
                fields=["id", "product_type"], name="catalog_attrdef_id_producttype_unique"
            ),
            models.CheckConstraint(
                condition=models.Q(
                    data_type__in=[
                        "text",
                        "integer",
                        "decimal",
                        "boolean",
                        "measurement",
                        "choice",
                        "multi_choice",
                    ]
                ),
                name="catalog_attrdef_data_type_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(min_value__isnull=True)
                | models.Q(max_value__isnull=True)
                | models.Q(min_value__lte=models.F("max_value")),
                name="catalog_attrdef_bounds_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.product_type_id}:{self.key}"


class AttributeDefinitionTranslation(models.Model):
    definition = models.ForeignKey(
        AttributeDefinition, on_delete=models.CASCADE, related_name="translations"
    )
    language_code = models.CharField(max_length=2, choices=LANGUAGES)
    label = models.CharField(max_length=160)

    class Meta:
        db_table = "catalog_attributedefinitiontranslation"
        constraints = [
            models.UniqueConstraint(
                fields=["definition", "language_code"],
                name="catalog_attrdeftrans_def_lang_unique",
            ),
            models.CheckConstraint(
                condition=models.Q(language_code__in=["fa", "en"]),
                name="catalog_attrdeftrans_language_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.definition_id}:{self.language_code}"


class AttributeOption(models.Model):
    definition = models.ForeignKey(
        AttributeDefinition, on_delete=models.CASCADE, related_name="options"
    )
    slug = models.CharField(max_length=64, validators=[slug_validator])
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "catalog_attributeoption"
        ordering = ["sort_order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["definition", "slug"], name="catalog_attroption_def_slug_unique"
            ),
            models.UniqueConstraint(
                fields=["definition", "id"], name="catalog_attroption_def_id_unique"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.definition_id}:{self.slug}"


class AttributeOptionTranslation(models.Model):
    option = models.ForeignKey(AttributeOption, on_delete=models.CASCADE, related_name="translations")
    language_code = models.CharField(max_length=2, choices=LANGUAGES)
    label = models.CharField(max_length=160)

    class Meta:
        db_table = "catalog_attributeoptiontranslation"
        constraints = [
            models.UniqueConstraint(
                fields=["option", "language_code"],
                name="catalog_attroptiontrans_opt_lang_unique",
            ),
            models.CheckConstraint(
                condition=models.Q(language_code__in=["fa", "en"]),
                name="catalog_attroptiontrans_language_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.option_id}:{self.language_code}"


class ProductAttributeValue(models.Model):
    """Typed attribute value with copied discriminators (ADR-009).

    Composite foreign keys are added by migration SQL because Django does not
    model composite FKs directly.
    """

    id = models.BigAutoField(primary_key=True)
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="attribute_values")
    definition = models.ForeignKey(
        AttributeDefinition, on_delete=models.PROTECT, related_name="values"
    )
    product_type_id = models.BigIntegerField()
    data_type = models.CharField(max_length=16)
    value_text = models.TextField(null=True, blank=True)  # noqa: DJ001 - typed CHECK requires NULL for non-text
    value_int = models.BigIntegerField(null=True, blank=True)
    value_decimal = models.DecimalField(max_digits=18, decimal_places=4, null=True, blank=True)
    value_bool = models.BooleanField(null=True, blank=True)
    option_id = models.BigIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "catalog_productattributevalue"
        indexes = [
            models.Index(fields=["definition", "value_int"], name="catalog_pav_def_int_idx"),
            models.Index(fields=["definition", "value_decimal"], name="catalog_pav_def_dec_idx"),
            models.Index(
                fields=["definition", "value_text"],
                name="catalog_pav_def_text_idx",
                condition=models.Q(value_text__isnull=False),
            ),
            models.Index(
                fields=["definition", "option_id"],
                name="catalog_pav_def_option_idx",
                condition=models.Q(option_id__isnull=False),
            ),
            models.Index(fields=["product"], name="catalog_pav_product_idx"),
            models.Index(
                fields=["definition", "product_type_id"], name="catalog_pav_def_type_idx"
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["product", "definition"], name="catalog_pav_product_definition_unique"
            ),
            models.UniqueConstraint(
                fields=["id", "definition_id"], name="catalog_pav_id_definition_unique"
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        data_type="text",
                        value_text__isnull=False,
                        value_int__isnull=True,
                        value_decimal__isnull=True,
                        value_bool__isnull=True,
                        option_id__isnull=True,
                    )
                    | models.Q(
                        data_type="integer",
                        value_int__isnull=False,
                        value_text__isnull=True,
                        value_decimal__isnull=True,
                        value_bool__isnull=True,
                        option_id__isnull=True,
                    )
                    | models.Q(
                        data_type="decimal",
                        value_decimal__isnull=False,
                        value_text__isnull=True,
                        value_int__isnull=True,
                        value_bool__isnull=True,
                        option_id__isnull=True,
                    )
                    | models.Q(
                        data_type="boolean",
                        value_bool__isnull=False,
                        value_text__isnull=True,
                        value_int__isnull=True,
                        value_decimal__isnull=True,
                        option_id__isnull=True,
                    )
                    | models.Q(
                        data_type="measurement",
                        value_decimal__isnull=False,
                        value_text__isnull=True,
                        value_int__isnull=True,
                        value_bool__isnull=True,
                        option_id__isnull=True,
                    )
                    | models.Q(
                        data_type="choice",
                        option_id__isnull=False,
                        value_text__isnull=True,
                        value_int__isnull=True,
                        value_decimal__isnull=True,
                        value_bool__isnull=True,
                    )
                    | models.Q(
                        data_type="multi_choice",
                        option_id__isnull=True,
                        value_text__isnull=True,
                        value_int__isnull=True,
                        value_decimal__isnull=True,
                        value_bool__isnull=True,
                    )
                ),
                name="catalog_productattributevalue_typed_value",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.product_id}:{self.definition_id}"


class ProductAttributeChoice(models.Model):
    """Multi-choice selection row. Composite FKs and parent trigger come from SQL."""

    id = models.BigAutoField(primary_key=True)
    value = models.ForeignKey(
        ProductAttributeValue, on_delete=models.CASCADE, related_name="choices"
    )
    definition_id = models.BigIntegerField()
    option_id = models.BigIntegerField()

    class Meta:
        db_table = "catalog_productattributechoice"
        indexes = [
            models.Index(fields=["option_id", "value_id"], name="catalog_pac_option_value_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["value", "option_id"], name="catalog_pac_value_option_unique"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.value_id}:{self.option_id}"


class ProductImage(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="images")
    asset_public_id = models.UUIDField()
    sort_order = models.PositiveIntegerField(default=0)
    is_primary = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.UUIDField(null=True, blank=True)

    class Meta:
        db_table = "catalog_productimage"
        ordering = ["sort_order", "id"]
        indexes = [
            models.Index(fields=["product", "sort_order"], name="catalog_prodimage_order_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["product", "asset_public_id"], name="catalog_prodimage_unique_asset"
            ),
            models.UniqueConstraint(
                fields=["product"],
                condition=models.Q(is_primary=True),
                name="catalog_prodimage_one_primary",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.product_id}:{self.asset_public_id}"


class RelatedProduct(models.Model):
    from_product = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="related_from"
    )
    to_product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="related_to")
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "catalog_relatedproduct"
        ordering = ["sort_order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["from_product", "to_product"], name="catalog_related_unique_pair"
            ),
            models.CheckConstraint(
                condition=~models.Q(from_product=models.F("to_product")),
                name="catalog_related_not_self",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.from_product_id}:{self.to_product_id}"


def validate_slug_value(value: str) -> None:
    try:
        slug_validator(value)
    except ValidationError:
        raise
