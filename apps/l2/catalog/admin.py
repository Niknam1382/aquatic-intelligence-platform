"""Django Admin management for the catalog, routed through catalog services.

All mutations check catalog capabilities, run through transactional services,
and produce audit records. Publication and archive are validated actions, not
free-form status fields.
"""

from __future__ import annotations

from typing import Any

from django import forms
from django.conf import settings
from django.contrib import admin, messages
from django.contrib.admin.options import ActionLocation
from django.core.exceptions import ValidationError as DjangoValidationError
from django.forms.models import BaseInlineFormSet
from django.http import HttpRequest
from django.utils.html import format_html

from apps.l0.core import hooks
from apps.l0.core.errors import AppError
from apps.l0.media import queries as media_queries
from apps.l0.media.validation import MediaValidationError, inspect_image_bytes, sanitize_filename
from apps.l2.catalog import services
from apps.l2.catalog.models import (
    AttributeDefinition,
    AttributeDefinitionTranslation,
    AttributeOption,
    AttributeOptionTranslation,
    Category,
    CategoryTranslation,
    Product,
    ProductAttributeValue,
    ProductImage,
    ProductTranslation,
    ProductType,
)


def _cap(user: Any, capability: str) -> bool:
    return bool(
        getattr(user, "is_active", False)
        and getattr(user, "is_staff", False)
        and hooks.has_capability(user, capability)
    )


class CatalogAdminMixin(admin.ModelAdmin):
    view_capability = "catalog.view"

    def has_module_permission(self, request: HttpRequest) -> bool:
        return _cap(request.user, self.view_capability)

    def has_view_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return _cap(request.user, self.view_capability)

    def has_delete_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False


class RequireDefaultTranslationFormSet(BaseInlineFormSet):
    """Require one Persian translation row when creating a parent object."""

    def clean(self) -> None:
        super().clean()
        if self.instance.pk is not None:
            return
        for form in self.forms:
            cleaned = getattr(form, "cleaned_data", None)
            if not cleaned or cleaned.get("DELETE"):
                continue
            if cleaned.get("language_code") != "fa":
                continue
            values = [
                value
                for key, value in cleaned.items()
                if key not in {"language_code", "id", "DELETE", "category", "product", "definition", "option"}
            ]
            if any(str(value).strip() for value in values):
                return
        raise DjangoValidationError("A complete Persian (fa) translation is required.")


def _finalize_formsets(formsets: Any) -> None:
    """Mark inline formsets as handled for Django admin change messages.

    Catalog saves translations through services in `save_related`, not through
    `BaseInlineFormSet.save()`. Django's admin log builder still reads these
    attributes, so set them to empty lists explicitly.
    """
    iterable = formsets.values() if hasattr(formsets, "values") else formsets
    for formset in iterable:
        if not hasattr(formset, "new_objects"):
            formset.new_objects = []
        if not hasattr(formset, "changed_objects"):
            formset.changed_objects = []
        if not hasattr(formset, "deleted_objects"):
            formset.deleted_objects = []


def _collect_translations(
    formsets: Any,
    model: type[Any],
    field_names: list[str],
) -> dict[str, dict[str, str]]:
    result: dict[str, dict[str, str]] = {}
    iterable = formsets.values() if hasattr(formsets, "values") else formsets
    for formset in iterable:
        if getattr(formset, "model", None) is not model:
            continue
        for form in formset.forms:
            cleaned = getattr(form, "cleaned_data", None)
            if not cleaned or cleaned.get("DELETE"):
                continue
            language = cleaned.get("language_code")
            if not language:
                continue
            values = {name: cleaned.get(name) or "" for name in field_names}
            if not any(str(value).strip() for value in values.values()):
                continue
            result[str(language)] = values
    return result


class CategoryTranslationInline(admin.TabularInline):
    model = CategoryTranslation
    formset = RequireDefaultTranslationFormSet
    extra = 2
    can_delete = False
    fields = ("language_code", "name", "slug", "description", "seo_title", "seo_description")


