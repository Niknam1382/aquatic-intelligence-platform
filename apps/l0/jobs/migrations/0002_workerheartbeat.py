"""Move WorkerHeartbeat ownership from observability to jobs (A0.5 section 6.1).

Forward: create jobs_worker_heartbeat, copy existing rows, then observability
0002 drops the old table. Reverse: observability 0002 re-creates the old table,
then this migration copies rows back and drops the new table.
"""

from django.db import migrations, models

COPY_FORWARD = """
INSERT INTO jobs_worker_heartbeat (id, kind, name, last_seen_at, metadata)
SELECT id, kind, name, last_seen_at, metadata
FROM observability_worker_heartbeat;
SELECT setval(
    pg_get_serial_sequence('jobs_worker_heartbeat', 'id'),
    COALESCE((SELECT MAX(id) FROM jobs_worker_heartbeat), 0) + 1,
    false
);
"""

COPY_REVERSE = """
INSERT INTO observability_worker_heartbeat (id, kind, name, last_seen_at, metadata)
SELECT id, kind, name, last_seen_at, metadata
FROM jobs_worker_heartbeat;
SELECT setval(
    pg_get_serial_sequence('observability_worker_heartbeat', 'id'),
    COALESCE((SELECT MAX(id) FROM observability_worker_heartbeat), 0) + 1,
    false
);
"""


class Migration(migrations.Migration):
    dependencies = [
        ("jobs", "0001_initial"),
        ("observability", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="WorkerHeartbeat",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                (
                    "kind",
                    models.CharField(
                        choices=[("worker", "Worker"), ("scheduler", "Scheduler")], max_length=16
                    ),
                ),
                ("name", models.CharField(max_length=128)),
                ("last_seen_at", models.DateTimeField(db_index=True)),
                ("metadata", models.JSONField(blank=True, default=dict)),
            ],
            options={
                "db_table": "jobs_worker_heartbeat",
                "constraints": [
                    models.UniqueConstraint(fields=("kind", "name"), name="jobs_heartbeat_unique"),
                    models.CheckConstraint(
                        condition=models.Q(("kind__in", ["worker", "scheduler"])),
                        name="jobs_heartbeat_kind_valid",
                    ),
                ],
            },
        ),
        migrations.RunSQL(COPY_FORWARD, COPY_REVERSE),
    ]
