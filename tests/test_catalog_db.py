"""PostgreSQL-level constraint, trigger, and transaction tests for catalog."""

from __future__ import annotations

import pytest
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.test import Client

from apps.l0.core.errors import ValidationError
from apps.l0.jobs.models import OutboxEvent
from apps.l2.catalog import services
from apps.l2.catalog.models import (
    AttributeDefinition,
    Category,
    CategoryTranslation,
    Product,
    ProductAttributeChoice,
    ProductAttributeValue,
)
from tests.helpers import catalog_fixtures


def _product(owner_user, fx, sku="SKU-DB-1", slug="db-one") -> Product:
    return services.create_product(
        actor=owner_user,
        sku=sku,
        product_type=fx["product_type"],
        category=fx["child"],
        translations={
            "fa": {"name": "محصول", "slug": f"fa-{slug}", "description": "توضیح"},
            "en": {"name": "Product", "slug": f"en-{slug}", "description": "Description"},
        },
    )


def _attribute(owner_user, product_type, key: str, data_type: str, **kwargs) -> AttributeDefinition:
    return services.create_attribute_definition(
        actor=owner_user,
        product_type=product_type,
        key=key,
        data_type=data_type,
        translations={"fa": {"label": key}},
        **kwargs,
    )


@pytest.mark.django_db(transaction=True)
def test_postgresql_schema_contains_composite_fks_triggers_and_indexes():
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT conname FROM pg_constraint
            WHERE conname LIKE 'catalog_pav_fk_%' OR conname LIKE 'catalog_pac_fk_%'
            """
        )
        constraints = {row[0] for row in cursor.fetchall()}
        assert {
            "catalog_pav_fk_type",
            "catalog_pav_fk_definition_product_type",
            "catalog_pav_fk_product_product_type",
            "catalog_pav_fk_option",
            "catalog_pac_fk_value_definition",
            "catalog_pac_fk_definition_option",
        } <= constraints
        cursor.execute(
            """
            SELECT tgname FROM pg_trigger
            WHERE tgname IN (
                'catalog_productattributechoice_multi_choice_guard',
                'catalog_category_acyclic_guard'
            ) AND NOT tgisinternal
            """
        )
        triggers = {row[0] for row in cursor.fetchall()}
        assert triggers == {
            "catalog_productattributechoice_multi_choice_guard",
            "catalog_category_acyclic_guard",
        }
        cursor.execute(
            """
            SELECT indexname FROM pg_indexes
            WHERE tablename = 'catalog_productattributevalue'
              AND indexname IN ('catalog_pav_def_int_idx', 'catalog_pav_def_dec_idx',
                                'catalog_pav_def_text_idx', 'catalog_pav_def_option_idx')
            """
        )
        assert len(cursor.fetchall()) == 4
        cursor.execute(
            "SELECT indexname FROM pg_indexes WHERE indexname = 'catalog_prodtrans_search_gin'"
        )
        assert cursor.fetchone() is not None
        cursor.execute(
            """
            SELECT c.conname FROM pg_constraint c
            JOIN pg_class t ON t.oid = c.conrelid
            WHERE t.relname = 'catalog_productattributevalue'
              AND c.conname = 'catalog_productattributevalue_typed_value'
            """
        )
        assert cursor.fetchone() is not None


@pytest.mark.django_db(transaction=True)
def test_database_rejects_type_mismatch_product_type_mismatch_and_bad_typed_rows(owner_user):
    fx = catalog_fixtures(owner_user)
    product = _product(owner_user, fx)
    text_def = _attribute(owner_user, fx["product_type"], "note", "text")
    int_def = _attribute(owner_user, fx["product_type"], "count", "integer")
    # Composite FK 1: copied data_type must equal definition data_type.
    with pytest.raises(IntegrityError), transaction.atomic():
        ProductAttributeValue.objects.create(
            product=product,
            definition=text_def,
            product_type_id=product.product_type_id,
            data_type="integer",
            value_int=5,
        )
    # Composite FK 2/3: product_type_id must match both definition and product.
    with pytest.raises(IntegrityError), transaction.atomic():
        ProductAttributeValue.objects.create(
            product=product,
            definition=text_def,
            product_type_id=product.product_type_id + 999,
            data_type="text",
            value_text="x",
        )
    # Row-local typed CHECK rejects multiple populated columns.
    with pytest.raises(IntegrityError), transaction.atomic():
        ProductAttributeValue.objects.create(
            product=product,
            definition=int_def,
            product_type_id=product.product_type_id,
            data_type="integer",
            value_int=5,
            value_text="also set",
        )
    # Duplicate (product, definition) is rejected.
    services.set_attribute_value(actor=owner_user, product=product, definition=text_def, value="ok")
    with pytest.raises(IntegrityError), transaction.atomic():
        ProductAttributeValue.objects.create(
            product=product,
            definition=text_def,
            product_type_id=product.product_type_id,
            data_type="text",
            value_text="dup",
        )
    # Composite FK target (id, definition_id) exists, required by choice FK.
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT 1 FROM pg_constraint
            WHERE conname = 'catalog_pav_id_definition_unique'
            """
        )
        assert cursor.fetchone() is not None


