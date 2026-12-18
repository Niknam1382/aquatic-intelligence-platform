from __future__ import annotations

from django.test import Client

from apps.l0.audit.models import AuditEvent
from apps.l2.catalog import services
from apps.l2.catalog.models import Category, Product, ProductImage
from tests.helpers import SimpleUpload, catalog_fixtures, make_png


def _inline(prefix: str, index: int, data: dict) -> dict:
    return {f"{prefix}-{index}-{key}": value for key, value in data.items()}


def _management(prefix: str, total: int, initial: int = 0) -> dict:
    return {
        f"{prefix}-TOTAL_FORMS": str(total),
        f"{prefix}-INITIAL_FORMS": str(initial),
        f"{prefix}-MIN_NUM_FORMS": "0",
        f"{prefix}-MAX_NUM_FORMS": "1000",
    }


def _create_product_in_admin(client: Client, fx, sku="SKU-ADMIN-1"):
    data = {
        "sku": sku,
        "product_type": str(fx["product_type"].pk),
        "category": str(fx["child"].pk),
        "primary_species_ref": "",
        "translations-TOTAL_FORMS": "2",
        "translations-INITIAL_FORMS": "0",
        "translations-MIN_NUM_FORMS": "0",
        "translations-MAX_NUM_FORMS": "1000",
    }
    data.update(
        _inline(
            "translations",
            0,
            {
                "language_code": "fa",
                "name": "محصول ادمین",
                "slug": f"admin-{sku.lower()}",
                "short_description": "خلاصه",
                "description": "توضیح کامل محصول",
                "care_summary": "",
                "seo_title": "",
                "seo_description": "",
            },
        )
    )
    data.update(
        _inline(
            "translations",
            1,
            {
                "language_code": "en",
                "name": "Admin product",
                "slug": f"admin-{sku.lower()}",
                "short_description": "Summary",
                "description": "Full product description",
                "care_summary": "",
                "seo_title": "",
                "seo_description": "",
            },
        )
    )
    response = client.post("/admin/catalog/product/add/", data)
    return response


import pytest  # noqa: E402


@pytest.mark.django_db
def test_admin_access_control_matrix(owner_user, content_editor_user, staff_user, customer_user):
    fx = catalog_fixtures(owner_user)
    product = services.create_product(
        actor=owner_user,
        sku="SKU-ADMIN-ACL",
        product_type=fx["product_type"],
        category=fx["child"],
        translations={
            "fa": {"name": "محصول", "slug": "acl-product", "description": "توضیح"}
        },
    )
    owner = Client()
    owner.force_login(owner_user)
    for url in (
        "/admin/catalog/product/",
        "/admin/catalog/category/",
        "/admin/catalog/producttype/",
        "/admin/catalog/attributedefinition/add/",
        "/admin/catalog/productimage/add/",
        "/admin/catalog/productattributevalue/add/",
    ):
        assert owner.get(url).status_code == 200, url
    editor = Client()
    editor.force_login(content_editor_user)
    assert editor.get("/admin/catalog/product/").status_code == 200
    assert editor.get("/admin/catalog/category/").status_code == 200
    assert editor.get(f"/admin/catalog/product/{product.pk}/change/").status_code == 200
    # Attribute definition management is forbidden for content editor.
    assert editor.get("/admin/catalog/attributedefinition/add/").status_code == 403
    assert editor.get("/admin/catalog/producttype/add/").status_code == 403
    # Direct mutation attempts also fail server-side.
    post_attr = editor.post(
        "/admin/catalog/attributedefinition/add/",
        {
            "product_type": str(fx["product_type"].pk),
            "key": "illegal_attr",
            "data_type": "text",
            "sort_order": "0",
            "is_active": "on",
            "translations-TOTAL_FORMS": "1",
            "translations-INITIAL_FORMS": "0",
            "translations-MIN_NUM_FORMS": "0",
            "translations-MAX_NUM_FORMS": "1000",
            "translations-0-language_code": "fa",
            "translations-0-label": "غیرمجاز",
        },
    )
    assert post_attr.status_code == 403
    assert not fx["product_type"].attribute_definitions.filter(key="illegal_attr").exists()
    # Staff without catalog capability is denied.
    staff = Client()
    staff.force_login(staff_user)
    assert staff.get("/admin/catalog/product/").status_code == 403
    assert staff.get(f"/admin/catalog/product/{product.pk}/change/").status_code == 403
    assert staff.get("/admin/catalog/productimage/add/").status_code == 403
    # Non-staff authenticated users cannot enter admin at all.
    customer = Client()
    customer.force_login(customer_user)
    response = customer.get("/admin/catalog/product/")
    assert response.status_code == 302
    assert "/admin/login/" in response["Location"]
    # Anonymous redirected to login.
    anon = Client()
    assert anon.get("/admin/catalog/product/").status_code == 302


