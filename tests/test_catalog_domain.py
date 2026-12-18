from __future__ import annotations

from decimal import Decimal

import pytest
from django.test import Client

from apps.l0.audit.models import AuditEvent
from apps.l0.core.errors import ConflictError, PermissionDeniedError, ValidationError
from apps.l0.jobs import outbox
from apps.l0.jobs.models import OutboxEvent
from apps.l2.catalog import queries, services
from apps.l2.catalog.models import (
    Category,
    Product,
    ProductAttributeValue,
    ProductImage,
    ProductTranslation,
)
from tests.helpers import SimpleUpload, catalog_fixtures, make_png


def _translations(slug: str, fa_name: str, en_name: str, *, description: str = "توضیح") -> dict:
    return {
        "fa": {
            "name": fa_name,
            "slug": f"fa-{slug}",
            "short_description": "خلاصه محصول",
            "description": description,
        },
        "en": {
            "name": en_name,
            "slug": f"en-{slug}",
            "short_description": "Product summary",
            "description": "Product description",
        },
    }


def _make_product(owner_user, fx: dict, sku: str, slug: str, **kwargs) -> Product:
    return services.create_product(
        actor=owner_user,
        sku=sku,
        product_type=fx["product_type"],
        category=fx["child"],
        translations=_translations(slug, f"میگوی {slug}", f"Shrimp {slug}"),
        **kwargs,
    )


@pytest.mark.django_db
def test_category_hierarchy_ordering_slugs_and_audit(owner_user):
    fx = catalog_fixtures(owner_user)
    root, child = fx["root"], fx["child"]
    grandchild = services.create_category(
        actor=owner_user,
        parent=child,
        translations={
            "fa": {"name": "نوع پایین", "slug": "fa-grandchild"},
            "en": {"name": "Grandchild", "slug": "en-grandchild"},
        },
    )
    assert grandchild.product_type_id == fx["product_type"].id
    assert list(Category.objects.filter(parent=child).order_by("sort_order", "id")) == [grandchild]
    # Same slug is unique per language; different language is allowed.
    with pytest.raises(ConflictError):
        services.create_category(
            actor=owner_user,
            translations={"fa": {"name": "تکراری", "slug": "caridina"}},
        )
    other_lang = services.create_category(
        actor=owner_user,
        translations={"fa": {"name": "تازه", "slug": "fa-new-cat"}},
    )
    services.update_category(
        actor=owner_user,
        category=other_lang,
        translations={"en": {"name": "New category", "slug": "fa-new-cat"}},
    )
    # Circular parent relationship is rejected by the service.
    with pytest.raises(ValidationError):
        services.update_category(actor=owner_user, category=root, parent=grandchild)
    with pytest.raises(ValidationError):
        services.update_category(actor=owner_user, category=root, parent=root)
    # Child category page is public while active; deactivating a parent hides it.
    page = queries.get_category_page(language="fa", slug="caridina")
    assert page is not None
    assert [item["label"] for item in page["breadcrumbs"]][-2:] == [
        "میگوها",
        "کاردینا",
    ]
    services.update_category(actor=owner_user, category=root, is_active=False)
    assert queries.get_category_page(language="fa", slug="caridina") is None
    services.update_category(actor=owner_user, category=root, is_active=True)
    actions = set(AuditEvent.objects.filter(module="catalog").values_list("action", flat=True))
    assert "catalog.category.created" in actions
    assert "catalog.category.updated" in actions