@admin.register(Category)
class CategoryAdmin(CatalogAdminMixin):
    list_display = ("__str__", "parent", "product_type", "is_active", "sort_order")
    list_filter = ("is_active", "product_type")
    fields = ("parent", "product_type", "sort_order", "is_active")
    inlines = [CategoryTranslationInline]

    def has_add_permission(self, request: HttpRequest) -> bool:
        return _cap(request.user, "catalog.create")

    def has_change_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return _cap(request.user, "catalog.edit")

    def save_model(self, request: HttpRequest, obj: Any, form: Any, change: bool) -> Any:
        # Saving happens in save_related after translations are collected.
        return obj

    def save_related(self, request: HttpRequest, form: Any, formsets: Any, change: bool) -> None:
        translations = _collect_translations(
            formsets,
            CategoryTranslation,
            ["name", "slug", "description", "seo_title", "seo_description"],
        )
        data = form.cleaned_data
        try:
            if change:
                services.update_category(
                    actor=request.user,
                    category=obj_instance(form.instance),
                    parent=data.get("parent"),
                    product_type=data.get("product_type"),
                    sort_order=data.get("sort_order") or 0,
                    is_active=bool(data.get("is_active")),
                    translations=translations,
                )
            else:
                created = services.create_category(
                    actor=request.user,
                    translations=translations,
                    parent=data.get("parent"),
                    product_type=data.get("product_type"),
                    sort_order=data.get("sort_order") or 0,
                    is_active=bool(data.get("is_active")),
                )
                _copy_pk(form.instance, created)
        except AppError as exc:
            messages.error(request, exc.message)
        finally:
            _finalize_formsets(formsets)


def obj_instance(instance: Any) -> Any:
    """Reload a saved model instance so services lock the current row."""
    return instance.__class__.objects.get(pk=instance.pk)


class ProductTranslationInline(admin.TabularInline):
    model = ProductTranslation
    formset = RequireDefaultTranslationFormSet
    extra = 2
    can_delete = False
    fields = (
        "language_code",
        "name",
        "slug",
        "short_description",
        "description",
        "care_summary",
        "seo_title",
        "seo_description",
    )


def _copy_pk(target: Any, source: Any) -> None:
    target.pk = source.pk
    target._state.adding = False
    target._state.db = "default"
    if hasattr(source, "public_id"):
        target.public_id = source.public_id


