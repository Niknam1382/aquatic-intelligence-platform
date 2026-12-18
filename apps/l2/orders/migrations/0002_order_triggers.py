from django.db import migrations

FORWARD_SQL = r"""
CREATE OR REPLACE FUNCTION orders_order_guard() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'orders_order rows cannot be deleted';
    END IF;
    IF NEW.public_id IS DISTINCT FROM OLD.public_id
       OR NEW.customer_ref IS DISTINCT FROM OLD.customer_ref
       OR NEW.checkout_submission_key IS DISTINCT FROM OLD.checkout_submission_key
       OR NEW.request_fingerprint IS DISTINCT FROM OLD.request_fingerprint
       OR NEW.currency_code IS DISTINCT FROM OLD.currency_code
       OR NEW.subtotal_rial IS DISTINCT FROM OLD.subtotal_rial
       OR NEW.discount_rial IS DISTINCT FROM OLD.discount_rial
       OR NEW.tax_rial IS DISTINCT FROM OLD.tax_rial
       OR NEW.shipping_rial IS DISTINCT FROM OLD.shipping_rial
       OR NEW.total_rial IS DISTINCT FROM OLD.total_rial
       OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
        RAISE EXCEPTION 'orders_order commercial snapshot fields are immutable';
    END IF;
    IF OLD.financial_status = 'paid' AND NEW.financial_status = 'unpaid' THEN
        RAISE EXCEPTION 'orders_order financial_status cannot return from paid to unpaid';
    END IF;
    IF OLD.financial_status IN ('partially_refunded', 'refunded')
       AND NEW.financial_status = 'unpaid' THEN
        RAISE EXCEPTION 'orders_order financial_status regression is forbidden';
    END IF;
    IF OLD.paid_at IS NOT NULL AND NEW.paid_at IS DISTINCT FROM OLD.paid_at THEN
        RAISE EXCEPTION 'orders_order paid_at is immutable once set';
    END IF;
    IF OLD.cancelled_at IS NOT NULL AND NEW.cancelled_at IS DISTINCT FROM OLD.cancelled_at THEN
        RAISE EXCEPTION 'orders_order cancelled_at is immutable once set';
    END IF;
    IF NEW.financial_status = 'paid'
       AND (NEW.payment_ref IS NULL OR NEW.captured_amount_rial IS NULL
            OR NEW.captured_amount_rial <> NEW.total_rial OR NEW.paid_at IS NULL) THEN
        RAISE EXCEPTION 'orders_order paid requires verified payment_ref, captured_amount_rial=total_rial and paid_at';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS orders_order_guard_trigger ON orders_order;
CREATE TRIGGER orders_order_guard_trigger
BEFORE UPDATE OR DELETE ON orders_order
FOR EACH ROW EXECUTE FUNCTION orders_order_guard();

CREATE OR REPLACE FUNCTION orders_orderline_guard() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'orders_orderline rows are immutable and cannot be updated or deleted';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS orders_orderline_guard_trigger ON orders_orderline;
CREATE TRIGGER orders_orderline_guard_trigger
BEFORE UPDATE OR DELETE ON orders_orderline
FOR EACH ROW EXECUTE FUNCTION orders_orderline_guard();

CREATE OR REPLACE FUNCTION orders_orderstatushistory_guard() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'orders_orderstatushistory is append-only';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS orders_orderstatushistory_guard_trigger ON orders_orderstatushistory;
CREATE TRIGGER orders_orderstatushistory_guard_trigger
BEFORE UPDATE OR DELETE ON orders_orderstatushistory
FOR EACH ROW EXECUTE FUNCTION orders_orderstatushistory_guard();

CREATE OR REPLACE FUNCTION orders_ordernote_guard() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'orders_ordernote rows cannot be deleted';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS orders_ordernote_guard_trigger ON orders_ordernote;
CREATE TRIGGER orders_ordernote_guard_trigger
BEFORE DELETE ON orders_ordernote
FOR EACH ROW EXECUTE FUNCTION orders_ordernote_guard();
"""

REVERSE_SQL = r"""
DROP TRIGGER IF EXISTS orders_ordernote_guard_trigger ON orders_ordernote;
DROP TRIGGER IF EXISTS orders_orderstatushistory_guard_trigger ON orders_orderstatushistory;
DROP TRIGGER IF EXISTS orders_orderline_guard_trigger ON orders_orderline;
DROP TRIGGER IF EXISTS orders_order_guard_trigger ON orders_order;
DROP FUNCTION IF EXISTS orders_ordernote_guard();
DROP FUNCTION IF EXISTS orders_orderstatushistory_guard();
DROP FUNCTION IF EXISTS orders_orderline_guard();
DROP FUNCTION IF EXISTS orders_order_guard();
"""


class Migration(migrations.Migration):
    dependencies = [("orders", "0001_initial")]
    operations = [migrations.RunSQL(FORWARD_SQL, REVERSE_SQL)]
