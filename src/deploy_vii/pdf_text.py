"""Fast PDF text extraction (pypdfium2 with pypdf fallback), Markdown tables, and OCR guards."""

from __future__ import annotations

import contextlib
import importlib
import io
import logging
import re
import threading
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from typing import NoReturn, Protocol, cast

MAX_PDF_BYTES = 50 * 1024 * 1024
MAX_PDF_PAGES = 2_000
MAX_PDF_TEXT_CHARS = 25_000_000
MAX_TABLE_COLS = 64
MAX_TABLE_CELLS = 20_000
BLANK_PAGE_CHAR_THRESHOLD = 20
PDF_COPY_PERMISSION_BIT = 0x10
ENCRYPTED_PDF_ERROR = "Encrypted PDF: supply an authorized decrypted copy"
OMITTED_PAGE_TEMPLATE = "[Boilerplate omitted — original page {page}]"

LOGGER = logging.getLogger(__name__)
_PDFIUM_LOCK = threading.Lock()

_NUMERIC_TOKEN_RE = re.compile(r"^\(?-?[$€£]?\(?-?\d[\d,]*(?:\.\d+)?%?\)?$")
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

_OCR_SIGNATURES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("section-sign-currency", re.compile(r"§\s*\d{1,3}(?:[.,]\d{3})+(?!\d)")),
    ("colon-in-number", re.compile(r"(?<![\d.:])\d{1,3}:\d{3}(?![\d:])")),
    (
        "dot-thousands-currency",
        re.compile(
            r"\$\s*\d{1,3}\.\d{3}(?!\d|\s*(?:billion|million|thousand|trillion|"
            r"bn\b|mn\b|m\b|b\b|/|per\b))",
            re.IGNORECASE,
        ),
    ),
)


class _PdfTextPage(Protocol):
    def get_text_bounded(self) -> str | None: ...
    def close(self) -> None: ...


class _PdfPage(Protocol):
    def get_textpage(self) -> _PdfTextPage: ...
    def get_size(self) -> tuple[float, float]: ...
    def close(self) -> None: ...


class _PdfDocument(Protocol):
    raw: object

    def __len__(self) -> int: ...
    def __getitem__(self, index: int) -> _PdfPage: ...
    def close(self) -> None: ...


class _PdfiumModule(Protocol):
    PdfDocument: Callable[[bytes], _PdfDocument]


class _PdfiumRawModule(Protocol):
    def FPDF_GetSecurityHandlerRevision(self, document: object) -> int: ...
    def FPDF_GetDocPermissions(self, document: object) -> int: ...


@dataclass(frozen=True)
class RelevantPages:
    """Filtered PDF pages with 1-based kept page numbers and character reduction."""

    pages: tuple[str, ...]
    kept_page_numbers: tuple[int, ...]
    source_page_count: int
    char_reduction_pct: float


def _split_table_cells(line: str) -> list[str] | None:
    stripped = line.strip()
    if not stripped:
        return None
    parts = [part.strip() for part in re.split(r" {2,}|\t+", stripped) if part.strip()]
    if len(parts) >= 2:
        return None if len(parts) > MAX_TABLE_COLS else parts
    tokens = stripped.split()
    tail_start = len(tokens)
    while tail_start > 1 and _NUMERIC_TOKEN_RE.match(tokens[tail_start - 1]):
        tail_start -= 1
    tail = tokens[tail_start:]
    if len(tail) < 2 or 1 + len(tail) > MAX_TABLE_COLS:
        return None
    return [" ".join(tokens[:tail_start]), *tail]


def _split_table_row(line: str) -> list[str] | None:
    cells = _split_table_cells(line)
    if cells is not None:
        return cells
    tokens = line.strip().split()
    if len(tokens) == 2 and all(_NUMERIC_TOKEN_RE.match(tok) for tok in tokens):
        return tokens
    return None


def _format_markdown_table(rows: Sequence[Sequence[str]]) -> Iterator[str]:
    width = max(len(row) for row in rows)
    for idx, row in enumerate(rows):
        cells = [cell.replace("|", "\\|") for cell in row]
        cells.extend([""] * (width - len(cells)))
        yield "| " + " | ".join(cells) + " |"
        if idx == 0:
            yield "| " + " | ".join(["---"] * width) + " |"


def _append_markdown_line(
    out: list[str], line: str, emitted_chars: int, max_chars: int | None
) -> int:
    next_chars = emitted_chars + (1 if out else 0) + len(line)
    if max_chars is not None and next_chars > max_chars:
        raise ValueError("extracted PDF text exceeds limit")
    out.append(line)
    return next_chars