@admin.register(Product)
class ProductAdmin(CatalogAdminMixin):
    list_display = ("sku", "product_type", "category", "sale_status", "version", "updated_at")
    list_filter = ("sale_status", "product_type")
    search_fields = ("sku",)
    fields = ("sku", "product_type", "category", "primary_species_ref")
    readonly_fields = ("sale_status", "published_at", "version", "created_at", "updated_at")
    inlines = [ProductTranslationInline]
    actions = ["publish_selected", "unpublish_selected", "archive_selected"]

    def has_add_permission(self, request: HttpRequest) -> bool:
        return _cap(request.user, "catalog.create")

    def has_change_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return _cap(request.user, "catalog.edit")

    def get_actions(
        self,
        request: HttpRequest,
        action_location: ActionLocation = ActionLocation.CHANGE_LIST,
    ) -> dict[str, Any]:
        actions = super().get_actions(request, action_location)
        if not _cap(request.user, "catalog.publish"):
            actions.pop("publish_selected", None)
            actions.pop("unpublish_selected", None)
        if not _cap(request.user, "catalog.archive"):
            actions.pop("archive_selected", None)
        return actions

    def save_model(self, request: HttpRequest, obj: Any, form: Any, change: bool) -> Any:
        return obj

    def save_related(self, request: HttpRequest, form: Any, formsets: Any, change: bool) -> None:
        translations = _collect_translations(
            formsets,
            ProductTranslation,
            [
                "name",
                "slug",
                "short_description",
                "description",
                "care_summary",
                "seo_title",
                "seo_description",
            ],
        )
        data = form.cleaned_data
        try:
            if change:
                services.update_product(
                    actor=request.user,
                    product=obj_instance(form.instance),
                    sku=data.get("sku"),
                    product_type=data.get("product_type"),
                    category=data.get("category"),
                    primary_species_ref=data.get("primary_species_ref"),
                )
                for language, values in translations.items():
                    services.upsert_product_translation(
                        actor=request.user,
                        product=obj_instance(form.instance),
                        language=language,
                        **values,
                    )
            else:
                created = services.create_product(
                    actor=request.user,
                    sku=data.get("sku") or "",
                    product_type=data.get("product_type"),
                    category=data.get("category"),
                    primary_species_ref=data.get("primary_species_ref"),
                )
                for language, values in translations.items():
                    services.upsert_product_translation(
                        actor=request.user, product=created, language=language, **values
                    )
                _copy_pk(form.instance, created)
        except AppError as exc:
            messages.error(request, exc.message)
        finally:
            _finalize_formsets(formsets)

    def _require_action_capability(self, request: HttpRequest, capability: str) -> bool:
        if not _cap(request.user, capability):
            self.message_user(request, "You do not have permission for this action.", level=messages.ERROR)
            return False
        return True

    @admin.action(description="Publish selected products (validated)")
    def publish_selected(self, request: HttpRequest, queryset: Any) -> None:
        if not self._require_action_capability(request, "catalog.publish"):
            return
        published = 0
        errors: list[str] = []
        for product in queryset:
            try:
                services.publish_product(actor=request.user, product=product, reason="Admin publish action")
                published += 1
            except AppError as exc:
                errors.append(f"{product.sku}: {exc.message}")
        if published:
            self.message_user(request, f"Published {published} product(s).", level=messages.SUCCESS)
        for error in errors:
            self.message_user(request, error, level=messages.ERROR)

    @admin.action(description="Unpublish selected products")
    def unpublish_selected(self, request: HttpRequest, queryset: Any) -> None:
        if not self._require_action_capability(request, "catalog.publish"):
            return
        changed = 0
        errors: list[str] = []
        for product in queryset:
            try:
                services.unpublish_product(
                    actor=request.user, product=product, reason="Admin unpublish action"
                )
                changed += 1
            except AppError as exc:
                errors.append(f"{product.sku}: {exc.message}")
        if changed:
            self.message_user(request, f"Unpublished {changed} product(s).", level=messages.SUCCESS)
        for error in errors:
            self.message_user(request, error, level=messages.ERROR)

    @admin.action(description="Archive selected products")
    def archive_selected(self, request: HttpRequest, queryset: Any) -> None:
        if not self._require_action_capability(request, "catalog.archive"):
            return
        changed = 0
        errors: list[str] = []
        for product in queryset:
            try:
                services.archive_product(
                    actor=request.user, product=product, reason="Admin archive action"
                )
                changed += 1
            except AppError as exc:
                errors.append(f"{product.sku}: {exc.message}")
        if changed:
            self.message_user(request, f"Archived {changed} product(s).", level=messages.SUCCESS)
        for error in errors:
            self.message_user(request, error, level=messages.ERROR)


@admin.register(ProductType)
class ProductTypeAdmin(CatalogAdminMixin):
    list_display = ("code", "name", "is_active", "sort_order")

    def has_add_permission(self, request: HttpRequest) -> bool:
        return _cap(request.user, "catalog.attributes.manage")

    def has_change_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return _cap(request.user, "catalog.attributes.manage")

    def save_model(self, request: HttpRequest, obj: Any, form: Any, change: bool) -> Any:
        if not change:
            created = services.create_product_type(
                actor=request.user,
                code=obj.code,
                name=obj.name,
                description=obj.description,
                sort_order=obj.sort_order,
                is_active=obj.is_active,
            )
            _copy_pk(obj, created)
        else:
            existing = ProductType.objects.get(pk=obj.pk)
            existing.name = obj.name
            existing.description = obj.description
            existing.sort_order = obj.sort_order
            existing.is_active = obj.is_active
            existing.save()
        return obj


class AttributeDefinitionTranslationInline(admin.TabularInline):
    model = AttributeDefinitionTranslation
    formset = RequireDefaultTranslationFormSet
    extra = 2
    can_delete = False
    fields = ("language_code", "label")


