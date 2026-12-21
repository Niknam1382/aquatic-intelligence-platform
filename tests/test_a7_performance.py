"""A7 query-count, N+1 and export performance checks against real PostgreSQL.

Measurements are deterministic query counts and bounded-memory/timing checks
over synthetic data only. Set A7_PERF_ARTIFACT to write a JSON measurement file.
"""

from __future__ import annotations

import csv
import io
import json
import os
import time
import tracemalloc
import uuid
import zipfile
from datetime import date
from pathlib import Path

import pytest
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from pypdf import PdfReader

from apps.l2.breeding import services as breeding_services
from apps.l2.livestock import services as livestock_services
from apps.l3.support import services as support_services
from apps.l4.accounting import services as accounting_services
from apps.l4.accounting.models import Expense
from apps.l4.reporting import exports
from apps.l4.reporting import services as reporting_services
from tests.helpers import catalog_fixtures


def _product(owner, sku: str):
    from apps.l2.catalog import services as catalog_services
    from apps.l2.catalog.models import Product

    existing = Product.objects.filter(sku=sku).first()
    if existing is not None:
        return existing
    fx = catalog_fixtures(owner)
    slug = sku.lower().replace("_", "-")
    return catalog_services.create_product(
        actor=owner,
        sku=sku,
        product_type=fx["product_type"],
        category=fx["child"],
        translations={
            "fa": {
                "name": f"x {sku}",
                "slug": f"{slug}-fa",
                "short_description": "A7",
                "description": "A7 perf",
            },
            "en": {
                "name": f"Product {sku}",
                "slug": f"{slug}-en",
                "short_description": "A7",
                "description": "A7 perf",
            },
        },
    )


def _measure_page(client: Client, path: str) -> int:
    with CaptureQueriesContext(connection) as ctx:
        response = client.get(path)
    assert response.status_code == 200, (path, response.status_code)
    return len(ctx)


MEASUREMENTS: list[dict] = []


def _record(measurements: list[dict], name: str, data: dict) -> None:
    item = {"name": name, **data}
    measurements.append(item)
    MEASUREMENTS.append(item)


def _flush(measurements: list[dict]) -> None:
    out = os.environ.get("A7_PERF_ARTIFACT")
    if out:
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_text(json.dumps({"measurements": MEASUREMENTS}, indent=2), encoding="utf-8")