def _flush_table_buf(
    table_buf: list[tuple[str, list[str]]],
    out: list[str],
    emitted_chars: int,
    max_chars: int | None,
) -> int:
    # pdfium drops empty cells, so a numeric row whose width differs from the header's
    # (narrower, wider, or a blank top-left header) cannot be placed under a column without
    # guessing its period: leave the block raw.
    numeric_widths = {
        len(row) for _, row in table_buf if any(ch.isdigit() for cell in row for ch in cell)
    }
    ragged = bool(table_buf) and (
        len(numeric_widths) > 1 or len(table_buf[0][1]) not in numeric_widths
    )
    if (
        not ragged
        and len(table_buf) >= 2
        and any(ch.isdigit() for _, row in table_buf for cell in row for ch in cell)
    ):
        width = max(len(row) for _, row in table_buf)
        if len(table_buf) * width <= MAX_TABLE_CELLS:
            for md_line in _format_markdown_table([row for _, row in table_buf]):
                emitted_chars = _append_markdown_line(out, md_line, emitted_chars, max_chars)
            table_buf.clear()
            return emitted_chars
    for raw_line, _ in table_buf:
        emitted_chars = _append_markdown_line(out, raw_line, emitted_chars, max_chars)
    table_buf.clear()
    return emitted_chars


def lines_to_markdown(raw: str, *, max_chars: int | None = MAX_PDF_TEXT_CHARS) -> str:
    """Reconstruct Markdown pipe tables for numeric multi-column blocks while keeping prose."""
    if max_chars is not None and max_chars < 0:
        raise ValueError("extracted PDF text exceeds limit")
    normalized = raw.replace("\r\n", "\n").replace("\r", "\n")
    out: list[str] = []
    emitted_chars = 0
    table_buf: list[tuple[str, list[str]]] = []
    table_raw_chars = 0
    table_md_min_chars = 0
    table_width = 0
    for line in normalized.splitlines():
        cells = _split_table_row(line)
        if cells is not None:
            raw_line = line.rstrip()
            table_buf.append((raw_line, cells))
            sep = 1 if out or len(table_buf) > 1 else 0
            table_raw_chars += sep + len(raw_line)
            table_md_min_chars += sep + sum(len(cell) for cell in cells) + 3 * len(cells) + 1
            if len(table_buf) == 2:
                # Guaranteed Markdown separator row: "\n| --- | --- |" (>= 14 chars).
                table_md_min_chars += 14
            table_width = max(table_width, len(cells))
            min_table_chars = (
                table_raw_chars
                if len(table_buf) * table_width > MAX_TABLE_CELLS
                else min(table_raw_chars, table_md_min_chars)
            )
            if max_chars is not None and emitted_chars + min_table_chars > max_chars:
                raise ValueError("extracted PDF text exceeds limit")
        else:
            emitted_chars = _flush_table_buf(table_buf, out, emitted_chars, max_chars)
            table_raw_chars = 0
            table_md_min_chars = 0
            table_width = 0
            emitted_chars = _append_markdown_line(out, line.rstrip(), emitted_chars, max_chars)
    _flush_table_buf(table_buf, out, emitted_chars, max_chars)
    return "\n".join(out)


def _has_dense_numeric_table(text: str) -> bool:
    numeric_tokens = 0
    numeric_lines = 0
    for line in text.splitlines():
        line_count = 0
        for token in line.split():
            cleaned = token.strip("|")
            if cleaned and _NUMERIC_TOKEN_RE.match(cleaned):
                line_count += 1
        if line_count > 0:
            numeric_lines += 1
            numeric_tokens += line_count
            if numeric_tokens >= 6 and numeric_lines >= 3:
                return True
    return False


def has_usable_page_text(text: str) -> bool:
    """Return True when page text has letters, a dense numeric table, or >= 2 numeric table rows."""
    if any(ch.isalpha() for ch in text):
        return True
    if _has_dense_numeric_table(text):
        return True
    consecutive_rows = 0
    for line in text.splitlines():
        cells = _split_table_row(line)
        if cells is not None and any(ch.isdigit() for cell in cells for ch in cell):
            consecutive_rows += 1
            if consecutive_rows >= 2:
                return True
        else:
            consecutive_rows = 0
    return False


