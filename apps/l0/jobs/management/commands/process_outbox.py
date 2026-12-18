from __future__ import annotations

import json
from typing import Any

from django.core.management.base import BaseCommand

from apps.l0.jobs import outbox


class Command(BaseCommand):
    help = "Process one batch of due transactional outbox events."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--limit", type=int, default=None)
        parser.add_argument("--worker-name", default=None)
        parser.add_argument("--json", action="store_true", dest="as_json")

    def handle(self, *args: Any, **options: Any) -> None:
        result = outbox.process_outbox(
            limit=options["limit"],
            worker_name=options["worker_name"],
        )
        if options["as_json"]:
            self.stdout.write(json.dumps(result.as_dict()))
        else:
            self.stdout.write(
                f"claimed={result.claimed} processed={result.processed} "
                f"retried={result.retried} dead_lettered={result.dead_lettered} "
                f"skipped={result.skipped}"
            )
