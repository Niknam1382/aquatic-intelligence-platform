from __future__ import annotations

import json
from typing import Any

from django.core.management.base import BaseCommand, CommandError

from apps.l0.jobs import outbox


class Command(BaseCommand):
    help = "Safely replay a dead-lettered outbox event (operator action, audited)."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("event_id", help="Outbox event UUID")
        parser.add_argument("--actor", required=True, help="Operator user public UUID for the audit trail")
        parser.add_argument("--reason", required=True, help="Reason for the replay")
        parser.add_argument(
            "--requeue-handler",
            default=None,
            help="Delete the ProcessedEvent marker for one handler (audited; use only after a fix).",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        try:
            event = outbox.replay_dead_letter(
                options["event_id"],
                actor_id=options["actor"],
                reason=options["reason"],
                requeue_handler=options["requeue_handler"],
            )
        except Exception as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(
            json.dumps({"event_id": str(event.event_id), "status": event.status, "attempts": event.attempts})
        )