def is_relevant_page(page_text: str, page_number: int) -> bool:
    """Return True when a 1-based page should be kept by the credit-relevance filter."""
    if page_number < 1:
        raise ValueError("page_number must be at least 1")
    if page_number <= 3:
        return True
    if len(page_text.strip()) < BLANK_PAGE_CHAR_THRESHOLD or _SIGNATURE_RE.search(page_text):
        return False
    has_fin_or_debt = bool(_FINANCIAL_OR_DEBT_RE.search(page_text))
    if not has_fin_or_debt and (
        _EXHIBIT_INDEX_RE.search(page_text) or _COMPENSATION_ONLY_RE.search(page_text)
    ):
        return False
    return bool(_RELEVANT_PAGE_RE.search(page_text)) or _has_dense_numeric_table(page_text)


def filter_relevant_pages(
    pages: Sequence[str], *, preserve_page_numbers: bool = True
) -> RelevantPages:
    """Filter extracted PDF pages to cover + financial/debt/numeric pages."""
    total = len(pages)
    if total == 0:
        return RelevantPages(
            pages=(), kept_page_numbers=(), source_page_count=0, char_reduction_pct=0.0
        )
    if not any(page.strip() for page in pages):
        return RelevantPages(
            pages=tuple(pages),
            kept_page_numbers=tuple(range(1, total + 1)),
            source_page_count=total,
            char_reduction_pct=0.0,
        )
    kept_indices = [idx for idx, text in enumerate(pages, 1) if is_relevant_page(text, idx)]
    if not any(pages[idx - 1].strip() for idx in kept_indices):
        kept_indices = list(range(1, total + 1))

    kept_set = set(kept_indices)
    if preserve_page_numbers:
        out_pages = tuple(
            pages[idx - 1] if idx in kept_set else OMITTED_PAGE_TEMPLATE.format(page=idx)
            for idx in range(1, total + 1)
        )
    else:
        out_pages = tuple(pages[idx - 1] for idx in kept_indices)

    raw_chars = sum(len(page) for page in pages)
    out_chars = sum(len(page) for page in out_pages)
    reduction_pct = max(0.0, (raw_chars - out_chars) / raw_chars * 100.0) if raw_chars > 0 else 0.0
    return RelevantPages(
        pages=out_pages,
        kept_page_numbers=tuple(kept_indices),
        source_page_count=total,
        char_reduction_pct=reduction_pct,
    )


def ocr_numeric_warnings(text: str) -> tuple[str, ...]:
    """Return deduplicated OCR numeric-corruption tags without modifying raw text."""
    return tuple(tag for tag, pattern in _OCR_SIGNATURES if pattern.search(text))


def _load_pypdfium2() -> tuple[_PdfiumModule, _PdfiumRawModule] | None:
    try:
        pdfium_mod = importlib.import_module("pypdfium2")
        pdfium_raw = importlib.import_module("pypdfium2.raw")
    except (ImportError, OSError):
        return None
    return cast(_PdfiumModule, pdfium_mod), cast(_PdfiumRawModule, pdfium_raw)


def _is_pdfium_encrypted_error(exc: Exception) -> bool:
    err_code = getattr(exc, "err_code", None)
    msg = str(exc).lower()
    return err_code in (4, 5) or "password" in msg or "security" in msg


_ENCRYPTION_ERROR_TOKENS = (
    "aes",
    "encrypt",
    "cryptography",
    "security",
    "subfilter",
    "stmf",
    "strf",
    "eff method",
    "/crypt",
)


def is_pypdf_encryption_error(exc: Exception) -> bool:
    """Return True when a pypdf DependencyError/NotImplementedError stems from encryption."""
    msg = str(exc).lower()
    return any(token in msg for token in _ENCRYPTION_ERROR_TOKENS)


def raise_pypdf_error(exc: Exception) -> NoReturn:
    """Translate pypdf structural, missing-dependency, and unsupported-feature errors."""
    from pypdf.errors import PyPdfError

    if isinstance(exc, AttributeError):
        raise PyPdfError(f"Damaged PDF structure: {exc}") from exc
    if is_pypdf_encryption_error(exc):
        raise ValueError(ENCRYPTED_PDF_ERROR) from exc
    raise PyPdfError(f"Unsupported PDF feature: {exc}") from exc


def _strict_int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _check_pdfium_encryption(doc: _PdfDocument, pdfium_raw: _PdfiumRawModule) -> None:
    """Allow unencrypted or empty-user-password copy-permitted PDFs; fail closed otherwise."""
    rev_fn = getattr(pdfium_raw, "FPDF_GetSecurityHandlerRevision", None)
    rev = _strict_int(rev_fn(doc.raw) if callable(rev_fn) else None)
    if rev == -1:
        return
    if rev is None or rev <= 0:
        raise ValueError(ENCRYPTED_PDF_ERROR)
    perms_fn = getattr(pdfium_raw, "FPDF_GetDocPermissions", None)
    perms = _strict_int(perms_fn(doc.raw) if callable(perms_fn) else None)
    if perms is None or perms <= 0 or (perms & PDF_COPY_PERMISSION_BIT) == 0:
        raise ValueError(ENCRYPTED_PDF_ERROR)


