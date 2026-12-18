"""Secure owner bootstrap.

No default username, email, or password exists. Email is required as an
argument; the password comes from AIP_BOOTSTRAP_OWNER_PASSWORD or an
interactive prompt (never from a CLI argument). Refuses to run when an active
owner already exists.
"""

from __future__ import annotations

import getpass
import os
import sys
from typing import Any

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.l0.audit import services as audit_services
from apps.l1.identity.capabilities import ROLE_OWNER
from apps.l1.identity.models import User, UserRole
from apps.l1.identity.services import assign_role


class Command(BaseCommand):
    help = "Create the first owner account with an explicit email and a secure password."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--email", required=True, help="Owner email address (login identifier)")
        parser.add_argument("--full-name", default="", help="Owner display name (optional)")

    def _read_password(self) -> str:
        env_password = os.environ.get("AIP_BOOTSTRAP_OWNER_PASSWORD", "")
        if env_password:
            return env_password
        if not sys.stdin.isatty():
            raise CommandError(
                "No password available. Set AIP_BOOTSTRAP_OWNER_PASSWORD or run interactively."
            )
        first = getpass.getpass("Owner password: ")
        second = getpass.getpass("Repeat owner password: ")
        if first != second:
            raise CommandError("Passwords do not match.")
        return first

    def handle(self, *args: Any, **options: Any) -> None:
        email = str(options["email"]).strip().lower()
        if not email:
            raise CommandError("An email address is required.")
        if UserRole.objects.filter(role__code=ROLE_OWNER, user__is_active=True).exists():
            raise CommandError("An active owner already exists. Owner bootstrap refuses to run again.")
        if User.objects.filter(email__iexact=email).exists():
            raise CommandError("A user with this email already exists. Refusing to promote it silently.")
        password = self._read_password()
        if len(password) < 12:
            raise CommandError("Owner password must be at least 12 characters.")
        candidate = User(email=email, full_name=str(options.get("full_name") or ""))
        try:
            validate_password(password, user=candidate)
        except ValidationError as exc:
            raise CommandError("Password rejected: " + " ".join(exc.messages)) from exc
        with transaction.atomic():
            user = User.objects.create_superuser(
                email=email,
                password=password,
                full_name=str(options.get("full_name") or ""),
            )
            assign_role(
                actor_id=None,
                user=user,
                role_code=ROLE_OWNER,
                reason="Owner bootstrap command",
            )
            audit_services.record(
                actor_type="system",
                actor_id=None,
                action="identity.owner.bootstrapped",
                target_type="User",
                target_public_id=user.public_id,
                module="identity",
                source="command",
                metadata={"email": user.email},
            )
        self.stdout.write(
            self.style.SUCCESS(f"Owner account created: {user.email} ({user.public_id})")
        )
