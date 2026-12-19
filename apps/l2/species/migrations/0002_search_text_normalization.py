from django.db import migrations, models

CREATE_INDEX = """
CREATE INDEX IF NOT EXISTS species_trans_search_gin
ON species_speciesprofiletranslation
USING GIN (to_tsvector('simple', coalesce(search_text, '')));
"""

DROP_INDEX = "DROP INDEX IF EXISTS species_trans_search_gin;"


def backfill_search_text(apps, schema_editor):
    from apps.l0.core.search import normalize_text

    SpeciesProfileTranslation = apps.get_model("species", "SpeciesProfileTranslation")
    for row in SpeciesProfileTranslation.objects.all().iterator():
        row.search_text = normalize_text(
            " ".join([row.common_name or "", row.description or "", row.care_summary or ""])
        )
        row.save(update_fields=["search_text"])


class Migration(migrations.Migration):
    dependencies = [
        ("species", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="speciesprofiletranslation",
            name="search_text",
            field=models.TextField(blank=True, editable=False),
        ),
        migrations.RunPython(backfill_search_text, migrations.RunPython.noop),
        migrations.RunSQL(CREATE_INDEX, DROP_INDEX),
    ]
