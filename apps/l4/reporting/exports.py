"""Deterministic report exports (CSV, minimal XLSX, Unicode/RTL PDF)."""

from __future__ import annotations

import csv
import io
import unicodedata
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

import arabic_reshaper
from bidi.algorithm import get_display
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as pdf_canvas

CONTENT_TYPES = {
    "csv": "text/csv; charset=utf-8",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
}


def _cell_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _csv_safe(text: str) -> str:
    """Neutralize spreadsheet formula injection for CSV cells."""
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def export_csv(rows: list[tuple[str, str]]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["Metric", "Value"])
    for metric, value in rows:
        writer.writerow([_csv_safe(_cell_text(metric)), _csv_safe(_cell_text(value))])
    return buffer.getvalue().encode("utf-8")


def _column_letter(index: int) -> str:
    letters = ""
    n = index + 1
    while n > 0:
        n, rem = divmod(n - 1, 26)
        letters = chr(65 + rem) + letters
    return letters


def export_xlsx(rows: list[tuple[str, str]], *, sheet_title: str = "Report") -> bytes:
    all_rows = [("Metric", "Value"), *rows]
    xml_rows = []
    for r_idx, (metric, value) in enumerate(all_rows, start=1):
        cells = []
        for c_idx, text in enumerate((_cell_text(metric), _cell_text(value))):
            ref = f"{_column_letter(c_idx)}{r_idx}"
            cells.append(
                f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{xml_escape(text)}</t></is></c>'
            )
        xml_rows.append(f'<row r="{r_idx}">{"".join(cells)}</row>')
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"<sheetData>{''.join(xml_rows)}</sheetData></worksheet>"
    )
    safe_title = "".join(ch for ch in sheet_title if ch.isalnum() or ch in " _-")[:31] or "Report"
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets><sheet name="{xml_escape(safe_title)}" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        "</Types>"
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="xl/workbook.xml"/></Relationships>'
    )
    workbook_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet1.xml"/></Relationships>'
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", root_rels)
        archive.writestr("xl/workbook.xml", workbook_xml)
        archive.writestr("xl/_rels/workbook.xml.rels", workbook_rels)
        archive.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return buffer.getvalue()


PDF_FONT_NAME = "Vazirmatn"
PDF_FONT_PATH = Path(__file__).resolve().parent / "fonts" / "Vazirmatn-Regular.ttf"
_PDF_PAGE_WIDTH = 595
_PDF_PAGE_HEIGHT = 842
_PDF_MARGIN = 40
_PDF_BODY_SIZE = 9
_PDF_BODY_LEADING = 12
_PDF_TITLE_SIZE = 13
_PDF_LINES_PER_PAGE = 48
_PDF_MAX_LINES = 2000
_pdf_font_registered = False


def _ensure_pdf_font() -> None:
    global _pdf_font_registered
    if _pdf_font_registered:
        return
    if not PDF_FONT_PATH.is_file():
        raise RuntimeError(f"PDF export font is missing: {PDF_FONT_PATH}")
    pdfmetrics.registerFont(TTFont(PDF_FONT_NAME, str(PDF_FONT_PATH)))
    _pdf_font_registered = True


def _has_rtl(text: str) -> bool:
    return any("\u0590" <= ch <= "\u08ff" or "\ufb1d" <= ch <= "\ufeff" for ch in text)


def _pdf_base_dir(text: str) -> str:
    """Pick the paragraph direction from the first strong character."""
    if not _has_rtl(text):
        return "L"
    for ch in text:
        direction = unicodedata.bidirectional(ch)
        if direction == "L":
            return "L"
        if direction in ("R", "AL"):
            return "R"
    return "R"


def _shape_pdf_text(text: str, *, base_dir: str) -> str:
    if not _has_rtl(text):
        return text
    reshaped = arabic_reshaper.reshape(text)
    return str(get_display(reshaped, base_dir=base_dir))


