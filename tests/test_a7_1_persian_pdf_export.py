"""A7.1 Persian PDF export checks: Unicode text, RTL shaping, embedded font, bounds."""

from __future__ import annotations

import io
import time
import unicodedata
import zipfile

from pypdf import PdfReader

from apps.l4.reporting import exports


def _extract_text(payload: bytes) -> str:
    reader = PdfReader(io.BytesIO(payload))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def _normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", text)


def test_pdf_font_asset_and_license_are_bundled():
    assert exports.PDF_FONT_PATH.is_file()
    assert exports.PDF_FONT_PATH.name == "Vazirmatn-Regular.ttf"
    font_bytes = exports.PDF_FONT_PATH.read_bytes()
    assert font_bytes[:4] == b"\x00\x01\x00\x00"
    assert len(font_bytes) > 100_000
    license_path = exports.PDF_FONT_PATH.with_name("OFL.txt")
    assert license_path.is_file()
    license_text = license_path.read_text(encoding="utf-8")
    assert "SIL Open Font License" in license_text


def test_export_pdf_renders_persian_text_with_shaping_and_embedded_font():
    rows = [
        ("درآمد کل", "۱٬۲۳۴ ریال"),
        ("یادداشت", "گزارش آزمایشی فارسی"),
        ("order_count", "12"),
    ]
    payload = exports.export_pdf(rows, title="گزارش فروش")
    assert payload.startswith(b"%PDF-1.4")
    assert payload.rstrip().endswith(b"%%EOF")
    raw_pdf = payload.decode("latin-1")
    assert "Vazirmatn" in raw_pdf
    assert "/FontFile2" in raw_pdf
    assert "ToUnicode" in raw_pdf

    extracted = _normalize(_extract_text(payload))
    assert "گزارش فروش" in extracted
    assert "درآمد کل" in extracted
    assert "یادداشت" in extracted
    assert "گزارش آزمایشی فارسی" in extracted
    assert "order_count: 12" in extracted
    assert "?" not in extracted


def test_export_pdf_is_deterministic_and_handles_special_characters():
    rows = [
        ("note (1)", r"back\\slash ) paren ("),
        ("فارسی", "پرانتز) و (کمان"),
    ]
    first = exports.export_pdf(rows, title="AIP report: test")
    second = exports.export_pdf(rows, title="AIP report: test")
    assert first == second
    assert first.startswith(b"%PDF-1.4")
    extracted = _normalize(_extract_text(first))
    assert "note (1)" in extracted
    assert "پرانتز" in extracted
    assert "Page 1 of 1" in extracted


def test_export_pdf_truncates_long_lines_and_bounds_pages():
    long_persian = "گزارش " * 120
    rows = [(f"metric.{i}", long_persian if i == 0 else f"value {i}") for i in range(5000)]
    started = time.perf_counter()
    payload = exports.export_pdf(rows, title="Persian bounds")
    elapsed = time.perf_counter() - started
    assert elapsed < 10.0
    assert payload.startswith(b"%PDF-1.4")
    assert payload.rstrip().endswith(b"%%EOF")
    reader = PdfReader(io.BytesIO(payload))
    assert len(reader.pages) == 42  # 2000-line cap at 48 lines per page
    text = _normalize("\n".join(page.extract_text() or "" for page in reader.pages))
    assert "metric.0:" in text
    assert "..." in text
    assert "metric.1997" in text
    assert "metric.1998" not in text


def test_csv_and_xlsx_keep_persian_content_without_replacement():
    rows = [("درآمد", "مقدار فارسی")]
    csv_text = exports.export_csv(rows).decode("utf-8")
    assert "درآمد,مقدار فارسی" in csv_text
    xlsx_payload = exports.export_xlsx(rows, sheet_title="گزارش")
    with zipfile.ZipFile(io.BytesIO(xlsx_payload)) as archive:
        sheet = archive.read("xl/worksheets/sheet1.xml").decode("utf-8")
    assert "درآمد" in sheet
    assert "مقدار فارسی" in sheet
    assert ">درآمد</t>" in sheet
    assert ">مقدار فارسی</t>" in sheet
