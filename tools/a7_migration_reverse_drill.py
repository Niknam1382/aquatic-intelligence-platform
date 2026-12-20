"""A7 migration forward/reverse/reapply drill on a disposable PostgreSQL database.

Creates a dedicated database named aip_a7_drill (never the shared/default DB),
applies the complete migration graph, reverses every A7 migration in dependency
order, verifies tables/triggers/functions/sequence removal, reapplies, and runs
an inline integrity probe (balanced posting, immutability trigger, reversal).

Usage:
    python tools/a7_migration_reverse_drill.py [--out path.json]
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DRILL_DB = "aip_a7_drill"
A7_TABLES = [
    "livestock_batch",
    "livestock_animal",
    "livestock_healthobservation",
    "livestock_holdingparameterlog",
    "livestock_passportpublication",
    "breeding_colony",
    "breeding_cycle",
    "breeding_batch",
    "breeding_parentlink",
    "breeding_sourcerecord",
    "breeding_populationestimate",
    "breeding_cost",
    "breeding_waterparameterlog",
    "breeding_mortalityrecord",
    "support_ticket",
    "support_ticketmessage",
    "support_doaclaim",
    "support_doaevidence",
    "support_claimdecision",
    "accounting_account",
    "accounting_ledgerconfig",
    "accounting_journalentry",
    "accounting_journalline",
    "accounting_expense",
    "accounting_supplierinvoice",
    "accounting_reconciliationissue",
    "accounting_periodsnapshot",
    "accounting_alertrule",
    "accounting_alert",
    "reporting_reportsnapshot",
    "reporting_savedreport",
    "reporting_dashboardwidgetconfig",
]
REVERSE_STEPS = [
    ["reporting", "zero"],
    ["accounting", "0001"],
    ["accounting", "zero"],
    ["support", "zero"],
    ["breeding", "zero"],
    ["livestock", "zero"],
]
INTEGRITY_PROBE = r"""
import uuid
from datetime import date
from django.db import DatabaseError, transaction
from django.contrib.auth import get_user_model
from apps.l1.identity.services import assign_role
from apps.l4.accounting import services
from apps.l4.accounting.models import JournalEntry
User = get_user_model()
owner = User.objects.create_user(
    email="drill-owner@example.com",
    password="DrillStrongPass!2026",
    full_name="Drill Owner",
    is_staff=True,
)
assign_role(actor_id=None, user=owner, role_code="owner", reason="drill")
services.seed_chart_of_accounts(actor=None)
with transaction.atomic():
    entry, created = services._post_entry_internal(
        source_type="drill", source_id=str(uuid.uuid4()), external_key="drill-key",
        accounting_date=date.today(), memo="Drill balanced entry",
        lines=[{"account_code": "1000", "debit": 1000}, {"account_code": "3000", "credit": 1000}],
        actor_id=None,
    )
assert created and entry.lines.count() == 2
blocked = False
try:
    with transaction.atomic():
        JournalEntry.objects.filter(pk=entry.pk).update(memo="tamper")
except DatabaseError:
    blocked = True
