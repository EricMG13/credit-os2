"""Isolated multi-arm PDF converter and non-PDF baseline benchmark helpers."""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from deploy_vii.preparation import pdf_page_text
from deploy_workflow.docx_text import docx_text
from deploy_workflow.model import handoff
from deploy_workflow.model.redact import KEY_ENV_NAMES
from deploy_workflow.owners import cpos_launch
from deploy_workflow.pptx_text import pptx_slides

LOGGER = logging.getLogger(__name__)

CONVERTER_ARMS: tuple[str, ...] = (
    "pypdf-baseline",
    "pypdfium2-md",
    "pdfplumber-hybrid",
    "docling-hybrid",
    "ocr-relevant-text",
)
OCR_STRESS_ARMS: tuple[str, ...] = ("tesseract-ocr", "docling-ocr")
ALL_ARMS: tuple[str, ...] = CONVERTER_ARMS + OCR_STRESS_ARMS
MAX_BENCHMARK_WORKERS = 4
BLANK_PAGE_CHAR_THRESHOLD = 20
_EXTRA_SECRET_ENV_KEYS: tuple[str, ...] = (
    "COPILOT_GITHUB_TOKEN",
    "GH_TOKEN",
    "GITHUB_TOKEN",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "OPENROUTER_API_KEY",
    "GEMINI_API_KEY",
)
_SCRUBBED_ENV_KEYS: frozenset[str] = frozenset((*KEY_ENV_NAMES, *_EXTRA_SECRET_ENV_KEYS))
_SIGNATURE_RE = re.compile(
    r"(?:POWER\s+OF\s+ATTORNEY|Pursuant\s+to\s+the\s+requirements\s+of\s+Section\s+(?:13|15\(d\)))",
    re.IGNORECASE,
)
_EXHIBIT_INDEX_RE = re.compile(
    r"(?:\bEXHIBIT\s+INDEX\b|\bItem\s+15\b[^a-z0-9]{0,20}Exhibits)",
    re.IGNORECASE,
)
_COMPENSATION_ONLY_RE = re.compile(
    r"(?:stock[- ]based\s+compensation|restricted\s+stock\s+units?|"
    r"stock\s+options?\s+(?:granted|exercised|outstanding)|executive\s+compensation|"
    r"401\(k\)\s+plan|defined\s+benefit\s+plan)",
    re.IGNORECASE,
)
_FINANCIAL_OR_DEBT_PATTERNS: tuple[str, ...] = (
    (
        r"consolidated\s+statements?\s+of\s+(?:operations|income|earnings|comprehensive|"
        r"cash\s+flows?|stockholders['’]?\s+equity|shareholders['’]?\s+equity|"
        r"financial\s+position)"
    ),
    r"consolidated\s+balance\s+sheets?",
    (
        r"non-?gaap|adjusted\s+ebitda|ebitda\s+reconciliation|"
        r"reconciliation\s+of\s+net\s+(?:income|loss)"
    ),
    (
        r"segment\s+(?:results|information|data)|net\s+sales\s+by\s+segment|"
        r"reportable\s+segments?"
    ),
    r"long-term\s+debt|short-term\s+debt|total\s+debt|indebtedness|debt\s+obligations?",
    (
        r"credit\s+(?:agreement|facilit(?:y|ies))|"
        r"revolving\s+(?:credit|facilit(?:y|ies)|loan)|term\s+loan|"
        r"senior\s+(?:secured\s+)?notes?|subordinated\s+notes?|convertible\s+notes?|"
        r"indenture|maturit(?:y|ies)"
    ),
    (
        r"covenant|leverage\s+ratio|interest\s+coverage|fixed\s+charge\s+coverage|"
        r"borrowing\s+base"
    ),
    (
        r"liquidity\s+and\s+capital\s+resources|guarantor\s+subsidiaries?|"
        r"restricted\s+subsidiaries?"
    ),
)
_FINANCIAL_OR_DEBT_RE = re.compile("|".join(_FINANCIAL_OR_DEBT_PATTERNS), re.IGNORECASE)
_RELEVANT_EXTRA_PATTERNS: tuple[str, ...] = (
    (
        r"interest\s+rate\s+(?:swap|cap|collar)|derivative\s+instruments?|"
        r"hedging\s+activities?"
    ),
    r"lease\s+obligations?|operating\s+leases?|finance\s+leases?",
    (
        r"acquisitions?\s+and\s+divestitures?|business\s+combinations?|"
        r"goodwill\s+and\s+intangible"
    ),
    r"subsequent\s+events?|commitments\s+and\s+contingencies",
    r"item\s+1\b[^a-z0-9]+business\b|item\s+7a?\b[^a-z0-9]+(?:management|quantitative)",
    (
        r"consolidated\s+financial\s+statements|net\s+(?:revenues?|sales)|"
        r"operating\s+(?:income|loss)|interest\s+expense"
    ),
)
_RELEVANT_PAGE_RE = re.compile(
    "|".join((*_FINANCIAL_OR_DEBT_PATTERNS, *_RELEVANT_EXTRA_PATTERNS)),
    re.IGNORECASE,
)

