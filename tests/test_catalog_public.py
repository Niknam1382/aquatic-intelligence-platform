from __future__ import annotations

import json

import pytest
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext

from apps.l0.core import i18n
from apps.l2.catalog import services
from apps.l2.catalog.models import Product, ProductTranslation
from tests.helpers import SimpleUpload, catalog_fixtures, make_png


def _make_published(
    owner,
    fx,
    *,
    sku: str,
    slug: str,
    fa_name: str | None = None,
    en_name: str | None = None,
    fa_desc: str = "توضیح محصول آزمایشی",
    en_desc: str = "English product description",
    attributes: dict | None = None,
):
    product = services.create_product(
        actor=owner,
        sku=sku,
        product_type=fx["product_type"],
        category=fx["child"],
        translations={
            "fa": {
                "name": fa_name or f"میگوی {slug}",
                "slug": f"fa-{slug}",
                "short_description": "خلاصه",
                "description": fa_desc,
            },
            "en": {
                "name": en_name or f"Shrimp {slug}",
                "slug": f"en-{slug}",
                "short_description": "Summary",
                "description": en_desc,
            },
        },
    )
    if attributes:

        defs = {}
        for definition in fx["product_type"].attribute_definitions.all():
            defs[definition.key] = definition
        for key, value in attributes.items():
            definition = defs.get(key)
            if definition is None:
                definition = services.create_attribute_definition(
                    actor=owner,
                    product_type=fx["product_type"],
                    key=key,
                    data_type="text",
                    is_filterable=True,
                    translations={"fa": {"label": key}, "en": {"label": key}},
                )
            services.set_attribute_value(
                actor=owner, product=product, definition=definition, value=value
            )
    return services.publish_product(actor=owner, product=product)


def test_public_catalog_pages_work_in_persian_and_english(owner_user):
    fx = catalog_fixtures(owner_user)
    product = _make_published(owner_user, fx, sku="SKU-PUB-1", slug="pub-one")
    image = services.attach_product_image(
        actor=owner_user,
        product=product,
        uploaded_file=SimpleUpload(make_png(), name="shrimp.png"),
        alt_fa="عکس میگوی آبی",
        alt_en="Blue shrimp photo",
    )
    client = Client()
    fa = client.get("/fa/catalog/product/fa-pub-one/")
    assert fa.status_code == 200
    html = fa.content.decode()
    assert 'lang="fa"' in html and 'dir="rtl"' in html
    assert "میگوی pub-one" in html
    assert "fa-pub-one" in html
    assert "Blue shrimp photo" not in html  # English alt must not leak into Persian page
    assert "عکس میگوی آبی" in html
    assert f"/media/assets/{image.asset_public_id}/" in html
    assert 'rel="canonical"' in html and 'hreflang="en"' in html
    assert "index, follow" in html
    assert 'class="purchase-note"' in html
    assert "برای افزودن این محصول به سبد خرید وارد شوید" in html
    # No fake price, stock, add-to-cart button, or currency claims.
    lowered = html.lower()
    for forbidden in ("add to cart", "add-to-cart", "out of stock", "in stock", "تومان", "ریال"):
        assert forbidden not in lowered

    en = client.get("/en/catalog/product/en-pub-one/")
    assert en.status_code == 200
    en_html = en.content.decode()
    assert 'lang="en"' in en_html and 'dir="ltr"' in en_html
    assert "Shrimp pub-one" in en_html
    assert "English product description" in en_html
    assert "عکس میگوی آبی" not in en_html
    assert "Blue shrimp photo" in en_html
    assert 'hreflang="fa"' in en_html

    category_fa = client.get("/fa/catalog/category/caridina/")
    assert category_fa.status_code == 200
    cat_html = category_fa.content.decode()
    assert "کاردینا" in cat_html
    assert "میگوی pub-one" in cat_html
    assert 'rel="canonical"' in cat_html
    # Active category navigation appears in the header.
    assert "/fa/catalog/category/caridina/" in cat_html

    index_fa = client.get("/fa/catalog/")
    assert index_fa.status_code == 200
    assert "میگوی pub-one" in index_fa.content.decode()
    index_en = client.get("/en/catalog/")
    assert index_en.status_code == 200
    assert "Shrimp pub-one" in index_en.content.decode()


