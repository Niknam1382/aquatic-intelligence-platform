# A7.1 Post-Acceptance Hardening Report

## Status

- **Branch:** `phase/a7.1-post-acceptance-hardening-2026-12-20`, created from verified A7 remote tip `dad75d3d7a530c3847752eaf6c805e7f717cb9b7`.
- **A7 branch preserved:** `phase/a7-business-os-2026-12-20` remains at `dad75d3` (unchanged).
- **Checkpoint 1 — Persian PDF export investigation and implementation:** implemented and verified locally; commit/CI record is added after commit and push.
- **Out of scope:** A8, merge to `main`, public deployment, real customer/animal/payment/financial data, policy invention. ODD-03/04/11/14/23/24/25/26/27 remain open.

## 1. Persian PDF export investigation (findings)

- A7 `apps/l4/reporting/exports.py::export_pdf` wrote a hand-built PDF 1.4 using the standard Type1 `Helvetica` font and converted every line with `text.encode("ascii", "replace")`.
- Result: any non-ASCII character (Persian/Arabic letters, Persian digits, ZWNJ) was replaced by `?`. Persian text was unreadable in PDF exports.
- The PDF had no Unicode font, no Arabic shaping, no bidirectional reordering, and no RTL alignment.
- This was recorded as a known A7 limitation in `A7_REPORTING_BI_IMPLEMENTATION_REPORT.md`, `A7_FINAL_SECURITY_AND_DATA_INTEGRITY_AUDIT.md`, `A7_QUERY_AND_EXPORT_PERFORMANCE_REPORT.md`, `A7_BROWSER_E2E_ACCEPTANCE_REPORT.md` and `A7_SECURITY_AND_DATA_INTEGRITY_AUDIT.md`.
- CSV (`text/csv; charset=utf-8`) and XLSX (UTF-8 inline strings) already preserved Persian text.

## 2. Implementation

- **Bundled font:** `apps/l4/reporting/fonts/Vazirmatn-Regular.ttf` (122,752 bytes) with `OFL.txt` (SIL Open Font License 1.1). The font is committed to the repository and is included in the Docker image with the application source.
- **PDF engine:** ReportLab `5.1.3` canvas with `invariant=1`, PDF version 1.4, uncompressed content streams, fixed author/subject metadata, deterministic output bytes. Title metadata uses an ASCII fallback when the title is non-ASCII; the document body still renders the Unicode title.
- **Shaping and bidi:** `arabic-reshaper` `3.1.0` converts Persian/Arabic letters to presentation forms present in Vazirmatn; `python-bidi` `0.6.12` reorders lines for display.
- **Direction:** paragraph base direction is chosen from the first strong character. Pure Persian titles/lines use RTL base and are right-aligned; key-value lines starting with a Latin key use LTR base so the key stays first and Persian values render correctly. Lines with no RTL characters are unchanged.
- **Layout bounds:** lines are truncated with `...` to the usable page width; logical lines are capped at 2,000; pages hold 48 lines each; each page is A4 (595x842 pt) with a `Page X of Y` footer.
- **Fail-closed:** if the bundled font file is missing, `export_pdf` raises `RuntimeError` instead of writing an unreadable PDF.
- **Dependencies:** `reportlab==5.1.3`, `arabic-reshaper==3.1.0`, `python-bidi==0.6.12` added to runtime dependencies; `pypdf==7.4.2` added to the dev group for PDF verification tests. `uv.lock` regenerated and checked with `uv lock --check`.
- **Unchanged contracts:** CSV and XLSX serializers, capability checks, filter validation, audit event (`reporting.export.generated`), attachment disposition and `nosniff` are unchanged.

## 3. Files changed

- `apps/l4/reporting/exports.py` — Unicode/RTL PDF export with embedded Vazirmatn font.
- `apps/l4/reporting/fonts/Vazirmatn-Regular.ttf`, `apps/l4/reporting/fonts/OFL.txt` — bundled font and license.
- `tests/test_a7_1_persian_pdf_export.py` — new focused A7.1 tests.
- `tests/test_a7_performance.py` — PDF export test now checks embedded font, `ToUnicode`, `FontFile2` and extracted text instead of raw ASCII bytes.
- `pyproject.toml`, `uv.lock` — pinned dependencies.

## 4. Verification (A7.1 local runs on 2026-12-21)

These results are from the A7.1 branch; they are not A7 results.

