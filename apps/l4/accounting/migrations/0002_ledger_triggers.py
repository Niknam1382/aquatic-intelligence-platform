from django.db import migrations

FORWARD_SQL = r"""
CREATE SEQUENCE IF NOT EXISTS accounting_journal_entry_no_seq START WITH 1 INCREMENT BY 1;

CREATE OR REPLACE FUNCTION accounting_journalentry_guard() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'accounting_journalentry rows are append-only and cannot be updated or deleted';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS accounting_journalentry_guard_trigger ON accounting_journalentry;
CREATE TRIGGER accounting_journalentry_guard_trigger
BEFORE UPDATE OR DELETE ON accounting_journalentry
FOR EACH ROW EXECUTE FUNCTION accounting_journalentry_guard();

CREATE OR REPLACE FUNCTION accounting_journalline_guard() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'accounting_journalline rows are append-only and cannot be updated or deleted';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS accounting_journalline_guard_trigger ON accounting_journalline;
CREATE TRIGGER accounting_journalline_guard_trigger
BEFORE UPDATE OR DELETE ON accounting_journalline
FOR EACH ROW EXECUTE FUNCTION accounting_journalline_guard();

CREATE OR REPLACE FUNCTION accounting_ledgerconfig_guard() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'accounting_ledgerconfig cannot be deleted';
    END IF;
    IF NEW.functional_currency IS DISTINCT FROM OLD.functional_currency THEN
        IF EXISTS (SELECT 1 FROM accounting_journalentry) THEN
            RAISE EXCEPTION 'functional_currency cannot change while journal entries exist';
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS accounting_ledgerconfig_guard_trigger ON accounting_ledgerconfig;
CREATE TRIGGER accounting_ledgerconfig_guard_trigger
BEFORE UPDATE OR DELETE ON accounting_ledgerconfig
FOR EACH ROW EXECUTE FUNCTION accounting_ledgerconfig_guard();

CREATE OR REPLACE FUNCTION accounting_assert_functional_currency() RETURNS trigger AS $$
DECLARE configured varchar(3);
BEGIN
    SELECT functional_currency INTO configured
    FROM accounting_ledgerconfig WHERE id = 1 FOR SHARE;
    IF configured IS NULL THEN
        RAISE EXCEPTION 'accounting_ledgerconfig row is missing' USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.currency_code IS DISTINCT FROM configured THEN
        RAISE EXCEPTION 'currency % does not match functional currency %',
            NEW.currency_code, configured USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS accounting_entry_currency_trigger ON accounting_journalentry;
CREATE TRIGGER accounting_entry_currency_trigger
BEFORE INSERT ON accounting_journalentry
FOR EACH ROW EXECUTE FUNCTION accounting_assert_functional_currency();

DROP TRIGGER IF EXISTS accounting_line_currency_trigger ON accounting_journalline;
CREATE TRIGGER accounting_line_currency_trigger
BEFORE INSERT ON accounting_journalline
FOR EACH ROW EXECUTE FUNCTION accounting_assert_functional_currency();

CREATE OR REPLACE FUNCTION accounting_assert_entry_has_lines() RETURNS trigger AS $$
DECLARE line_count integer;
BEGIN
    SELECT count(*) INTO line_count FROM accounting_journalline WHERE entry_id = NEW.id;
    IF line_count < 2 THEN
        RAISE EXCEPTION 'journal entry % requires at least two lines', NEW.id
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS accounting_journalentry_has_lines_trigger ON accounting_journalentry;
CREATE CONSTRAINT TRIGGER accounting_journalentry_has_lines_trigger
AFTER INSERT OR UPDATE ON accounting_journalentry
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION accounting_assert_entry_has_lines();

CREATE OR REPLACE FUNCTION accounting_assert_entry_balanced() RETURNS trigger AS $$
DECLARE
    target_entry_id bigint;
    line_count integer;
    total_debit numeric;
    total_credit numeric;
    entry_currency varchar(3);
    configured varchar(3);
BEGIN
    IF TG_OP = 'DELETE' THEN
        target_entry_id := OLD.entry_id;
    ELSE
        target_entry_id := NEW.entry_id;
    END IF;
    SELECT count(*), COALESCE(sum(debit_amount_rial), 0), COALESCE(sum(credit_amount_rial), 0)
    INTO line_count, total_debit, total_credit
    FROM accounting_journalline WHERE entry_id = target_entry_id;
    SELECT currency_code INTO entry_currency FROM accounting_journalentry WHERE id = target_entry_id;
    IF entry_currency IS NULL THEN
        RETURN NULL;
    END IF;
    IF line_count < 2 THEN
        RAISE EXCEPTION 'journal entry % requires at least two lines', target_entry_id
            USING ERRCODE = 'check_violation';
    END IF;
    IF total_debit <= 0 OR total_debit <> total_credit THEN
        RAISE EXCEPTION 'journal entry % is unbalanced (debit %, credit %)',
            target_entry_id, total_debit, total_credit USING ERRCODE = 'check_violation';
    END IF;
    IF EXISTS (
        SELECT 1 FROM accounting_journalline
        WHERE entry_id = target_entry_id AND currency_code <> entry_currency
    ) THEN
        RAISE EXCEPTION 'journal line currency does not match entry currency'
            USING ERRCODE = 'check_violation';
    END IF;
    SELECT functional_currency INTO configured FROM accounting_ledgerconfig WHERE id = 1;
    IF configured IS NULL OR entry_currency <> configured THEN
        RAISE EXCEPTION 'journal entry currency does not match functional currency'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS accounting_journalline_balanced_trigger ON accounting_journalline;
CREATE CONSTRAINT TRIGGER accounting_journalline_balanced_trigger
AFTER INSERT OR UPDATE OR DELETE ON accounting_journalline
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION accounting_assert_entry_balanced();

CREATE OR REPLACE FUNCTION accounting_assert_reversal_target() RETURNS trigger AS $$
DECLARE target_type varchar(16);
BEGIN
    IF NEW.entry_type = 'reversal' THEN
        SELECT entry_type INTO target_type FROM accounting_journalentry WHERE id = NEW.reverses_entry_id;
        IF target_type IS NULL THEN
            RAISE EXCEPTION 'reversal target entry does not exist';
        END IF;
        IF target_type <> 'original' THEN
            RAISE EXCEPTION 'reversal target must be an original entry';
        END IF;
        IF EXISTS (SELECT 1 FROM accounting_journalentry WHERE reverses_entry_id = NEW.reverses_entry_id) THEN
            RAISE EXCEPTION 'journal entry is already reversed';
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS accounting_entry_reversal_guard_trigger ON accounting_journalentry;
CREATE TRIGGER accounting_entry_reversal_guard_trigger
BEFORE INSERT ON accounting_journalentry
FOR EACH ROW EXECUTE FUNCTION accounting_assert_reversal_target();

CREATE OR REPLACE FUNCTION accounting_assert_reversal_lines() RETURNS trigger AS $$
DECLARE mismatch integer;
BEGIN
    IF NEW.entry_type <> 'reversal' THEN
        RETURN NULL;
    END IF;
    SELECT count(*) INTO mismatch FROM (
        SELECT account_id, credit_amount_rial AS debit_amount_rial,
               debit_amount_rial AS credit_amount_rial, currency_code
        FROM accounting_journalline WHERE entry_id = NEW.reverses_entry_id
        EXCEPT
        SELECT account_id, debit_amount_rial, credit_amount_rial, currency_code
        FROM accounting_journalline WHERE entry_id = NEW.id
    ) diff;
    IF mismatch > 0 THEN
        RAISE EXCEPTION 'reversal lines do not mirror original lines' USING ERRCODE = 'check_violation';
    END IF;
    SELECT count(*) INTO mismatch FROM (
        SELECT account_id, debit_amount_rial, credit_amount_rial, currency_code
        FROM accounting_journalline WHERE entry_id = NEW.id
        EXCEPT
        SELECT account_id, credit_amount_rial AS debit_amount_rial,
               debit_amount_rial AS credit_amount_rial, currency_code
        FROM accounting_journalline WHERE entry_id = NEW.reverses_entry_id
    ) diff2;
    IF mismatch > 0 THEN
        RAISE EXCEPTION 'reversal contains lines not present in original' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS accounting_entry_reversal_lines_trigger ON accounting_journalentry;
CREATE CONSTRAINT TRIGGER accounting_entry_reversal_lines_trigger
AFTER INSERT ON accounting_journalentry
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION accounting_assert_reversal_lines();

CREATE OR REPLACE FUNCTION accounting_expense_guard() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'accounting_expense rows are immutable and cannot be updated or deleted';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS accounting_expense_guard_trigger ON accounting_expense;
CREATE TRIGGER accounting_expense_guard_trigger
BEFORE UPDATE OR DELETE ON accounting_expense
FOR EACH ROW EXECUTE FUNCTION accounting_expense_guard();

CREATE OR REPLACE FUNCTION accounting_periodsnapshot_guard() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'accounting_periodsnapshot rows are immutable and cannot be updated or deleted';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS accounting_periodsnapshot_guard_trigger ON accounting_periodsnapshot;
CREATE TRIGGER accounting_periodsnapshot_guard_trigger
BEFORE UPDATE OR DELETE ON accounting_periodsnapshot
FOR EACH ROW EXECUTE FUNCTION accounting_periodsnapshot_guard();

CREATE OR REPLACE FUNCTION accounting_supplierinvoice_guard() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'accounting_supplierinvoice rows cannot be deleted';
    END IF;
    IF NEW.invoice_no IS DISTINCT FROM OLD.invoice_no
       OR NEW.supplier_ref IS DISTINCT FROM OLD.supplier_ref
       OR NEW.invoice_date IS DISTINCT FROM OLD.invoice_date
       OR NEW.amount_rial IS DISTINCT FROM OLD.amount_rial
       OR NEW.currency_code IS DISTINCT FROM OLD.currency_code
       OR NEW.recorded_by IS DISTINCT FROM OLD.recorded_by
       OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
        RAISE EXCEPTION 'accounting_supplierinvoice financial facts are immutable';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS accounting_supplierinvoice_guard_trigger ON accounting_supplierinvoice;
CREATE TRIGGER accounting_supplierinvoice_guard_trigger
BEFORE UPDATE OR DELETE ON accounting_supplierinvoice
FOR EACH ROW EXECUTE FUNCTION accounting_supplierinvoice_guard();
"""