@admin.register(AttributeDefinition)
class AttributeDefinitionAdmin(CatalogAdminMixin):
    list_display = ("key", "product_type", "data_type", "unit", "is_required", "is_filterable", "is_active")
    list_filter = ("product_type", "data_type", "is_active", "is_filterable")
    fields = (
        "product_type",
        "key",
        "data_type",
        "unit",
        "min_value",
        "max_value",
        "is_required",
        "is_filterable",
        "is_searchable",
        "sort_order",
        "is_active",
    )
    inlines = [AttributeDefinitionTranslationInline]

    def has_add_permission(self, request: HttpRequest) -> bool:
        return _cap(request.user, "catalog.attributes.manage")

    def has_change_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return _cap(request.user, "catalog.attributes.manage")

    def save_model(self, request: HttpRequest, obj: Any, form: Any, change: bool) -> Any:
        return obj

    def save_related(self, request: HttpRequest, form: Any, formsets: Any, change: bool) -> None:
        translations = _collect_translations(formsets, AttributeDefinitionTranslation, ["label"])
        data = form.cleaned_data
        try:
            if change:
                services.update_attribute_definition(
                    actor=request.user,
                    definition=AttributeDefinition.objects.get(pk=form.instance.pk),
                    key=data.get("key"),
                    data_type=data.get("data_type"),
                    translations=translations or None,
                    unit=data.get("unit"),
                    min_value=data.get("min_value"),
                    max_value=data.get("max_value"),
                    is_required=bool(data.get("is_required")),
                    is_filterable=bool(data.get("is_filterable")),
                    is_searchable=bool(data.get("is_searchable")),
                    sort_order=data.get("sort_order") or 0,
                    is_active=bool(data.get("is_active")),
                )
            else:
                created = services.create_attribute_definition(
                    actor=request.user,
                    product_type=data.get("product_type"),
                    key=data.get("key") or "",
                    data_type=data.get("data_type") or "",
                    translations=translations,
                    unit=data.get("unit") or "",
                    min_value=data.get("min_value"),
                    max_value=data.get("max_value"),
                    is_required=bool(data.get("is_required")),
                    is_filterable=bool(data.get("is_filterable")),
                    is_searchable=bool(data.get("is_searchable")),
                    sort_order=data.get("sort_order") or 0,
                    is_active=bool(data.get("is_active")),
                )
                _copy_pk(form.instance, created)
        except AppError as exc:
            messages.error(request, exc.message)
        finally:
            _finalize_formsets(formsets)


class AttributeOptionTranslationInline(admin.TabularInline):
    model = AttributeOptionTranslation
    formset = RequireDefaultTranslationFormSet
    extra = 2
    can_delete = False
    fields = ("language_code", "label")


@admin.register(AttributeOption)
class AttributeOptionAdmin(CatalogAdminMixin):
    list_display = ("slug", "definition", "sort_order", "is_active")
    list_filter = ("is_active", "definition__product_type")
    fields = ("definition", "slug", "sort_order", "is_active")
    inlines = [AttributeOptionTranslationInline]

    def has_add_permission(self, request: HttpRequest) -> bool:
        return _cap(request.user, "catalog.attributes.manage")

    def has_change_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return _cap(request.user, "catalog.attributes.manage")

    def save_model(self, request: HttpRequest, obj: Any, form: Any, change: bool) -> Any:
        return obj

    def save_related(self, request: HttpRequest, form: Any, formsets: Any, change: bool) -> None:
        translations = _collect_translations(formsets, AttributeOptionTranslation, ["label"])
        data = form.cleaned_data
        try:
            if change:
                services.update_attribute_option(
                    actor=request.user,
                    option=AttributeOption.objects.get(pk=form.instance.pk),
                    translations=translations or None,
                    sort_order=data.get("sort_order") or 0,
                    is_active=bool(data.get("is_active")),
                )
            else:
                created = services.create_attribute_option(
                    actor=request.user,
                    definition=data.get("definition"),
                    slug=data.get("slug") or "",
                    translations=translations,
                    sort_order=data.get("sort_order") or 0,
                    is_active=bool(data.get("is_active")),
                )
                _copy_pk(form.instance, created)
        except AppError as exc:
            messages.error(request, exc.message)
        finally:
            _finalize_formsets(formsets)


