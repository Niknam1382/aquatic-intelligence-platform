from django.db import migrations

FORWARD_SQL = r"""
CREATE OR REPLACE FUNCTION payments_intent_guard() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'payments_paymentintent rows cannot be deleted';
    END IF;
    IF NEW.public_id IS DISTINCT FROM OLD.public_id
       OR NEW.order_ref IS DISTINCT FROM OLD.order_ref
       OR NEW.amount_rial IS DISTINCT FROM OLD.amount_rial
       OR NEW.currency_code IS DISTINCT FROM OLD.currency_code
       OR NEW.idempotency_key IS DISTINCT FROM OLD.idempotency_key
       OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
        RAISE EXCEPTION 'payments_paymentintent identity and amount fields are immutable';
    END IF;
    IF OLD.provider_code <> '' AND NEW.provider_code IS DISTINCT FROM OLD.provider_code THEN
        RAISE EXCEPTION 'payments_paymentintent provider_code is immutable once set';
    END IF;
    IF OLD.status IN ('captured', 'cancelled')
       AND NEW.status IS DISTINCT FROM OLD.status THEN
        RAISE EXCEPTION 'payments_paymentintent terminal status is immutable';
    END IF;
    IF OLD.status = 'captured' AND NEW.captured_at IS DISTINCT FROM OLD.captured_at THEN
        RAISE EXCEPTION 'payments_paymentintent captured_at is immutable once captured';
    END IF;
    IF NEW.status = 'captured' AND NEW.captured_at IS NULL THEN
        RAISE EXCEPTION 'payments_paymentintent captured requires captured_at';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS payments_intent_guard_trigger ON payments_paymentintent;
CREATE TRIGGER payments_intent_guard_trigger
BEFORE UPDATE OR DELETE ON payments_paymentintent
FOR EACH ROW EXECUTE FUNCTION payments_intent_guard();

CREATE OR REPLACE FUNCTION payments_attempt_guard() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'payments_paymentattempt rows cannot be deleted';
    END IF;
    IF NEW.public_id IS DISTINCT FROM OLD.public_id
       OR NEW.intent_id IS DISTINCT FROM OLD.intent_id
       OR NEW.attempt_no IS DISTINCT FROM OLD.attempt_no
       OR NEW.provider_code IS DISTINCT FROM OLD.provider_code
       OR NEW.amount_rial IS DISTINCT FROM OLD.amount_rial
       OR NEW.currency_code IS DISTINCT FROM OLD.currency_code
       OR NEW.idempotency_key IS DISTINCT FROM OLD.idempotency_key
       OR NEW.provider_amount IS DISTINCT FROM OLD.provider_amount
       OR NEW.provider_currency IS DISTINCT FROM OLD.provider_currency
       OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
        RAISE EXCEPTION 'payments_paymentattempt identity fields are immutable';
    END IF;
    IF OLD.provider_reference IS NOT NULL
       AND NEW.provider_reference IS DISTINCT FROM OLD.provider_reference THEN
        RAISE EXCEPTION 'payments_paymentattempt provider_reference is immutable once set';
    END IF;
    IF OLD.status = 'captured' AND NEW.status NOT IN ('captured', 'reversed') THEN
        RAISE EXCEPTION 'captured attempt cannot leave captured except to reversed';
    END IF;
    IF OLD.status IN ('failed', 'expired', 'reversed') AND NEW.status IS DISTINCT FROM OLD.status THEN
        RAISE EXCEPTION 'payments_paymentattempt terminal status is immutable';
    END IF;
    IF OLD.status = 'amount_mismatch' AND NEW.status NOT IN ('amount_mismatch', 'captured', 'failed') THEN
        RAISE EXCEPTION 'amount_mismatch attempt must be resolved with evidence';
    END IF;
    IF OLD.captured_amount_rial IS NOT NULL
       AND NEW.captured_amount_rial IS DISTINCT FROM OLD.captured_amount_rial THEN
        RAISE EXCEPTION 'payments_paymentattempt captured_amount_rial is immutable once set';
    END IF;
    IF NEW.status = 'captured' AND NEW.captured_amount_rial IS NULL THEN
        RAISE EXCEPTION 'captured attempt requires captured_amount_rial';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS payments_attempt_guard_trigger ON payments_paymentattempt;
CREATE TRIGGER payments_attempt_guard_trigger
BEFORE UPDATE OR DELETE ON payments_paymentattempt
FOR EACH ROW EXECUTE FUNCTION payments_attempt_guard();

CREATE OR REPLACE FUNCTION payments_settlement_guard() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'payments_paymentsettlement rows cannot be deleted';
    END IF;
    IF NEW.public_id IS DISTINCT FROM OLD.public_id
       OR NEW.provider_code IS DISTINCT FROM OLD.provider_code
       OR NEW.settlement_reference IS DISTINCT FROM OLD.settlement_reference
       OR NEW.settlement_date IS DISTINCT FROM OLD.settlement_date
       OR NEW.gross_amount_rial IS DISTINCT FROM OLD.gross_amount_rial
       OR NEW.fee_amount_rial IS DISTINCT FROM OLD.fee_amount_rial
       OR NEW.net_amount_rial IS DISTINCT FROM OLD.net_amount_rial
       OR NEW.currency_code IS DISTINCT FROM OLD.currency_code
       OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
        RAISE EXCEPTION 'payments_paymentsettlement facts are immutable';
    END IF;
    IF OLD.status = 'recorded' AND NEW.status NOT IN ('recorded', 'reconciled', 'disputed') THEN
        RAISE EXCEPTION 'invalid settlement status transition';
    END IF;
    IF OLD.status IN ('reconciled', 'disputed') AND NEW.status IS DISTINCT FROM OLD.status THEN
        RAISE EXCEPTION 'settlement status is terminal once reconciled or disputed';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS payments_settlement_guard_trigger ON payments_paymentsettlement;
CREATE TRIGGER payments_settlement_guard_trigger
BEFORE UPDATE OR DELETE ON payments_paymentsettlement
FOR EACH ROW EXECUTE FUNCTION payments_settlement_guard();

CREATE OR REPLACE FUNCTION payments_callback_guard() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'payments_providercallbacklog is append-only';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS payments_callback_guard_trigger ON payments_providercallbacklog;
CREATE TRIGGER payments_callback_guard_trigger
BEFORE UPDATE OR DELETE ON payments_providercallbacklog
FOR EACH ROW EXECUTE FUNCTION payments_callback_guard();
"""

REVERSE_SQL = r"""
DROP TRIGGER IF EXISTS payments_callback_guard_trigger ON payments_providercallbacklog;
DROP TRIGGER IF EXISTS payments_settlement_guard_trigger ON payments_paymentsettlement;
DROP TRIGGER IF EXISTS payments_attempt_guard_trigger ON payments_paymentattempt;
DROP TRIGGER IF EXISTS payments_intent_guard_trigger ON payments_paymentintent;
DROP FUNCTION IF EXISTS payments_callback_guard();
DROP FUNCTION IF EXISTS payments_settlement_guard();
DROP FUNCTION IF EXISTS payments_attempt_guard();
DROP FUNCTION IF EXISTS payments_intent_guard();
"""


class Migration(migrations.Migration):
    dependencies = [("payments", "0001_initial")]
    operations = [migrations.RunSQL(FORWARD_SQL, REVERSE_SQL)]
