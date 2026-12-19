from django.db import migrations, models

BACKFILL_FORWARD = None

CREATE_INDEX = """
DROP INDEX IF EXISTS catalog_prodtrans_search_gin;
CREATE INDEX catalog_prodtrans_search_gin
ON catalog_producttranslation
USING GIN (to_tsvector('simple', coalesce(search_text, '')));
"""

RESTORE_INDEX = """
DROP INDEX IF EXISTS catalog_prodtrans_search_gin;
CREATE INDEX catalog_prodtrans_search_gin
ON catalog_producttranslation
USING GIN (
  to_tsvector('simple',
    coalesce(name, '') || ' ' || coalesce(short_description, '') || ' ' || coalesce(description, '')
  )
);
"""


def backfill_search_text(apps, schema_editor):
    from apps.l0.core.search import normalize_text

    ProductTranslation = apps.get_model("catalog", "ProductTranslation")
    for row in ProductTranslation.objects.all().iterator():
        row.search_text = normalize_text(
            " ".join([row.name or "", row.short_description or "", row.description or ""])
        )
        row.save(update_fields=["search_text"])


class Migration(migrations.Migration):
    dependencies = [
        ("catalog", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="producttranslation",
            name="search_text",
            field=models.TextField(blank=True, editable=False),
        ),
        migrations.RunPython(backfill_search_text, migrations.RunPython.noop),
        migrations.RunSQL(CREATE_INDEX, RESTORE_INDEX),
    ]