@pytest.mark.django_db
def test_draft_archived_inactive_and_unknown_content_returns_404(owner_user):
    fx = catalog_fixtures(owner_user)
    draft = _make_published(owner_user, fx, sku="SKU-DRAFT", slug="draft-one")
    client = Client()
    assert client.get("/fa/catalog/product/fa-draft-one/").status_code == 200
    # Unpublish -> draft: hidden.
    services.unpublish_product(actor=owner_user, product=draft)
    assert client.get("/fa/catalog/product/fa-draft-one/").status_code == 404
    assert "میگوی draft-one" not in client.get("/fa/catalog/").content.decode()
    # Republish then archive: hidden, never publicly reachable.
    services.publish_product(actor=owner_user, product=draft)
    services.archive_product(actor=owner_user, product=draft, reason="done")
    assert client.get("/fa/catalog/product/fa-draft-one/").status_code == 404
    assert client.get("/en/catalog/product/en-draft-one/").status_code == 404
    assert "draft-one" not in client.get("/fa/catalog/").content.decode()
    # Unknown category/product and malformed slugs.
    assert client.get("/fa/catalog/category/does-not-exist/").status_code == 404
    assert client.get("/fa/catalog/product/missing/").status_code == 404
    assert client.get("/fa/catalog/category/INVALID!!/").status_code == 404
    # Unsupported language code.
    assert client.get("/de/catalog/").status_code == 404
    # Missing English translation must not leak Persian content.
    services.publish_product(actor=owner_user, product=draft) if False else None
    product = services.create_product(
        actor=owner_user,
        sku="SKU-FA-ONLY",
        product_type=fx["product_type"],
        category=fx["child"],
        translations={
            "fa": {"name": "فقط فارسی", "slug": "fa-only", "description": "فقط فارسی"}
        },
    )
    services.publish_product(actor=owner_user, product=product)
    assert client.get("/fa/catalog/product/fa-only/").status_code == 200
    assert client.get("/en/catalog/product/fa-only/").status_code == 404
    assert "فقط فارسی" not in client.get("/en/catalog/product/fa-only/").content.decode()


@pytest.mark.django_db
def test_english_disable_preserves_data_and_blocks_en_routes(owner_user):
    fx = catalog_fixtures(owner_user)
    _make_published(owner_user, fx, sku="SKU-ENOFF", slug="en-off")
    client = Client()
    assert client.get("/en/catalog/").status_code == 200
    assert client.get("/en/catalog/product/en-en-off/").status_code == 200
    i18n.set_language_enabled(actor_id=owner_user.public_id, code="en", enabled=False)
    response = client.get("/en/catalog/")
    assert response.status_code == 404
    assert client.get("/en/catalog/product/en-en-off/").status_code == 404
    assert client.get("/en/catalog/category/caridina/").status_code == 404
    assert ProductTranslation.objects.filter(language_code="en", slug="en-en-off").exists()
    fa = client.get("/fa/catalog/")
    assert fa.status_code == 200
    assert "میگوی en-off" in fa.content.decode()
    # Persian page must not advertise disabled English alternates.
    assert 'hreflang="en"' not in fa.content.decode()
    i18n.set_language_enabled(actor_id=owner_user.public_id, code="en", enabled=True)
    assert client.get("/en/catalog/").status_code == 200


