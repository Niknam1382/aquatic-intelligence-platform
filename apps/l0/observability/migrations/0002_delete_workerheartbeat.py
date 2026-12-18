from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("observability", "0001_initial"),
        ("jobs", "0002_workerheartbeat"),
    ]

    operations = [
        migrations.DeleteModel(name="WorkerHeartbeat"),
    ]
