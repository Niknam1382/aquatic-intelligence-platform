from django.db import migrations

CREATE_INDEX = """
CREATE INDEX IF NOT EXISTS assistant_chunk_search_gin
    ON assistant_knowledgechunk
    USING gin (to_tsvector('simple', coalesce(search_text, '')));
"""

DROP_INDEX = "DROP INDEX IF EXISTS assistant_chunk_search_gin;"


class Migration(migrations.Migration):
    dependencies = [
        ("assistant", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(CREATE_INDEX, DROP_INDEX),
    ]