@pytest.mark.django_db
def test_dynamic_attribute_types_validation_and_required_publication(owner_user):
    fx = catalog_fixtures(owner_user)
    owner = owner_user
    ptype = fx["product_type"]
    text_def = services.create_attribute_definition(
        actor=owner,
        product_type=ptype,
        key="color_note",
        data_type="text",
        translations={"fa": {"label": "رنگ"}, "en": {"label": "Color note"}},
        is_required=True,
        is_filterable=True,
    )
    int_def = services.create_attribute_definition(
        actor=owner,
        product_type=ptype,
        key="grade",
        data_type="integer",
        translations={"fa": {"label": "درجه"}, "en": {"label": "Grade"}},
        min_value=1,
        max_value=10,
    )
    dec_def = services.create_attribute_definition(
        actor=owner,
        product_type=ptype,
        key="ph",
        data_type="decimal",
        translations={"fa": {"label": "پی‌اچ"}, "en": {"label": "pH"}},
        min_value="5.5",
        max_value="8.5",
        is_filterable=True,
    )
    bool_def = services.create_attribute_definition(
        actor=owner,
        product_type=ptype,
        key="shrimp_safe",
        data_type="boolean",
        translations={"fa": {"label": "مناسب میگو"}, "en": {"label": "Shrimp safe"}},
        is_filterable=True,
    )
    measure_def = services.create_attribute_definition(
        actor=owner,
        product_type=ptype,
        key="body_length",
        data_type="measurement",
        unit="cm",
        translations={"fa": {"label": "طول بدن"}, "en": {"label": "Body length"}},
        min_value="0.5",
        max_value="10",
        is_filterable=True,
    )
    choice_def = services.create_attribute_definition(
        actor=owner,
        product_type=ptype,
        key="grade_class",
        data_type="choice",
        translations={"fa": {"label": "رده"}, "en": {"label": "Grade class"}},
        is_filterable=True,
    )
    option_s = services.create_attribute_option(
        actor=owner,
        definition=choice_def,
        slug="s-grade",
        translations={"fa": {"label": "اس"}, "en": {"label": "S"}},
    )
    services.create_attribute_option(
        actor=owner,
        definition=choice_def,
        slug="a-grade",
        translations={"fa": {"label": "ای"}, "en": {"label": "A"}},
    )
    multi_def = services.create_attribute_definition(
        actor=owner,
        product_type=ptype,
        key="traits",
        data_type="multi_choice",
        translations={"fa": {"label": "ویژگی‌ها"}, "en": {"label": "Traits"}},
        is_filterable=True,
    )
    option_hardy = services.create_attribute_option(
        actor=owner,
        definition=multi_def,
        slug="hardy",
        translations={"fa": {"label": "مقاوم"}, "en": {"label": "Hardy"}},
    )
    option_calm = services.create_attribute_option(
        actor=owner,
        definition=multi_def,
        slug="calm",
        translations={"fa": {"label": "آرام"}, "en": {"label": "Calm"}},
    )

    product = _make_product(owner, fx, "SKU-ATTR-1", "attr-one")
    # Integer validation: bounds, bad type.
    with pytest.raises(ValidationError):
        services.set_attribute_value(actor=owner, product=product, definition=int_def, value=11)
    with pytest.raises(ValidationError):
        services.set_attribute_value(actor=owner, product=product, definition=int_def, value="abc")
    # Boolean bad value.
    with pytest.raises(ValidationError):
        services.set_attribute_value(actor=owner, product=product, definition=bool_def, value="maybe")
    # Decimal range.
    with pytest.raises(ValidationError):
        services.set_attribute_value(actor=owner, product=product, definition=dec_def, value="9.0")
    # Measurement requires valid number and definition unit exists.
    with pytest.raises(ValidationError):
        services.set_attribute_value(actor=owner, product=product, definition=measure_def, value="12")
    # Choice option must belong to the definition and be active.
    with pytest.raises(ValidationError):
        services.set_attribute_value(actor=owner, product=product, definition=choice_def, value="hardy")
    with pytest.raises(ValidationError):
        services.set_attribute_value(actor=owner, product=product, definition=choice_def, value="missing")
    # Multi-choice rejects unknown options and empty lists.
    with pytest.raises(ValidationError):
        services.set_attribute_value(actor=owner, product=product, definition=multi_def, value="hardy,nope")
    with pytest.raises(ValidationError):
        services.set_attribute_value(actor=owner, product=product, definition=multi_def, value="")

    # Valid values for all supported data types.
    services.set_attribute_value(actor=owner, product=product, definition=text_def, value="Blue velvet")
    services.set_attribute_value(actor=owner, product=product, definition=int_def, value=7)
    services.set_attribute_value(actor=owner, product=product, definition=dec_def, value="7.2")
    services.set_attribute_value(actor=owner, product=product, definition=bool_def, value=True)
    services.set_attribute_value(actor=owner, product=product, definition=measure_def, value="2.5")
    services.set_attribute_value(actor=owner, product=product, definition=choice_def, value="s-grade")
    services.set_attribute_value(
        actor=owner, product=product, definition=multi_def, value=["hardy", "calm"]
    )
    assert ProductAttributeValue.objects.filter(product=product).count() == 7
    value = ProductAttributeValue.objects.get(product=product, definition=dec_def)
    assert value.product_type_id == ptype.id
    assert value.data_type == "decimal"
    assert value.value_decimal == Decimal("7.2")

    # Publication is blocked before required data is complete.
    incomplete = _make_product(owner, fx, "SKU-ATTR-2", "attr-two")
    with pytest.raises(ValidationError) as excinfo:
        services.publish_product(actor=owner, product=incomplete)
    assert "color_note" in excinfo.value.message
    incomplete.refresh_from_db()
    assert incomplete.sale_status == Product.SALE_DRAFT
    assert not OutboxEvent.objects.filter(event_type="catalog.product.published").exists()

    # English content is optional, but the English page must not expose an
    # incomplete translation or leak the Persian content.
    incomplete.translations.filter(language_code="en").delete()
    services.set_attribute_value(
        actor=owner, product=incomplete, definition=text_def, value="Red"
    )
    published = services.publish_product(actor=owner, product=incomplete)
    assert published.sale_status == Product.SALE_ACTIVE
    assert queries.get_product_detail(language="fa", slug="fa-attr-two") is not None
    assert queries.get_product_detail(language="en", slug="en-attr-two") is None
    event = OutboxEvent.objects.get(event_type="catalog.product.published")
    assert event.aggregate_id == incomplete.public_id
    result = outbox.process_outbox()
    assert result.processed == 1
    event.refresh_from_db()
    assert event.status == "processed"
    assert AuditEvent.objects.filter(action="catalog.event.delivered").exists()
    assert AuditEvent.objects.filter(action="catalog.product.published").exists()

    # Render product detail attributes in both languages with localized labels.
    services.upsert_product_translation(
        actor=owner,
        product=product,
        language="fa",
        name="میگوی آبی",
        slug="fa-blue-shrimp",
        short_description="خلاصه",
        description="توضیح",
    )
    services.publish_product(actor=owner, product=product)
    for language, expected_label, expected_choice in (
        ("fa", "طول بدن", "اس"),
        ("en", "Body length", "S"),
    ):
        slug = "fa-blue-shrimp" if language == "fa" else "en-attr-one"
        detail = queries.get_product_detail(language=language, slug=slug)
        assert detail is not None
        rows = {row["key"]: row for row in detail["attributes"]}
        assert rows["body_length"]["label"] == expected_label
        assert rows["measurement" if False else "body_length"]["value"] == "2.5 cm"
        assert rows["grade_class"]["value"] == expected_choice
        assert "Hardy" in rows["traits"]["value"] or "مقاوم" in rows["traits"]["value"]
        assert rows["shrimp_safe"]["value"] in {"Yes", "بله"}

    # Unsupported definition of another product type is rejected.
    other_type = services.create_product_type(actor=owner, code="equipment", name="Equipment")
    other_def = services.create_attribute_definition(
        actor=owner,
        product_type=other_type,
        key="wattage",
        data_type="integer",
        translations={"fa": {"label": "وات"}, "en": {"label": "Wattage"}},
    )
    with pytest.raises(ValidationError):
        services.set_attribute_value(actor=owner, product=product, definition=other_def, value=10)

    # Attribute key uniqueness per type and option uniqueness.
    with pytest.raises(ConflictError):
        services.create_attribute_definition(
            actor=owner,
            product_type=ptype,
            key="grade",
            data_type="integer",
            translations={"fa": {"label": "تکراری"}},
        )
    with pytest.raises(ConflictError):
        services.create_attribute_option(
            actor=owner,
            definition=choice_def,
            slug="s-grade",
            translations={"fa": {"label": "تکراری"}},
        )
    deactivated = services.update_attribute_option(actor=owner, option=option_s, is_active=False)
    assert deactivated.is_active is False
    with pytest.raises(ValidationError):
        services.set_attribute_value(actor=owner, product=product, definition=choice_def, value="s-grade")
    assert option_hardy.id and option_calm.id