@pytest.mark.django_db
def test_a7_page_query_counts_are_stable_and_bounded(owner_user):
    product = _product(owner_user, "SKU-A7-PERF-1")
    accounting_services.seed_chart_of_accounts(actor=None)
    batch = livestock_services.create_batch(
        actor=owner_user,
        entry_date=date.today(),
        public_code="LB-PERF-1",
        variety="Blue",
        supplier_ref="PERF-SUPPLIER",
        supplier_price_rial=1000,
        internal_notes="PERF-PRIVATE-NOTE",
    )
    animal = livestock_services.register_animal(
        actor=owner_user,
        product_ref=product.public_id,
        batch=batch.public_id,
        public_code="AN-PERF-1",
    )
    colony = breeding_services.create_colony(
        actor=owner_user, name="Perf colony", start_date=date.today()
    )
    cycle = breeding_services.create_cycle(
        actor=owner_user,
        colony_id=colony.public_id,
        name="Perf cycle",
        start_date=date.today(),
    )
    breed_batch = breeding_services.create_batch(
        actor=owner_user,
        cycle_id=cycle.public_id,
        entry_date=date.today(),
        public_code="BB-PERF-1",
        product_ref=product.public_id,
    )
    customer = owner_user.__class__.objects.create_user(
        email="perf-customer@example.com",
        password="PerfCustomerPass!2026",
        full_name="Perf Customer",
    )
    claim = support_services.open_doa_claim(
        actor=customer,
        reported_condition="perf DOA",
        reported_issue_date=date.today(),
        description="PERF claim description",
        evidence_files=[],
    )
    entry = accounting_services.post_entry(
        actor=owner_user,
        source_type="perf",
        source_id=str(uuid.uuid4()),
        external_key=f"perf:{uuid.uuid4()}",
        accounting_date=date.today(),
        memo="Perf entry",
        lines=[
            {"account_code": "1000", "debit": 5000},
            {"account_code": "3000", "credit": 5000},
        ],
    )
    reporting_services.create_saved_report(
        owner_user, name="Perf saved", report_type="accounting_summary"
    )

    client = Client()
    client.force_login(owner_user)
    measurements: list[dict] = []

    # Livestock detail: observation and parameter history count must not add per-row queries.
    livestock_path = f"/en/manage/livestock/{batch.public_id}/"
    for index in range(2):
        livestock_services.add_health_observation(
            actor=owner_user,
            observation_date=date.today(),
            observation_type="observation",
            description=f"PERF observation {index}",
            animal=animal.public_id,
        )
        livestock_services.add_holding_parameter(
            actor=owner_user,
            parameter="temperature",
            value="24.5",
            recorded_at=None,
            animal=animal.public_id,
        )
    small_livestock = _measure_page(client, livestock_path)
    for index in range(2, 10):
        livestock_services.add_health_observation(
            actor=owner_user,
            observation_date=date.today(),
            observation_type="observation",
            description=f"PERF observation {index}",
            animal=animal.public_id,
        )
        livestock_services.add_holding_parameter(
            actor=owner_user,
            parameter="temperature",
            value="24.5",
            recorded_at=None,
            animal=animal.public_id,
        )
    large_livestock = _measure_page(client, livestock_path)
    assert small_livestock == large_livestock, (small_livestock, large_livestock)
    _record(measurements, "livestock_detail_8_obs_8_params", {"queries": large_livestock})

    # Breeding detail: estimate/cost/water/mortality history must stay constant.
    breed_path = f"/en/manage/breeding/batch/{breed_batch.public_id}/"
    for index in range(2):
        breeding_services.record_estimate(
            actor=owner_user, batch_id=breed_batch.public_id, estimated_count=20 + index
        )
        breeding_services.record_cost(
            actor=owner_user,
            cycle_id=cycle.public_id,
            batch_id=breed_batch.public_id,
            cost_date=date.today(),
            category="food",
            amount_rial=1000 + index,
            direct_or_shared="direct",
        )
    small_breeding = _measure_page(client, breed_path)
    for index in range(2, 10):
        breeding_services.record_estimate(
            actor=owner_user, batch_id=breed_batch.public_id, estimated_count=20 + index
        )
        breeding_services.record_cost(
            actor=owner_user,
            cycle_id=cycle.public_id,
            batch_id=breed_batch.public_id,
            cost_date=date.today(),
            category="food",
            amount_rial=1000 + index,
            direct_or_shared="direct",
        )
    large_breeding = _measure_page(client, breed_path)
    assert small_breeding == large_breeding, (small_breeding, large_breeding)
    _record(measurements, "breeding_detail_8_estimates_8_costs", {"queries": large_breeding})

    # Support claim detail: evidence/decision count must stay constant.
    support_path = f"/en/manage/support/claims/{claim.public_id}/"
    small_support = _measure_page(client, support_path)
    for index in range(5):
        support_services.add_internal_note(
            actor=owner_user, claim_id=claim.public_id, note=f"PERF note {index}"
        )
        support_services.decide_claim(
            actor=owner_user, claim_id=claim.public_id, decision="review_noted", note="perf"
        )
    large_support = _measure_page(client, support_path)
    assert small_support == large_support, (small_support, large_support)
    _record(measurements, "support_manage_detail_5_notes_6_decisions", {"queries": large_support})

    # Accounting entry detail: line count must not add per-line account queries.
    entry_path = f"/en/manage/accounting/entries/{entry.public_id}/"
    small_entry = _measure_page(client, entry_path)
    for index in range(4):
        accounting_services.post_entry(
            actor=owner_user,
            source_type="perf",
            source_id=str(uuid.uuid4()),
            external_key=f"perf-extra:{uuid.uuid4()}",
            accounting_date=date.today(),
            memo=f"Perf entry {index}",
            lines=[
                {"account_code": "1000", "debit": 1000 + index},
                {"account_code": "3000", "credit": 1000 + index},
            ],
        )
    large_entry = _measure_page(client, entry_path)
    assert small_entry == large_entry, (small_entry, large_entry)
    _record(measurements, "accounting_entry_detail_2_lines", {"queries": large_entry})

    # Static page query counts (record exact values).
    page_counts = {}
    for name, path in (
        ("livestock_list", "/en/manage/livestock/"),
        ("breeding_list", "/en/manage/breeding/"),
        ("support_list", "/en/manage/support/"),
        ("accounting_dashboard", "/en/manage/accounting/"),
        ("accounting_entries", "/en/manage/accounting/entries/"),
        ("reporting_dashboard", "/en/manage/reports/"),
        ("reporting_build", "/en/manage/reports/build/?report_type=accounting_summary"),
        ("reporting_saved", "/en/manage/reports/saved/"),
    ):
        page_counts[name] = _measure_page(client, path)
    _record(measurements, "page_query_counts", page_counts)
    _flush(measurements)


@pytest.mark.django_db
def test_report_query_counts_are_constant_and_role_scoped(owner_user, support_user):
    Expense.objects.bulk_create(
        [
            Expense(
                category="operating" if i % 2 == 0 else "supplies",
                expense_date=date.today(),
                amount_rial=1000 + i,
                description=f"PERF expense {i}",
            )
            for i in range(5)
        ]
    )
    measurements: list[dict] = []

    def count_report(actor, report_type):
        with CaptureQueriesContext(connection) as ctx:
            report = reporting_services.build_report(actor, report_type, None)
        return len(ctx), report

    small_count, _small_report = count_report(owner_user, "operating_expenses")
    Expense.objects.bulk_create(
        [
            Expense(
                category="operating" if i % 2 == 0 else "supplies",
                expense_date=date.today(),
                amount_rial=1000 + i,
                description=f"PERF bulk expense {i}",
            )
            for i in range(195)
        ]
    )
    large_count, large_report = count_report(owner_user, "operating_expenses")
    assert small_count == large_count, (small_count, large_count)
    assert large_report["data"]["expense_count"] == 200
    _record(
        measurements,
        "operating_expenses_query_count_5_vs_200_rows",
        {"small_queries": small_count, "large_queries": large_count, "rows": 200},
    )

    # Role-scoped reporting: support actor cannot access accounting report.
    assert not reporting_services.can_access_report(support_user, "accounting_summary")
    support_count, support_report = count_report(support_user, "support_summary")
    assert support_count <= 10, support_count
    assert "accounting_summary" not in support_report["report_type"]
    _record(measurements, "support_summary_support_actor", {"queries": support_count})

    # Accounting summary and inventory summary query counts.
    for report_type in ("accounting_summary", "inventory_summary", "reconciliation_status"):
        queries, _report = count_report(owner_user, report_type)
        _record(measurements, f"{report_type}_owner", {"queries": queries})
    _flush(measurements)


