# Work-PC PDF, OCR, and PowerPoint Setup

This guide complements the [go-live prompt](WORK-PC-GO-LIVE-PROMPT.md) (the 2026-11-16
audit-handoff prompt stays frozen at
[docs/audit/2026-11-16-final/work-pc-init-prompt.md](../audit/2026-11-16-final/work-pc-init-prompt.md))
and summarizes the approved PDF/OCR/PPTX runtime stack
established in [2026-11-29-work-pc-pdf-stack.md](../rulings/2026-11-29-work-pc-pdf-stack.md).

## Approved Runtime Stack

| Need | Component | Pin / Source | Status | Where Used |
| :--- | :--- | :--- | :--- | :--- |
| Fast PDF text extraction | `pypdfium2` | `5.15.2` (`pyproject.toml` `[project.optional-dependencies] work-pc`, locked in `uv.lock`, zero transitive deps, BSD-3-Clause / Apache-2.0) | Approved | `src/deploy_vii/pdf_text.py` (called by `src/deploy_workflow/model/handoff.py`; serialized via `_PDFIUM_LOCK`, automatic fallback to `pypdf`) |
| Fallback PDF / cover parser | `pypdf` | `6.21.4` (`[project] dependencies`, locked in `uv.lock`) | Approved | `src/deploy_vii/preparation.py`, `src/deploy_workflow/model/handoff.py` (`pdf_cover_pages` + fallback) |
| Scanned PDF rendering | `pdftoppm` (Poppler) | Corporate distribution on `PATH` | Approved | `src/deploy_vii/preparation.py` (`_Ocr`) |
| Scanned PDF OCR | `tesseract` | `5.5.0` on `PATH` | Explicitly supported | `src/deploy_vii/preparation.py` (`_Ocr`, augmented with `ocr_numeric_warnings`) |
| PowerPoint (`.pptx`) | Python stdlib (`zipfile`, `xml.etree.ElementTree`) | Built into Python 3.13 | Approved (0 deps) | `src/deploy_workflow/pptx_text.py`, `src/deploy_workflow/owners/cpos_launch.py` |
| Higher-level PDF tables *(optional)* | `pdfplumber` | Not pinned in `pyproject.toml` yet; use `x_tolerance=1.5` and `"text_x_tolerance": 1.5` when invoked | Strongly evidenced (optional) | `tools/ocr_benchmark_converters.py` (`pdfplumber-hybrid` arm) |
| Excluded | `PyMuPDF` (`AGPL-3.0`), `Docling` | Not installed | Excluded / unapproved | None in `src/` |

## Installing on the Work PC

From the adapted repository root:

```powershell
uv sync --locked --extra work-pc
```

- If `pypdfium2` cannot be installed in a restricted environment (including the standalone
  `apps/issuer-library/packaging/runtime.py` wheel bundle), omit `--extra work-pc`; Credit OS
  automatically falls back to `pypdf==6.21.4` (with Priority 1 single-pass extraction and fast cover
  detection enabled by default).
- For scanned PDFs, ensure corporate `pdftoppm` (Poppler) and `tesseract` (`5.5.0`) are on `PATH`.
  Because Tesseract 5.5.0 can misread dot-leader financial tables (e.g. `$6,261` → `§ 6.261`,
  `1,255` → `1:255`), `src/deploy_vii/preparation.py` now attaches a `numeric OCR warning (...)`
  limitation whenever suspicious numeric corruption tokens appear; always verify OCR'd financial
  tables against the original PDF.