def _raw_value(instance: ProductAttributeValue) -> str:
    if instance.data_type == AttributeDefinition.DATA_TEXT:
        return instance.value_text or ""
    if instance.data_type == AttributeDefinition.DATA_INTEGER:
        return "" if instance.value_int is None else str(instance.value_int)
    if instance.data_type in {
        AttributeDefinition.DATA_DECIMAL,
        AttributeDefinition.DATA_MEASUREMENT,
    }:
        return "" if instance.value_decimal is None else str(instance.value_decimal)
    if instance.data_type == AttributeDefinition.DATA_BOOLEAN:
        return "" if instance.value_bool is None else ("true" if instance.value_bool else "false")
    if instance.data_type == AttributeDefinition.DATA_CHOICE:
        if instance.option_id:
            option = AttributeOption.objects.filter(pk=instance.option_id).first()
            return option.slug if option else ""
        return ""
    slugs = list(
        AttributeOption.objects.filter(
            id__in=instance.choices.values_list("option_id", flat=True)
        ).values_list("slug", flat=True)
    )
    return ", ".join(slugs)


class ProductAttributeValueAdminForm(forms.ModelForm):
    product = forms.ModelChoiceField(queryset=Product.objects.order_by("sku"))
    definition = forms.ModelChoiceField(
        queryset=AttributeDefinition.objects.order_by("product_type__code", "key")
    )
    value = forms.CharField(
        required=False,
        help_text="Choice: option slug. Multi-choice: comma-separated slugs. Boolean: true/false.",
    )

    class Meta:
        model = ProductAttributeValue
        fields = ()

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        if self.initial.get("value") is None:
            self.fields["value"].initial = ""

    def _post_clean(self) -> None:
        # Validation happens through catalog.services, not model full_clean on a
        # partially constructed row without copied discriminators.
        return None

    def save_m2m(self) -> None:
        # No many-to-many fields on this admin form; Django admin calls
        # save_m2m() during save_related().
        return None

    def clean(self) -> dict[str, Any]:
        cleaned = super().clean() or {}
        product = cleaned.get("product")
        definition = cleaned.get("definition")
        raw_value = cleaned.get("value", "")
        if product is not None and definition is not None:
            if definition.product_type_id != product.product_type_id:
                self.add_error("definition", "Attribute definition does not apply to this product's type.")
            elif not definition.is_active:
                self.add_error("definition", "Attribute definition is inactive.")
            elif product.sale_status == Product.SALE_ARCHIVED:
                self.add_error("product", "Archived products cannot be edited.")
            else:
                try:
                    services._parse_attribute_value(definition, raw_value)
                except AppError as exc:
                    self.add_error("value", exc.message)
        return cleaned


@admin.register(ProductAttributeValue)
class ProductAttributeValueAdmin(CatalogAdminMixin):
    form = ProductAttributeValueAdminForm
    list_display = ("product", "definition", "data_type", "value_preview", "updated_at")
    list_filter = ("data_type", "definition__product_type")
    search_fields = ("product__sku",)

    def has_add_permission(self, request: HttpRequest) -> bool:
        return _cap(request.user, "catalog.edit")

    def has_change_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return _cap(request.user, "catalog.edit")

    def get_changeform_initial_data(self, request: HttpRequest) -> dict[str, Any]:
        initial = super().get_changeform_initial_data(request)
        product_id = request.GET.get("product")
        if product_id and product_id.isdigit():
            initial["product"] = product_id
        return initial

    def get_form(self, request: HttpRequest, obj: Any = None, change: bool = False, **kwargs: Any) -> Any:
        if obj is not None:
            initial = dict(kwargs.get("initial") or {})
            initial.update(
                {
                    "product": obj.product_id,
                    "definition": obj.definition_id,
                    "value": _raw_value(obj),
                }
            )
            kwargs["initial"] = initial
        return super().get_form(request, obj, change, **kwargs)

    def save_form(self, request: HttpRequest, form: Any, change: bool) -> Any:
        instance = ProductAttributeValue()
        instance.product = form.cleaned_data["product"]
        instance.definition = form.cleaned_data["definition"]
        return instance

    def save_model(self, request: HttpRequest, obj: Any, form: Any, change: bool) -> Any:
        try:
            saved = services.set_attribute_value(
                actor=request.user,
                product=form.cleaned_data["product"],
                definition=form.cleaned_data["definition"],
                value=form.cleaned_data["value"],
            )
            _copy_pk(obj, saved)
        except AppError as exc:
            messages.error(request, exc.message)
        return obj

    @admin.display(description="Value")
    def value_preview(self, obj: ProductAttributeValue) -> str:
        return _raw_value(obj)