@pytest.mark.django_db
def test_report_exports_match_dataset_safe_and_bounded(owner_user):
    Expense.objects.bulk_create(
        [
            Expense(
                category="operating" if i % 3 else "marketing",
                expense_date=date.today(),
                amount_rial=1000 + i,
                description=f"Export row {i}",
            )
            for i in range(100)
        ]
    )
    report = reporting_services.build_report(owner_user, "operating_expenses", None)
    rows = reporting_services.report_rows(report)
    client = Client()
    client.force_login(owner_user)
    results = {}
    for fmt in ("csv", "xlsx", "pdf"):
        with CaptureQueriesContext(connection) as ctx:
            response = client.get(
                f"/en/manage/reports/export/?report_type=operating_expenses&format={fmt}"
            )
        assert response.status_code == 200, fmt
        content = response.content
        assert response["Content-Disposition"].startswith("attachment;")
        assert response["X-Content-Type-Options"] == "nosniff"
        results[fmt] = {"queries": len(ctx), "bytes": len(content)}
        if fmt == "csv":
            assert content == exports.export_csv(rows)
            parsed = list(csv.reader(io.StringIO(content.decode("utf-8"))))
            assert parsed[0] == ["Metric", "Value"]
            assert parsed[1:] == [[str(m), str(v)] for m, v in rows]
        elif fmt == "xlsx":
            assert content[:2] == b"PK"
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                assert archive.testzip() is None
                sheet = archive.read("xl/worksheets/sheet1.xml").decode("utf-8")
                assert "expense_total_rial" in sheet
                assert str(report["data"]["expense_total_rial"]) in sheet
        else:
            assert content.startswith(b"%PDF-1.4")
            assert content.rstrip().endswith(b"%%EOF")
            raw_pdf = content.decode("latin-1")
            assert "Vazirmatn" in raw_pdf
            assert "ToUnicode" in raw_pdf
            assert "/FontFile2" in raw_pdf
            reader = PdfReader(io.BytesIO(content))
            extracted = "\n".join(page.extract_text() or "" for page in reader.pages)
            assert "expense_total_rial" in extracted
            assert str(report["data"]["expense_total_rial"]) in extracted
    # Hostile formula injection values are neutralized in CSV and kept inert as text in XLSX.
    hostile = [("=@SUM(1,1)", "+cmd|' /C calc'!A0"), ("neg", "-5"), ("at", "@x")]
    hostile_csv = exports.export_csv(hostile).decode("utf-8")
    assert "'=@SUM(1,1)" in hostile_csv
    assert "'+cmd|' /C calc'!A0" in hostile_csv
    assert "'-5" in hostile_csv
    assert "'@x" in hostile_csv
    hostile_xlsx = exports.export_xlsx(hostile)
    with zipfile.ZipFile(io.BytesIO(hostile_xlsx)) as archive:
        sheet_xml = archive.read("xl/worksheets/sheet1.xml").decode("utf-8")
        assert 't="inlineStr"' in sheet_xml
        assert "&lt;t" not in sheet_xml
        assert "=@SUM(1,1)" in sheet_xml
        assert "<f>" not in sheet_xml

    # Bounded memory/time for 5000 export rows.
    big_rows = [(f"metric.{i}", f"value {i}") for i in range(5000)]
    timings = {}
    for name, func in (
        ("csv", exports.export_csv),
        ("xlsx", exports.export_xlsx),
        ("pdf", exports.export_pdf),
    ):
        tracemalloc.start()
        started = time.perf_counter()
        payload = func(big_rows)
        elapsed = time.perf_counter() - started
        _current, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        assert payload
        assert peak < 64 * 1024 * 1024, (name, peak)
        assert elapsed < 10.0, (name, elapsed)
        timings[name] = {
            "rows": 5000,
            "bytes": len(payload),
            "elapsed_seconds": round(elapsed, 4),
            "peak_tracemalloc_bytes": peak,
        }

    measurements: list[dict] = []
    _record(
        measurements,
        "http_exports_100_expenses",
        {
            "formats": results,
            "dataset_rows": len(rows),
            "hostile_csv_protected": True,
            "hostile_xlsx_inline_string": True,
            "bounded_5000_row_exports": timings,
        },
    )
    _flush(measurements)