def _pdf_text_width(text: str, *, base_dir: str, font_size: int) -> float:
    return float(pdfmetrics.stringWidth(_shape_pdf_text(text, base_dir=base_dir), PDF_FONT_NAME, font_size))


def _fit_pdf_line(text: str, *, base_dir: str, max_width: float, font_size: int) -> str:
    """Truncate one logical line with an ellipsis so it fits the page width."""
    text = text[:400]
    if _pdf_text_width(text, base_dir=base_dir, font_size=font_size) <= max_width:
        return _shape_pdf_text(text, base_dir=base_dir)
    ellipsis = "..."
    if _pdf_text_width(ellipsis, base_dir="L", font_size=font_size) > max_width:
        return ""
    low, high = 0, len(text)
    best = 0
    while low <= high:
        mid = (low + high) // 2
        candidate = text[:mid].rstrip() + ellipsis
        if _pdf_text_width(candidate, base_dir=base_dir, font_size=font_size) <= max_width:
            best = mid
            low = mid + 1
        else:
            high = mid - 1
    return _shape_pdf_text(text[:best].rstrip() + ellipsis, base_dir=base_dir)


def export_pdf(rows: list[tuple[str, str]], *, title: str = "Report") -> bytes:
    """Render a deterministic PDF report with an embedded Unicode Persian font.

    Persian/Arabic text is shaped and reordered for RTL display with Vazirmatn
    (SIL Open Font License, bundled in apps/l4/reporting/fonts). The font is
    embedded as a subset and output is byte-for-byte deterministic (invariant
    canvas, fixed metadata, PDF 1.4, uncompressed content streams).
    """
    _ensure_pdf_font()
    lines: list[tuple[str, str]] = [(title, _pdf_base_dir(title)), ("", "L")]
    for metric, value in rows[: max(0, _PDF_MAX_LINES - 2)]:
        text = f"{metric}: {_cell_text(value)}"
        lines.append((text, _pdf_base_dir(text)))

    usable_width = _PDF_PAGE_WIDTH - 2 * _PDF_MARGIN
    total_pages = max(1, (len(lines) + _PDF_LINES_PER_PAGE - 1) // _PDF_LINES_PER_PAGE)

    buffer = io.BytesIO()
    pdf = pdf_canvas.Canvas(
        buffer,
        pagesize=(_PDF_PAGE_WIDTH, _PDF_PAGE_HEIGHT),
        invariant=1,
        pageCompression=0,
        pdfVersion=(1, 4),
    )
    metadata_title = title if title.isascii() else "Aquatic Intelligence Platform report"
    pdf.setTitle(metadata_title[:200] or "Report")
    pdf.setAuthor("Aquatic Intelligence Platform")
    pdf.setSubject("Deterministic report export")

    for page_index in range(total_pages):
        page_lines = lines[page_index * _PDF_LINES_PER_PAGE : (page_index + 1) * _PDF_LINES_PER_PAGE]
        y = _PDF_PAGE_HEIGHT - _PDF_MARGIN - _PDF_TITLE_SIZE
        for line_index, (text, base_dir) in enumerate(page_lines):
            is_title = page_index == 0 and line_index == 0
            font_size = _PDF_TITLE_SIZE if is_title else _PDF_BODY_SIZE
            fitted = _fit_pdf_line(text, base_dir=base_dir, max_width=usable_width, font_size=font_size)
            if fitted:
                pdf.setFont(PDF_FONT_NAME, font_size)
                if base_dir == "R":
                    pdf.drawRightString(_PDF_PAGE_WIDTH - _PDF_MARGIN, y, fitted)
                else:
                    pdf.drawString(_PDF_MARGIN, y, fitted)
            y -= (_PDF_TITLE_SIZE + 6) if is_title else _PDF_BODY_LEADING
        pdf.setFont(PDF_FONT_NAME, 8)
        pdf.drawCentredString(
            _PDF_PAGE_WIDTH / 2, _PDF_MARGIN / 2, f"Page {page_index + 1} of {total_pages}"
        )
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()