_NUMERIC_TOKEN_RE = re.compile(r"^[($€£]?-?[\d,]+(?:\.\d+)?%?\)?$")
_PAGE_SUFFIX_RE = re.compile(r"-(\d+)\.png$")

_PYPDFIUM2_SCRIPT = """
import json, pathlib, sys
import pypdfium2 as pdfium

pdf_path, png_dir = sys.argv[1], pathlib.Path(sys.argv[2])
png_dir.mkdir(parents=True, exist_ok=True)
pages, blank_pages = [], []
pdf = pdfium.PdfDocument(pdf_path)
try:
    for idx in range(len(pdf)):
        page = pdf[idx]
        textpage = None
        try:
            textpage = page.get_textpage()
            raw = textpage.get_text_bounded() or ""
            pages.append(raw)
            if len(raw.strip()) < 20:
                blank_pages.append(idx + 1)
                bitmap = page.render(scale=300 / 72)
                pil_img = bitmap.to_pil()
                try:
                    pil_img.save(png_dir / f"page_{idx + 1:04d}.png")
                finally:
                    pil_img.close()
                    if hasattr(bitmap, "close"):
                        bitmap.close()
        finally:
            if textpage is not None:
                textpage.close()
            page.close()
finally:
    pdf.close()
print(json.dumps({"pages": pages, "blank_pages": blank_pages}))
""".strip()

_PDFPLUMBER_SCRIPT = """
import json, sys
import pdfplumber

def _in_boxes(obj, boxes):
    x0 = float(obj.get("x0", 0.0))
    x1 = float(obj.get("x1", x0))
    top = float(obj.get("top", 0.0))
    bot = float(obj.get("bottom", top))
    cx, cy = (x0 + x1) / 2.0, (top + bot) / 2.0
    return any(b[0] - 1 <= cx <= b[2] + 1 and b[1] - 1 <= cy <= b[3] + 1 for b in boxes)

def _rows_to_md(rows):
    width = max(len(r) for r in rows)
    clean = []
    for row in rows:
        cells = [(c or "").replace("|", "\\\\|").replace("\\n", " ").strip() for c in row]
        cells.extend([""] * (width - len(cells)))
        clean.append("| " + " | ".join(cells) + " |")
    sep = "| " + " | ".join(["---"] * width) + " |"
    return "\\n".join([clean[0], sep, *clean[1:]])

def _prose_blocks(page, boxes):
    if not boxes:
        text = page.extract_text(x_tolerance=1.5) or ""
        return [(0.0, text)] if text else []
    filtered = page.filter(lambda obj: not _in_boxes(obj, boxes))
    words = filtered.extract_words(x_tolerance=1.5)
    if not words:
        return []
    words = sorted(words, key=lambda w: (float(w["top"]), float(w["x0"])))
    lines = []
    cur_top = float(words[0]["top"])
    cur = []
    for word in words:
        wtop = float(word["top"])
        if abs(wtop - cur_top) > 3.0 and cur:
            lines.append((cur_top, " ".join(cur)))
            cur_top = wtop
            cur = []
        cur.append(word["text"])
    if cur:
        lines.append((cur_top, " ".join(cur)))
    return lines

pages, blank_pages = [], []
with pdfplumber.open(sys.argv[1]) as pdf:
    for pno, page in enumerate(pdf.pages, 1):
        tables = page.find_tables({"text_x_tolerance": 1.5})
        if not tables:
            raw = page.extract_text(x_tolerance=1.5) or ""
            num_lines = sum(1 for ln in raw.splitlines() if any(ch.isdigit() for ch in ln))
            if num_lines >= 4:
                tables = page.find_tables({
                    "vertical_strategy": "text",
                    "horizontal_strategy": "lines",
                    "snap_tolerance": 3,
                    "text_x_tolerance": 1.5,
                })
        blocks, boxes = [], []
        for tbl in tables:
            rows = tbl.extract(x_tolerance=1.5) or []
            max_cols = max((len(r) for r in rows), default=0)
            if len(rows) >= 2 and max_cols >= 2:
                blocks.append((float(tbl.bbox[1]), _rows_to_md(rows)))
                boxes.append(tuple(float(v) for v in tbl.bbox))
        prose = _prose_blocks(page, boxes)
        if not prose and not blocks:
            fallback = page.extract_text(x_tolerance=1.5) or ""
            combined = fallback
        else:
            merged = sorted([*prose, *blocks], key=lambda item: item[0])
            combined = "\\n".join(text for _, text in merged if text)
        pages.append(combined)
        if len(combined.strip()) < 20:
            blank_pages.append(pno)
print(json.dumps({"pages": pages, "blank_pages": blank_pages}))
""".strip()

