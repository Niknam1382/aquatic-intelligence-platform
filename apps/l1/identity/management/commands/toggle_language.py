"""Server-side language enable/disable. Disabling keeps stored translations."""

from __future__ import annotations

from typing import Any

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.l0.audit import services as audit_services
from apps.l0.core import i18n


class Command(BaseCommand):
    help = "Enable or disable a frontend language without deleting stored translation data."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("language", choices=sorted(i18n.SUPPORTED_LANGUAGES))
        parser.add_argument("--disable", action="store_true")
        parser.add_argument("--enable", action="store_true")
        parser.add_argument("--actor", default=None, help="Operator user public UUID for audit")

    def handle(self, *args: Any, **options: Any) -> None:
        if options["disable"] == options["enable"]:
            raise CommandError("Specify exactly one of --enable or --disable.")
        code = options["language"]
        enabled = bool(options["enable"])
        try:
            with transaction.atomic():
                languages = i18n.set_language_enabled(
                    actor_id=options["actor"],
                    code=code,
                    enabled=enabled,
                )
                audit_services.record(
                    actor_type="user" if options["actor"] else "system",
                    actor_id=options["actor"],
                    action="language.toggled",
                    target_type="PlatformSetting",
                    target_public_id=i18n.ACTIVE_LANGUAGES_KEY,
                    module="core",
                    source="command",
                    metadata={"language": code, "enabled": enabled, "active_languages": languages},
                )
        except Exception as exc:
            raise CommandError(str(exc)) from exc
        state = "enabled" if enabled else "disabled"
        self.stdout.write(f"{code} {state}; active languages: {', '.join(languages)}")
