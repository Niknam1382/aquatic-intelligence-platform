from django.db import migrations

CREATE_TRIGGER = """
CREATE OR REPLACE FUNCTION compatibility_evaluation_append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'compatibility_evaluation rows are append-only';
END;
$$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS compatibility_eval_no_update ON compatibility_evaluation;
CREATE TRIGGER compatibility_eval_no_update
    BEFORE UPDATE OR DELETE ON compatibility_evaluation
    FOR EACH ROW EXECUTE FUNCTION compatibility_evaluation_append_only();
"""

DROP_TRIGGER = """
DROP TRIGGER IF EXISTS compatibility_eval_no_update ON compatibility_evaluation;
DROP FUNCTION IF EXISTS compatibility_evaluation_append_only();
"""


class Migration(migrations.Migration):
    dependencies = [
        ("compatibility", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(CREATE_TRIGGER, DROP_TRIGGER),
    ]