class ProductImageAdminForm(forms.ModelForm):
    upload = forms.FileField(required=False, help_text="PNG, JPEG, WebP, or GIF. SVG is rejected.")
    alt_fa = forms.CharField(required=False, max_length=255)
    alt_en = forms.CharField(required=False, max_length=255)
    caption_fa = forms.CharField(required=False, max_length=500)
    caption_en = forms.CharField(required=False, max_length=500)

    class Meta:
        model = ProductImage
        fields = ("product", "sort_order", "is_primary")

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        if self.instance.pk is None:
            self.fields["upload"].required = True

    def clean_upload(self) -> Any:
        uploaded = self.cleaned_data.get("upload")
        if not uploaded:
            return uploaded
        limit = int(getattr(settings, "AIP_MEDIA_MAX_UPLOAD_BYTES", 5 * 1024 * 1024))
        try:
            data = uploaded.read(limit + 1)
            uploaded.seek(0)
            sanitize_filename(getattr(uploaded, "name", "upload"))
            inspect_image_bytes(data)
        except MediaValidationError as exc:
            raise DjangoValidationError(str(exc)) from exc
        if len(data) > limit:
            raise DjangoValidationError("Uploaded file is too large.")
        return uploaded

    def clean(self) -> dict[str, Any]:
        cleaned = super().clean() or {}
        product = cleaned.get("product")
        if product is not None and product.sale_status == Product.SALE_ARCHIVED:
            self.add_error("product", "Archived products cannot be edited.")
        return cleaned


@admin.register(ProductImage)
class ProductImageAdmin(CatalogAdminMixin):
    form = ProductImageAdminForm
    list_display = ("product", "asset_public_id", "sort_order", "is_primary", "created_at")
    list_filter = ("is_primary",)
    search_fields = ("product__sku",)
    view_capability = "catalog.view"

    def has_add_permission(self, request: HttpRequest) -> bool:
        return _cap(request.user, "catalog.media.manage")

    def has_change_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return _cap(request.user, "catalog.media.manage")

    def get_form(self, request: HttpRequest, obj: Any = None, change: bool = False, **kwargs: Any) -> Any:
        if obj is not None:
            initial = dict(kwargs.get("initial") or {})
            asset = media_queries.get_asset(obj.asset_public_id)
            if asset is not None:
                translations = media_queries.translations_for(asset)
                fa = translations.get("fa")
                en = translations.get("en")
                initial.update(
                    {
                        "alt_fa": fa.alt_text if fa else "",
                        "caption_fa": fa.caption if fa else "",
                        "alt_en": en.alt_text if en else "",
                        "caption_en": en.caption if en else "",
                    }
                )
            kwargs["initial"] = initial
        return super().get_form(request, obj, change, **kwargs)

    def save_model(self, request: HttpRequest, obj: Any, form: Any, change: bool) -> Any:
        data = form.cleaned_data
        try:
            if change:
                existing = ProductImage.objects.get(pk=form.instance.pk)
                saved = services.update_product_image(
                    actor=request.user,
                    image=existing,
                    alt_fa=data.get("alt_fa") or "",
                    alt_en=data.get("alt_en") or "",
                    caption_fa=data.get("caption_fa") or "",
                    caption_en=data.get("caption_en") or "",
                    sort_order=data.get("sort_order") or 0,
                    is_primary=bool(data.get("is_primary")),
                )
            else:
                saved = services.attach_product_image(
                    actor=request.user,
                    product=data.get("product"),
                    uploaded_file=data.get("upload"),
                    alt_fa=data.get("alt_fa") or "",
                    alt_en=data.get("alt_en") or "",
                    caption_fa=data.get("caption_fa") or "",
                    caption_en=data.get("caption_en") or "",
                    sort_order=data.get("sort_order") if data.get("sort_order") else None,
                    is_primary=bool(data.get("is_primary")),
                )
            _copy_pk(obj, saved)
        except AppError as exc:
            messages.error(request, exc.message)
        return obj

    @admin.display(description="Asset")
    def asset_preview(self, obj: ProductImage) -> Any:
        asset = media_queries.get_asset(obj.asset_public_id)
        if asset is None:
            return obj.asset_public_id
        return format_html(
            '<a href="/media/assets/{}/">{}</a>',
            asset.public_id,
            asset.original_filename,
        )