@pytest.mark.django_db
def test_admin_category_and_attribute_definition_creation(owner_user):
    fx = catalog_fixtures(owner_user)
    client = Client()
    client.force_login(owner_user)
    data = {
        "parent": "",
        "product_type": str(fx["product_type"].pk),
        "sort_order": "5",
        "is_active": "on",
        "translations-TOTAL_FORMS": "2",
        "translations-INITIAL_FORMS": "0",
        "translations-MIN_NUM_FORMS": "0",
        "translations-MAX_NUM_FORMS": "1000",
        "translations-0-language_code": "fa",
        "translations-0-name": "دسته ادمین",
        "translations-0-slug": "admin-category",
        "translations-0-description": "توضیح دسته",
        "translations-0-seo_title": "سئو دسته",
        "translations-0-seo_description": "توضیح سئو",
        "translations-1-language_code": "en",
        "translations-1-name": "Admin category",
        "translations-1-slug": "admin-category",
        "translations-1-description": "Category description",
        "translations-1-seo_title": "",
        "translations-1-seo_description": "",
    }
    response = client.post("/admin/catalog/category/add/", data)
    assert response.status_code == 302, response.content.decode()[:500]
    category = Category.objects.get(translations__slug="admin-category", translations__language_code="fa")
    assert category.parent_id is None
    assert category.sort_order == 5
    assert AuditEvent.objects.filter(action="catalog.category.created").exists()

    attr_data = {
        "product_type": str(fx["product_type"].pk),
        "key": "admin_required_text",
        "data_type": "text",
        "unit": "",
        "min_value": "",
        "max_value": "",
        "is_required": "on",
        "is_filterable": "on",
        "is_active": "on",
        "sort_order": "1",
        "translations-TOTAL_FORMS": "2",
        "translations-INITIAL_FORMS": "0",
        "translations-MIN_NUM_FORMS": "0",
        "translations-MAX_NUM_FORMS": "1000",
        "translations-0-language_code": "fa",
        "translations-0-label": "ویژگی اجباری",
        "translations-1-language_code": "en",
        "translations-1-label": "Required attribute",
    }
    response = client.post("/admin/catalog/attributedefinition/add/", attr_data)
    assert response.status_code == 302, response.content.decode()[:1000]
    definition = fx["product_type"].attribute_definitions.get(key="admin_required_text")
    assert definition.is_required is True and definition.is_filterable is True
    assert definition.translations.filter(language_code="fa", label="ویژگی اجباری").exists()
    assert definition.translations.filter(language_code="en", label="Required attribute").exists()
    assert AuditEvent.objects.filter(action="catalog.attribute_definition.created").exists()