assert blocked, "immutability trigger did not block update"
rev = services.reverse_entry(actor=owner, entry_id=entry.public_id, reason="drill")
print("REVERSAL_OK" if rev.entry_type == "reversal" else "REVERSAL_BAD")
"""


def _admin_conn():
    return psycopg.connect(
        host=os.environ.get("POSTGRES_HOST", "127.0.0.1"),
        port=os.environ.get("POSTGRES_PORT", "5432"),
        user=os.environ.get("POSTGRES_USER", "aip"),
        password=os.environ.get("POSTGRES_PASSWORD", ""),
        dbname="postgres",
        autocommit=True,
    )


def _drill_env() -> dict[str, str]:
    env = dict(os.environ)
    env["POSTGRES_DB"] = DRILL_DB
    env.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.test")
    env.setdefault("DJANGO_SECRET_KEY", "drill-only-secret-key-0123456789abcdef")
    env.setdefault("AIP_MFA_ENCRYPTION_KEY", "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")
    env.setdefault("DJANGO_ALLOWED_HOSTS", "testserver,localhost,127.0.0.1")
    return env


def _manage(args: list[str], env: dict[str, str]) -> str:
    proc = subprocess.run(  # noqa: S603 - fixed manage.py arguments only

        [sys.executable, str(ROOT / "manage.py"), *args],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"manage.py {' '.join(args)} failed:\n{proc.stdout}\n{proc.stderr}")
    return proc.stdout


def _query_conn():
    return psycopg.connect(
        host=os.environ.get("POSTGRES_HOST", "127.0.0.1"),
        port=os.environ.get("POSTGRES_PORT", "5432"),
        user=os.environ.get("POSTGRES_USER", "aip"),
        password=os.environ.get("POSTGRES_PASSWORD", ""),
        dbname=DRILL_DB,
    )


def _inspect() -> dict[str, Any]:
    with _query_conn() as conn:
        tables = [
            row[0]
            for row in conn.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname='public' "
                "AND tablename = ANY(%s) ORDER BY tablename",
                [A7_TABLES],
            ).fetchall()
        ]
        triggers = [
            row[0]
            for row in conn.execute(
                """
                SELECT t.tgname
                FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid
                WHERE NOT t.tgisinternal AND c.relname LIKE 'accounting_%'
                ORDER BY t.tgname
                """
            ).fetchall()
        ]
        functions = [
            row[0]
            for row in conn.execute(
                "SELECT proname FROM pg_proc WHERE pronamespace = 'public'::regnamespace "
                "AND proname LIKE 'accounting_%' ORDER BY proname"
            ).fetchall()
        ]
        sequence = conn.execute(
            "SELECT to_regclass('public.accounting_journal_entry_no_seq') IS NOT NULL"
        ).fetchone()[0]
        columns = conn.execute(
            "SELECT count(*) FROM information_schema.columns "
            "WHERE table_schema='public' AND table_name = ANY(%s)",
            [A7_TABLES],
        ).fetchone()[0]
    return {
        "a7_table_count": len(tables),
        "a7_tables": tables,
        "accounting_trigger_count": len(triggers),
        "accounting_triggers": triggers,
        "accounting_function_count": len(functions),
        "accounting_functions": functions,
        "entry_sequence_exists": bool(sequence),
        "a7_column_count": columns,
    }


def main() -> int:
    out_path = None
    args = sys.argv[1:]
    if "--out" in args:
        out_path = args[args.index("--out") + 1]
    if DRILL_DB != "aip_a7_drill" or "drill" not in DRILL_DB:
        raise SystemExit("Refusing to run migration drill outside the named disposable drill database.")
    env = _drill_env()
    with _admin_conn() as admin:
        admin.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = %s AND pid <> pg_backend_pid()",
            [DRILL_DB],
        )
        admin.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(DRILL_DB)))
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(DRILL_DB)))
    report: dict[str, Any] = {"database": DRILL_DB, "steps": []}
    try:
        _manage(["migrate", "--noinput"], env)
        forward = _inspect()
        report["forward"] = forward
        report["steps"].append("forward_migrate")
        assert forward["a7_table_count"] == len(A7_TABLES), forward
        assert forward["accounting_trigger_count"] == 12, forward
        assert forward["entry_sequence_exists"] is True
        for step in REVERSE_STEPS:
            _manage(["migrate", *step], env)
            report["steps"].append("reverse " + " ".join(step))
        reversed_state = _inspect()
        report["reversed"] = reversed_state
        assert reversed_state["a7_table_count"] == 0, reversed_state
        assert reversed_state["accounting_trigger_count"] == 0, reversed_state
        assert reversed_state["accounting_function_count"] == 0, reversed_state
        assert reversed_state["entry_sequence_exists"] is False
        _manage(["migrate", "--noinput"], env)
        reapplied = _inspect()
        report["reapplied"] = reapplied
        assert reapplied["a7_table_count"] == len(A7_TABLES), reapplied
        assert reapplied["accounting_trigger_count"] == 12, reapplied
        assert reapplied["entry_sequence_exists"] is True
        probe = subprocess.run(  # noqa: S603 - fixed local manage.py command
            [sys.executable, str(ROOT / "manage.py"), "shell", "-c", INTEGRITY_PROBE],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
        )
        report["integrity_probe_stdout"] = probe.stdout.strip()
        report["integrity_probe_returncode"] = probe.returncode
        if probe.returncode != 0 or "REVERSAL_OK" not in probe.stdout:
            raise RuntimeError(f"Integrity probe failed:\n{probe.stdout}\n{probe.stderr}")
        # Verify migration recorder state is clean vs disk.
        drift = subprocess.run(  # noqa: S603 - fixed local manage.py command
            [sys.executable, str(ROOT / "manage.py"), "makemigrations", "--check", "--dry-run"],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
        )
        report["migration_drift_exit"] = drift.returncode
        assert drift.returncode == 0, drift.stdout + drift.stderr
        report["passed"] = True
    finally:
        with _admin_conn() as admin:
            admin.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = %s AND pid <> pg_backend_pid()",
                [DRILL_DB],
            )
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(DRILL_DB)))
    text = json.dumps(report, indent=2)
    if out_path:
        Path(out_path).write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
