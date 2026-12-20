"""Split-role PostgreSQL private-ledger isolation integration tests.

Creates two disposable databases and two non-superuser roles on the configured
disposable PostgreSQL server:

* business role: DML on business_probe only, no private table access;
* private role: DML on private_probe only, no business DB access;
* Django router: private_ledger app routes only to the private alias and never
  migrates to the business database.

The test never uses a role superuser connection to perform the access checks.
Admin credentials are used only to provision and drop the disposable objects.
"""

from __future__ import annotations

import uuid

import psycopg
import pytest
from django.conf import settings
from django.db import connections
from django.test import Client, override_settings
from psycopg import sql

from apps.l1.identity.mfa import MFA_SESSION_KEY, MFA_SESSION_USER_KEY
from apps.l4.private_ledger.middleware import SESSION_REAUTH_KEY, private_alias_ready
from apps.l4.private_ledger.router import PRIVATE_ALIAS, PrivateLedgerRouter


@pytest.fixture
def isolated_databases():
    suffix = uuid.uuid4().hex[:8]
    biz_role = f"aip_biz_{suffix}"
    priv_role = f"aip_priv_{suffix}"
    biz_db = f"aip_biz_{suffix}"
    priv_db = f"aip_priv_{suffix}"
    biz_pass = "BizRolePass!2026"
    priv_pass = "PrivRolePass!2026"
    admin = settings.DATABASES["default"]
    conninfo = {
        "host": admin["HOST"],
        "port": admin["PORT"],
        "user": admin["USER"],
        "password": admin["PASSWORD"],
        "dbname": "postgres",
    }
    with psycopg.connect(**conninfo, autocommit=True) as conn:
        conn.execute(
            sql.SQL("CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT").format(
                sql.Identifier(biz_role), sql.Literal(biz_pass)
            )
        )
        conn.execute(
            sql.SQL("CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT").format(
                sql.Identifier(priv_role), sql.Literal(priv_pass)
            )
        )
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(biz_db)))
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(priv_db)))
        for db_name in (biz_db, priv_db):
            conn.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(sql.Identifier(db_name)))
        grant_connect = sql.SQL("GRANT CONNECT ON DATABASE {} TO {}")
        conn.execute(grant_connect.format(sql.Identifier(biz_db), sql.Identifier(biz_role)))
        # Business role may connect to the private DB only to be denied schema/table access.
        conn.execute(grant_connect.format(sql.Identifier(priv_db), sql.Identifier(priv_role)))
        conn.execute(grant_connect.format(sql.Identifier(priv_db), sql.Identifier(biz_role)))
    # Provision probes inside each database with the admin role.
    for db_name in (biz_db, priv_db):
        with psycopg.connect(**{**conninfo, "dbname": db_name}, autocommit=True) as conn:
            conn.execute("REVOKE ALL ON SCHEMA public FROM PUBLIC")
            conn.execute("CREATE TABLE public.business_probe (id integer PRIMARY KEY, secret text)")
            conn.execute("CREATE TABLE public.private_probe (id integer PRIMARY KEY, secret text)")
            role = biz_role if db_name == biz_db else priv_role
            conn.execute(
                sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(role))
            )
            table = "business_probe" if db_name == biz_db else "private_probe"
            conn.execute(
                sql.SQL("GRANT SELECT, INSERT, UPDATE, DELETE ON public.{} TO {}").format(
                    sql.Identifier(table), sql.Identifier(role)
                )
            )
    info = {
        "biz_role": biz_role,
        "priv_role": priv_role,
        "biz_db": biz_db,
        "priv_db": priv_db,
        "biz_pass": biz_pass,
        "priv_pass": priv_pass,
        "host": admin["HOST"],
        "port": admin["PORT"],
    }
    try:
        yield info
    finally:
        with psycopg.connect(**conninfo, autocommit=True) as conn:
            for db_name in (biz_db, priv_db):
                conn.execute(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = %s AND pid <> pg_backend_pid()",
                    [db_name],
                )
                conn.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(db_name)))
            for role in (biz_role, priv_role):
                conn.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(role)))


def _connect(info: dict[str, str], role: str, password: str, dbname: str) -> psycopg.Connection:
    return psycopg.connect(
        host=info["host"],
        port=info["port"],
        user=role,
        password=password,
        dbname=dbname,
        autocommit=True,
    )


def _assert_permission_denied(conn: psycopg.Connection, statement: str) -> None:
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute(statement)