def check_pypdf_encryption(reader: object) -> None:
    """Allow owner-encrypted PDFs with empty user password and copy permission; refuse others."""
    if not getattr(reader, "is_encrypted", False):
        return
    from pypdf import PasswordType
    from pypdf.constants import UserAccessPermissions

    decrypt = getattr(reader, "decrypt", None)
    if not callable(decrypt):
        raise ValueError(ENCRYPTED_PDF_ERROR)
    res = decrypt("")
    if isinstance(res, bool) or res != PasswordType.USER_PASSWORD:
        raise ValueError(ENCRYPTED_PDF_ERROR)
    if getattr(reader, "are_permissions_valid", None) is not True:
        raise ValueError(ENCRYPTED_PDF_ERROR)
    perms = _strict_int(getattr(reader, "user_access_permissions", None))
    if perms is None or perms <= 0 or not (perms & UserAccessPermissions.EXTRACT):
        raise ValueError(ENCRYPTED_PDF_ERROR)


def _read_textpage(textpage: _PdfTextPage, total_chars: int) -> str:
    count_fn = getattr(textpage, "count_chars", None)
    if callable(count_fn):
        n_chars = count_fn()
        if (
            isinstance(n_chars, int)
            and not isinstance(n_chars, bool)
            and total_chars + n_chars > MAX_PDF_TEXT_CHARS
        ):
            raise ValueError("extracted PDF text exceeds limit")
    raw_text = textpage.get_text_bounded() or ""
    return raw_text.replace("\r\n", "\n").replace("\r", "\n")


def _read_pdfium_page(doc: _PdfDocument, idx: int, total_chars: int) -> str:
    page = doc[idx]
    try:
        textpage = page.get_textpage()
        try:
            return _read_textpage(textpage, total_chars)
        finally:
            textpage.close()
    finally:
        page.close()


def _read_pdfium_page_size(doc: _PdfDocument, idx: int) -> tuple[float, float]:
    page = doc[idx]
    try:
        width, height = page.get_size()
        return float(width), float(height)
    finally:
        page.close()


def _read_pdfium_page_and_size(
    doc: _PdfDocument, idx: int, total_chars: int
) -> tuple[str, tuple[float, float]]:
    page = doc[idx]
    try:
        width, height = page.get_size()
        textpage = page.get_textpage()
        try:
            raw_text = _read_textpage(textpage, total_chars)
        finally:
            textpage.close()
    finally:
        page.close()
    return raw_text, (float(width), float(height))


def _extract_pdfium_doc_pages(doc: _PdfDocument) -> list[str]:
    pages: list[str] = []
    total_chars = 0
    for idx in range(len(doc)):
        raw_text = _read_pdfium_page(doc, idx, total_chars)
        total_chars += len(raw_text)
        if total_chars > MAX_PDF_TEXT_CHARS:
            raise ValueError("extracted PDF text exceeds limit")
        pages.append(raw_text if has_usable_page_text(raw_text) else "")
    return pages


def _extract_pdfium_cover_pages(doc: _PdfDocument, limit: int) -> list[str]:
    pages: list[str] = []
    has_text = False
    total_chars = 0
    for idx in range(len(doc)):
        raw_text = _read_pdfium_page(doc, idx, total_chars)
        total_chars += len(raw_text)
        if total_chars > MAX_PDF_TEXT_CHARS:
            raise ValueError("extracted PDF text exceeds limit")
        text = raw_text if has_usable_page_text(raw_text) else ""
        pages.append(text)
        has_text = has_text or bool(text.strip())
        if len(pages) >= limit and has_text:
            break
    return pages


def _extract_pdfium_pages_and_sizes(
    doc: _PdfDocument,
) -> tuple[list[str], list[tuple[float, float]]]:
    pages: list[str] = []
    sizes: list[tuple[float, float]] = []
    total_chars = 0
    for idx in range(len(doc)):
        raw_text, size = _read_pdfium_page_and_size(doc, idx, total_chars)
        total_chars += len(raw_text)
        if total_chars > MAX_PDF_TEXT_CHARS:
            raise ValueError("extracted PDF text exceeds limit")
        pages.append(raw_text if has_usable_page_text(raw_text) else "")
        sizes.append(size)
    return pages, sizes


