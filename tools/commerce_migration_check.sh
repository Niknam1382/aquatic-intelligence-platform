#!/usr/bin/env bash
# Real PostgreSQL forward / reverse / reapply verification for A4 commerce modules.
# Uses a disposable database on the running project PostgreSQL container.
set -euo pipefail
DB="${1:-aip_a4_mig}"
PG_CONTAINER="${PG_CONTAINER:-aquatic-intelligence-platform-postgres-1}"
set -a
. ./.env
set +a
export POSTGRES_DB="$DB"
export AIP_COMMERCE_CHECKOUT_ENABLED=true
export AIP_PAYMENT_TEST_ADAPTER_ENABLED=true
PY=".venv/Scripts/python.exe"

echo "=== 1. Recreate disposable database $DB ==="
docker exec -i "$PG_CONTAINER" psql -U aip -d postgres -v ON_ERROR_STOP=1 \
  -c "DROP DATABASE IF EXISTS $DB WITH (FORCE);" -c "CREATE DATABASE $DB OWNER aip;"

echo "=== 2. Apply all migrations from an empty database ==="
$PY manage.py migrate --noinput --settings=config.settings.development

echo "=== 3. Verify A4 schema objects ==="
docker exec -i "$PG_CONTAINER" psql -U aip -d "$DB" -v ON_ERROR_STOP=1 -At <<'SQL'
SELECT 'TABLES=' || string_agg(tablename, ',' ORDER BY tablename)
FROM pg_tables WHERE schemaname='public'
  AND (tablename LIKE 'orders_%' OR tablename LIKE 'payments_%' OR tablename LIKE 'cart_%');
SELECT 'TRIGGERS=' || string_agg(tgname, ',' ORDER BY tgname)
FROM pg_trigger WHERE NOT tgisinternal
  AND (tgname LIKE 'orders_%' OR tgname LIKE 'payments_%' OR tgname LIKE 'cart_%');
SELECT 'CONSTRAINTS=' || count(*) FROM pg_constraint
WHERE conrelid::regclass::text ~ '^(orders_|payments_|cart_)';
SELECT 'INDEXES=' || count(*) FROM pg_indexes
WHERE tablename ~ '^(orders_|payments_|cart_)';
SQL

echo "=== 4. Insert representative commerce data through domain services ==="
$PY tools/commerce_migration_seed.py

echo "=== 5. Verify rows and guards in PostgreSQL ==="
docker exec -i "$PG_CONTAINER" psql -U aip -d "$DB" -v ON_ERROR_STOP=1 -At <<'SQL'
SELECT 'ORDERS=' || count(*) FROM orders_order;
SELECT 'ORDER_LINES=' || count(*) FROM orders_orderline;
SELECT 'INTENTS=' || count(*) FROM payments_paymentintent;
SELECT 'ATTEMPTS=' || count(*) FROM payments_paymentattempt;
SELECT 'SETTLEMENTS=' || count(*) FROM payments_paymentsettlement;
SELECT 'OUTBOX_COMMERCE=' || count(*) FROM jobs_outbox_event
  WHERE event_type IN ('checkout.completed','order.created','order.paid','payment.captured','settlement.recorded');
SELECT 'CART_CONVERTED=' || count(*) FROM cart_cart WHERE status='converted';
SELECT 'CAPTURED_ORDER_PAID=' || count(*) FROM orders_order WHERE financial_status='paid' AND stock_status='committed';
SQL
# Trigger guard checks: immutable order snapshot and append-only payment rows.
docker exec -i "$PG_CONTAINER" psql -U aip -d "$DB" -v ON_ERROR_STOP=0 -At <<'SQL'
DO $$
BEGIN
  BEGIN
    UPDATE orders_order SET total_rial = total_rial + 1;
    RAISE EXCEPTION 'order snapshot update was not blocked';
  EXCEPTION WHEN others THEN
    IF SQLERRM LIKE '%order snapshot update was not blocked%' THEN RAISE; END IF;
    RAISE NOTICE 'ORDER_SNAPSHOT_GUARD=ok';
  END;
  BEGIN
    DELETE FROM payments_paymentattempt;
    RAISE EXCEPTION 'payment attempt delete was not blocked';
  EXCEPTION WHEN others THEN
    IF SQLERRM LIKE '%payment attempt delete was not blocked%' THEN RAISE; END IF;
    RAISE NOTICE 'PAYMENT_DELETE_GUARD=ok';
  END;
  BEGIN
    UPDATE payments_paymentattempt SET amount_rial = 1;
    RAISE EXCEPTION 'payment amount update was not blocked';
  EXCEPTION WHEN others THEN
    IF SQLERRM LIKE '%payment amount update was not blocked%' THEN RAISE; END IF;
    RAISE NOTICE 'PAYMENT_AMOUNT_GUARD=ok';
  END;
END $$;
SQL

echo "=== 6. Reverse commerce migrations (payments, cart, orders) while applied ==="
$PY manage.py migrate payments zero --noinput --settings=config.settings.development
$PY manage.py migrate cart zero --noinput --settings=config.settings.development
$PY manage.py migrate orders zero --noinput --settings=config.settings.development
docker exec -i "$PG_CONTAINER" psql -U aip -d "$DB" -v ON_ERROR_STOP=1 -At <<'SQL'
SELECT 'COMMERCE_TABLES_AFTER_REVERSE=' || count(*) FROM pg_tables
WHERE schemaname='public' AND tablename ~ '^(orders_|payments_|cart_)';
SELECT 'COMMERCE_TRIGGERS_AFTER_REVERSE=' || count(*) FROM pg_trigger
WHERE NOT tgisinternal AND tgname ~ '^(orders_|payments_|cart_)';
SELECT 'CATALOG_TABLES_STILL_PRESENT=' || count(*) FROM pg_tables
WHERE schemaname='public' AND tablename LIKE 'catalog_%';
SELECT 'INVENTORY_TABLES_STILL_PRESENT=' || count(*) FROM pg_tables
WHERE schemaname='public' AND tablename LIKE 'inventory_%';
SQL

echo "=== 7. Reapply commerce migrations ==="
$PY manage.py migrate --noinput --settings=config.settings.development
docker exec -i "$PG_CONTAINER" psql -U aip -d "$DB" -v ON_ERROR_STOP=1 -At <<'SQL'
SELECT 'TABLES_AFTER_REAPPLY=' || count(*) FROM pg_tables
WHERE schemaname='public' AND tablename ~ '^(orders_|payments_|cart_)';
SELECT 'TRIGGERS_AFTER_REAPPLY=' || count(*) FROM pg_trigger
WHERE NOT tgisinternal AND tgname ~ '^(orders_|payments_|cart_)';
SELECT 'CONSTRAINTS_AFTER_REAPPLY=' || count(*) FROM pg_constraint
WHERE conrelid::regclass::text ~ '^(orders_|payments_|cart_)';
SQL

echo "=== 8. Migration graph and drift ==="
$PY manage.py makemigrations --check --dry-run --settings=config.settings.development
$PY manage.py showmigrations orders payments cart --settings=config.settings.development

echo "=== 9. Drop disposable database ==="
docker exec -i "$PG_CONTAINER" psql -U aip -d postgres -v ON_ERROR_STOP=1 \
  -c "DROP DATABASE IF EXISTS $DB WITH (FORCE);"
echo "COMMERCE MIGRATION CHECK COMPLETE"
