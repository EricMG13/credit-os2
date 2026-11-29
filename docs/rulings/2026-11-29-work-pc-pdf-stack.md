# Work-PC PDF/OCR Stack Decision Record (`pypdfium2==5.15.2`, `pdfplumber` optional, Tesseract 5.5.0 numeric guard)

date: 2026-11-29
by: user (owner authorization: "3. proceed with recommended work pc setup and pr")
branch: local_ocr_performance

## Decision

1. **Pin `pypdfium2==5.15.2` as an explicit optional extra (`[project.optional-dependencies] work-pc = ["pypdfium2==5.15.2"]`) in `pyproject.toml` and lock its cross-platform hashes in `uv.lock`.**
   - **License & supply chain:** Dual-licensed `BSD-3-Clause` / `Apache-2.0` (plus PDFium third-party notices), **zero transitive Python dependencies** (`requires: None`), explicitly **Approved** on the corporate work-PC software table.
   - **Why optional extra `work-pc` rather than `[project] dependencies`:**
     - Preserves the frozen 2026-11-16 audit dependency manifest (`docs/audit/2026-11-16-final/output/4-register/lead-tools/requirements_table.py`, 54 rows) and `apps/issuer-library/packaging/runtime.py`'s `-cp313-` wheel check without mutating frozen audit artifacts.
     - On the work PC and in CI, `uv sync --locked --extra work-pc` installs `pypdfium2==5.15.2` deterministically from `uv.lock`; environments without the extra fall back automatically to `pypdf==6.21.2` with zero breakage.
   - **Empirical justification (offline + live benchmarks on real TDG FY2024 160p and Caesars FY2025 195p 10-K PDFs):**
     - `pypdfium2` extracted the 195-page Caesars 10-K in `0.66s` vs `15.68s` for `pypdf` (`23.7×` faster) and the 160-page TDG 10-K in `0.97s–2.04s`, achieving `100%` golden recall (`100/100` Caesars lines, `16/16` TDG facts) and `100%` negative-sign preservation (`83/83` Caesars, `2/2` TDG), while natively extracting `/Form` XObject text without layout dropouts.
     - In live OpenAI `sol-medium` 3-arm TDG `CP-0..CP-1D` testing, `pypdfium2-md` (`\$2.92`, `31.9m`) and `ocr-relevant-text` (`\$2.64`, `33.2m`, `19/30` in-scope `module_golden`) delivered cleanly with `0` CP-1 issues and `0` disagreed `method_scripts`.

2. **Retain `pypdf==6.21.2` as the built-in fallback and cover/preparation extractor.**
   - `deploy_vii.pdf_text.extract_pdf_pages` runs `pypdfium2` under a process-wide `threading.Lock()` (PDFium is not thread-safe; explicit `.close()` of `PdfTextPage`, `PdfPage`, and `PdfDocument` happens inside `try...finally` before releasing the lock), fails closed on encrypted PDFs (`PdfiumError.err_code in (4, 5)` or `FPDF_GetSecurityHandlerRevision != -1`), and falls back cleanly to `pypdf` on `ImportError` or non-encryption `PdfiumError` (converting damaged-tree `AttributeError` to `PyPdfError` for `react_frontend/sources.py`).
   - `deploy_vii.preparation.pdf_content` keeps its `pypdf` layout/Form-XObject contract unchanged; `deploy_workflow.model.handoff.pdf_cover_pages` stays on fast single-pass `pypdf` (`0.02–0.05s`) with encrypted-PDF refusal added.
   - **Coordinator ruling on `tests/test_react_sources.py:201`:** Because `handoff._read_pages` now uses `pypdfium2` when installed (which natively extracts `/Form` XObjects without appending `pypdf`'s `[Reading-order text: ...]` fallback banner), `test_pdf_form_text_reaches_source_page_without_changing_original` asserts that both `Page heading 2026` and `Revenue 4,275.5` reach `page.body` without altering original PDF bytes; a separate fallback test verifies the `pypdf` `[Reading-order text: ...]` banner still appears when `pypdfium2` is absent.

3. **Keep `pdfplumber` optional (`x_tolerance=1.5`, `"text_x_tolerance": 1.5`) and exclude PyMuPDF and Docling.**
   - `pdfplumber` is marked "Strongly evidenced" (not yet "Approved") and pulls in `pdfminer.six` + `Pillow`; it remains an optional tool in `tools/ocr_benchmark_converters.py` (with `x_tolerance=1.5` fixing tight-kerned SEC PDF word-gluing on TDG while keeping `100/100` on Caesars).
   - **PyMuPDF (`AGPL-3.0`)** is excluded (not permitted on work PC).
   - **Docling** is excluded from production (approval unconfirmed; `137–206s` per 10-K due to `TableFormerMode.ACCURATE`).

4. **Augment `pdftoppm` + `Tesseract 5.5.0` OCR fallback with non-blocking post-OCR numeric corruption warnings.**
   - Empirical rasterized TDG statement testing proved Tesseract 5.5.0 (`--psm 4`) silently corrupted dot-leader credit tables (`$6,261` → `§ 6.261`, `19,330` → `119,330`, `1,255` → `1:255`).
   - `deploy_vii.pdf_text.ocr_numeric_warnings` checks OCR output for tightened corruption signatures (`section-sign-currency`, `colon-in-number`, `dot-thousands-currency`) while avoiding false positives on legal section references (`§ 101`, `§ 7.01`), clock times (`12:30`), and 3-decimal unit-scaled prose (`$6.261 billion`). Raw OCR text is never silently altered; `deploy_vii.preparation._Ocr.page` appends `; numeric OCR warning (...)` to the page limitation string while preserving `limitation.startswith(OCR_MARK)`.

5. **Expose page-number-preserving relevant-text filtering (`deploy_vii.pdf_text.filter_relevant_pages`) and stdlib `.pptx` extraction (`deploy_workflow.pptx_text`).**
   - `filter_relevant_pages(..., preserve_page_numbers=True)` replaces boilerplate SEC pages with `[Boilerplate omitted — original page N]` so 1-based PDF page citations remain invariant while cutting `37%–54%` of boilerplate text when opted into.
   - `.pptx` extraction uses Python stdlib (`zipfile` + `xml.etree.ElementTree`) with zero third-party dependencies.

## Prior-Art Search Record (2026-11-29)

- **Current repo:** `src/deploy_vii/preparation.py`, `src/deploy_workflow/model/handoff.py`, `tools/ocr_benchmark_converters.py`.
- **Owner's other repos:** `gh search repos --owner EricMG13 "pypdfium2 OR pdfplumber OR tesseract"` (`0` matches); `gh search code --owner EricMG13 "pypdfium2 OR pdfplumber"` (`0` matches).
- **Public GitHub:** `gh search repos "pypdfium2 pdf extraction ocr financial"` (`0` matches).
- **Decision:** Repurpose and harden our benchmarked `pypdfium2` + Markdown-table + relevant-text logic from `tools/ocr_benchmark_converters.py` into `src/deploy_vii/pdf_text.py`, and deduplicate the benchmark harness to import those shared helpers.