_DOCLING_SCRIPT = """
import json, sys
from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions, TableFormerMode
from docling.document_converter import DocumentConverter, PdfFormatOption

pdf_path, force_ocr, expected_pages = sys.argv[1], sys.argv[2], int(sys.argv[3])
is_ocr = (force_ocr == "1")
pipeline_options = PdfPipelineOptions(do_ocr=is_ocr, do_table_structure=True)
pipeline_options.table_structure_options.mode = TableFormerMode.ACCURATE
ocr_opts = getattr(pipeline_options, "ocr_options", None)
if ocr_opts is not None and hasattr(ocr_opts, "force_full_page_ocr"):
    ocr_opts.force_full_page_ocr = is_ocr
converter = DocumentConverter(
    format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options)}
)
result = converter.convert(pdf_path)
doc_pages = len(getattr(result.document, "pages", {}))
total = max(doc_pages, expected_pages)
pages = []
for pno in range(1, total + 1):
    try:
        pages.append(result.document.export_to_markdown(page_no=pno) or "")
    except (KeyError, IndexError, ValueError):
        pages.append("")
ocr_pages = list(range(1, total + 1)) if is_ocr else []
print(json.dumps({"pages": pages, "ocr_pages": ocr_pages}))
""".strip()

_PILLOW_PDF_SCRIPT = """
import sys
from PIL import Image

out_pdf, img_paths = sys.argv[1], sys.argv[2:]
images = [Image.open(path).convert("RGB") for path in img_paths]
try:
    images[0].save(out_pdf, save_all=True, append_images=images[1:])
finally:
    for img in images:
        img.close()
""".strip()


@dataclass(frozen=True)
class ConversionResult:
    """Result of running one converter arm on a PDF file."""

    arm: str
    source_path: str
    pages: tuple[str, ...]
    elapsed_seconds: float
    page_count: int
    non_empty_pages: int
    ocr_pages: tuple[int, ...]
    total_chars: int
    jsonl_bytes: int
    error: str | None = None
    source_page_count: int | None = None
    kept_pages: tuple[int, ...] = ()
    char_reduction_pct: float = 0.0


@dataclass(frozen=True)
class _ConvertOptions:
    timeout_seconds: int
    max_workers: int


@dataclass(frozen=True)
class _ResultMeta:
    ocr_pages: tuple[int, ...] = ()
    source_page_count: int | None = None
    kept_pages: tuple[int, ...] = ()
    char_reduction_pct: float = 0.0


def pages_to_jsonl(pages: Sequence[str]) -> bytes:
    """Serialize 1-based pages in the exact JSONL format read by handoff._read_pages."""
    if not pages:
        return b""
    lines = [json.dumps({"page": i, "text": body}) for i, body in enumerate(pages, 1)]
    return ("\n".join(lines) + "\n").encode("utf-8")


def _build_result(
    arm: str,
    pdf_path: Path,
    pages: Sequence[str],
    elapsed_seconds: float,
    meta: _ResultMeta | None = None,
) -> ConversionResult:
    page_tuple = tuple(pages)
    jsonl_raw = pages_to_jsonl(page_tuple)
    extra = meta or _ResultMeta()
    src_pages = extra.source_page_count if extra.source_page_count is not None else len(page_tuple)
    return ConversionResult(
        arm=arm,
        source_path=str(pdf_path),
        pages=page_tuple,
        elapsed_seconds=elapsed_seconds,
        page_count=len(page_tuple),
        non_empty_pages=sum(1 for page in page_tuple if page.strip()),
        ocr_pages=extra.ocr_pages,
        total_chars=sum(len(page) for page in page_tuple),
        jsonl_bytes=len(jsonl_raw),
        error=None,
        source_page_count=src_pages,
        kept_pages=extra.kept_pages,
        char_reduction_pct=extra.char_reduction_pct,
    )


def _error_result(
    arm: str, pdf_path: Path, elapsed_seconds: float, message: str
) -> ConversionResult:
    LOGGER.warning("Converter %s failed on %s: %s", arm, pdf_path, message)
    return ConversionResult(
        arm=arm,
        source_path=str(pdf_path),
        pages=(),
        elapsed_seconds=elapsed_seconds,
        page_count=0,
        non_empty_pages=0,
        ocr_pages=(),
        total_chars=0,
        jsonl_bytes=0,
        error=message,
        source_page_count=0,
        kept_pages=(),
        char_reduction_pct=0.0,
    )


def _compress_page_ranges(page_numbers: Sequence[int]) -> str:
    if not page_numbers:
        return "none"
    ordered = sorted(set(page_numbers))
    ranges: list[str] = []
    start = end = ordered[0]
    for pno in ordered[1:]:
        if pno == end + 1:
            end = pno
        else:
            ranges.append(f"{start}-{end}" if start != end else str(start))
            start = end = pno
    ranges.append(f"{start}-{end}" if start != end else str(start))
    return ", ".join(ranges)