@pytest.mark.django_db(transaction=True)
def test_multi_choice_parent_trigger_and_option_ownership(owner_user):
    fx = catalog_fixtures(owner_user)
    product = _product(owner_user, fx)
    choice_def = _attribute(owner_user, fx["product_type"], "class", "choice")
    other_def = _attribute(owner_user, fx["product_type"], "other_class", "choice")
    multi_def = _attribute(owner_user, fx["product_type"], "traits", "multi_choice")
    option = services.create_attribute_option(
        actor=owner_user, definition=choice_def, slug="s", translations={"fa": {"label": "اس"}}
    )
    multi_option = services.create_attribute_option(
        actor=owner_user, definition=multi_def, slug="calm", translations={"fa": {"label": "آرام"}}
    )
    other_option = services.create_attribute_option(
        actor=owner_user, definition=other_def, slug="x", translations={"fa": {"label": "ایکس"}}
    )
    # A scalar/choice parent cannot have choice rows (trigger rejects).
    scalar_value = services.set_attribute_value(
        actor=owner_user, product=product, definition=choice_def, value="s"
    )
    with pytest.raises(DatabaseError), transaction.atomic():
        ProductAttributeChoice.objects.create(
            value=scalar_value, definition_id=choice_def.id, option_id=option.id
        )
    # Composite FK B rejects an option from another definition.
    multi_value = services.set_attribute_value(
        actor=owner_user, product=product, definition=multi_def, value=["calm"]
    )
    assert ProductAttributeChoice.objects.filter(value=multi_value).count() == 1
    with pytest.raises(IntegrityError), transaction.atomic():
        ProductAttributeChoice.objects.create(
            value=multi_value, definition_id=multi_def.id, option_id=other_option.id
        )
    # Duplicate option on one multi-choice value is rejected.
    with pytest.raises(IntegrityError), transaction.atomic():
        ProductAttributeChoice.objects.create(
            value=multi_value, definition_id=multi_def.id, option_id=multi_option.id
        )
    # Option from another definition cannot be set as a single choice through FK 4.
    services.set_attribute_value(actor=owner_user, product=product, definition=other_def, value="x")
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT conname FROM pg_constraint WHERE conname = 'catalog_pav_fk_option'"
        )
        assert cursor.fetchone()


@pytest.mark.django_db(transaction=True)
def test_category_cycle_trigger_rejects_direct_sql_and_self_parent(owner_user):
    fx = catalog_fixtures(owner_user)
    root, child = fx["root"], fx["child"]
    with pytest.raises(DatabaseError), transaction.atomic():
        Category.objects.filter(pk=root.pk).update(parent=child)
    root.refresh_from_db()
    assert root.parent_id is None
    with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
        cursor.execute(
            "UPDATE catalog_category SET parent_id = id WHERE id = %s", [child.pk]
        )
    with pytest.raises(DatabaseError), transaction.atomic():
        Category.objects.create(id=child.pk, parent=child, sort_order=0, is_active=True)
    # Simulate a deep valid chain and then reject a cycle via service and DB.
    grandchild = services.create_category(
        actor=owner_user,
        parent=child,
        translations={"fa": {"name": "نوه", "slug": "fa-grandchild-db"}},
    )
    with pytest.raises(ValidationError):
        services.update_category(actor=owner_user, category=root, parent=grandchild)
    with pytest.raises(DatabaseError), transaction.atomic():
        Category.objects.filter(pk=root.pk).update(parent=grandchild)