@pytest.mark.django_db(transaction=True)
def test_split_role_database_privileges_and_no_cross_database_fk(isolated_databases):
    info = isolated_databases
    # Business role: business probe works; private probe read/write/create denied.
    with _connect(info, info["biz_role"], info["biz_pass"], info["biz_db"]) as biz_business:
        biz_business.execute("INSERT INTO public.business_probe VALUES (1, 'ok')")
        assert biz_business.execute("SELECT secret FROM public.business_probe").fetchone()[0] == "ok"
        assert biz_business.execute("SELECT current_user, current_database()").fetchone() == (
            info["biz_role"],
            info["biz_db"],
        )
        _assert_permission_denied(biz_business, "CREATE TABLE public.should_fail (id int)")
    with _connect(info, info["biz_role"], info["biz_pass"], info["priv_db"]) as biz_private:
        _assert_permission_denied(biz_private, "SELECT * FROM public.private_probe")
        _assert_permission_denied(
            biz_private, "INSERT INTO public.private_probe VALUES (1, 'leak')"
        )
        _assert_permission_denied(
            biz_private, "UPDATE public.private_probe SET secret = 'x'"
        )
        _assert_permission_denied(biz_private, "DELETE FROM public.private_probe")
        _assert_permission_denied(biz_private, "CREATE TABLE public.should_fail (id int)")
    # Private role: private probe works; business DB connection denied; create denied.
    with _connect(info, info["priv_role"], info["priv_pass"], info["priv_db"]) as priv:
        priv.execute("INSERT INTO public.private_probe VALUES (1, 'private-ok')")
        assert priv.execute("SELECT secret FROM public.private_probe").fetchone()[0] == "private-ok"
        priv.execute("UPDATE public.private_probe SET secret = 'private-updated' WHERE id = 1")
        priv.execute("DELETE FROM public.private_probe WHERE id = 1")
        _assert_permission_denied(priv, "CREATE TABLE public.should_fail (id int)")
    expected_error = (psycopg.errors.InsufficientPrivilege, psycopg.OperationalError)
    with pytest.raises(expected_error), _connect(
        info, info["priv_role"], info["priv_pass"], info["biz_db"]
    ) as priv_business:
        priv_business.execute("SELECT * FROM public.business_probe")
    # No cross-database foreign keys: PostgreSQL rejects a foreign key to the other DB
    # (the referenced table is simply absent in the private database).
    with _connect(info, info["priv_role"], info["priv_pass"], info["priv_db"]) as priv:
        _assert_permission_denied(
            priv,
            "ALTER TABLE public.private_probe ADD CONSTRAINT cross_fk "
            "FOREIGN KEY (id) REFERENCES public.business_probe(id)",
        )


@pytest.mark.django_db(databases=["default", "private_ledger"], transaction=True)
def test_django_router_and_alias_connection_use_private_database(isolated_databases):
    info = isolated_databases
    router = PrivateLedgerRouter()
    fake_private = type(
        "PrivateModel",
        (),
        {"_meta": type("Meta", (), {"app_label": "private_ledger"})()},
    )()
    fake_business = type(
        "BusinessModel",
        (),
        {"_meta": type("Meta", (), {"app_label": "reporting"})()},
    )()
    assert router.db_for_read(fake_private) == PRIVATE_ALIAS
    assert router.db_for_write(fake_private) == PRIVATE_ALIAS
    assert router.db_for_read(fake_business) is None
    assert router.allow_migrate("default", "private_ledger") is False
    assert router.allow_migrate(PRIVATE_ALIAS, "reporting") is False
    assert router.allow_migrate(PRIVATE_ALIAS, "private_ledger") is True
    assert router.allow_relation(fake_private, fake_private) is True
    assert router.allow_relation(fake_private, fake_business) is False
    default_conn = connections["default"]
    private_conn = connections[PRIVATE_ALIAS]
    original_default = dict(default_conn.settings_dict)
    original_private = dict(private_conn.settings_dict)
    connections.close_all()
    try:
        default_conn.settings_dict.update(
            {"NAME": info["biz_db"], "USER": info["biz_role"], "PASSWORD": info["biz_pass"]}
        )
        private_conn.settings_dict.update(
            {"NAME": info["priv_db"], "USER": info["priv_role"], "PASSWORD": info["priv_pass"]}
        )
        assert private_alias_ready() is True
        with default_conn.cursor() as cursor:
            cursor.execute("SELECT current_user, current_database()")
            assert cursor.fetchone() == (info["biz_role"], info["biz_db"])
        with private_conn.cursor() as cursor:
            cursor.execute("SELECT current_user, current_database()")
            assert cursor.fetchone() == (info["priv_role"], info["priv_db"])
    finally:
        connections.close_all()
        default_conn.settings_dict.clear()
        default_conn.settings_dict.update(original_default)
        private_conn.settings_dict.clear()
        private_conn.settings_dict.update(original_private)
        connections.close_all()


@pytest.mark.django_db(transaction=True)
@pytest.mark.filterwarnings("ignore:Overriding setting DATABASES")
def test_missing_or_misconfigured_alias_fails_closed_and_owner_gate_independent(owner_user, support_user):
    original = dict(settings.DATABASES)
    # Missing alias fails closed.
    missing = {"default": original["default"]}
    with override_settings(DATABASES=missing, AIP_PRIVATE_LEDGER_ENABLED=True):
        assert private_alias_ready() is False
    # Same database name as business fails closed.
    reused = {
        **original,
        PRIVATE_ALIAS: {**original["default"], "NAME": original["default"]["NAME"]},
    }
    with override_settings(DATABASES=reused, AIP_PRIVATE_LEDGER_ENABLED=True):
        assert private_alias_ready() is False
    # Gate disabled fails closed even with a distinct alias.
    with override_settings(AIP_PRIVATE_LEDGER_ENABLED=False):
        assert private_alias_ready() is False
    # Owner-only authorization remains enforced independently of DB routing.
    client = Client()
    client.force_login(support_user)
    session = client.session
    session[MFA_SESSION_USER_KEY] = str(support_user.pk)
    session[MFA_SESSION_KEY] = int(__import__("time").time())
    session[SESSION_REAUTH_KEY] = int(__import__("time").time())
    session.save()
    assert client.get("/owner/ledger/").status_code == 403