def _is_relevant_credit_page(text: str) -> bool:
    if len(text.strip()) < BLANK_PAGE_CHAR_THRESHOLD:
        return False
    if _SIGNATURE_RE.search(text):
        return False
    has_fin_or_debt = bool(_FINANCIAL_OR_DEBT_RE.search(text))
    if _EXHIBIT_INDEX_RE.search(text) and not has_fin_or_debt:
        return False
    if _COMPENSATION_ONLY_RE.search(text) and not has_fin_or_debt:
        return False
    return bool(_RELEVANT_PAGE_RE.search(text))


def filter_relevant_pages(
    pages: Sequence[str], *, source_name: str = ""
) -> tuple[tuple[str, ...], tuple[int, ...], float]:
    """Filter extracted PDF pages to cover pages 1..3 + Relevant Page Map + credit pages."""
    total = len(pages)
    if total == 0:
        return (), (), 0.0
    if not any(p.strip() for p in pages):
        return tuple(pages), (), 0.0
    cover_end = min(3, total)
    kept_indices = list(range(1, cover_end + 1))
    if total <= 3:
        return tuple(pages), tuple(kept_indices), 0.0

    for pno in range(4, total + 1):
        if _is_relevant_credit_page(pages[pno - 1]):
            kept_indices.append(pno)

    raw_chars = sum(len(page) for page in pages)
    kept_raw_chars = sum(len(pages[pno - 1]) for pno in kept_indices)
    reduction_pct = ((raw_chars - kept_raw_chars) / raw_chars * 100.0) if raw_chars > 0 else 0.0

    kept_set = set(kept_indices)
    dropped_indices = [pno for pno in range(1, total + 1) if pno not in kept_set]
    label = source_name or "document"
    page_map = (
        f"[Relevant Page Map for {label}]\n"
        f"kept {len(kept_indices)} of {total} original pages "
        f"({reduction_pct:.1f}% char reduction)\n"
        f"Original pages kept: {_compress_page_ranges(kept_indices)}\n"
        f"Original pages dropped: {_compress_page_ranges(dropped_indices)}"
    )
    filtered: list[str] = [*pages[:cover_end], page_map]
    for pno in kept_indices:
        if pno > 3:
            filtered.append(f"[Original PDF page {pno} of {total}]\n{pages[pno - 1]}")
    return tuple(filtered), tuple(kept_indices), reduction_pct


def _split_table_cells(line: str) -> list[str] | None:
    stripped = line.strip()
    if not stripped:
        return None
    parts = [part.strip() for part in re.split(r" {2,}|\t+", stripped) if part.strip()]
    if len(parts) >= 2:
        return parts
    tokens = stripped.split()
    tail_start = len(tokens)
    while tail_start > 1 and _NUMERIC_TOKEN_RE.match(tokens[tail_start - 1]):
        tail_start -= 1
    tail = tokens[tail_start:]
    if len(tail) < 2:
        return None
    return [" ".join(tokens[:tail_start]), *tail]


def _format_markdown_table(rows: Sequence[Sequence[str]]) -> list[str]:
    width = max(len(row) for row in rows)
    formatted: list[str] = []
    for row in rows:
        cells = [cell.replace("|", "\\|") for cell in row]
        cells.extend([""] * (width - len(cells)))
        formatted.append("| " + " | ".join(cells) + " |")
    sep = "| " + " | ".join(["---"] * width) + " |"
    return [formatted[0], sep, *formatted[1:]]


def _lines_to_markdown(raw: str) -> str:
    """Reconstruct Markdown pipe tables from multi-column lines while keeping prose."""
    out: list[str] = []
    table_buf: list[list[str]] = []

    def flush_table() -> None:
        if len(table_buf) >= 2:
            out.extend(_format_markdown_table(table_buf))
        elif len(table_buf) == 1:
            out.append("  ".join(table_buf[0]))
        table_buf.clear()

    for line in raw.replace("\r\n", "\n").replace("\r", "\n").splitlines():
        cells = _split_table_cells(line)
        if cells is not None:
            table_buf.append(cells)
        else:
            flush_table()
            out.append(line.rstrip())
    flush_table()
    return "\n".join(out)


def _sanitized_subprocess_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if k not in _SCRUBBED_ENV_KEYS}


def _run_subprocess(cmd: list[str], timeout_seconds: int) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout_seconds,
        env=_sanitized_subprocess_env(),
        check=False,
    )