REVERSE_SQL = r"""
DROP TRIGGER IF EXISTS accounting_supplierinvoice_guard_trigger ON accounting_supplierinvoice;
DROP FUNCTION IF EXISTS accounting_supplierinvoice_guard();
DROP TRIGGER IF EXISTS accounting_periodsnapshot_guard_trigger ON accounting_periodsnapshot;
DROP FUNCTION IF EXISTS accounting_periodsnapshot_guard();
DROP TRIGGER IF EXISTS accounting_expense_guard_trigger ON accounting_expense;
DROP FUNCTION IF EXISTS accounting_expense_guard();
DROP TRIGGER IF EXISTS accounting_entry_reversal_lines_trigger ON accounting_journalentry;
DROP FUNCTION IF EXISTS accounting_assert_reversal_lines();
DROP TRIGGER IF EXISTS accounting_entry_reversal_guard_trigger ON accounting_journalentry;
DROP FUNCTION IF EXISTS accounting_assert_reversal_target();
DROP TRIGGER IF EXISTS accounting_journalline_balanced_trigger ON accounting_journalline;
DROP FUNCTION IF EXISTS accounting_assert_entry_balanced();
DROP TRIGGER IF EXISTS accounting_journalentry_has_lines_trigger ON accounting_journalentry;
DROP FUNCTION IF EXISTS accounting_assert_entry_has_lines();
DROP TRIGGER IF EXISTS accounting_line_currency_trigger ON accounting_journalline;
DROP TRIGGER IF EXISTS accounting_entry_currency_trigger ON accounting_journalentry;
DROP FUNCTION IF EXISTS accounting_assert_functional_currency();
DROP TRIGGER IF EXISTS accounting_ledgerconfig_guard_trigger ON accounting_ledgerconfig;
DROP FUNCTION IF EXISTS accounting_ledgerconfig_guard();
DROP TRIGGER IF EXISTS accounting_journalline_guard_trigger ON accounting_journalline;
DROP FUNCTION IF EXISTS accounting_journalline_guard();
DROP TRIGGER IF EXISTS accounting_journalentry_guard_trigger ON accounting_journalentry;
DROP FUNCTION IF EXISTS accounting_journalentry_guard();
DROP SEQUENCE IF EXISTS accounting_journal_entry_no_seq;
"""


class Migration(migrations.Migration):
    dependencies = [("accounting", "0001_initial")]
    operations = [migrations.RunSQL(FORWARD_SQL, REVERSE_SQL)]