@pytest.mark.django_db
def test_admin_end_to_end_staff_workflow_and_publish_guard(owner_user, content_editor_user):
    fx = catalog_fixtures(owner_user)
    client = Client()
    client.force_login(owner_user)
    # 1. Category through admin.
    cat_response = client.post(
        "/admin/catalog/category/add/",
        {
            "parent": str(fx["root"].pk),
            "product_type": str(fx["product_type"].pk),
            "sort_order": "2",
            "is_active": "on",
            **_management("translations", 2),
            **_inline(
                "translations",
                0,
                {
                    "language_code": "fa",
                    "name": "بخش ادمین",
                    "slug": "admin-section",
                    "description": "شرح",
                    "seo_title": "",
                    "seo_description": "",
                },
            ),
            **_inline(
                "translations",
                1,
                {
                    "language_code": "en",
                    "name": "Admin section",
                    "slug": "admin-section",
                    "description": "Desc",
                    "seo_title": "",
                    "seo_description": "",
                },
            ),
        },
    )
    assert cat_response.status_code == 302, cat_response.content.decode()[:800]
    category = Category.objects.get(translations__language_code="fa", translations__slug="admin-section")

    # 2. Dynamic attribute definition through admin (assigned via product type).
    attr_response = client.post(
        "/admin/catalog/attributedefinition/add/",
        {
            "product_type": str(fx["product_type"].pk),
            "key": "workflow_finish",
            "data_type": "text",
            "unit": "",
            "min_value": "",
            "max_value": "",
            "is_required": "on",
            "is_filterable": "on",
            "is_active": "on",
            "sort_order": "0",
            **_management("translations", 2),
            **_inline("translations", 0, {"language_code": "fa", "label": "پایان‌بندی"}),
            **_inline("translations", 1, {"language_code": "en", "label": "Finish"}),
        },
    )
    assert attr_response.status_code == 302, attr_response.content.decode()[:1200]
    definition = fx["product_type"].attribute_definitions.get(key="workflow_finish")
    # The category inherits type binding explicitly via Category.product_type.
    assert category.product_type_id == fx["product_type"].id

    # 3. Product through admin with fa/en translations.
    product_response = client.post(
        "/admin/catalog/product/add/",
        {
            "sku": "SKU-ADMIN-FLOW",
            "product_type": str(fx["product_type"].pk),
            "category": str(category.pk),
            "primary_species_ref": "",
            **_management("translations", 2),
            **_inline(
                "translations",
                0,
                {
                    "language_code": "fa",
                    "name": "محصول گردش کار",
                    "slug": "admin-flow",
                    "short_description": "خلاصه",
                    "description": "توضیح",
                    "care_summary": "",
                    "seo_title": "",
                    "seo_description": "",
                },
            ),
            **_inline(
                "translations",
                1,
                {
                    "language_code": "en",
                    "name": "Workflow product",
                    "slug": "admin-flow",
                    "short_description": "Summary",
                    "description": "Description",
                    "care_summary": "",
                    "seo_title": "",
                    "seo_description": "",
                },
            ),
        },
    )
    assert product_response.status_code == 302, product_response.content.decode()[:1200]
    product = Product.objects.get(sku="SKU-ADMIN-FLOW")
    assert product.sale_status == Product.SALE_DRAFT
    assert product.translations.filter(language_code="fa").exists()
    assert product.translations.filter(language_code="en").exists()

    # 4. Publishing fails while the required attribute and media are missing.
    publish = client.post(
        "/admin/catalog/product/",
        {
            "action": "publish_selected",
            "_selected_action": [str(product.pk)],
            "index": "0",
        },
        follow=True,
    )
    assert publish.status_code == 200
    product.refresh_from_db()
    assert product.sale_status == Product.SALE_DRAFT
    assert "Missing required attributes" in publish.content.decode()
    # 5. Add required attribute value through admin.
    attr_value_response = client.post(
        "/admin/catalog/productattributevalue/add/",
        {
            "product": str(product.pk),
            "definition": str(definition.pk),
            "value": "Matte",
        },
    )
    assert attr_value_response.status_code == 302, attr_value_response.content.decode()[:1000]
    assert product.attribute_values.filter(definition=definition).exists()
    # Invalid type-specific value is rejected in admin form.
    bad_value = client.post(
        "/admin/catalog/productattributevalue/add/",
        {"product": str(product.pk), "definition": str(definition.pk), "value": ""},
    )
    assert bad_value.status_code == 200
    # 6. Attach media through admin with localized alt text.
    upload = SimpleUpload(make_png(64, 48), name="admin-photo.png")
    image_response = client.post(
        "/admin/catalog/productimage/add/",
        {
            "product": str(product.pk),
            "sort_order": "0",
            "is_primary": "on",
            "upload": upload,
            "alt_fa": "عکس محصول",
            "alt_en": "Product photo",
            "caption_fa": "",
            "caption_en": "",
        },
    )
    assert image_response.status_code == 302, image_response.content.decode()[:1500]
    image = ProductImage.objects.get(product=product)
    assert image.is_primary is True
    assert AuditEvent.objects.filter(action="catalog.product_image.attached").exists()

    # 7. Publishing now succeeds and emits outbox/audit records.
    publish_ok = client.post(
        "/admin/catalog/product/",
        {
            "action": "publish_selected",
            "_selected_action": [str(product.pk)],
            "index": "0",
        },
        follow=True,
    )
    assert publish_ok.status_code == 200
    product.refresh_from_db()
    assert product.sale_status == Product.SALE_ACTIVE
    assert product.published_at is not None
    assert AuditEvent.objects.filter(action="catalog.product.published").exists()

    # 8. Content editor lacks publish/archive capabilities; forged actions do
    # not change the product.
    editor = Client()
    editor.force_login(content_editor_user)
    forged = editor.post(
        "/admin/catalog/product/",
        {
            "action": "archive_selected",
            "_selected_action": [str(product.pk)],
            "index": "0",
        },
    )
    assert forged.status_code in {200, 302, 403}
    product.refresh_from_db()
    assert product.sale_status == Product.SALE_ACTIVE
    # Editor can edit product content, but cannot alter attribute definitions.
    disallowed = editor.post(
        f"/admin/catalog/attributedefinition/{definition.pk}/change/",
        {"key": "hacked"},
    )
    assert disallowed.status_code == 403
    # 9. Owner can archive through admin action.
    archive = client.post(
        "/admin/catalog/product/",
        {
            "action": "archive_selected",
            "_selected_action": [str(product.pk)],
            "index": "0",
        },
        follow=True,
    )
    assert archive.status_code == 200
    product.refresh_from_db()
    assert product.sale_status == Product.SALE_ARCHIVED
    assert AuditEvent.objects.filter(action="catalog.product.archived").exists()
    # Archived product remains in database (archive, never delete).
    assert Product.objects.filter(pk=product.pk).exists()