@pytest.mark.django_db(transaction=True)
def test_slug_translation_uniqueness_and_attribute_key_uniqueness_in_database(owner_user):
    fx = catalog_fixtures(owner_user)
    other = services.create_category(
        actor=owner_user,
        translations={"fa": {"name": "دیگر", "slug": "fa-db-other"}},
    )
    with pytest.raises(IntegrityError), transaction.atomic():
        CategoryTranslation.objects.create(
            category=other, language_code="fa", name="تکراری", slug="caridina"
        )
    # Same slug in another language is valid.
    CategoryTranslation.objects.create(
        category=other, language_code="en", name="Other", slug="fa-caridina"
    )
    # Duplicate translation for (category, language) is rejected.
    with pytest.raises(IntegrityError), transaction.atomic():
        CategoryTranslation.objects.create(
            category=other, language_code="fa", name="دوباره", slug="fa-db-other-2"
        )
    _attribute(owner_user, fx["product_type"], "key_one", "text")
    with pytest.raises(IntegrityError), transaction.atomic():
        AttributeDefinition.objects.create(
            product_type=fx["product_type"], key="key_one", data_type="text"
        )
    # Product type change is restricted while attribute values exist.
    product = _product(owner_user, fx, sku="SKU-TYPE-CHANGE", slug="type-change")
    definition = _attribute(owner_user, fx["product_type"], "attr_lock", "text")
    services.set_attribute_value(actor=owner_user, product=product, definition=definition, value="x")
    other_type = services.create_product_type(actor=owner_user, code="betta", name="Betta")
    with pytest.raises(DatabaseError), transaction.atomic():
        Product.objects.filter(pk=product.pk).update(product_type=other_type)


@pytest.mark.django_db
def test_publication_transaction_rolls_back_on_outbox_failure(owner_user, monkeypatch):
    fx = catalog_fixtures(owner_user)
    product = _product(owner_user, fx, sku="SKU-ROLLBACK", slug="rollback")
    event_count = OutboxEvent.objects.count()

    def explode(*args, **kwargs):
        raise RuntimeError("outbox unavailable")

    monkeypatch.setattr(services.outbox, "publish", explode)
    with pytest.raises(RuntimeError):
        services.publish_product(actor=owner_user, product=product)
    product.refresh_from_db()
    assert product.sale_status == Product.SALE_DRAFT
    assert product.published_at is None
    assert OutboxEvent.objects.count() == event_count
    assert not OutboxEvent.objects.filter(event_type="catalog.product.published").exists()
    from apps.l0.audit.models import AuditEvent

    assert not AuditEvent.objects.filter(action="catalog.product.published").exists()
    # With outbox restored, publication works.
    monkeypatch.undo()
    published = services.publish_product(actor=owner_user, product=product)
    assert published.sale_status == Product.SALE_ACTIVE
    assert OutboxEvent.objects.filter(event_type="catalog.product.published").count() == 1


@pytest.mark.django_db
def test_inactive_parent_hides_child_products_and_category(owner_user):
    fx = catalog_fixtures(owner_user)
    product = _product(owner_user, fx, sku="SKU-HIDE", slug="hide")
    services.publish_product(actor=owner_user, product=product)
    client = Client()
    assert client.get("/fa/catalog/product/fa-hide/").status_code == 200
    services.update_category(actor=owner_user, category=fx["root"], is_active=False)
    assert client.get("/fa/catalog/product/fa-hide/").status_code == 404
    assert client.get("/fa/catalog/category/caridina/").status_code == 404
    response = client.get("/fa/catalog/")
    assert response.status_code == 200
    assert "میگوی hide" not in response.content.decode()
    services.update_category(actor=owner_user, category=fx["root"], is_active=True)
    assert client.get("/fa/catalog/product/fa-hide/").status_code == 200
