from django.db import migrations

CREATE_TRIGGER = """
CREATE OR REPLACE FUNCTION knowledge_revision_append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'knowledge_articlerevision rows are append-only';
END;
$$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS knowledge_revision_no_update ON knowledge_articlerevision;
CREATE TRIGGER knowledge_revision_no_update
    BEFORE UPDATE OR DELETE ON knowledge_articlerevision
    FOR EACH ROW EXECUTE FUNCTION knowledge_revision_append_only();
"""

DROP_TRIGGER = """
DROP TRIGGER IF EXISTS knowledge_revision_no_update ON knowledge_articlerevision;
DROP FUNCTION IF EXISTS knowledge_revision_append_only();
"""

CREATE_INDEX = """
CREATE INDEX IF NOT EXISTS knowledge_trans_search_gin
    ON knowledge_articletranslation
    USING gin (to_tsvector('simple', coalesce(search_text, '')));
"""

DROP_INDEX = "DROP INDEX IF EXISTS knowledge_trans_search_gin;"


class Migration(migrations.Migration):
    dependencies = [
        ("knowledge", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(CREATE_TRIGGER, DROP_TRIGGER),
        migrations.RunSQL(CREATE_INDEX, DROP_INDEX),
    ]
