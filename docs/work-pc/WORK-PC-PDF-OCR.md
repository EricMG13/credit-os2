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
| Scanned PDF rendering | `pdftoppm` (Poppler) | Corporate distribution on `PATH` | Approved | `src/deploy_vii/preparation.py` (`_Ocr`; prepared packs and, through `ocr_pdf_pages`, CP-OS handoffs) |
| Scanned PDF OCR | `tesseract` | `5.5.0` on `PATH` | Explicitly supported | `src/deploy_vii/preparation.py` (`_Ocr`, augmented with `ocr_numeric_warnings`; prepared packs and CP-OS handoffs) |
| PowerPoint (`.pptx`) | Python stdlib (`zipfile`, `xml.etree.ElementTree`) | Built into Python 3.13 | Approved (0 deps) | `src/deploy_workflow/pptx_text.py`, `src/deploy_workflow/owners/cpos_launch.py` |
| Higher-level PDF tables *(optional)* | `pdfplumber` | Not pinned in `pyproject.toml` yet; use `x_tolerance=1.5` and `"text_x_tolerance": 1.5` when invoked | Strongly evidenced (optional) | `tools/ocr_benchmark_converters.py` (`pdfplumber-hybrid` arm) |
| Excluded | `PyMuPDF` (`AGPL-3.0`), `Docling` | Not installed | Excluded / unapproved | None in `src/` |

## Installing on the Work PC

For a packaged installation, use the [Windows release guide's OCR
settings](../windows-release.md#set-up-ocr-for-scanned-pdfs). For an
adapted source copy, open CMD at the repository root and run

```bat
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

## When OCR runs

`src/deploy_vii/preparation.py` (`pdf_content`) OCRs a PDF page in two cases, at most 20 pages
per document (`OCR_PAGE_CAP`):

- **No text layer.** The page's OCR text replaces the empty page. Its limitation starts
  `OCR text: the page has no text layer`.
- **Mostly an image beside a little text**, such as a group structure chart drawn as one image
  with a real-text footer. Both limits must hold:
  - fewer than 200 visible characters of the page's own text (`OCR_TEXT_LIMIT`). A footer,
    header or page number holds well under 100 (a chart page's footer measured 35); a page of
    running text holds thousands;
  - an image of at least 250,000 pixels, for example 500 × 500 (`OCR_IMAGE_PIXELS`), counted
    from the image's own width and height. Only images the page draws count, including those
    inside the Form XObjects it draws, not every image its resources list. Logos, icons and
    signatures are smaller; a chart or scan drawn across most of a page is larger.

  The page keeps its own text unchanged. OCR text is added after it under the line
  `[OCR text: read from the image on this page; verify against the original]`, and the
  limitation starts `OCR text added after the page's own text`. When OCR is missing, hits the
  page cap, fails or finds nothing, the page keeps only its own text, and its limitation says
  the page is mostly an image, so a chart or diagram may be missing from the text and the
  original should be checked. OCR of a chart gives many of the names but few of the links or
  ownership percentages, and has read a chart's 100% as 400%, so check the original either
  way. On these pages a percentage above 100 adds `percent-over-100` to the numeric OCR
  warning; the figure itself is kept as read.

### CP-OS handoffs

The issuer workflow's handoffs read a PDF with `extract_pdf_pages` and then apply the same
fallback (`ocr_pdf_pages`, called by `handoff._read_pages`). Handoff pages have no coverage
record, so the note goes in the page text, in square brackets:

- a page with no text layer: `[OCR text: the page has no text layer (tesseract X); verify
  against the original]`, then the OCR text. A page left unread by the page cap, an OCR
  failure or missing tools carries the reason, for example
  `[No extractable text; OCR page cap reached]`, when another page of the file has text. A page
  where OCR finds no line holding both a letter and a digit stays empty, with no note. A file
  with no readable text stays all empty, so it is still refused at launch;
- a page that is mostly an image: its own text, then `[OCR text added after the page's own
  text: …]` and the OCR text, or, when OCR adds nothing, `[The page is mostly an image with
  little text: …; <reason>]`.

A file with no empty or near-empty page is not read a second time. Each file is OCR'd once per
process: once at launch and once in the run, which keeps it in memory for every module.

Every other page gives the same text as before. Both cases share the 20-page cap, so in a
document with many pages that are mostly an image, a later page with no text layer can now
reach the cap where it was read before.

OCR figures are not composed unchecked (CP1H-R23.23). On the prepared-pack path the arithmetic
gate holds them back. In CP-OS the module checker (`cpos_launch._ocr_citation_issues`) sends a
module's answer back when it cites a page carrying either OCR note and the line lacks
`; read by OCR` as an item of its own: the module checks those figures against the original's
arithmetic or another page, then marks the citation, for example
`Basis: annual-report.pdf, page 12; read by OCR.` The issuer library reads that item as a mark,
not a gap. A page where OCR added nothing is not flagged.