def _run_tesseract_png(
    tesseract_bin: str, png_path: Path, timeout_seconds: int
) -> tuple[str, str | None]:
    try:
        proc = _run_subprocess(
            [tesseract_bin, str(png_path.resolve()), "stdout", "--psm", "4"],
            timeout_seconds,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return "", f"tesseract failed on {png_path.name}: {exc}"
    if proc.returncode != 0:
        detail = proc.stderr.strip() or f"exit {proc.returncode}"
        return "", f"tesseract failed on {png_path.name}: {detail}"
    return proc.stdout, None


def _ocr_png_map(
    png_by_page: dict[int, Path], options: _ConvertOptions
) -> tuple[dict[int, str], tuple[int, ...], tuple[str, ...]]:
    if not png_by_page:
        return {}, (), ()
    tesseract_bin = shutil.which("tesseract")
    if tesseract_bin is None:
        return {}, (), ("tesseract binary not found",)
    ordered = sorted(png_by_page.items())
    results: dict[int, str] = {}
    ran: list[int] = []
    errors: list[str] = []
    with ThreadPoolExecutor(max_workers=options.max_workers) as pool:
        futures = {
            page_no: pool.submit(
                _run_tesseract_png, tesseract_bin, png_path, options.timeout_seconds
            )
            for page_no, png_path in ordered
        }
        for page_no, future in futures.items():
            text, err = future.result()
            if err is not None:
                LOGGER.warning("%s", err)
                errors.append(err)
                continue
            ran.append(page_no)
            if text.strip():
                results[page_no] = text
    return results, tuple(ran), tuple(errors)


def _parse_json_stdout(proc: subprocess.CompletedProcess[str], label: str) -> dict[str, Any]:
    if proc.returncode != 0:
        detail = proc.stderr.strip() or proc.stdout.strip() or f"exit {proc.returncode}"
        raise RuntimeError(f"{label} exited {proc.returncode}: {detail}")
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{label} returned invalid JSON: {exc}") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("pages"), list):
        raise TypeError(f"{label} JSON missing 'pages' list")
    return payload


def _run_pypdf_baseline(pdf_path: Path, started: float) -> ConversionResult:
    try:
        reader = PdfReader(str(pdf_path.resolve()))
        pages = [pdf_page_text(page)[0] for page in reader.pages]
    except (OSError, PyPdfError, ValueError, AttributeError, KeyError, TypeError) as exc:
        return _error_result("pypdf-baseline", pdf_path, time.perf_counter() - started, str(exc))
    return _build_result("pypdf-baseline", pdf_path, pages, time.perf_counter() - started)


def _run_pypdfium2_md(pdf_path: Path, started: float, options: _ConvertOptions) -> ConversionResult:
    uv_bin = shutil.which("uv")
    if uv_bin is None:
        return _error_result(
            "pypdfium2-md", pdf_path, time.perf_counter() - started, "uv not found"
        )
    resolved_pdf = str(pdf_path.resolve())
    with tempfile.TemporaryDirectory(prefix="pypdfium2-ocr-") as tmp_dir:
        png_dir = Path(tmp_dir)
        cmd = [
            uv_bin,
            "run",
            "--no-project",
            "--with",
            "pypdfium2",
            "--with",
            "pillow",
            "python",
            "-c",
            _PYPDFIUM2_SCRIPT,
            resolved_pdf,
            str(png_dir),
        ]
        try:
            proc = _run_subprocess(cmd, options.timeout_seconds)
            payload = _parse_json_stdout(proc, "pypdfium2-md")
            pages = [_lines_to_markdown(str(page)) for page in payload["pages"]]
            blank_pages = [int(p) for p in payload.get("blank_pages", [])]
        except (OSError, subprocess.TimeoutExpired, RuntimeError, ValueError, TypeError) as exc:
            return _error_result("pypdfium2-md", pdf_path, time.perf_counter() - started, str(exc))
        png_map = {
            p: png_dir / f"page_{p:04d}.png"
            for p in blank_pages
            if (png_dir / f"page_{p:04d}.png").is_file()
        }
        ocr_texts, ocr_pages, ocr_errors = _ocr_png_map(png_map, options)
        if ocr_errors:
            return _error_result(
                "pypdfium2-md", pdf_path, time.perf_counter() - started, "; ".join(ocr_errors[:3])
            )
        for pno, text in ocr_texts.items():
            if 1 <= pno <= len(pages):
                pages[pno - 1] = text
    return _build_result(
        "pypdfium2-md",
        pdf_path,
        pages,
        time.perf_counter() - started,
        _ResultMeta(ocr_pages=ocr_pages),
    )


def _render_selected_pages_to_dir(
    pdf_path: Path, page_numbers: Sequence[int], png_dir: Path, timeout_seconds: int
) -> tuple[dict[int, Path], tuple[str, ...]]:
    pdftoppm_bin = shutil.which("pdftoppm")
    if pdftoppm_bin is None:
        return {}, ("pdftoppm not found",)
    resolved_pdf = str(pdf_path.resolve())
    rendered: dict[int, Path] = {}
    errors: list[str] = []
    for pno in page_numbers:
        prefix = png_dir / f"p_{pno:04d}"
        cmd = [
            pdftoppm_bin,
            "-r",
            "300",
            "-f",
            str(pno),
            "-l",
            str(pno),
            "-png",
            resolved_pdf,
            str(prefix),
        ]
        try:
            proc = _run_subprocess(cmd, timeout_seconds)
        except (OSError, subprocess.TimeoutExpired) as exc:
            errors.append(f"pdftoppm failed on page {pno}: {exc}")
            continue
        if proc.returncode != 0:
            detail = proc.stderr.strip() or f"exit {proc.returncode}"
            errors.append(f"pdftoppm failed on page {pno}: {detail}")
            continue
        matches = sorted(png_dir.glob(f"p_{pno:04d}-*.png"))
        if matches:
            rendered[pno] = matches[0]
    return rendered, tuple(errors)


def _run_pdfplumber_hybrid(
    pdf_path: Path, started: float, options: _ConvertOptions
) -> ConversionResult:
    uv_bin = shutil.which("uv")
    if uv_bin is None:
        return _error_result(
            "pdfplumber-hybrid", pdf_path, time.perf_counter() - started, "uv not found"
        )
    cmd = [
        uv_bin,
        "run",
        "--no-project",
        "--with",
        "pdfplumber",
        "python",
        "-c",
        _PDFPLUMBER_SCRIPT,
        str(pdf_path.resolve()),
    ]
    try:
        proc = _run_subprocess(cmd, options.timeout_seconds)
        payload = _parse_json_stdout(proc, "pdfplumber-hybrid")
        pages = [str(page) for page in payload["pages"]]
        blank_pages = [int(p) for p in payload.get("blank_pages", [])]
    except (OSError, subprocess.TimeoutExpired, RuntimeError, ValueError, TypeError) as exc:
        return _error_result("pdfplumber-hybrid", pdf_path, time.perf_counter() - started, str(exc))
    ocr_pages: tuple[int, ...] = ()
    if blank_pages:
        with tempfile.TemporaryDirectory(prefix="pdfplumber-ocr-") as tmp_dir:
            png_map, render_errors = _render_selected_pages_to_dir(
                pdf_path, blank_pages, Path(tmp_dir), options.timeout_seconds
            )
            if render_errors:
                return _error_result(
                    "pdfplumber-hybrid",
                    pdf_path,
                    time.perf_counter() - started,
                    "; ".join(render_errors[:3]),
                )
            ocr_texts, ocr_pages, ocr_errors = _ocr_png_map(png_map, options)
            if ocr_errors:
                return _error_result(
                    "pdfplumber-hybrid",
                    pdf_path,
                    time.perf_counter() - started,
                    "; ".join(ocr_errors[:3]),
                )
            for pno, text in ocr_texts.items():
                if 1 <= pno <= len(pages):
                    pages[pno - 1] = text
    return _build_result(
        "pdfplumber-hybrid",
        pdf_path,
        pages,
        time.perf_counter() - started,
        _ResultMeta(ocr_pages=ocr_pages),
    )


_MD_DIVIDER_CELL_RE = re.compile(r"^(:?)-{3,}(:?)$")
_MD_PIPE_SPLIT_RE = re.compile(r"(?<!\\)\|")


def _compact_markdown_table_line(line: str) -> str:
    stripped = line.strip()
    if len(stripped) < 2 or not stripped.startswith("|") or not stripped.endswith("|"):
        return line
    if stripped.endswith("\\|"):
        return line
    cells = [part.strip() for part in _MD_PIPE_SPLIT_RE.split(stripped[1:-1])]
    if all(_MD_DIVIDER_CELL_RE.fullmatch(cell) for cell in cells):
        cells = [_MD_DIVIDER_CELL_RE.sub(r"\1---\2", cell) for cell in cells]
    return "| " + " | ".join(cells) + " |"


def _compact_markdown_tables(text: str) -> str:
    """Collapse fixed-width space padding on GitHub-flavored Markdown table lines."""
    if "|" not in text:
        return text
    out: list[str] = []
    for chunk in text.splitlines(keepends=True):
        body = chunk.rstrip("\r\n")
        eol = chunk[len(body) :]
        out.append(_compact_markdown_table_line(body) + eol)
    return "".join(out)


def _run_docling_arm(
    pdf_path: Path, arm: str, started: float, options: _ConvertOptions
) -> ConversionResult:
    uv_bin = shutil.which("uv")
    if uv_bin is None:
        return _error_result(arm, pdf_path, time.perf_counter() - started, "uv not found")
    resolved_pdf = str(pdf_path.resolve())
    try:
        expected_pages = len(PdfReader(resolved_pdf).pages)
    except (OSError, PyPdfError, ValueError, AttributeError, KeyError, TypeError) as exc:
        return _error_result(arm, pdf_path, time.perf_counter() - started, str(exc))
    force_ocr = "1" if arm == "docling-ocr" else "0"
    cmd = [
        uv_bin,
        "run",
        "--no-project",
        "--with",
        "docling",
        "python",
        "-c",
        _DOCLING_SCRIPT,
        resolved_pdf,
        force_ocr,
        str(expected_pages),
    ]
    try:
        proc = _run_subprocess(cmd, options.timeout_seconds)
        payload = _parse_json_stdout(proc, arm)
        pages = [_compact_markdown_tables(str(page)) for page in payload["pages"]]
        ocr_pages = tuple(int(p) for p in payload.get("ocr_pages", []))
    except (OSError, subprocess.TimeoutExpired, RuntimeError, ValueError, TypeError) as exc:
        return _error_result(arm, pdf_path, time.perf_counter() - started, str(exc))
    return _build_result(
        arm, pdf_path, pages, time.perf_counter() - started, _ResultMeta(ocr_pages=ocr_pages)
    )


def _png_page_number(path: Path) -> int:
    match = _PAGE_SUFFIX_RE.search(path.name)
    return int(match.group(1)) if match is not None else 0


def _run_tesseract_ocr(
    pdf_path: Path, started: float, options: _ConvertOptions
) -> ConversionResult:
    pdftoppm_bin = shutil.which("pdftoppm")
    tesseract_bin = shutil.which("tesseract")
    if pdftoppm_bin is None or tesseract_bin is None:
        return _error_result(
            "tesseract-ocr",
            pdf_path,
            time.perf_counter() - started,
            "pdftoppm or tesseract not found",
        )
    resolved_pdf = str(pdf_path.resolve())
    try:
        expected_pages = len(PdfReader(resolved_pdf).pages)
    except (OSError, PyPdfError, ValueError, AttributeError, KeyError, TypeError) as exc:
        return _error_result("tesseract-ocr", pdf_path, time.perf_counter() - started, str(exc))
    with tempfile.TemporaryDirectory(prefix="tesseract-ocr-") as tmp_dir:
        prefix = Path(tmp_dir) / "page"
        try:
            proc = _run_subprocess(
                [pdftoppm_bin, "-r", "300", "-png", resolved_pdf, str(prefix)],
                options.timeout_seconds,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return _error_result("tesseract-ocr", pdf_path, time.perf_counter() - started, str(exc))
        if proc.returncode != 0:
            detail = proc.stderr.strip() or f"exit {proc.returncode}"
            return _error_result("tesseract-ocr", pdf_path, time.perf_counter() - started, detail)
        pngs = sorted(Path(tmp_dir).glob("page-*.png"), key=_png_page_number)
        png_map = {_png_page_number(png) or idx: png for idx, png in enumerate(pngs, 1)}
        ocr_texts, _, ocr_errors = _ocr_png_map(png_map, options)
        if ocr_errors:
            return _error_result(
                "tesseract-ocr",
                pdf_path,
                time.perf_counter() - started,
                "; ".join(ocr_errors[:3]),
            )
        total = max(expected_pages, len(png_map))
        pages = [ocr_texts.get(pno, "") for pno in range(1, total + 1)]
        ocr_pages = tuple(range(1, total + 1))
    return _build_result(
        "tesseract-ocr",
        pdf_path,
        pages,
        time.perf_counter() - started,
        _ResultMeta(ocr_pages=ocr_pages),
    )


def _run_ocr_relevant_text(
    pdf_path: Path, started: float, options: _ConvertOptions
) -> ConversionResult:
    base = _run_pypdfium2_md(pdf_path, started, options)
    if base.error is not None:
        return _error_result(
            "ocr-relevant-text", pdf_path, time.perf_counter() - started, base.error
        )
    filtered, kept_pages, reduction_pct = filter_relevant_pages(
        base.pages, source_name=pdf_path.name
    )
    return _build_result(
        "ocr-relevant-text",
        pdf_path,
        filtered,
        time.perf_counter() - started,
        _ResultMeta(
            ocr_pages=base.ocr_pages,
            source_page_count=base.page_count,
            kept_pages=kept_pages,
            char_reduction_pct=reduction_pct,
        ),
    )


def convert_pdf(
    pdf_path: Path, arm: str, *, timeout_seconds: int = 900, max_workers: int = 4
) -> ConversionResult:
    """Convert ``pdf_path`` using one isolated converter or OCR arm."""
    if not 1 <= max_workers <= MAX_BENCHMARK_WORKERS:
        raise ValueError(f"max_workers must be between 1 and {MAX_BENCHMARK_WORKERS}")
    if arm not in ALL_ARMS:
        raise ValueError(f"unknown converter arm: {arm}")
    started = time.perf_counter()
    options = _ConvertOptions(timeout_seconds=timeout_seconds, max_workers=max_workers)
    if arm == "pypdf-baseline":
        return _run_pypdf_baseline(pdf_path, started)
    if arm == "pypdfium2-md":
        return _run_pypdfium2_md(pdf_path, started, options)
    if arm == "ocr-relevant-text":
        return _run_ocr_relevant_text(pdf_path, started, options)
    if arm == "pdfplumber-hybrid":
        return _run_pdfplumber_hybrid(pdf_path, started, options)
    if arm in ("docling-hybrid", "docling-ocr"):
        return _run_docling_arm(pdf_path, arm, started, options)
    return _run_tesseract_ocr(pdf_path, started, options)


def rasterize_pdf_pages(
    pdf_path: Path, page_numbers: Sequence[int], out_pdf: Path, *, dpi: int = 300
) -> Path:
    """Render selected 1-based PDF pages via pdftoppm and assemble an image-only PDF."""
    if not page_numbers:
        raise ValueError("page_numbers must not be empty")
    pdftoppm_bin = shutil.which("pdftoppm")
    uv_bin = shutil.which("uv")
    if pdftoppm_bin is None or uv_bin is None:
        raise RuntimeError("pdftoppm and uv are required for rasterize_pdf_pages")
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    resolved_pdf = str(pdf_path.resolve())
    with tempfile.TemporaryDirectory(prefix="rasterize-pages-") as tmp_dir:
        tmp = Path(tmp_dir)
        pngs: list[Path] = []
        for idx, pno in enumerate(page_numbers, 1):
            prefix = tmp / f"sel_{idx:04d}"
            proc = _run_subprocess(
                [
                    pdftoppm_bin,
                    "-r",
                    str(dpi),
                    "-f",
                    str(pno),
                    "-l",
                    str(pno),
                    "-png",
                    resolved_pdf,
                    str(prefix),
                ],
                timeout_seconds=300,
            )
            if proc.returncode != 0:
                raise RuntimeError(f"pdftoppm failed on page {pno}: {proc.stderr.strip()}")
            matches = sorted(tmp.glob(f"sel_{idx:04d}-*.png"))
            if not matches:
                raise RuntimeError(f"pdftoppm produced no PNG for page {pno}")
            pngs.append(matches[0])
        proc = _run_subprocess(
            [
                uv_bin,
                "run",
                "--no-project",
                "--with",
                "pillow",
                "python",
                "-c",
                _PILLOW_PDF_SCRIPT,
                str(out_pdf),
                *(str(png) for png in pngs),
            ],
            timeout_seconds=300,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"pillow PDF assembly failed: {proc.stderr.strip()}")
    return out_pdf


def _benchmark_pptx(pptx_path: Path | None) -> dict[str, Any]:
    pptx_supported = ".pptx" in cpos_launch.SOURCE_SUFFIXES
    if pptx_path is not None and pptx_path.is_file() and pptx_supported:
        started = time.perf_counter()
        slides = pptx_slides(pptx_path.read_bytes())
        return {
            "status": "ok",
            "pptx_supported": True,
            "path": str(pptx_path),
            "elapsed_seconds": time.perf_counter() - started,
            "slide_count": len(slides),
            "hidden_slides": sum(1 for slide in slides if slide.hidden),
            "chars": sum(len(slide.text) for slide in slides),
        }
    return {
        "status": "skipped",
        "pptx_supported": pptx_supported,
        "path": str(pptx_path) if pptx_path else None,
        "note": (
            ".pptx is supported via stdlib deploy_workflow.pptx_text"
            if pptx_supported
            else ".pptx is excluded from cpos_launch.SOURCE_SUFFIXES"
        ),
    }


def benchmark_non_pdf_formats(
    *,
    docx_path: Path | None,
    xlsx_path: Path | None,
    pptx_path: Path | None = None,
) -> dict[str, Any]:
    """Benchmark non-PDF document extractors (.docx, .xlsx, .pptx)."""
    docx_info: dict[str, Any] = {"status": "skipped", "path": str(docx_path) if docx_path else None}
    if docx_path is not None and docx_path.is_file():
        started = time.perf_counter()
        text = docx_text(docx_path.read_bytes())
        docx_info = {
            "status": "ok",
            "path": str(docx_path),
            "elapsed_seconds": time.perf_counter() - started,
            "chars": len(text),
            "lines": len(text.splitlines()),
        }

    xlsx_info: dict[str, Any] = {"status": "skipped", "path": str(xlsx_path) if xlsx_path else None}
    if xlsx_path is not None and xlsx_path.is_file():
        started = time.perf_counter()
        pages = handoff._read_pages(xlsx_path.name, xlsx_path.read_bytes())
        xlsx_info = {
            "status": "ok",
            "path": str(xlsx_path),
            "elapsed_seconds": time.perf_counter() - started,
            "page_count": len(pages),
            "chars": sum(len(page) for page in pages),
        }

    return {
        "docx": docx_info,
        "xlsx": xlsx_info,
        "pptx": _benchmark_pptx(pptx_path),
    }
