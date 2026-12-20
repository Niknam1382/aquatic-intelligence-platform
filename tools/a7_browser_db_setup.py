"""Create the disposable private-ledger browser database/role for A7 browser checks.

Idempotent and restricted to disposable verification environments. Reads
POSTGRES_* admin credentials plus PRIVATE_POSTGRES_DB, PRIVATE_POSTGRES_USER and
PRIVATE_POSTGRES_PASSWORD.
"""

from __future__ import annotations

import os

import psycopg
from psycopg import sql


def main() -> None:
    private_db = os.environ.get("PRIVATE_POSTGRES_DB", "").strip()
    private_user = os.environ.get("PRIVATE_POSTGRES_USER", "").strip()
    private_password = os.environ.get("PRIVATE_POSTGRES_PASSWORD", "")
    if not private_db or not private_user or not private_password:
        raise SystemExit("PRIVATE_POSTGRES_DB/USER/PASSWORD are required")
    if "private" not in private_db:
        raise SystemExit("Refusing to create a private browser database without 'private' in its name")
    with psycopg.connect(
        host=os.environ.get("POSTGRES_HOST", "127.0.0.1"),
        port=os.environ.get("POSTGRES_PORT", "5432"),
        user=os.environ.get("POSTGRES_USER", "aip"),
        password=os.environ.get("POSTGRES_PASSWORD", ""),
        dbname="postgres",
        autocommit=True,
    ) as conn:
        role_exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [private_user]).fetchone()
        if not role_exists:
            conn.execute(
                sql.SQL(
                    "CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT"
                ).format(sql.Identifier(private_user), sql.Literal(private_password))
            )
        else:
            conn.execute(
                sql.SQL("ALTER ROLE {} WITH LOGIN PASSWORD {}").format(
                    sql.Identifier(private_user), sql.Literal(private_password)
                )
            )
        db_exists = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", [private_db]).fetchone()
        if not db_exists:
            conn.execute(
                sql.SQL("CREATE DATABASE {} OWNER {}").format(
                    sql.Identifier(private_db), sql.Identifier(private_user)
                )
            )
        conn.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(sql.Identifier(private_db)))
    print(f"private browser database ready: {private_db} ({private_user})")


if __name__ == "__main__":
    main()
