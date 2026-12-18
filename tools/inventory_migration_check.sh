#!/usr/bin/env bash
# Real PostgreSQL forward / reverse / reapply verification for inventory.
# Uses a disposable database on the running project PostgreSQL container.
set -euo pipefail
DB="${1:-aip_a3_mig}"
PG_CONTAINER="${PG_CONTAINER:-aquatic-intelligence-platform-postgres-1}"
set -a
. ./.env
set +a
export POSTGRES_DB="$DB"
PY=".venv/Scripts/python.exe"

echo "=== 1. Recreate disposable database $DB ==="
docker exec -i "$PG_CONTAINER" psql -U aip -d postgres -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS $DB;" -c "CREATE DATABASE $DB OWNER aip;"

echo "=== 2. Confirm inventory migration is not applied ==="
$PY manage.py showmigrations inventory

echo "=== 3. Apply all migrations from an empty database ==="
$PY manage.py migrate --noinput

echo "=== 4. Verify inventory schema objects ==="
docker exec -i "$PG_CONTAINER" psql -U aip -d "$DB" -v ON_ERROR_STOP=1 -At <<'SQL'
SELECT 'TABLES=' || string_agg(tablename, ',' ORDER BY tablename)
FROM pg_tables WHERE schemaname='public' AND tablename LIKE 'inventory_%';
SELECT 'TRIGGERS=' || string_agg(tgname, ',' ORDER BY tgname)
FROM pg_trigger WHERE NOT tgisinternal AND tgname LIKE 'inventory_%';
SELECT 'FUNCTIONS=' || string_agg(proname, ',' ORDER BY proname)
FROM pg_proc WHERE proname LIKE 'inventory_%';
SELECT 'CONSTRAINTS=' || count(*) FROM pg_constraint
WHERE conrelid::regclass::text LIKE 'inventory_%';
SELECT 'INDEXES=' || count(*) FROM pg_indexes WHERE tablename LIKE 'inventory_%';
SQL

echo "=== 5. Insert representative rows and verify constraints/triggers ==="
$PY tools/inventory_migration_seed.py

echo "=== 6. Reverse inventory migration while applied ==="
$PY manage.py migrate inventory zero --noinput
docker exec -i "$PG_CONTAINER" psql -U aip -d "$DB" -v ON_ERROR_STOP=1 -At <<'SQL'
SELECT 'INVENTORY_TABLES_AFTER_REVERSE=' || count(*) FROM pg_tables WHERE schemaname='public' AND tablename LIKE 'inventory_%';
SELECT 'INVENTORY_TRIGGERS_AFTER_REVERSE=' || count(*) FROM pg_trigger WHERE NOT tgisinternal AND tgname LIKE 'inventory_%';
SELECT 'CATALOG_TABLES_STILL_PRESENT=' || count(*) FROM pg_tables WHERE schemaname='public' AND tablename LIKE 'catalog_%';
SELECT 'OTHER_APPS_PRESENT=' || string_agg(DISTINCT split_part(tablename,'_',1), ',' ORDER BY split_part(tablename,'_',1))
FROM pg_tables WHERE schemaname='public' AND tablename NOT LIKE 'inventory_%' AND tablename <> 'django_migrations';
SQL

echo "=== 7. Reapply inventory migration ==="
$PY manage.py migrate inventory --noinput
docker exec -i "$PG_CONTAINER" psql -U aip -d "$DB" -v ON_ERROR_STOP=1 -At <<'SQL'
SELECT 'TABLES_AFTER_REAPPLY=' || count(*) FROM pg_tables WHERE schemaname='public' AND tablename LIKE 'inventory_%';
SELECT 'TRIGGERS_AFTER_REAPPLY=' || count(*) FROM pg_trigger WHERE NOT tgisinternal AND tgname LIKE 'inventory_%';
SELECT 'CONSTRAINTS_AFTER_REAPPLY=' || count(*) FROM pg_constraint WHERE conrelid::regclass::text LIKE 'inventory_%';
SQL

echo "=== 8. Migration graph and drift ==="
$PY manage.py makemigrations --check --dry-run
$PY manage.py showmigrations inventory

echo "=== 9. Drop disposable database ==="
docker exec -i "$PG_CONTAINER" psql -U aip -d postgres -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS $DB;"
echo "MIGRATION CHECK COMPLETE"