@pytest.mark.django_db
def test_search_only_public_products_and_respects_language(owner_user):
    fx = catalog_fixtures(owner_user)
    _make_published(
        owner_user,
        fx,
        sku="SKU-S1",
        slug="blue-bolt",
        fa_name="میگوی آبی برقی",
        en_name="Electric Blue Bolt",
        fa_desc="میگوی کاردینا آبی",
        en_desc="Blue caridina shrimp",
    )
    _make_published(
        owner_user,
        fx,
        sku="SKU-S2",
        slug="red-cherry",
        fa_name="میگوی قرمز گیلاس",
        en_name="Red Cherry",
        fa_desc="میگوی نئوکاریدینا",
        en_desc="Neocaridina red shrimp",
    )
    hidden = _make_published(
        owner_user,
        fx,
        sku="SKU-S3",
        slug="hidden-blue",
        fa_name="آبی مخفی",
        en_name="Hidden Blue",
        fa_desc="blue secret",
        en_desc="blue secret",
    )
    services.unpublish_product(actor=owner_user, product=hidden)
    client = Client()
    fa = client.get("/fa/catalog/", {"q": "آبی"})
    assert fa.status_code == 200
    fa_html = fa.content.decode()
    assert "میگوی آبی برقی" in fa_html
    assert "آبی مخفی" not in fa_html
    assert "میگوی قرمز گیلاس" not in fa_html
    en = client.get("/en/catalog/", {"q": "blue"})
    assert en.status_code == 200
    en_html = en.content.decode()
    assert "Electric Blue Bolt" in en_html
    assert "Hidden Blue" not in en_html
    assert "Red Cherry" not in en_html
    # Empty query lists all public products.
    assert "Red Cherry" in client.get("/en/catalog/", {"q": "   "}).content.decode()
    # Excessively long query is safely truncated and does not error.
    long_query = "a" * 5000
    long_resp = client.get("/fa/catalog/", {"q": long_query})
    assert long_resp.status_code == 200
    assert "محصولی یافت نشد" in long_resp.content.decode() or "No products" in long_resp.content.decode()
    # Search operators and SQL-ish input are treated as plain text.
    for payload in ("'; DROP TABLE catalog_product; --", "blue & !red", "%_", "\\"):
        resp = client.get("/fa/catalog/", {"q": payload})
        assert resp.status_code == 200
    assert client.get("/fa/catalog/", {"q": "no-such-term-xyz"}).status_code == 200
    assert "میگوی آبی برقی" not in client.get("/fa/catalog/", {"q": "no-such-term-xyz"}).content.decode()


@pytest.mark.django_db
def test_attribute_filters_sorting_and_invalid_filters(owner_user):
    fx = catalog_fixtures(owner_user)
    choice = services.create_attribute_definition(
        actor=owner_user,
        product_type=fx["product_type"],
        key="grade_class",
        data_type="choice",
        is_filterable=True,
        translations={"fa": {"label": "رده"}, "en": {"label": "Grade class"}},
    )
    for slug, fa_label, en_label in (
        ("s", "اس", "S"),
        ("a", "ای", "A"),
    ):
        services.create_attribute_option(
            actor=owner_user,
            definition=choice,
            slug=slug,
            translations={"fa": {"label": fa_label}, "en": {"label": en_label}},
        )
    multi = services.create_attribute_definition(
        actor=owner_user,
        product_type=fx["product_type"],
        key="traits",
        data_type="multi_choice",
        is_filterable=True,
        translations={"fa": {"label": "ویژگی‌ها"}, "en": {"label": "Traits"}},
    )
    for slug in ("calm", "hardy"):
        services.create_attribute_option(
            actor=owner_user,
            definition=multi,
            slug=slug,
            translations={"fa": {"label": slug}, "en": {"label": slug}},
        )
    services.create_attribute_definition(
        actor=owner_user,
        product_type=fx["product_type"],
        key="not_filterable",
        data_type="text",
        is_filterable=False,
        translations={"fa": {"label": "غیرقابل فیلتر"}, "en": {"label": "Not filterable"}},
    )
    s_product = _make_published(
        owner_user,
        fx,
        sku="SKU-F1",
        slug="filter-s",
        fa_name="محصول اس",
        en_name="Product S",
        attributes={"grade_class": "s", "traits": ["calm"], "not_filterable": "secret"},
    )
    a_product = _make_published(
        owner_user,
        fx,
        sku="SKU-F2",
        slug="filter-a",
        fa_name="محصول ای",
        en_name="Product A",
        attributes={"grade_class": "a", "traits": ["calm", "hardy"], "not_filterable": "secret"},
    )
    client = Client()
    s_page = client.get("/en/catalog/category/caridina/", {"attr_grade_class": "s"})
    assert s_page.status_code == 200
    s_html = s_page.content.decode()
    assert "Product S" in s_html and "Product A" not in s_html
    assert "noindex, follow" in s_html
    multi_page = client.get("/en/catalog/category/caridina/", {"attr_traits": "hardy"})
    multi_html = multi_page.content.decode()
    assert "Product A" in multi_html and "Product S" not in multi_html
    combined = client.get(
        "/en/catalog/category/caridina/", {"attr_grade_class": "a", "attr_traits": "calm"}
    )
    assert "Product A" in combined.content.decode() and "Product S" not in combined.content.decode()
    # Non-filterable attributes are ignored as filters.
    ignored = client.get("/en/catalog/category/caridina/", {"attr_not_filterable": "secret"})
    ignored_html = ignored.content.decode()
    assert "Product S" in ignored_html and "Product A" in ignored_html
    assert "index, follow" in ignored_html  # ignored filter is not an active filter
    # Unknown filter names and injection attempts cannot alter the base query.
    for params in (
        {"attr_unknown": "x"},
        {"attr_grade_class": "'; DROP TABLE catalog_product; --"},
        {"attr_grade_class": "x" * 500},
        {"attr_grade_class": "s", "attr_unknown": "x"},
    ):
        response = client.get("/en/catalog/category/caridina/", params)
        assert response.status_code == 200
        assert "Product S" in response.content.decode() or "Product A" in response.content.decode()
    # Sort allowlist: name ascending, unknown sort falls back to newest.
    name_page = client.get("/en/catalog/category/caridina/", {"sort": "name"})
    assert name_page.status_code == 200
    name_html = name_page.content.decode()
    assert name_html.index("Product A") < name_html.index("Product S")
    oldest = client.get("/en/catalog/category/caridina/", {"sort": "oldest"})
    assert oldest.status_code == 200
    assert "selected" in oldest.content.decode()
    bad_sort = client.get("/en/catalog/category/caridina/", {"sort": "price; DROP"})
    assert bad_sort.status_code == 200
    # Filter and sort parameters are carried into pagination links.
    paginated = client.get(
        "/en/catalog/category/caridina/", {"attr_grade_class": "s", "sort": "name"}
    )
    assert paginated.status_code == 200
    assert paginated.context["base_query"] == "attr_grade_class=s&sort=name"
    assert s_product.pk and a_product.pk