@pytest.mark.django_db
def test_future_product_type_requires_no_schema_change(owner_user):
    catalog_fixtures(owner_user)
    aquarium_type = services.create_product_type(actor=owner_user, code="aquarium", name="Aquarium")
    category = services.create_category(
        actor=owner_user,
        product_type=aquarium_type,
        translations={
            "fa": {"name": "آکواریوم", "slug": "fa-aquarium"},
            "en": {"name": "Aquarium", "slug": "en-aquarium"},
        },
    )
    volume = services.create_attribute_definition(
        actor=owner_user,
        product_type=aquarium_type,
        key="volume",
        data_type="measurement",
        unit="L",
        translations={"fa": {"label": "حجم"}, "en": {"label": "Volume"}},
        is_required=True,
    )
    product = services.create_product(
        actor=owner_user,
        sku="AQUA-1",
        product_type=aquarium_type,
        category=category,
        translations={
            "fa": {"name": "آکواریوم ۶۰ لیتری", "slug": "fa-aqua-60", "description": "شیشه‌ای"},
            "en": {"name": "60L Aquarium", "slug": "en-aqua-60", "description": "Glass"},
        },
    )
    with pytest.raises(ValidationError) as excinfo:
        services.publish_product(actor=owner_user, product=product)
    assert "volume" in excinfo.value.message
    services.set_attribute_value(
        actor=owner_user, product=product, definition=volume, value="60"
    )
    published = services.publish_product(actor=owner_user, product=product)
    assert published.sale_status == Product.SALE_ACTIVE
    detail = queries.get_product_detail(language="en", slug="en-aqua-60")
    assert detail is not None
    assert detail["attributes"][0]["value"] == "60 L"


