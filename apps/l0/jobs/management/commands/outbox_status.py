from __future__ import annotations

import json
from typing import Any

from django.core.management.base import BaseCommand

from apps.l0.jobs import outbox


class Command(BaseCommand):
    help = "Show outbox lag and status counts (queryable operational indicator)."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--json", action="store_true", dest="as_json")

    def handle(self, *args: Any, **options: Any) -> None:
        stats = outbox.outbox_stats()
        if options["as_json"]:
            self.stdout.write(json.dumps(stats))
        else:
            for key, value in stats.items():
                self.stdout.write(f"{key}={value}")