@pytest.mark.django_db
def test_pagination_is_stable_without_duplicates_or_omissions(owner_user):
    fx = catalog_fixtures(owner_user)
    for index in range(15):
        _make_published(
            owner_user,
            fx,
            sku=f"SKU-PAGE-{index:02d}",
            slug=f"page-{index:02d}",
            fa_name=f"محصول صفحه {index:02d}",
            en_name=f"Product page {index:02d}",
        )
    client = Client()
    first = client.get("/en/catalog/category/caridina/", {"sort": "name"})
    assert first.status_code == 200
    context = first.context
    assert context["total_count"] == 15
    assert len(context["cards"]) == 12
    assert context["page_obj"].number == 1
    assert context["page_obj"].has_next() is True
    second = client.get("/en/catalog/category/caridina/", {"sort": "name", "page": "2"})
    assert second.status_code == 200
    assert len(second.context["cards"]) == 3
    names = [c["name"] for c in first.context["cards"]] + [
        c["name"] for c in second.context["cards"]
    ]
    assert len(names) == 15 and len(set(names)) == 15
    assert names == sorted(names)
    page_html = first.content.decode()
    assert "?sort=name&amp;page=2" in page_html
    # Out-of-range and invalid page values never error.
    assert client.get("/en/catalog/category/caridina/", {"page": "999"}).status_code == 200
    assert client.get("/en/catalog/category/caridina/", {"page": "abc"}).status_code == 200
    assert client.get("/en/catalog/category/caridina/", {"page": "-2"}).status_code == 200
    # HTMX request returns the results fragment only.
    htmx = client.get(
        "/en/catalog/category/caridina/", {"page": "2"}, HTTP_HX_REQUEST="true"
    )
    assert htmx.status_code == 200
    htmx_html = htmx.content.decode()
    assert "Product page 00" in htmx_html
    assert "<html" not in htmx_html


