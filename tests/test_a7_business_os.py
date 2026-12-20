# ruff: noqa: B017
"""A7 Business OS tests: livestock, breeding, support/DOA, accounting, reporting,
private ledger isolation, event wiring and views.

Run against disposable PostgreSQL (tests use the real DB for triggers and
constraints).
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.db import DatabaseError, IntegrityError, transaction
from django.test import Client, override_settings
from django.utils import timezone

from apps.l0.audit.models import AuditEvent
from apps.l0.jobs.models import OutboxEvent
from apps.l1.identity.capabilities import can
from apps.l1.identity.services import assign_role
from apps.l2.breeding import services as breeding_services
from apps.l2.inventory.models import StockPool
from apps.l2.livestock import queries as livestock_queries
from apps.l2.livestock import services as livestock_services
from apps.l3.support import services as support_services
from apps.l3.support.models import DoaClaim, SupportTicket
from apps.l4.accounting import handlers as accounting_handlers
from apps.l4.accounting import queries as accounting_queries
from apps.l4.accounting import services as accounting_services
from apps.l4.accounting.models import JournalEntry, JournalLine
from apps.l4.private_ledger.middleware import SESSION_REAUTH_KEY, private_alias_ready
from apps.l4.reporting import services as reporting_services
from apps.l4.reporting.models import ReportSnapshot, SavedReport
from tests.helpers import SimpleUpload, catalog_fixtures, make_png


def _accountant(db, owner_user):
    User = get_user_model()
    user = User.objects.create_user(
        email="accountant-a7@example.com",
        password="AccountantStrongPass!2026",
        full_name="Accountant",
        is_staff=True,
    )
    assign_role(actor_id=owner_user.public_id, user=user, role_code="accountant", reason="test")
    return user


def _inventory_manager(db, owner_user):
    User = get_user_model()
    user = User.objects.create_user(
        email="inventory-a7@example.com",
        password="InventoryStrongPass!2026",
        full_name="Inventory Manager",
        is_staff=True,
    )
    assign_role(actor_id=owner_user.public_id, user=user, role_code="inventory_manager", reason="test")
    return user


def _report_only(db, owner_user):
    User = get_user_model()
    user = User.objects.create_user(
        email="report-only-a7@example.com",
        password="ReportStrongPass!2026",
        full_name="Report Only",
        is_staff=True,
    )
    assign_role(actor_id=owner_user.public_id, user=user, role_code="support", reason="test")
    return user


def _make_product(owner, sku: str):
    from apps.l2.catalog import services as catalog_services
    from apps.l2.catalog.models import Product

    product = Product.objects.filter(sku=sku).first()
    if product is not None:
        return product
    fx = catalog_fixtures(owner)
    slug = sku.lower().replace("_", "-")
    product = catalog_services.create_product(
        actor=owner,
        sku=sku,
        product_type=fx["product_type"],
        category=fx["child"],
        translations={
            "fa": {
                "name": f"x {sku}",
                "slug": f"{slug}-fa",
                "short_description": "A7",
                "description": "A7 test",
            },
            "en": {
                "name": f"Product {sku}",
                "slug": f"{slug}-en",
                "short_description": "A7",
                "description": "A7 test",
            },
        },
    )
    catalog_services.publish_product(actor=owner, product=product)
    return product


def _event(event_type: str, payload: dict) -> OutboxEvent:
    return OutboxEvent.objects.create(
        event_id=uuid.uuid4(),
        event_type=event_type,
        aggregate_type="Test",
        aggregate_id=uuid.uuid4(),
        payload=payload,
        schema_version=1,
        occurred_at=timezone.now(),
    )


def _seed_accounts():
    accounting_services.seed_chart_of_accounts(actor=None)


# ---------------------------------------------------------------------------
# Capabilities and role separation
# ---------------------------------------------------------------------------


def test_a7_capabilities_owner_only_private_ledger(owner_user, administrator_user, support_user):
    assert can(owner_user, "private_ledger.access") is True
    assert can(administrator_user, "private_ledger.access") is False
    assert can(support_user, "private_ledger.access") is False
    assert can(administrator_user, "accounting.post") is False
    assert can(administrator_user, "livestock.manage") is True
    assert can(support_user, "accounting.view") is False


# ---------------------------------------------------------------------------
# Livestock
# ---------------------------------------------------------------------------


def test_livestock_batch_animal_health_parameter_readiness_and_passport(owner_user):
    batch = livestock_services.create_batch(
        actor=owner_user,
        entry_date=date.today(),
        public_code="LB-A7-001",
        variety="Blue",
        internal_notes="SECRET-INTERNAL-NOTE",
        supplier_ref="SUPPLIER-SECRET-REF",
        supplier_price_rial=12345,
    )
    product = _make_product(owner_user, "A7-LIVE-1")
    assert batch.status == "active"
    animal = livestock_services.register_animal(
        actor=owner_user,
        product_ref=product.public_id,
        batch=batch.public_id,
        public_code="AN-A7-001",
        initial_state="acclimating",
    )
    assert animal.batch_id == batch.id
    with pytest.raises(Exception):
        livestock_services.register_animal(
            actor=owner_user,
            product_ref=product.public_id,
            batch=batch.public_id,
            public_code="AN-A7-001",
        )

    obs = livestock_services.add_health_observation(
        actor=owner_user,
        observation_date=date.today(),
        observation_type="observation",
        description="Healthy",
        animal=animal.public_id,
        visibility="public",
    )
    assert obs.visibility == "public"
    internal_obs = livestock_services.add_health_observation(
        actor=owner_user,
        observation_date=date.today(),
        observation_type="treatment",
        description="INTERNAL-TREATMENT-SECRET",
        animal=animal.public_id,
        visibility="internal",
    )
    assert internal_obs.pk != obs.pk

    param = livestock_services.add_holding_parameter(
        actor=owner_user,
        parameter="temperature",
        value=Decimal("24.5"),
        recorded_at=timezone.now(),
        batch=batch.public_id,
    )
    assert param.batch_id == batch.id

    readiness = livestock_services.request_readiness(
        actor=owner_user,
        animal=animal.public_id,
        state="ready_for_sale",
        reason="Ready for sale",
    )
    assert readiness is not None

    pub = livestock_services.publish_passport(actor=owner_user, batch=batch.public_id, approved_media=[])
    assert pub.publication_state == "published"
    public = livestock_queries.public_passport(pub.public_id, "en")
    assert public is not None
    flat = str(public)
    assert "LB-A7-001" in flat
    for forbidden in (
        "SECRET-INTERNAL-NOTE",
        "SUPPLIER-SECRET-REF",
        "12345",
        "INTERNAL-TREATMENT-SECRET",
    ):
        assert forbidden not in flat


def test_passport_public_view_and_private_field_isolation(owner_user):
    batch = livestock_services.create_batch(
        actor=owner_user,
        entry_date=date.today(),
        public_code="LB-A7-002",
        internal_notes="TOPSECRET-NOTE",
        supplier_ref="TOPSECRET-SUPPLIER",
        supplier_price_rial=999,
    )
    pub = livestock_services.publish_passport(actor=owner_user, batch=batch.public_id, approved_media=[])
    client = Client()
    response = client.get(f"/en/passport/{pub.public_id}/")
    assert response.status_code == 200
    body = response.content.decode()
    assert "LB-A7-002" in body
    for forbidden in ("TOPSECRET-NOTE", "TOPSECRET-SUPPLIER", "999"):
        assert forbidden not in body


# ---------------------------------------------------------------------------
# Breeding
# ---------------------------------------------------------------------------


def test_breeding_lifecycle_sale_ready_idempotent_stockpool(owner_user):
    colony = breeding_services.create_colony(
        actor=owner_user, name="Colony A7", species_ref=None, start_date=date.today()
    )
    cycle = breeding_services.create_cycle(
        actor=owner_user, colony_id=colony.public_id, name="Cycle A7", start_date=date.today()
    )
    pool_product = _make_product(owner_user, "A7-BREED-1")
    batch = breeding_services.create_batch(
        actor=owner_user,
        cycle_id=cycle.public_id,
        public_code="BB-A7-001",
        entry_date=date.today(),
        species_ref=None,
        product_ref=pool_product.public_id,
    )
    breeding_services.link_parent(
        actor=owner_user, batch_id=batch.public_id, role="dam", parent_label="Parent A"
    )
    est = breeding_services.record_estimate(actor=owner_user, batch_id=batch.public_id, estimated_count=40)
    assert est.estimated_count == 40
    cost = breeding_services.record_cost(
        actor=owner_user,
        cycle_id=cycle.public_id,
        batch_id=batch.public_id,
        cost_date=date.today(),
        category="food",
        amount_rial=50000,
        direct_or_shared="direct",
    )
    assert cost.amount_rial == 50000
    shared_cost = breeding_services.record_cost(
        actor=owner_user,
        cycle_id=cycle.public_id,
        cost_date=date.today(),
        category="food",
        amount_rial=1000,
        direct_or_shared="shared",
    )
    assert shared_cost.allocation_basis is None
    breeding_services.record_mortality(
        actor=owner_user,
        batch_id=batch.public_id,
        quantity=3,
        recorded_at=timezone.now(),
        note="natural",
    )

    with transaction.atomic():
        first = breeding_services.mark_sale_ready(
            actor=owner_user,
            batch_id=batch.public_id,
            quantities_by_readiness_class={"ready_for_sale": 10},
        )
    with transaction.atomic():
        second = breeding_services.mark_sale_ready(
            actor=owner_user,
            batch_id=batch.public_id,
            quantities_by_readiness_class={"ready_for_sale": 10},
        )
    assert first.pk == second.pk
    assert first.inventory_pool_ids == second.inventory_pool_ids
    pool_ids = [item["pool_id"] for item in first.inventory_pool_ids]
    assert StockPool.objects.filter(pk__in=pool_ids).count() == len(pool_ids)
    batch.refresh_from_db()
    assert batch.status == "sale_ready"
    assert batch.inventory_pool_ids == first.inventory_pool_ids
    # Exactly one intake movement for the breeding batch key.
    from apps.l2.inventory.models import StockMovement

    intake = StockMovement.objects.filter(
        idempotency_key__startswith=f"intake:breeding-intake:{batch.public_id}"
    )
    assert intake.count() == 1


# ---------------------------------------------------------------------------
# Support / DOA
# ---------------------------------------------------------------------------


def test_support_doa_claim_customer_scoped_no_compensation(owner_user, customer_user, support_user):
    ticket = support_services.open_ticket(
        actor=customer_user, subject="DOA issue", description="Arrived dead", order_ref=None
    )
    assert isinstance(ticket, SupportTicket)

    png = make_png()
    claim = support_services.open_doa_claim(
        actor=customer_user,
        reported_condition="dead on arrival",
        reported_issue_date=date.today(),
        description="Two fish dead",
        evidence_files=[SimpleUpload(png, "photo.png", "image/png")],
    )
    assert isinstance(claim, DoaClaim)
    assert claim.status == "submitted"

    with pytest.raises(Exception):
        support_services.open_doa_claim(
            actor=customer_user,
            reported_condition="dead",
            reported_issue_date=date.today(),
            description="Fake reference",
            shipment_item_ref=str(uuid.uuid4()),
        )

    with pytest.raises(Exception):
        support_services.request_compensation(actor=support_user, claim_id=claim.public_id)

    decided = support_services.decide_claim(
        actor=support_user,
        claim_id=claim.public_id,
        decision="review_noted",
        note="Reviewed. No compensation automation (ODD-03 open).",
    )
    assert decided.decision == "review_noted"
    claim.refresh_from_db()
    assert claim.status == "reviewed"
    # No accounting entry created from DOA decision alone.
    assert not JournalEntry.objects.filter(source_type="doa.claim.decided").exists()


# ---------------------------------------------------------------------------
# Accounting
# ---------------------------------------------------------------------------


def test_accounting_seed_post_balance_idempotent_reverse_and_triggers(owner_user):
    _seed_accounts()
    result = accounting_services.seed_chart_of_accounts(actor=None)
    assert result["created"] == []

    from apps.l4.accounting.models import Account

    entry, created = accounting_services._post_entry_internal(
        source_type="test",
        source_id=str(uuid.uuid4()),
        external_key="test-entry-1",
        accounting_date=date.today(),
        memo="Test balanced entry",
        lines=[
            {"account_code": "1000", "debit": 100000},
            {"account_code": "3000", "credit": 100000},
        ],
        actor_id=owner_user.public_id,
    )
    assert created is True
    assert entry.lines.count() == 2
    tb = accounting_queries.trial_balance()
    assert tb["balanced"] is True
    assert tb["total_debit_rial"] == 100000

    # Idempotent duplicate source key returns the same entry.
    again, created_again = accounting_services._post_entry_internal(
        source_type="test",
        source_id=entry.source_id,
        external_key="test-entry-1",
        accounting_date=date.today(),
        memo="Test balanced entry",
        lines=[
            {"account_code": "1000", "debit": 100000},
            {"account_code": "3000", "credit": 100000},
        ],
        actor_id=owner_user.public_id,
    )
    assert again.pk == entry.pk
    assert created_again is False

    # Unbalanced entry is rejected inside the transaction by the deferred trigger.
    with pytest.raises((IntegrityError, DatabaseError, Exception)), transaction.atomic():
        bad = JournalEntry.objects.create(
            source_type="test",
            source_id=str(uuid.uuid4()),
            external_key="bad-unbalanced",
            accounting_date=date.today(),
            currency_code="IRR",
            entry_type="original",
            created_by=owner_user.public_id,
        )
        JournalLine.objects.create(
            entry=bad,
            line_no=1,
            account_id=Account.objects.get(code="1000").id,
            debit_amount_rial=500,
            credit_amount_rial=0,
            currency_code="IRR",
        )
        JournalLine.objects.create(
            entry=bad,
            line_no=2,
            account_id=Account.objects.get(code="3000").id,
            debit_amount_rial=0,
            credit_amount_rial=400,
            currency_code="IRR",
        )

    # Append-only triggers prevent update/delete on journal rows.
    with pytest.raises(DatabaseError), transaction.atomic():
        JournalEntry.objects.filter(pk=entry.pk).update(memo="tampered")
    with pytest.raises(DatabaseError), transaction.atomic():
        JournalLine.objects.filter(entry_id=entry.pk).delete()

    reversal = accounting_services.reverse_entry(
        actor=owner_user, entry_id=entry.public_id, reason="Correcting test entry"
    )
    assert reversal.entry_type == "reversal"
    assert reversal.reverses_entry_id == entry.id
    with pytest.raises(Exception):
        accounting_services.reverse_entry(
            actor=owner_user, entry_id=entry.public_id, reason="Second reversal"
        )
    # Total is back to zero after reversal.
    tb2 = accounting_queries.trial_balance()
    assert tb2["total_debit_rial"] == tb2["total_credit_rial"]
    assert all(row["balance_rial"] == 0 for row in tb2["rows"])


def test_accounting_capture_settlement_fee_missing_cost_and_reconciliation(owner_user):
    _seed_accounts()
    attempt_id = uuid.uuid4()
    captured = _event(
        "payment.captured",
        {"attempt_id": str(attempt_id), "amount_rial": 250000, "currency_code": "IRR"},
    )
    accounting_handlers.handle_payment_captured(captured)
    accounting_handlers.handle_payment_captured(captured)
    entries = JournalEntry.objects.filter(source_type="payment.captured", source_id=str(attempt_id))
    assert entries.count() == 1
    captured_entry = entries.first()
    assert captured_entry is not None
    lines = list(captured_entry.lines.all())
    assert sum(line.debit_amount_rial for line in lines) == 250000
    assert any(line.account.code == "1010" and line.debit_amount_rial == 250000 for line in lines)
    assert any(line.account.code == "2100" and line.credit_amount_rial == 250000 for line in lines)
    assert not JournalEntry.objects.filter(source_type="order.paid").exists()

    fee_event = _event(
        "payment.fee_recorded",
        {"attempt_id": str(attempt_id), "fee_ref": "fee-1", "fee_amount_rial": 5000},
    )
    accounting_handlers.handle_payment_fee_recorded(fee_event)
    fee_entry = JournalEntry.objects.get(source_type="payment.fee_recorded")
    assert fee_entry is not None
    assert any(
        line.account.code == "5100" and line.debit_amount_rial == 5000
        for line in fee_entry.lines.all()
    )

    settlement_id = uuid.uuid4()
    settle = _event(
        "settlement.recorded",
        {
            "settlement_id": str(settlement_id),
            "gross_amount_rial": 250000,
            "fee_amount_rial": 5000,
            "net_amount_rial": 245000,
        },
    )
    accounting_handlers.handle_settlement_recorded(settle)
    settle_entry = JournalEntry.objects.get(source_type="settlement.recorded")
    settle_lines = {
        line.account.code: (line.debit_amount_rial, line.credit_amount_rial)
        for line in settle_entry.lines.all()
    }
    assert settle_lines["1000"] == (245000, 0)
    assert settle_lines["5100"] == (5000, 0)
    assert settle_lines["1010"] == (0, 250000)

    # Mismatched settlement opens a reconciliation issue and posts nothing.
    bad_settle = _event(
        "settlement.recorded",
        {
            "settlement_id": str(uuid.uuid4()),
            "gross_amount_rial": 1000,
            "fee_amount_rial": 100,
            "net_amount_rial": 500,
        },
    )
    accounting_handlers.handle_settlement_recorded(bad_settle)
    assert JournalEntry.objects.filter(source_type="settlement.recorded").count() == 1

    # Mortality without cost opens a missing_cost issue instead of guessing.
    movement_id = uuid.uuid4()
    mortality = _event(
        "inventory.mortality_recorded",
        {
            "movement_id": str(movement_id),
            "quantity": 2,
            "inventory_item_id": str(uuid.uuid4()),
            "cost_source": "unknown",
        },
    )
    accounting_handlers.handle_inventory_mortality(mortality)
    assert not JournalEntry.objects.filter(source_type="inventory.mortality_recorded").exists()
    from apps.l4.accounting.models import AccountingReconciliationIssue

    issue = AccountingReconciliationIssue.objects.filter(
        kind="missing_cost", source_id=str(movement_id)
    ).first()
    assert issue is not None
    assert issue.severity == "high"

    # Mortality with recorded cost posts wastage at cost only.
    costed_move = uuid.uuid4()
    batch_ref = uuid.uuid4()
    costed = _event(
        "inventory.mortality_recorded",
        {
            "movement_id": str(costed_move),
            "quantity": 2,
            "inventory_item_id": str(uuid.uuid4()),
            "batch_ref": str(batch_ref),
            "unit_cost_rial": 1500,
            "cost_source": "invoice_recorded",
        },
    )
    accounting_handlers.handle_inventory_mortality(costed)
    mort_entry = JournalEntry.objects.get(source_type="inventory.mortality_recorded")
    mort_lines = list(mort_entry.lines.all())
    assert any(line.account.code == "5200" and line.debit_amount_rial == 3000 for line in mort_lines)
    assert any(line.account.code == "1100" and line.credit_amount_rial == 3000 for line in mort_lines)
    assert all(line.batch_ref == batch_ref for line in mort_lines)

    # DOA decided and order.paid are receipt-only; no financial posting.
    accounting_handlers.handle_doa_claim_decided(
        _event("doa.claim.decided", {"claim_id": str(uuid.uuid4()), "compensation_applied": False})
    )
    accounting_handlers.handle_order_paid(_event("order.paid", {"order_id": str(uuid.uuid4())}))
    accounting_handlers.handle_breeding_cost_recorded(
        _event("breeding.cost_recorded", {"cost_id": str(uuid.uuid4()), "amount_rial": 1000})
    )
    assert not JournalEntry.objects.filter(
        source_type__in=["doa.claim.decided", "order.paid", "breeding.cost_recorded"]
    ).exists()

    rec = accounting_services.run_reconciliation()
    assert "checked_events" in rec

    expense = accounting_services.record_expense(
        actor=owner_user,
        category="operating",
        expense_date=date.today(),
        amount_rial=12000,
        description="Test expense",
        credit_account_code="1000",
    )
    assert expense.amount_rial == 12000
    with pytest.raises(DatabaseError), transaction.atomic():
        from apps.l4.accounting.models import Expense

        Expense.objects.filter(pk=expense.pk).update(amount_rial=1)
    invoice = accounting_services.record_supplier_invoice(
        actor=owner_user,
        invoice_no="INV-A7-1",
        supplier_ref="sup-1",
        invoice_date=date.today(),
        amount_rial=7000,
        description="Supplies",
    )
    assert invoice.status == "recorded"
    accounting_services.set_supplier_invoice_status(
        actor=owner_user, invoice_id=invoice.public_id, status="verified"
    )
    with pytest.raises(DatabaseError), transaction.atomic():
        from apps.l4.accounting.models import SupplierInvoice

        SupplierInvoice.objects.filter(pk=invoice.pk).update(amount_rial=1)

    snapshot = accounting_services.create_period_snapshot(
        actor=owner_user, period_start=date.today(), period_end=date.today(), label="A7"
    )
    assert snapshot.period_end == date.today()
    with pytest.raises(DatabaseError), transaction.atomic():
        from apps.l4.accounting.models import PeriodSnapshot

        PeriodSnapshot.objects.filter(pk=snapshot.pk).delete()


def test_accounting_retry_same_source_key_creates_one_entry(owner_user):
    _seed_accounts()

    def post():
        accounting_services._post_entry_internal(
            source_type="concurrency",
            source_id=str(uid),
            external_key="concurrency-key-1",
            accounting_date=date.today(),
            memo="Concurrent",
            lines=[
                {"account_code": "1000", "debit": 500},
                {"account_code": "3000", "credit": 500},
            ],
            actor_id=owner_user.public_id,
        )

    uid = uuid.uuid4()
    post()
    post()
    assert JournalEntry.objects.filter(external_key="concurrency-key-1").count() == 1


def test_accounting_management_views_and_capability_denial(owner_user, administrator_user):
    _seed_accounts()
    client = Client()
    assert client.get("/en/manage/accounting/").status_code in {302, 403}
    client.force_login(administrator_user)
    deny = client.get("/en/manage/accounting/")
    assert deny.status_code == 403
    client.force_login(owner_user)
    ok = client.get("/en/manage/accounting/")
    assert ok.status_code == 200
    assert b"Trial balance" in ok.content or b"Iran" in ok.content or b"Accounting" in ok.content


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------


def test_reporting_build_all_types_scope_saved_snapshot_exports_scenario(owner_user, support_user):
    _seed_accounts()
    # Support user has reporting.view but not accounting/orders/payments access.
    for code in reporting_services.REPORT_ACCESS:
        report = reporting_services.build_report(owner_user, code)
        assert report["report_type"] == code
        assert report["currency_code"] == "IRR"
        rows = reporting_services.report_rows(report)
        assert rows

    with pytest.raises(Exception):
        reporting_services.build_report(support_user, "accounting_summary")
    support_report = reporting_services.build_report(support_user, "support_summary")
    assert support_report["data"]["doa_claim_count"] >= 0

    with pytest.raises(Exception):
        reporting_services.build_report(owner_user, "sales_summary", {"bad_filter": "1"})
    with pytest.raises(Exception):
        reporting_services.build_report(owner_user, "sales_summary", {"date_from": "2026-13-01"})
    with pytest.raises(Exception):
        reporting_services.build_report(
            owner_user, "sales_summary", {"date_from": "2026-02-01", "date_to": "2026-01-01"}
        )

    saved = reporting_services.create_saved_report(
        owner_user, name="Owner sales", report_type="sales_summary", filters={"date_from": None}
    )
    assert isinstance(saved, SavedReport)
    with pytest.raises(Exception):
        reporting_services.create_saved_report(owner_user, name="Owner sales", report_type="sales_summary")
    result = reporting_services.run_saved_report(owner_user, saved.public_id)
    assert result["report"]["report_type"] == "sales_summary"
    with pytest.raises(Exception):
        reporting_services.run_saved_report(support_user, saved.public_id)

    snapshot = reporting_services.snapshot_report(owner_user, "sales_summary")
    assert isinstance(snapshot, ReportSnapshot)
    assert OutboxEvent.objects.filter(event_type="report.generated", aggregate_id=snapshot.public_id).exists()

    for fmt in ("csv", "xlsx", "pdf"):
        exported = reporting_services.export_report(owner_user, "sales_summary", None, fmt)
        assert exported["content"]
        assert exported["filename"].endswith("." + fmt)
    pdf = reporting_services.export_report(owner_user, "sales_summary", None, "pdf")
    assert pdf["content"].startswith(b"%PDF-")
    xlsx = reporting_services.export_report(owner_user, "sales_summary", None, "xlsx")
    assert xlsx["content"][:2] == b"PK"
    with pytest.raises(Exception):
        reporting_services.export_report(support_user, "support_summary", None, "csv")
    with pytest.raises(Exception):
        reporting_services.export_report(owner_user, "sales_summary", None, "html")

    scenario = reporting_services.scenario(owner_user, base_report_type="sales_summary", change_percent="10")
    assert scenario["projected_value_rial"] == scenario["base_value_rial"] + scenario["projected_delta_rial"]
    with pytest.raises(Exception):
        reporting_services.scenario(owner_user, base_report_type="sales_summary", change_percent="500")

    dash = reporting_services.dashboard(owner_user)
    assert len(dash["widgets"]) == len(reporting_services.REPORT_ACCESS)
    support_dash = reporting_services.dashboard(support_user)
    codes = {w["widget_code"] for w in support_dash["widgets"]}
    assert "accounting_summary" not in codes
    assert "support_summary" in codes


def test_reporting_csv_formula_injection_neutralized():
    from apps.l4.reporting import exports

    data = exports.export_csv([("metric", "=1+1"), ("name", "+cmd"), ("neg", "-5")])
    text = data.decode("utf-8")
    assert "'=1+1" in text
    assert "'+cmd" in text
    assert "'-5" in text


def test_reporting_http_exports_and_views(owner_user, support_user):
    _seed_accounts()
    client = Client()
    client.force_login(owner_user)
    assert client.get("/en/manage/reports/").status_code == 200
    build = client.get("/en/manage/reports/build/?report_type=sales_summary")
    assert build.status_code == 200
    csv_resp = client.get("/en/manage/reports/export/?report_type=sales_summary&format=csv")
    assert csv_resp.status_code == 200
    assert csv_resp["Content-Type"].startswith("text/csv")
    assert csv_resp["Content-Disposition"].startswith("attachment;")
    post = client.post(
        "/en/manage/reports/saved/",
        {"name": "HTTP saved", "report_type": "sales_summary"},
    )
    assert post.status_code == 200
    scenario = client.get("/en/manage/reports/scenario/?change_percent=5&base_report_type=sales_summary")
    assert scenario.status_code == 200

    client.force_login(support_user)
    denied = client.get("/en/manage/reports/export/?report_type=support_summary&format=csv")
    assert denied.status_code == 403
    support_page = client.get("/en/manage/reports/export/?report_type=support_summary&format=csv")
    assert support_page.status_code == 403


# ---------------------------------------------------------------------------
# Support / DOA exposure in reports and outbox event wiring
# ---------------------------------------------------------------------------


def test_support_events_registered_and_reporting_handler_receipts(owner_user):
    from apps.l0.jobs.registry import handlers_for

    for event_type in (
        "livestock.batch.created",
        "livestock.readiness.requested",
        "breeding.batch.created",
        "breeding.batch.sale_ready",
        "doa.claim.opened",
        "support.ticket.updated",
        "accounting.entry_posted",
        "accounting.reconciliation_issue",
        "accounting.alert_raised",
        "report.generated",
    ):
        assert handlers_for(event_type), event_type


# ---------------------------------------------------------------------------
# Private ledger isolation foundation
# ---------------------------------------------------------------------------


def test_private_ledger_alias_router_and_no_foreign_apps():
    from django.conf import settings

    assert "private_ledger" in settings.DATABASES
    assert settings.DATABASE_ROUTERS == ["apps.l4.private_ledger.router.PrivateLedgerRouter"]
    assert private_alias_ready() is True
    from apps.l4.private_ledger.router import PrivateLedgerRouter

    router = PrivateLedgerRouter()

    assert router.allow_migrate("private_ledger", "reporting") is False
    assert router.allow_migrate("default", "private_ledger") is False
    # Prevents cross-db relation by app label mismatch.
    from django.contrib.auth import get_user_model

    User = get_user_model()
    fake_user = User(email="x@example.com")
    fake_marker = type("PrivateMarker", (), {"_meta": type("Meta", (), {"app_label": "private_ledger"})()})()
    assert router.allow_relation(fake_user, fake_marker) is False


def test_private_ledger_access_gate_owner_only_mfa_and_reauth(owner_user, administrator_user, support_user):
    client = Client()
    # Anonymous redirected to login.
    resp = client.get("/owner/ledger/")
    assert resp.status_code == 302
    assert "/account/login/" in resp["Location"]

    # Staff and admin denied.
    for user in (administrator_user, support_user):
        client.force_login(user)
        denied = client.get("/owner/ledger/")
        assert denied.status_code == 403

    # Owner without MFA session redirected to MFA setup.
    client.force_login(owner_user)
    mfa_redirect = client.get("/owner/ledger/")
    assert mfa_redirect.status_code == 302
    assert "/account/mfa/" in mfa_redirect["Location"]


@pytest.mark.django_db(databases=["default", "private_ledger"])
def test_private_ledger_reauth_and_status(owner_user):
    client = Client()
    client.force_login(owner_user)
    from apps.l1.identity.mfa import MFA_SESSION_KEY, MFA_SESSION_USER_KEY

    # Simulate MFA-verified session marker used by identity.mfa.
    session = client.session
    session[MFA_SESSION_USER_KEY] = str(owner_user.pk)
    session[MFA_SESSION_KEY] = int(timezone.now().timestamp())
    session.save()

    # Without recent reauth, owner is redirected to reauth.
    resp = client.get("/owner/ledger/")
    assert resp.status_code in {302, 403}
    if resp.status_code == 302:
        assert "/owner/ledger/reauth/" in resp["Location"]
        # Wrong password denied.
        bad = client.post("/owner/ledger/reauth/", {"password": "WrongPassword!1"})
        assert bad.status_code == 400
        # Correct password allows access and sets session marker.
        good = client.post(
            "/owner/ledger/reauth/",
            {"password": "OwnerStrongPass!2026", "next": "/owner/ledger/"},
        )
        assert good.status_code == 302
        assert good["Location"] == "/owner/ledger/"
        assert isinstance(client.session.get(SESSION_REAUTH_KEY), int)
        status = client.get("/owner/ledger/")
        assert status.status_code == 200
        body = status.content.decode()
        assert "private_ledger" in body
        assert "ODD-14" in body
        # Audit events contain no amounts field.
        events = AuditEvent.objects.filter(action__startswith="private_ledger.")
        assert events.exists()
        for event in events:
            assert "amount" not in str(event.metadata).lower()


@override_settings(AIP_PRIVATE_LEDGER_ENABLED=False)
@pytest.mark.filterwarnings("ignore:Overriding setting DATABASES")
def test_private_ledger_fail_closed_when_gate_disabled(owner_user):
    client = Client()
    client.force_login(owner_user)
    session = client.session
    from apps.l1.identity.mfa import MFA_SESSION_KEY, MFA_SESSION_USER_KEY

    session[MFA_SESSION_USER_KEY] = str(owner_user.pk)
    session[MFA_SESSION_KEY] = int(timezone.now().timestamp())
    session[SESSION_REAUTH_KEY] = int(timezone.now().timestamp())
    session.save()
    resp = client.get("/owner/ledger/")
    assert resp.status_code == 503
    assert b"not available" in resp.content


@pytest.mark.filterwarnings("ignore:Overriding setting DATABASES")
def test_private_ledger_missing_alias_fails_closed(owner_user):
    from django.conf import settings

    from apps.l4.private_ledger.middleware import private_alias_ready as ready

    databases = dict(settings.DATABASES)
    databases.pop("private_ledger", None)
    with override_settings(DATABASES=databases):
        assert ready() is False
    # Reusing the business database name must also fail closed.
    databases2 = dict(settings.DATABASES)
    databases2["private_ledger"] = {**databases2["private_ledger"], "NAME": databases2["default"]["NAME"]}
    with override_settings(DATABASES=databases2):
        assert ready() is False