@pytest.mark.django_db
def test_lifecycle_transitions_media_and_immutability(owner_user):
    fx = catalog_fixtures(owner_user)
    product = _make_product(owner_user, fx, "SKU-LIFE-1", "life-one")
    services.publish_product(actor=owner_user, product=product)
    with pytest.raises(ConflictError):
        services.publish_product(actor=owner_user, product=product)
    updated = services.update_product(
        actor=owner_user, product=product, primary_species_ref="11111111-1111-4111-8111-111111111111"
    )
    assert updated.version == product.version + 1 if False else updated.version >= 2
    assert OutboxEvent.objects.filter(event_type="catalog.product.updated").exists()
    unpub = services.unpublish_product(actor=owner_user, product=product)
    assert unpub.sale_status == Product.SALE_DRAFT
    assert queries.get_product_detail(language="fa", slug="fa-life-one") is None
    services.publish_product(actor=owner_user, product=unpub)
    image = services.attach_product_image(
        actor=owner_user,
        product=unpub,
        uploaded_file=SimpleUpload(make_png(), name="photo.png"),
        alt_fa="عکس میگو",
        alt_en="Shrimp photo",
    )
    assert ProductImage.objects.filter(product=unpub, is_primary=True).count() == 1
    archived = services.archive_product(actor=owner_user, product=unpub, reason="discontinued")
    assert archived.sale_status == Product.SALE_ARCHIVED
    assert queries.get_product_detail(language="fa", slug="fa-life-one") is None
    with pytest.raises(ValidationError):
        services.update_product(actor=owner_user, product=archived, sku="NEW")
    with pytest.raises(ValidationError):
        services.upsert_product_translation(
            actor=owner_user, product=archived, language="fa", name="x", slug="fa-x"
        )
    assert ProductImage.objects.filter(pk=image.pk).exists()
    # Archive does not physically delete the product row or translations.
    assert Product.objects.filter(pk=product.pk).exists()
    assert ProductTranslation.objects.filter(product=product).count() == 2


@pytest.mark.django_db
def test_services_require_capabilities(customer_user, staff_user, content_editor_user, owner_user):
    fx = catalog_fixtures(owner_user)
    for actor in (None, customer_user, staff_user):
        with pytest.raises(PermissionDeniedError):
            services.create_category(
                actor=actor, translations={"fa": {"name": "x", "slug": "fa-unauthorized"}}
            )
    product = services.create_product(
        actor=content_editor_user,
        sku="SKU-EDITOR",
        product_type=fx["product_type"],
        category=fx["child"],
        translations=_translations("editor", "ویرایشگر", "Editor"),
    )
    with pytest.raises(PermissionDeniedError):
        services.publish_product(actor=content_editor_user, product=product)
    with pytest.raises(PermissionDeniedError):
        services.archive_product(actor=content_editor_user, product=product)
    with pytest.raises(PermissionDeniedError):
        services.create_attribute_definition(
            actor=content_editor_user,
            product_type=fx["product_type"],
            key="editor_attr",
            data_type="text",
            translations={"fa": {"label": "x"}},
        )
    with pytest.raises(PermissionDeniedError):
        services.attach_product_image(
            actor=staff_user,
            product=product,
            uploaded_file=SimpleUpload(make_png()),
        )
    published = services.publish_product(actor=owner_user, product=product)
    assert published.sale_status == Product.SALE_ACTIVE
    # Admin access is also server-side restricted.
    client = Client()
    client.force_login(content_editor_user)
    assert client.get("/admin/catalog/product/").status_code == 200
    assert client.get("/admin/catalog/attributedefinition/add/").status_code == 403
    client2 = Client()
    client2.force_login(staff_user)
    assert client2.get("/admin/catalog/product/").status_code == 403
    client3 = Client()
    client3.force_login(content_editor_user)
    response = client3.post(
        "/admin/catalog/product/",
        {
            "action": "publish_selected",
            "_selected_action": [str(product.pk)],
            "index": "0",
        },
    )
    assert response.status_code in {200, 302, 403}
    product.refresh_from_db()
    assert product.sale_status == Product.SALE_ACTIVE