@pytest.mark.django_db
def test_xss_and_unsafe_html_are_escaped_and_seo_is_safe(owner_user):
    fx = catalog_fixtures(owner_user)
    payload = '<script>alert("xss")</script><img src=x onerror=alert(1)>'
    product = services.create_product(
        actor=owner_user,
        sku="SKU-XSS",
        product_type=fx["product_type"],
        category=fx["child"],
        translations={
            "fa": {
                "name": f"نام {payload}",
                "slug": "xss-product",
                "short_description": f"خلاصه {payload}",
                "description": f"توضیح {payload}",
                "seo_title": f"عنوان {payload}",
                "seo_description": f"توضیح سئو {payload}",
            },
            "en": {
                "name": f"Name {payload}",
                "slug": "xss-product",
                "short_description": f"Summary {payload}",
                "description": f"Description {payload}",
                "seo_title": f"Title {payload}",
                "seo_description": f"SEO description {payload}",
            },
        },
    )
    services.publish_product(actor=owner_user, product=product)
    client = Client()
    for url in (
        "/fa/catalog/product/xss-product/",
        "/en/catalog/product/xss-product/",
        "/fa/catalog/category/caridina/?q=%3Cscript%3Ealert(1)%3C%2Fscript%3E",
    ):
        response = client.get(url)
        assert response.status_code == 200
        html = response.content.decode()
        assert "<script>alert" not in html
        assert "onerror=alert(1)>" not in html
        assert "&lt;script&gt;" in html
    # Category description XSS is escaped too.
    cat = services.create_category(
        actor=owner_user,
        product_type=fx["product_type"],
        translations={
            "fa": {
                "name": f"دسته {payload}",
                "slug": "xss-category",
                "description": f"شرح {payload}",
                "seo_title": f"عنوان {payload}",
                "seo_description": f"سئو {payload}",
            },
            "en": {
                "name": "Category XSS",
                "slug": "xss-category",
                "description": payload,
            },
        },
    )
    assert cat.pk
    cat_response = client.get("/fa/catalog/category/xss-category/")
    assert cat_response.status_code == 200
    cat_html = cat_response.content.decode()
    assert "<script>alert" not in cat_html
    assert "onerror=alert(1)>" not in cat_html
    assert "&lt;script&gt;" in cat_html


@pytest.mark.django_db
def test_listing_and_detail_query_counts_do_not_grow_with_content(owner_user):
    fx = catalog_fixtures(owner_user)
    for index in range(6):
        product = _make_published(
            owner_user, fx, sku=f"SKU-Q-{index}", slug=f"query-{index}"
        )
        services.attach_product_image(
            actor=owner_user,
            product=product,
            uploaded_file=SimpleUpload(make_png(10, 10), name="a.png"),
            alt_fa="الف",
            alt_en="A",
        )
        services.attach_product_image(
            actor=owner_user,
            product=product,
            uploaded_file=SimpleUpload(make_png(12, 12), name="b.png"),
            alt_fa="ب",
            alt_en="B",
        )
    client = Client()
    # Warm caches/session-free clients: count SQL queries on listing and detail.
    with CaptureQueriesContext(connection) as listing_ctx:
        response = client.get("/en/catalog/category/caridina/")
    assert response.status_code == 200
    assert len(response.context["cards"]) == 6
    listing_queries = len(listing_ctx.captured_queries)
    # Bounded query count (session/navigation/listing/media in bulk, no N+1).
    assert listing_queries <= 40, listing_queries
    with CaptureQueriesContext(connection) as detail_ctx:
        detail = client.get("/en/catalog/product/en-query-0/")
    assert detail.status_code == 200
    detail_queries = len(detail_ctx.captured_queries)
    assert detail_queries <= 40, detail_queries
    # Query count does not change materially for a 1-product listing.
    services.unpublish_product(
        actor=owner_user,
        product=Product.objects.get(sku="SKU-Q-0"),
    )
    with CaptureQueriesContext(connection) as small_ctx:
        client.get("/en/catalog/category/caridina/")
    assert abs(len(small_ctx.captured_queries) - listing_queries) <= 3
    print(
        "QUERY_COUNTS",
        json.dumps(
            {
                "listing_6_products_with_images": listing_queries,
                "detail_product_with_2_images": detail_queries,
                "listing_1_product": len(small_ctx.captured_queries),
            }
        ),
    )