def _run_pdfium[T](raw: bytes, handler: Callable[[_PdfDocument], T]) -> T | None:
    if len(raw) > MAX_PDF_BYTES:
        raise ValueError("PDF exceeds size limit")
    loaded = _load_pypdfium2()
    if loaded is None:
        return None
    pdfium_mod, pdfium_raw = loaded
    pdfium_error_cls: type[Exception] = getattr(pdfium_mod, "PdfiumError", RuntimeError)
    with _PDFIUM_LOCK:
        try:
            doc = pdfium_mod.PdfDocument(raw)
            try:
                _check_pdfium_encryption(doc, pdfium_raw)
                if len(doc) > MAX_PDF_PAGES:
                    raise ValueError(f"PDF exceeds page limit ({MAX_PDF_PAGES})")
                return handler(doc)
            finally:
                doc.close()
        except pdfium_error_cls as exc:
            if _is_pdfium_encrypted_error(exc):
                raise ValueError(ENCRYPTED_PDF_ERROR) from exc
            LOGGER.debug("pypdfium2 extraction failed; falling back to pypdf: %s", exc)
            return None


def _extract_with_pypdfium2(raw: bytes) -> list[str] | None:
    return _run_pdfium(raw, _extract_pdfium_doc_pages)


def extract_pdf_cover_pages(raw: bytes, limit: int = 3) -> list[str] | None:
    """Extract leading cover pages up to `limit` (until non-blank text) via pypdfium2."""
    if limit < 1:
        raise ValueError("limit must be at least 1")
    return _run_pdfium(raw, lambda doc: _extract_pdfium_cover_pages(doc, limit))


def extract_pdf_page_sizes(raw: bytes) -> list[tuple[float, float]] | None:
    """Extract per-page `(width_pt, height_pt)` dimensions via pypdfium2."""
    return _run_pdfium(
        raw,
        lambda doc: [_read_pdfium_page_size(doc, idx) for idx in range(len(doc))],
    )


def extract_pdf_pages_and_sizes(
    raw: bytes,
) -> tuple[list[str], list[tuple[float, float]]] | None:
    """Extract normalized page texts and `(width_pt, height_pt)` sizes via pypdfium2."""
    return _run_pdfium(raw, _extract_pdfium_pages_and_sizes)


@contextlib.contextmanager
def pypdf_reader_context() -> Iterator[None]:
    """Skip pypdf 7.x legacy global checks so a PATH change cannot poison PdfReader."""
    from pypdf import apply_configuration

    with apply_configuration(disable_legacy_handling=True):
        yield


def _extract_with_pypdf(raw: bytes) -> list[str]:
    from pypdf import PdfReader
    from pypdf.errors import DependencyError

    from deploy_vii.preparation import pdf_page_text

    try:
        with pypdf_reader_context():
            reader = PdfReader(io.BytesIO(raw))
        check_pypdf_encryption(reader)
        if len(reader.pages) > MAX_PDF_PAGES:
            raise ValueError(f"PDF exceeds page limit ({MAX_PDF_PAGES})")
        pages: list[str] = []
        total_chars = 0
        for page in reader.pages:
            content = page.get_contents()
            if content is not None and len(content.get_data()) > MAX_PDF_BYTES:
                raise ValueError("PDF page content stream exceeds size limit")
            raw_text = pdf_page_text(page)[0].replace("\r\n", "\n").replace("\r", "\n")
            total_chars += len(raw_text)
            if total_chars > MAX_PDF_TEXT_CHARS:
                raise ValueError("extracted PDF text exceeds limit")
            pages.append(raw_text if has_usable_page_text(raw_text) else "")
        return pages
    except (AttributeError, DependencyError, NotImplementedError) as exc:
        raise_pypdf_error(exc)


def extract_pdf_pages(raw: bytes, *, markdown: bool = True) -> list[str]:
    """Extract normalized per-page PDF text via pypdfium2 with pypdf fallback."""
    if len(raw) > MAX_PDF_BYTES:
        raise ValueError("PDF exceeds size limit")
    pages = _extract_with_pypdfium2(raw)
    if pages is None:
        pages = _extract_with_pypdf(raw)
    if not markdown:
        return pages
    formatted: list[str] = []
    formatted_chars = 0
    for page in pages:
        remaining = MAX_PDF_TEXT_CHARS - formatted_chars
        md_page = lines_to_markdown(page, max_chars=remaining)
        formatted_chars += len(md_page)
        if formatted_chars > MAX_PDF_TEXT_CHARS:
            raise ValueError("extracted PDF text exceeds limit")
        formatted.append(md_page)
    return formatted
