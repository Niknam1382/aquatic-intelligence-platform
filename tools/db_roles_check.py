# ruff: noqa: E501, S603
"""Disposable PostgreSQL least-privilege role verification.

Creates a disposable database and four roles through tools/setup_db_roles.sql,
applies migrations with the migration role, then proves effective privileges by
running positive and negative SQL as each role. Drops the database and roles.
"""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_env() -> None:
    env_path = ROOT / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            text = line.strip()
            if text and not text.startswith("#") and "=" in text:
                key, value = text.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def _run(cmd: list[str], *, env: dict[str, str] | None = None, stdin: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=ROOT, env=env, input=stdin, text=True, capture_output=True, check=False)


def _exec_psql(
    args: list[str],
    *,
    sql: str | None = None,
    stdin: str | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    cmd = ["docker", "compose", "exec", "-T"]
    if env:
        for key, value in env.items():
            cmd += ["-e", f"{key}={value}"]
    cmd += ["postgres", "psql", *args]
    return _run(cmd, stdin=stdin if stdin is not None else (sql or ""))


def _admin(sql: str) -> str:
    user = os.environ.get("POSTGRES_USER", "aip")
    password = os.environ.get("POSTGRES_PASSWORD", "")
    result = _exec_psql(["-U", user, "-d", "postgres", "-v", "ON_ERROR_STOP=1", "-Atc", sql], env={"PGPASSWORD": password})
    if result.returncode != 0:
        raise RuntimeError(f"admin SQL failed: {result.stderr[:500]}")
    return result.stdout.strip()


def _as_role(role: str, password: str, db: str, sql: str) -> tuple[int, str]:
    result = _exec_psql(
        ["-U", role, "-h", "127.0.0.1", "-d", db, "-v", "ON_ERROR_STOP=1", "-Atc", sql],
        env={"PGPASSWORD": password},
    )
    return result.returncode, (result.stdout + result.stderr).strip()


def main() -> int:
    _load_env()
    stamp = datetime.now().strftime("%H%M%S")
    db = f"aip_roles_check_{stamp}"
    migrate_user = f"aip_mig_{stamp}"
    app_user = f"aip_app_{stamp}"
    backup_user = f"aip_bak_{stamp}"
    reporting_user = f"aip_rep_{stamp}"
    passwords = {
        migrate_user: f"MigratePass!{stamp}",
        app_user: f"AppPass!{stamp}",
        backup_user: f"BackupPass!{stamp}",
        reporting_user: f"ReportPass!{stamp}",
    }
    roles = list(passwords)
    admin_user = os.environ.get("POSTGRES_USER", "aip")
    admin_password = os.environ.get("POSTGRES_PASSWORD", "")
    results: dict[str, dict[str, object]] = {}
    try:
        _admin(f'DROP DATABASE IF EXISTS "{db}" WITH (FORCE)')
        _admin(f'CREATE DATABASE "{db}"')
        setup_sql = (ROOT / "tools" / "setup_db_roles.sql").read_text(encoding="utf-8")
        setup = _exec_psql(
            [
                "-U", admin_user, "-d", db, "-v", "ON_ERROR_STOP=1",
                "-v", f"db={db}",
                "-v", f"migrate_user={migrate_user}", "-v", f"migrate_password={passwords[migrate_user]}",
                "-v", f"app_user={app_user}", "-v", f"app_password={passwords[app_user]}",
                "-v", f"backup_user={backup_user}", "-v", f"backup_password={passwords[backup_user]}",
                "-v", f"reporting_user={reporting_user}", "-v", f"reporting_password={passwords[reporting_user]}",
                "-f", "-",
            ],
            stdin=setup_sql,
            env={"PGPASSWORD": admin_password},
        )
        if setup.returncode != 0:
            raise RuntimeError(f"setup_db_roles.sql failed: {setup.stderr[:1000]}")

        # Migration role applies migrations (owns schema) and collectstatic is static-only.
        migrate_env = {
            **os.environ,
            "DJANGO_SETTINGS_MODULE": "config.settings.development",
            "POSTGRES_DB": db,
            "POSTGRES_USER": migrate_user,
            "POSTGRES_PASSWORD": passwords[migrate_user],
        }
        migrate = _run([sys.executable, "manage.py", "migrate", "--noinput"], env=migrate_env)
        if migrate.returncode != 0:
            raise RuntimeError(f"migration role migrate failed: {migrate.stderr[-2000:]}")
        results["migrate_role"] = {
            "migrations_applied": True,
            "owns_schema": _as_role(migrate_user, passwords[migrate_user], db, "SELECT count(*) FROM django_migrations")[1],
        }

        # Application runtime role: DML works, DDL/role creation denied.
        app_dml = _as_role(
            app_user, passwords[app_user], db,
            "INSERT INTO core_platform_setting (key, value, description, created_at, updated_at) VALUES ('roles.check', '{}'::jsonb, '', now(), now()) "
            "ON CONFLICT (key) DO UPDATE SET value = excluded.value RETURNING key",
        )
        app_select = _as_role(app_user, passwords[app_user], db, "SELECT count(*) FROM catalog_product")
        app_delete = _as_role(app_user, passwords[app_user], db, "DELETE FROM core_platform_setting WHERE key = 'roles.check'")
        app_create = _as_role(app_user, passwords[app_user], db, "CREATE TABLE public.role_escape (id int)")
        app_drop = _as_role(app_user, passwords[app_user], db, "DROP TABLE catalog_product")
        app_create_role = _as_role(app_user, passwords[app_user], db, "CREATE ROLE escape_role")
        results["app_role"] = {
            "insert_update": app_dml[0] == 0,
            "select": app_select[0] == 0,
            "delete": app_delete[0] == 0,
            "create_table_denied": app_create[0] != 0 and "permission denied" in app_create[1].lower(),
            "drop_table_denied": app_drop[0] != 0 and "must be owner" in app_drop[1].lower(),
            "create_role_denied": app_create_role[0] != 0 and "permission denied" in app_create_role[1].lower(),
            "runtime_django_read": None,
            "debug_select": app_select[1][:300],
            "debug_dml": app_dml[1][:300],
            "debug_create": app_create[1][:300],
        }
        app_runtime = _run(
            [
                sys.executable, "manage.py", "shell", "-c",
                "from apps.l2.catalog.models import Product; print('products', Product.objects.count())",
            ],
            env={
                **os.environ,
                "DJANGO_SETTINGS_MODULE": "config.settings.development",
                "POSTGRES_DB": db,
                "POSTGRES_USER": app_user,
                "POSTGRES_PASSWORD": passwords[app_user],
                "POSTGRES_APP_USER": app_user,
            },
        )
        results["app_role"]["runtime_django_read"] = app_runtime.returncode == 0 and "products" in app_runtime.stdout

        # Backup/restore role: read-only.
        bak_select = _as_role(backup_user, passwords[backup_user], db, "SELECT count(*) FROM orders_order")
        bak_insert = _as_role(backup_user, passwords[backup_user], db, "INSERT INTO core_platform_setting (key, value, description, created_at, updated_at) VALUES ('bak', '{}'::jsonb, '', now(), now())")
        bak_create = _as_role(backup_user, passwords[backup_user], db, "CREATE TABLE public.bak_escape (id int)")
        results["backup_role"] = {
            "select": bak_select[0] == 0,
            "insert_denied": bak_insert[0] != 0 and "permission denied" in bak_insert[1].lower(),
            "create_table_denied": bak_create[0] != 0 and "permission denied" in bak_create[1].lower(),
            "debug_select": bak_select[1][:300],
        }

        # Reporting role: read-only, no writes, no DDL.
        rep_select = _as_role(reporting_user, passwords[reporting_user], db, "SELECT count(*) FROM payments_paymentattempt")
        rep_insert = _as_role(reporting_user, passwords[reporting_user], db, "INSERT INTO core_platform_setting (key, value, description, created_at, updated_at) VALUES ('rep', '{}'::jsonb, '', now(), now())")
        rep_update = _as_role(reporting_user, passwords[reporting_user], db, "UPDATE catalog_product SET sku = sku")
        rep_delete = _as_role(reporting_user, passwords[reporting_user], db, "DELETE FROM audit_auditevent")
        rep_create = _as_role(reporting_user, passwords[reporting_user], db, "CREATE TABLE public.rep_escape (id int)")
        results["reporting_role"] = {
            "select": rep_select[0] == 0,
            "insert_denied": rep_insert[0] != 0 and "permission denied" in rep_insert[1].lower(),
            "update_denied": rep_update[0] != 0 and "permission denied" in rep_update[1].lower(),
            "delete_denied": rep_delete[0] != 0 and "permission denied" in rep_delete[1].lower(),
            "create_table_denied": rep_create[0] != 0 and "permission denied" in rep_create[1].lower(),
        }

        required = [
            results["app_role"]["insert_update"],
            results["app_role"]["select"],
            results["app_role"]["delete"],
            results["app_role"]["create_table_denied"],
            results["app_role"]["drop_table_denied"],
            results["app_role"]["create_role_denied"],
            results["app_role"]["runtime_django_read"],
            results["backup_role"]["select"],
            results["backup_role"]["insert_denied"],
            results["backup_role"]["create_table_denied"],
            results["reporting_role"]["select"],
            results["reporting_role"]["insert_denied"],
            results["reporting_role"]["update_denied"],
            results["reporting_role"]["delete_denied"],
            results["reporting_role"]["create_table_denied"],
        ]
        payload = {
            "passed": all(required),
            "database": db,
            "roles": roles,
            "results": results,
        }
        if "--output" in sys.argv:
            output_path = Path(sys.argv[sys.argv.index("--output") + 1])
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(json.dumps(payload, indent=2))
        return 0 if payload["passed"] else 1
    finally:
        with contextlib.suppress(Exception):
            _admin(f'DROP DATABASE IF EXISTS "{db}" WITH (FORCE)')
        for role in roles:
            with contextlib.suppress(Exception):
                _admin(f'DROP ROLE IF EXISTS "{role}"')


if __name__ == "__main__":
    raise SystemExit(main())
