-- Least-privilege PostgreSQL roles for staging/production (run as cluster admin).
-- Connect to the target database (not the postgres maintenance database): schema
-- grants and default privileges apply to the database psql is connected to.
-- Usage (passwords supplied by ops; never commit real values):
--   psql "$ADMIN_DATABASE_URL" \
--     -v db=aip_staging \
--     -v migrate_user=aip_migrate -v migrate_password='***' \
--     -v app_user=aip_app -v app_password='***' \
--     -v backup_user=aip_backup -v backup_password='***' \
--     -v reporting_user=aip_reporting -v reporting_password='***' \
--     -f tools/setup_db_roles.sql
--
-- Roles:
--   * migrate: owns schema, runs migrations + collectstatic.
--   * app: runtime web/worker/scheduler; DML only, no DDL, no superuser.
--   * backup: read-only dump role (for pg_dump).
--   * reporting: read-only operational reporting.
-- Verify pg_hba/network isolation is enforced by Compose/staging network too.

\set ON_ERROR_STOP on

REVOKE ALL ON DATABASE :"db" FROM PUBLIC;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;

CREATE ROLE :"migrate_user" LOGIN PASSWORD :'migrate_password' NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
CREATE ROLE :"app_user" LOGIN PASSWORD :'app_password' NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
CREATE ROLE :"backup_user" LOGIN PASSWORD :'backup_password' NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
CREATE ROLE :"reporting_user" LOGIN PASSWORD :'reporting_password' NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;

ALTER DATABASE :"db" OWNER TO :"migrate_user";
GRANT CONNECT ON DATABASE :"db" TO :"app_user", :"backup_user", :"reporting_user";
GRANT USAGE ON SCHEMA public TO :"app_user", :"backup_user", :"reporting_user";

ALTER SCHEMA public OWNER TO :"migrate_user";
GRANT CREATE, USAGE ON SCHEMA public TO :"migrate_user";

-- Existing objects (rerun after migrations for newly created tables).
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO :"app_user";
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO :"app_user";
GRANT SELECT ON ALL TABLES IN SCHEMA public TO :"backup_user", :"reporting_user";
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO :"backup_user", :"reporting_user";

-- Future objects created by the migration role.
ALTER DEFAULT PRIVILEGES FOR ROLE :"migrate_user" IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO :"app_user";
ALTER DEFAULT PRIVILEGES FOR ROLE :"migrate_user" IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO :"app_user";
ALTER DEFAULT PRIVILEGES FOR ROLE :"migrate_user" IN SCHEMA public
  GRANT SELECT ON TABLES TO :"backup_user", :"reporting_user";
ALTER DEFAULT PRIVILEGES FOR ROLE :"migrate_user" IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO :"backup_user", :"reporting_user";

-- Application runtime must never create schema objects or administer the cluster.
ALTER ROLE :"app_user" SET default_transaction_read_only = off;
ALTER ROLE :"app_user" SET statement_timeout = '30s';
ALTER ROLE :"app_user" SET lock_timeout = '5s';