- New Persian PDF tests (`tests/test_a7_1_persian_pdf_export.py`): **5 passed**.
  - Font asset and OFL license bundled and present.
  - Persian title/rows render in a valid PDF 1.4 with Vazirmatn embedded (`/FontFile2`), `ToUnicode` map, no `?` replacement; pypdf extraction after NFKC normalization recovers `گزارش فروش`, `درآمد کل`, `یادداشت`, `گزارش آزمایشی فارسی` and `order_count: 12`.
  - Two identical calls produce byte-identical PDFs; parentheses/backslashes render without breaking the PDF; footer `Page 1 of 1` present.
  - 5,000 Persian-heavy rows are bounded to 42 pages (2,000-line cap), long lines are truncated with `...`, and 5,000 rows finish in 0.22 s.
  - CSV and XLSX preserve Persian text without replacement characters.
- Related A7 reporting/performance tests plus new tests: **26 passed** (`tests/test_a7_business_os.py`, `tests/test_a7_performance.py`, `tests/test_a7_1_persian_pdf_export.py`).
- Full `pytest` on the disposable PostgreSQL 18.7 (`aip_a7_pg`, 127.0.0.1:12448) and Redis (`aip_a7_redis`, 127.0.0.1:12449): **exit 0, 257 tests collected**.
- Ruff (apps, config, tests, tools listed in CI): **All checks passed**.
- MyPy (`apps config`): **Success: no issues found in 295 source files**.
- Import-linter: **28 kept, 0 broken**.
- Docs validators A0.2, A0.4, A0.5, A4: **exit 0**.
- Secret scan: **passed (535 files checked)**.
- `uv lock --check`: **pass (77 packages resolved)**.
- `pip-audit`: **No known vulnerabilities found**.
- Fresh export measurements from `A7_PERF_ARTIFACT` (`tests/test_a7_performance.py`):
  - HTTP export with 100 synthetic expenses (8 report rows): CSV 20 queries / 213 bytes; XLSX 20 queries / 1,766 bytes; PDF 20 queries / 15,960 bytes.
  - Direct serializer, 5,000 rows: CSV 112,793 bytes / 0.0074 s / 357,084 peak tracemalloc bytes; XLSX 69,560 bytes / 0.0526 s / 3,440,105 peak; PDF 179,581 bytes / 0.2208 s / 1,002,933 peak.

## 5. Commits and remote CI verification

- **Code commit:** `49fc28e10883bbb7e73a3072a3794c9476dfdf10` — `feat(a7.1): render Persian PDF exports with embedded Unicode font`.
- **Code commit remote CI:** run `50823718842` (https://github.com/Niknam1382/aquatic-intelligence-platform/actions/runs/50823718842) on exact SHA `49fc28e10883bbb7e73a3072a3794c9476dfdf10` completed with conclusion `success`; all four jobs `success`: Foundation quality checks (14:35:24Z–14:38:31Z), Catalog browser workflow (14:35:25Z–14:44:54Z), MFA and operations browser workflow (14:35:25Z–14:36:46Z), Container build, vulnerability scan, and SBOM (14:35:26Z–14:36:46Z).
- **Documentation commit:** `e08b1e7e13a14323f47f8dec37cb4c3bb3d53f02` — `docs(a7.1): record Persian PDF export hardening checkpoint`.
- **Documentation commit remote CI:** run `50825888253` (https://github.com/Niknam1382/aquatic-intelligence-platform/actions/runs/50825888253) on exact SHA `e08b1e7e13a14323f47f8dec37cb4c3bb3d53f02` completed with conclusion `success`; all four jobs `success`: Foundation quality checks (14:46:42Z–14:50:28Z), Catalog browser workflow (14:46:53Z–14:56:04Z), MFA and operations browser workflow (14:46:41Z–14:47:57Z), Container build, vulnerability scan, and SBOM (14:46:40Z–14:47:56Z).
- **A7 branch preserved:** remote `phase/a7-business-os-2026-12-20` still points to `dad75d3d7a530c3847752eaf6c805e7f717cb9b7` after the A7.1 push.
- This CI-evidence addendum is a documentation-only commit; its own remote CI run is checked after push.

## 6. Residual limitations

- Report labels and report data keys remain English; A7.1 did not invent Persian translations for report labels or change CSV/XLSX headers. The fix guarantees that any Persian/Arabic content (title, keys, values, notes) renders readably in PDF.
- Verification used PDF structure parsing and pypdf text extraction; no human or browser PDF viewer visual review was performed.
- The PDF uses Vazirmatn Regular only (no bold/italic) and presentation-form shaping; it is not PDF/A. ReportLab also keeps its default unused Helvetica font resource object in the file while all visible text uses the embedded Vazirmatn subset.
- Deterministic output depends on the pinned ReportLab and font versions; byte equality was tested on the local environment.
- Remaining A7.1 mission scope beyond the Persian PDF export was not present in this chat history or repository when this checkpoint was executed; it is not claimed as done.
