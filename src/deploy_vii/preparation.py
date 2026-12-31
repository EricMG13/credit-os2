"""Freeze explicitly selected sources; extraction never asserts analytical sufficiency."""

import codecs
import hashlib
import io
import json
import logging
import lzma
import math
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import zlib
from bisect import bisect_right
from collections.abc import Mapping
from contextlib import closing
from enum import StrEnum
from importlib.metadata import version
from pathlib import Path
from typing import Any, Literal, Self
from urllib.parse import quote
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

from pydantic import model_validator
from pypdf import PageObject, PdfReader
from pypdf.errors import DependencyError, PyPdfError

from deploy_vii import pdf_text
from deploy_vii.contracts import Contract, Coverage, Identifier, Run, Source, Span, Text
from deploy_vii.ocr_runtime import OcrSettings
from deploy_vii.ocr_selection import OCR_UNAVAILABLE_MARK, check_ocr, limitation
from deploy_vii.pdf_text import (
    ENCRYPTED_PDF_ERROR,
    check_pypdf_encryption,
    extract_pdf_page_sizes,
    extract_pdf_pages_and_sizes,
    has_usable_page_text,
    is_pypdf_encryption_error,
    lines_to_markdown,
    ocr_numeric_warnings,
    pypdf_reader_context,
    raise_pypdf_error,
)

MAX_BYTES = 50 * 1024 * 1024
MAX_EXPANDED_BYTES = 200 * 1024 * 1024
# Worksheet limits for `xlsx_content`. Cells: the largest workbook the repo parses holds 63,000
# (tests/test_rv_book.py); the 150,000 cap is about 2.4 times that and holds well inside the
# memory budget.
MAX_CELLS = 150_000
MAX_CELL_CHARS = 32_767  # Excel's own limit on one cell's text
MAX_TEXT_CHARS = 50_000_000  # all cells' text together: a shared string reused by many cells
# Start tags (`<`) over every part, counted on the bytes before a part is parsed. A stored cell has
# 4 to 8, so this holds the cap's worth of cells with room for rows, strings and styles. A coarse
# format count: memory is bounded by MAX_WORK_BYTES, not by this.
MAX_ELEMENTS = 8 * MAX_CELLS
# `=` characters over every part, counted the same way: one per attribute or namespace
# declaration (a cell has up to 6: r s t cm vm ph). A coarse format count like MAX_ELEMENTS.
MAX_ATTRIBUTES = 6 * MAX_CELLS
# A ZIP member name is quoted into every comment locator (up to 12x as long when every character
# quotes); each locator is charged to the budget, so this only keeps names plausible.
MAX_MEMBER_NAME = 255
MAX_SHEET_NAME = 31  # Excel's own limit; the name is copied into every cell's locator
MAX_LABEL_CHARS = 255  # a number format code or a comment author, copied into every use
MAX_COLUMNS = 16_384  # Excel's column count: `<col>` elements per sheet
# One budget per upload, in bytes (`WorkbookBudget`). Measured on CPython 3.13, pydantic 2.14,
# expat 2.8: 768 MiB plus one 16 KB chunk's elements and one span is about 0.86 GB per call.
MAX_WORK_BYTES = 768 * 1024 * 1024
MAX_MEMBERS = 10_000  # ZIP members; ZipFile holds about 580 bytes for each
MAX_NAMESPACE = 255  # bytes of one namespace URI; each distinct name keeps 2 copies of it
MAX_TAG_ATTRIBUTES = 256  # attributes on one tag; each costs a dict slot and a name
_CHUNK = 16_384  # bytes fed to the parser at a time, so a charge lands before much is built
_ELEMENT_BYTES = 384  # an element is 80-86 bytes flat, 289-332 unclosed and nested with text
_ATTRIBUTES_BYTES = 256  # the attribute dict of an element that has any (184 bytes)
_ATTRIBUTE_BYTES = 64  # one attribute beyond the dict (about 150 bytes each at 4 per element)
_NAME_BYTES = 256  # a tag or attribute name new to a part: interned name plus its namespace copies
_PIECE_BYTES = 48  # a text piece kept by the parser (newline-split shapes measured to 0.89 of this)
_ASCII_PART = 10  # bytes held per part byte when decoded: 19x worst case, 10x ASCII without `&#`
_WIDE_PART = 14  # the same with a wide character or a character reference
_NAMESPACE_BYTES = 128  # one `xmlns` declaration: a namespace table entry per element in scope
_CONTRACT_BYTES = 1_280  # a Span or Coverage is 1,072 bytes plus strings plus about 80 bytes
_MEMBER_BYTES = 640  # a ZipInfo is about 580 bytes plus its name
_CELL_TAG = re.compile(rb"<c[\s>/]")
_DECLARATION = re.compile(rb"\A(?:\xef\xbb\xbf)?<\?xml[^>]*?\sencoding\s*=\s*[\"']([^\"']*)")
_DECLARATIONS = re.compile(rb"<!(?:DOCTYPE|ENTITY)", re.IGNORECASE)
_LONG_NAMESPACE = re.compile(
    rb"\sxmlns(?::[^\s=<>]*)?\s*=\s*(?:\"[^\"<]{%d}|'[^'<]{%d})"
    % (MAX_NAMESPACE + 1, MAX_NAMESPACE + 1)
)
_CROWDED_TAG = re.compile(
    rb"<[^\s<>/!?]+(?:\s+[^\s=<>]+\s*=\s*(?:\"[^\"<]*\"|'[^'<]*')){%d}" % (MAX_TAG_ATTRIBUTES + 1)
)
_CELL_REF = re.compile(r"[A-Za-z]{1,3}[0-9]{1,7}")
_ROW_REF = re.compile(r"[0-9]{1,7}")
NS = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
LOGGER = logging.getLogger(__name__)
_LAST_OCR_FAILURE = threading.local()


def reset_last_ocr_failure() -> None:
    """Clear the per-thread transient OCR failure marker before reading a PDF."""
    _LAST_OCR_FAILURE.value = False


def last_ocr_had_failure() -> bool:
    """True when the most recent `ocr_pdf_pages` call on this thread hit a transient OCR error."""
    return bool(getattr(_LAST_OCR_FAILURE, "value", False))


OCR_PAGE_CAP = 20  # pages OCR'd per document; one subprocess pair each
# ponytail: ceiling: a very large page renders at a low dpi and OCRs poorly, so its arithmetic
# checks fail closed; upgrade: tile the page if real documents need it.
OCR_MAX_PIXELS = 3300  # longest rendered side: 11 in at 300 dpi
OCR_MARK = "OCR text: the page has no text layer"
# A page that is mostly an image (a group structure chart, a scanned table) may still hold a
# little real text, such as a footer. It is OCR'd when both limits hold:
# - fewer than OCR_TEXT_LIMIT visible characters of its own text: a footer, header or page number
#   holds well under 100 (a chart page's footer measured 35), a page of running text thousands;
# - an image of at least OCR_IMAGE_PIXELS pixels (500 x 500): logos, icons and signatures are
#   smaller; a chart or scan drawn as one image across most of a page is larger.
OCR_TEXT_LIMIT = 200
OCR_IMAGE_PIXELS = 250_000
OCR_ADDED_MARK = "OCR text added after the page's own text"
OCR_ADDED = (
    f"{OCR_ADDED_MARK}: the page is mostly an image with little text, and a chart or diagram "
    "there may be read incompletely"
)
OCR_ADDED_HEADER = "[OCR text: read from the image on this page; verify against the original]"
IMAGE_PAGE = (
    "The page is mostly an image with little text: a chart or diagram there may be missing "
    "from the text; check the original"
)
OCR_FOUND_NOTHING = "OCR found no text"
EMPTY_PAGE = "No extractable text; inspect original, OCR may be required"
PLAIN_ONLY = "Text read in reading order; layout extraction returned none"
APPENDED = "Layout extraction omitted text; reading-order text appended"
PLAIN_HEADER = "[Reading-order text: layout extraction omitted text on this page]"
NO_TEXT = "No extractable text"
OCR_MISSING = f"{OCR_UNAVAILABLE_MARK} pdftoppm or tesseract not found"
OCR_CAPPED = "OCR page cap reached"
OCR_UNAVAILABLE = f"{NO_TEXT}; {OCR_MISSING}"
OCR_CAP_REACHED = f"{NO_TEXT}; {OCR_CAPPED}"


def has_ocr_unavailable_note(page: str) -> bool:
    """Recognize emitted unavailable notes while preserving the legacy message check."""
    text, separator, image_note = page.rpartition("\n\n")
    candidates = [(page, "["), (page, f"[{NO_TEXT}; ")]
    if separator and text:
        candidates.append((image_note, f"[{IMAGE_PAGE}; "))
    for note, prefix in candidates:
        if note.startswith(prefix) and note.endswith("]"):
            reason = note[len(prefix) : -1]
            if reason == OCR_MISSING or re.fullmatch(
                r"OCR unavailable: (?:pdftoppm|tesseract|language_data|settings) "
                r"(?:unconfigured|missing|denied|timed out|probe failed)",
                reason,
            ):
                return True
    return False


class SourceRequest(Contract):
    source_id: Identifier
    path: Text
    media_type: Literal[
        "text/plain",
        "application/pdf",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ]


class PreparationRequest(Contract):
    schema_version: Literal["preparation-request/1"] = "preparation-request/1"
    run: Run
    sources: tuple[SourceRequest, ...]

    @model_validator(mode="after")
    def identities(self) -> Self:
        if len({item.source_id for item in self.sources}) != len(self.sources):
            raise ValueError("duplicate source identity")
        return self


class PreparedPack(Contract):
    schema_version: Literal["prepared-pack/1"] = "prepared-pack/1"
    run: Run
    sources: tuple[Source, ...]

    @model_validator(mode="after")
    def identities(self) -> Self:
        if len({source.source_id for source in self.sources}) != len(self.sources):
            raise ValueError("duplicate prepared source identity")
        return self


class Extraction(Contract):
    spans: tuple[Span, ...]
    coverage: tuple[Coverage, ...]
    limitations: tuple[str, ...] = ()
    ocr_version: str | None = None

    @model_validator(mode="after")
    def distinct_locators(self) -> Self:
        if len({span.locator for span in self.spans}) != len(self.spans):
            raise ValueError("Duplicate extracted locators")
        if len({item.locator for item in self.coverage}) != len(self.coverage):
            raise ValueError("Duplicate extraction coverage")
        return self


def text_content(raw: bytes) -> Extraction:
    text = raw.decode("utf-8-sig", errors="strict")
    if "\x00" in text:
        raise ValueError("NUL bytes: not supported UTF-8 text")
    # `line:N` follows str.splitlines(): besides \n, \r\n and \r it breaks on \v, \f, \x1c-\x1e,
    # \x85, U+2028 and U+2029. This is the canonical source-span numbering (user ruling on
    # S15-C05, 2026-11-07): retained citations depend on it. Handoff delivery numbers its own
    # lines on \n only (handoff_delivery.physical_lines); the two are separate citation spaces.
    spans = tuple(
        Span(locator=f"line:{i}", text=line) for i, line in enumerate(text.splitlines(), 1)
    )
    return Extraction(
        spans=spans,
        coverage=(Coverage(locator="document", status="retained" if text.strip() else "empty"),),
    )


def _tesseract_version() -> str:
    """The version `tesseract --version` prints on its first line (`tesseract X.Y.Z`)."""
    done = subprocess.run(["tesseract", "--version"], check=True, capture_output=True, timeout=30)
    lines = (done.stdout or done.stderr).decode("utf-8").splitlines()
    found = lines[0].removeprefix("tesseract").strip() if lines else ""
    if not found:
        raise OSError("tesseract --version printed no version")
    return found


def _run_pdftoppm(args: list[str], *, timeout: int = 60) -> subprocess.CompletedProcess[bytes]:
    try:
        return subprocess.run(args, check=True, capture_output=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as error:
        error.add_note("pdftoppm")
        raise


def _run_tesseract(args: list[str], *, timeout: int = 120) -> subprocess.CompletedProcess[bytes]:
    try:
        return subprocess.run(args, check=True, capture_output=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as error:
        error.add_note("tesseract")
        raise


def _ocr_page(source: Path, number: int, dpi: int, settings: OcrSettings | None = None) -> str:
    """OCR one page of a PDF file through the installed pdftoppm and tesseract binaries."""
    image = source.parent / f"page-{number}"
    _run_pdftoppm(
        [str(settings.pdftoppm) if settings else "pdftoppm", "-r", str(dpi), "-gray"]
        + ["-f", str(number), "-l", str(number)]
        + ["-png", "-singlefile", str(source), str(image)]
    )
    done = _run_tesseract(
        [str(settings.tesseract) if settings else "tesseract", f"{image}.png", "stdout"]
        + ["--psm", "4"]
        + (
            ["--tessdata-dir", str(settings.tessdata_dir), "-l", settings.language]
            if settings
            else []
        )
        + ["-c", "preserve_interword_spaces=1"]
    )
    return done.stdout.decode("utf-8")


# What one page's OCR can raise: a failed or timed-out pdftoppm or tesseract, a missing file, the
# strict UTF-8 decode (UnicodeDecodeError) and a malformed mediabox (ValueError).
OCR_ERRORS = (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError, ValueError)
SubprocessError = subprocess.SubprocessError
TimeoutExpired = subprocess.TimeoutExpired


def _ocr_failure(error: Exception, settings: OcrSettings | None) -> str:
    reason = f"OCR failed: {type(error).__name__}"
    if settings is not None and (notes := getattr(error, "__notes__", ())):
        return f"{reason} in {notes[0]}"
    return reason


def _dpi_from_size(width_pt: float, height_pt: float) -> int:
    """300, or lower so that the longest rendered side is at most `OCR_MAX_PIXELS`."""
    try:
        width = abs(float(width_pt))
        height = abs(float(height_pt))
    except (TypeError, ValueError, OverflowError):
        return 300
    if not (math.isfinite(width) and math.isfinite(height)):
        return 300
    longest = max(width, height)
    return max(1, int(min(300, OCR_MAX_PIXELS * 72 / longest))) if longest > 0 else 300


def _dpi(page: PageObject) -> int:
    """300, or lower so that the longest rendered side is at most `OCR_MAX_PIXELS`."""
    return _dpi_from_size(page.mediabox.width, page.mediabox.height)


_PERCENT = re.compile(r"(?<![\d.,])(\d+(?:\.\d+)?) ?%")


def _substantive(text: str) -> bool:
    """At least one line holds both an ASCII letter and a digit (a blank page does not)."""
    return any(
        re.search("[A-Za-z]", line) and re.search("[0-9]", line) for line in text.splitlines()
    )


class _Ocr:
    """The OCR backup for one PDF (CP1H-R23.23). A page that cannot be read keeps what it had,
    with the reason as its limitation; each failure is logged. `read_pages` holds the locators of
    pages with no text layer whose OCR text was kept, `added_pages` those of pages that are mostly
    an image whose OCR text was added after their own."""

    def __init__(self, raw: bytes, settings: OcrSettings | None = None) -> None:
        self.raw = raw
        self.settings = settings
        self._unavailable_reason = OCR_MISSING
        self.version: str | None = None
        self.read_pages: list[str] = []
        self.added_pages: list[str] = []
        self.had_failure = False
        self._attempts = 0
        self._available: bool | None = None
        self._directory: tempfile.TemporaryDirectory[str] | None = None

    def close(self) -> None:
        if self._directory is not None:
            self._directory.cleanup()

    def _file(self) -> Path:
        if self._directory is None:
            self._directory = tempfile.TemporaryDirectory()
            (Path(self._directory.name) / "in.pdf").write_bytes(self.raw)
        return Path(self._directory.name) / "in.pdf"

    def page(
        self, locator: str, number: int, page: PageObject | tuple[float, float]
    ) -> tuple[str | None, str]:
        """A page with no text: the OCR text to keep (None when none) and its limitation."""
        text, detail = self._read(locator, number, page)
        if text is None:
            return None, EMPTY_PAGE if detail == OCR_FOUND_NOTHING else f"{NO_TEXT}; {detail}"
        self.read_pages.append(locator)
        return text, f"{OCR_MARK} {detail}"

    def image_page(self, locator: str, number: int, page: PageObject) -> tuple[str | None, str]:
        """A page that is mostly an image: the OCR text to add (None when none) and the page's
        limitation, which it carries either way."""
        text, detail = self._read(locator, number, page, image=True)
        if text is None:
            return None, f"{IMAGE_PAGE}; {detail}"
        self.added_pages.append(locator)
        return text, f"{OCR_ADDED} {detail}"

    def _check_availability(self) -> None:
        if self.settings is None:
            self._available = bool(shutil.which("pdftoppm") and shutil.which("tesseract"))
        else:
            readiness = check_ocr(self.settings)
            self._available = readiness.ready
            if readiness.ready and readiness.tesseract_version:
                self.version = readiness.tesseract_version
            self._unavailable_reason = limitation(readiness)
        if not self._available:
            if self.settings is None:
                LOGGER.warning("OCR unavailable: pdftoppm or tesseract not found on PATH")
            else:
                self.had_failure = True
                LOGGER.warning("%s", self._unavailable_reason)

    def _page_dpi(self, page: PageObject | tuple[float, float]) -> int:
        if isinstance(page, tuple):
            return _dpi_from_size(page[0], page[1])
        return _dpi(page)

    def _run_page(self, number: int, page: PageObject | tuple[float, float]) -> str:
        dpi = self._page_dpi(page)
        if self.settings is not None:
            return _ocr_page(self._file(), number, dpi, self.settings)
        return _ocr_page(self._file(), number, dpi)

    def _read(
        self,
        locator: str,
        number: int,
        page: PageObject | tuple[float, float],
        *,
        image: bool = False,
    ) -> tuple[str | None, str]:
        """The OCR text and `(tesseract X); verify ...`, or None and why no text was kept. On an
        image page a percentage above 100 is also flagged: a chart's 100% has been read as 400%.
        """
        if self._available is None:
            self._check_availability()
        if not self._available:
            return None, self._unavailable_reason
        if self._attempts >= OCR_PAGE_CAP:
            return None, OCR_CAPPED
        self._attempts += 1
        try:
            if self.settings is None and self.version is None:
                self.version = _tesseract_version()
            text = self._run_page(number, page)
        except OCR_ERRORS as error:
            self.had_failure = True
            reason = _ocr_failure(error, self.settings)
            if self.settings is not None:
                LOGGER.warning(
                    "OCR failed for %s: %s", locator, reason.removeprefix("OCR failed: ")
                )
            else:
                LOGGER.warning("OCR failed for %s: %s: %s", locator, type(error).__name__, error)
            return None, reason
        if not _substantive(text):
            return None, OCR_FOUND_NOTHING
        note = f"(tesseract {self.version}); verify against the original"
        warnings = ocr_numeric_warnings(text)
        if image and any(float(found) > 100 for found in _PERCENT.findall(text)):
            warnings = (*warnings, "percent-over-100")
        if warnings:
            LOGGER.warning(
                "OCR numeric verification warning for %s: %s", locator, ", ".join(warnings)
            )
            note = f"{note}; numeric OCR warning ({', '.join(warnings)})"
        return text, note


def _alnum(text: str) -> int:
    return sum(char.isalnum() for char in text)


def _deref(obj: Any) -> Any:
    return obj.get_object() if hasattr(obj, "get_object") else obj


def _has_form_xobject(page: PageObject) -> bool:
    """True when page resources declare a /Form XObject (or inspection fails safe)."""
    try:
        get_inherited = getattr(page, "get_inherited", None)
        resources = _deref(
            get_inherited("/Resources") if callable(get_inherited) else page.get("/Resources")
        )
        if resources is None:
            return False
        if not isinstance(resources, Mapping):
            return True
        xobjects = _deref(resources.get("/XObject"))
        if xobjects is None:
            return False
        if not isinstance(xobjects, Mapping):
            return True
        return any(
            not isinstance(entry, Mapping) or _deref(entry.get("/Subtype")) == "/Form"
            for entry in (_deref(value) for value in xobjects.values())
        )
    except (
        AttributeError,
        KeyError,
        TypeError,
        ValueError,
        RecursionError,
        PyPdfError,
    ) as error:
        LOGGER.debug("Form XObject inspection failed; assuming present: %s", error)
        return True


_DRAWN = re.compile(rb"/([^\s/\[\]()<>{}%]+)\s*Do\b")


def _pixels(image: Mapping[str, Any]) -> int:
    """/Width x /Height of an image XObject; 0 when either is not a number."""
    width, height = _deref(image.get("/Width")), _deref(image.get("/Height"))
    if isinstance(width, (int, float)) and isinstance(height, (int, float)):
        return int(width) * int(height)
    return 0


def _largest_image(resources: Any, content: bytes, seen: set[int]) -> int:
    """Pixels of the largest image XObject that `content` draws (`/Name Do`), looking into the
    Form XObjects it draws; each form is searched once (`seen`). Read from the image
    dictionaries: no image is decoded."""
    xobjects = _deref(resources.get("/XObject")) if isinstance(resources, Mapping) else None
    if not isinstance(xobjects, Mapping):
        return 0
    largest = 0
    for name in {match.decode("latin-1") for match in _DRAWN.findall(content)}:
        entry = _deref(xobjects.get(f"/{name}"))
        if not isinstance(entry, Mapping) or id(entry) in seen:
            continue
        seen.add(id(entry))
        subtype = _deref(entry.get("/Subtype"))
        if subtype == "/Image":
            largest = max(largest, _pixels(entry))
        elif subtype == "/Form" and hasattr(entry, "get_data"):
            # A form without its own resources uses those of the content that draws it.
            inner = _deref(entry.get("/Resources")) or resources
            largest = max(largest, _largest_image(inner, entry.get_data(), seen))
    return largest


_TABLE_RULE = re.compile(r"\|(?:\s*---\s*\|)+")


def _visible(text: str) -> int:
    """Visible characters of a page's own text, leaving out the pipes and separator rows that
    `pdf_text.lines_to_markdown` adds to a table."""
    return sum(
        not char.isspace() and char != "|"
        for line in text.splitlines()
        if not _TABLE_RULE.fullmatch(line.strip())
        for char in line
    )


_OCR_PDF_READER_ERRORS = (
    PyPdfError,
    DependencyError,
    NotImplementedError,
    zlib.error,
    EOFError,
    IndexError,
    RecursionError,
    ValueError,
    TypeError,
    AttributeError,
    KeyError,
)


def _mostly_image(text: str, page: PageObject) -> bool:
    """True when the page has fewer than `OCR_TEXT_LIMIT` visible characters of text and draws
    an image of at least `OCR_IMAGE_PIXELS` pixels. A page whose images cannot be inspected is
    not one: it keeps its text as before, and the failure is logged."""
    if _visible(text) >= OCR_TEXT_LIMIT:
        return False
    try:
        content = page.get_contents()
        if content is None:
            return False
        get_inherited = getattr(page, "get_inherited", None)
        resources = _deref(
            get_inherited("/Resources") if callable(get_inherited) else page.get("/Resources")
        )
        return _largest_image(resources, content.get_data(), set()) >= OCR_IMAGE_PIXELS
    except _OCR_PDF_READER_ERRORS as error:
        name = type(error).__name__
        LOGGER.warning("Image inspection failed; page not OCR'd: %s: %s", name, error)
        return False


def pdf_page_text(page: PageObject) -> tuple[str, str | None]:
    """Layout text, plus reading-order text where layout mode dropped text (Form XObjects)."""
    layout = page.extract_text(extraction_mode="layout", layout_mode_strip_rotated=False)
    if layout.strip() and not _has_form_xobject(page):
        return layout, None
    plain = page.extract_text()
    if not layout.strip():
        # Alphabetic text or structured numeric tables are usable;
        # a numeric page marker still allows OCR.
        return (plain, PLAIN_ONLY) if has_usable_page_text(plain) else (layout, None)
    # Plain mode may split a number layout reads whole, so compare the amount of text, not tokens.
    if _alnum(plain) <= _alnum(layout):
        return layout, None
    return f"{layout}\n\n{PLAIN_HEADER}\n{plain}", APPENDED


_ENCRYPTION_FALLBACK_LIMITATION = (
    "Extracted via pypdfium2 encryption fallback; per-page raw content-stream size "
    "and image-heavy page OCR checks were unavailable."
)


def _pdf_content_from_pypdfium2(raw: bytes, settings: OcrSettings | None) -> Extraction | None:
    fallback = extract_pdf_pages_and_sizes(raw)
    if fallback is None:
        return None
    ocr = _Ocr(raw, settings) if settings is not None else _Ocr(raw)
    with closing(ocr):
        return _pdf_pages_from_fallback(fallback[0], fallback[1], ocr)


def pdf_content(raw: bytes, settings: OcrSettings | None = None) -> Extraction:
    reader_encrypted: bool | None = None
    try:
        with pypdf_reader_context():
            reader = PdfReader(io.BytesIO(raw), strict=True)
            reader_encrypted = bool(reader.is_encrypted)
        check_pypdf_encryption(reader)
        if len(reader.pages) > pdf_text.MAX_PDF_PAGES:
            raise ValueError(f"PDF exceeds page limit ({pdf_text.MAX_PDF_PAGES})")
        pages = list(reader.pages)
    # pypdf meets a damaged trailer or page tree (a number where a dictionary belongs, an object
    # that is a reference to itself) with AttributeError; the document has no readable structure.
    except (AttributeError, DependencyError, NotImplementedError) as error:
        if (
            reader_encrypted is not False
            and isinstance(error, (DependencyError, NotImplementedError))
            and is_pypdf_encryption_error(error)
        ):
            extracted = _pdf_content_from_pypdfium2(raw, settings)
            if extracted is not None:
                return extracted
        raise_pypdf_error(error)
    ocr = _Ocr(raw, settings) if settings is not None else _Ocr(raw)
    try:
        with closing(ocr):
            return _pdf_pages(pages, ocr)
    except ValueError as error:
        cause = error.__cause__
        if (
            reader_encrypted
            and isinstance(cause, (DependencyError, NotImplementedError))
            and is_pypdf_encryption_error(cause)
        ):
            extracted = _pdf_content_from_pypdfium2(raw, settings)
            if extracted is not None:
                return extracted
        raise


def _ocr_pdf_targets(raw: bytes, pages: list[str]) -> list[PageObject | tuple[float, float]] | None:
    try:
        with pypdf_reader_context():
            reader = PdfReader(io.BytesIO(raw))
        check_pypdf_encryption(reader)
        objects: list[PageObject | tuple[float, float]] = list(reader.pages)
        if len(objects) != len(pages):
            raise ValueError(f"{len(objects)} pages, {len(pages)} read")
        return objects
    except _OCR_PDF_READER_ERRORS as error:
        if isinstance(error, (DependencyError, NotImplementedError)) and (
            is_pypdf_encryption_error(error)
        ):
            try:
                sizes = extract_pdf_page_sizes(raw)
            except ValueError as fallback_error:
                LOGGER.warning(
                    "OCR fallback skipped: %s: %s",
                    type(fallback_error).__name__,
                    fallback_error,
                )
                return None
            if sizes is not None and len(sizes) == len(pages):
                targets: list[PageObject | tuple[float, float]] = list(sizes)
                return targets
        LOGGER.warning("OCR fallback skipped: %s: %s", type(error).__name__, error)
        return None


def ocr_pdf_pages(raw: bytes, pages: list[str], settings: OcrSettings | None = None) -> list[str]:
    """`pdf_text.extract_pdf_pages` text with the OCR fallback `pdf_content` applies, for CP-OS
    handoffs, which have no coverage records: a page with no text gets its OCR text under a
    bracketed note, and a page that is mostly an image beside a little text gets its OCR text,
    or a note that none was added, after its own text. A page with no text that was not read
    (page cap, OCR failure or missing tools) carries that reason in brackets, but only where
    another page of the file has text: a file with none stays all empty and is still refused.
    A file with no empty or near-empty page is returned as it is, without being read again."""
    reset_last_ocr_failure()
    total_chars = sum(len(text) for text in pages)
    if total_chars > pdf_text.MAX_PDF_TEXT_CHARS:
        raise ValueError("extracted PDF text exceeds limit")
    if all(_visible(text) >= OCR_TEXT_LIMIT for text in pages):
        return pages
    targets = _ocr_pdf_targets(raw, pages)
    if targets is None:
        return pages
    ocr = _Ocr(raw, settings) if settings is not None else _Ocr(raw)
    read: list[tuple[str, str | None]] = []
    with closing(ocr):
        for index, (text, target) in enumerate(zip(pages, targets, strict=True), 1):
            remaining = pdf_text.MAX_PDF_TEXT_CHARS - total_chars
            page_text, unread, added_chars = _ocr_page_result(
                ocr, index, text, target, max_chars=remaining
            )
            total_chars += added_chars
            read.append((page_text, unread))
    _LAST_OCR_FAILURE.value = ocr.had_failure
    if not any(text.strip() for text, _ in read):
        return [text for text, _ in read]
    return [f"[{unread}]" if unread else text for text, unread in read]


def _ocr_page_result(
    ocr: _Ocr, index: int, text: str, page: PageObject | tuple[float, float], *, max_chars: int
) -> tuple[str, str | None, int]:
    """The page's handoff text, any unread reason, and the OCR markdown character count added."""
    locator = f"page:{index}"
    if not text.strip():
        kept, note = ocr.page(locator, index, page)
        if kept is None:
            return text, (None if note == EMPTY_PAGE else note), 0
        md = lines_to_markdown(kept, max_chars=max_chars)
        return f"[{note}]\n{md}", None, len(md)
    if isinstance(page, tuple) or not _mostly_image(text, page):
        return text, None, 0
    added, note = ocr.image_page(locator, index, page)
    if added is None:
        return f"{text}\n\n[{note}]", None, 0
    md = lines_to_markdown(added, max_chars=max_chars)
    return f"{text}\n\n[{note}]\n{md}", None, len(md)


def _within_text_limit(total_chars: int, text: str) -> int:
    """The running extracted character count with `text` added; refused past the shared limit."""
    total_chars += len(text)
    if total_chars > pdf_text.MAX_PDF_TEXT_CHARS:
        raise ValueError("extracted PDF text exceeds limit")
    return total_chars


def _build_pdf_extraction(
    spans: list[Span],
    coverage: list[Coverage],
    ocr: _Ocr,
    *,
    extra_limitations: tuple[str, ...] = (),
) -> Extraction:
    notices = []
    if ocr.read_pages:
        notices.append(
            f"OCR (tesseract {ocr.version}) read {len(ocr.read_pages)} page(s) with no text "
            f"layer: {', '.join(ocr.read_pages)}."
        )
    if ocr.added_pages:
        notices.append(
            f"OCR (tesseract {ocr.version}) added text to {len(ocr.added_pages)} page(s) that "
            f"are mostly an image: {', '.join(ocr.added_pages)}."
        )
    notice = " ".join(notices) or "No OCR performed."
    return Extraction(
        spans=tuple(spans),
        coverage=tuple(coverage),
        limitations=(
            (
                "PDF text/layout extracted only; visual tables, charts, image regions and reading "
                "order require fidelity review. "
            )
            + notice,
            *extra_limitations,
        ),
        ocr_version=ocr.version if ocr.read_pages or ocr.added_pages else None,
    )


def _pdf_pages_from_fallback(
    page_texts: list[str], page_sizes: list[tuple[float, float]], ocr: _Ocr
) -> Extraction:
    if len(page_texts) > pdf_text.MAX_PDF_PAGES:
        raise ValueError(f"PDF exceeds page limit ({pdf_text.MAX_PDF_PAGES})")
    spans: list[Span] = []
    coverage: list[Coverage] = []
    total_chars = 0
    for index, (text, size) in enumerate(zip(page_texts, page_sizes, strict=True), 1):
        locator = f"page:{index}"
        if text.strip():
            total_chars = _within_text_limit(total_chars, text)
            spans.append(Span(locator=locator, text=text))
            coverage.append(Coverage(locator=locator, status="retained", limitation=None))
            continue
        kept, page_limitation = ocr.page(locator, index, size)
        if kept is None:
            total_chars = _within_text_limit(total_chars, text)
            spans.append(Span(locator=locator, text=text))
            coverage.append(Coverage(locator=locator, status="empty", limitation=page_limitation))
        else:
            total_chars = _within_text_limit(total_chars, kept)
            spans.append(Span(locator=locator, text=kept))
            coverage.append(
                Coverage(locator=locator, status="retained", limitation=page_limitation)
            )
    return _build_pdf_extraction(
        spans,
        coverage,
        ocr,
        extra_limitations=(_ENCRYPTION_FALLBACK_LIMITATION,),
    )


def _pdf_pages(pages: list[PageObject], ocr: _Ocr) -> Extraction:
    spans: list[Span] = []
    coverage: list[Coverage] = []
    total_chars = 0
    for index, page in enumerate(pages, 1):
        locator = f"page:{index}"
        try:
            content = page.get_contents()
            if content is not None and len(content.get_data()) > MAX_BYTES:
                coverage.append(
                    Coverage(
                        locator=locator,
                        status="unreadable",
                        limitation="Content stream exceeds extraction limit",
                    )
                )
                continue
            text, note = pdf_page_text(page)
        # A damaged page object (a loop of self references, a dictionary where a stream belongs)
        # makes pypdf raise PyPdfError or AttributeError; that page alone is unreadable.
        except (
            PyPdfError,
            AttributeError,
            ValueError,
            KeyError,
            TypeError,
            DependencyError,
            NotImplementedError,
        ) as error:
            if isinstance(error, (DependencyError, NotImplementedError)) and (
                is_pypdf_encryption_error(error)
            ):
                raise ValueError(ENCRYPTED_PDF_ERROR) from error
            coverage.append(
                Coverage(
                    locator=locator,
                    status="unreadable",
                    limitation=f"Extraction failed: {type(error).__name__}",
                )
            )
            continue
        if text.strip() and _mostly_image(text, page):
            added, limitation = ocr.image_page(locator, index, page)
            if added is not None:
                text = f"{text}\n\n{OCR_ADDED_HEADER}\n{added}"
            note = limitation if note is None else f"{limitation}; {note}"
        if text.strip():
            total_chars = _within_text_limit(total_chars, text)
            spans.append(Span(locator=locator, text=text))
            coverage.append(Coverage(locator=locator, status="retained", limitation=note))
            continue
        kept, limitation = ocr.page(locator, index, page)
        if kept is None:
            total_chars = _within_text_limit(total_chars, text)
            spans.append(Span(locator=locator, text=text))
            coverage.append(Coverage(locator=locator, status="empty", limitation=limitation))
        else:
            total_chars = _within_text_limit(total_chars, kept)
            spans.append(Span(locator=locator, text=kept))
            coverage.append(Coverage(locator=locator, status="retained", limitation=limitation))
    return _build_pdf_extraction(spans, coverage, ocr)


class Refusal(StrEnum):
    """Why the workbook reader refused a workbook: one member per limit it enforces."""

    CELLS = "cells"
    MEMORY = "memory"
    EXPANDED = "expanded"
    TEXT = "text"
    SHARED_STRINGS = "shared strings"
    STRUCTURE = "structure"
    MEMBERS = "members"
    COLUMNS = "columns"
    ENCODING = "encoding"
    UNPARSABLE = "unparsable"
    SOURCE_SIZE = "source size"


# What an analyst is told of a workbook the reader failed on for no reason a `Refusal` names: no
# exception class, text or archive member name.
UNREADABLE_XLSX = "it is not a readable .xlsx file"
# How `prepare_source` opens the limitation of a source whose reader raised.
PREPARE_FAILED = "Preparation failed ("


class WorkbookRefused(ValueError):
    """A workbook refused for a limit or an unreadable part. A `ValueError`, so every handler of
    that keeps working; `reason` says which refusal, and a cell refusal keeps its `counted` and
    `limit`, so a caller never matches the message."""

    def __init__(
        self, message: str, reason: Refusal, counted: int | None = None, limit: int | None = None
    ) -> None:
        super().__init__(message)
        self.reason = reason
        self.counted = counted
        self.limit = limit

    def __reduce__(self) -> tuple[Any, ...]:
        return (type(self), (str(self), self.reason, self.counted, self.limit))


def _cell_message(counted: int) -> str:
    return (
        f"Workbook cell count exceeds extraction limit: {counted:,} cells counted,"
        f" limit {MAX_CELLS:,}"
    )


def require_size(raw: bytes) -> None:
    """Refuse a source over `MAX_BYTES`, before any reader opens it."""
    if len(raw) > MAX_BYTES:
        raise WorkbookRefused("Source exceeds extraction byte limit", Refusal.SOURCE_SIZE)


def _cells_refused(counted: int) -> WorkbookRefused:
    return WorkbookRefused(_cell_message(counted), Refusal.CELLS, counted, MAX_CELLS)


class WorkbookBudget:
    """What one upload has used of the memory budget (`MAX_WORK_BYTES`, in bytes) and of the cell,
    text and format-count caps. Every allocation is charged here before it is made, by measured
    cost; a charge that would pass the limit is refused without being added."""

    def __init__(self) -> None:
        self.used = 0
        self.cells = 0
        self.characters = 0
        self.elements = 0
        self.attributes = 0
        self.tags = 0
        self.live = 0

    def charge(self, size: int) -> None:
        """Add `size` bytes, or refuse when that would pass the limit."""
        if self.live + size > MAX_WORK_BYTES:
            if self.tags > MAX_CELLS:  # a book over the cell cap is refused for its cells
                raise _cells_refused(self.tags)
            raise WorkbookRefused("Workbook exceeds the extraction memory limit", Refusal.MEMORY)
        self.used += size
        self.live += size

    def release(self, size: int) -> None:
        """Return `size` bytes charged for a part tree the caller has dropped."""
        self.live -= size

    def part(self, data: bytes) -> None:
        """Count a part's elements from its bytes, then charge what parsing it will hold."""
        self.elements += (
            data.count(b"<") - data.count(b"</") - data.count(b"<!") - data.count(b"<?")
        )
        self.attributes += data.count(b"=")
        if self.elements > MAX_ELEMENTS or self.attributes > MAX_ATTRIBUTES:
            raise WorkbookRefused("Workbook structure exceeds extraction limit", Refusal.STRUCTURE)
        wide = not data.isascii() or b"&#" in data
        self.charge(
            ((_WIDE_PART if wide else _ASCII_PART) - 2) * len(data)
            + _PIECE_BYTES * (data.count(b"\n") + data.count(b"\r") + data.count(b"&"))
            + _NAMESPACE_BYTES * data.count(b"xmlns")
        )

    def chunk(self, data: bytes) -> None:
        """Charge the elements and attributes a chunk will make, counted on its bytes, before it
        is fed: expat may build many chunks' elements at once after one large token."""
        starts = data.count(b"<") - data.count(b"</") - data.count(b"<!") - data.count(b"<?")
        attributes = data.count(b"=")
        self.charge(
            _ELEMENT_BYTES * starts
            + _ATTRIBUTES_BYTES * min(starts, attributes)
            + _ATTRIBUTE_BYTES * attributes
        )

    def start(self, element: ET.Element, names: set[str]) -> None:
        """Charge the names an element the parser has built adds; `names` are the part's so far."""
        for name in (element.tag, *element.keys()):
            if name not in names:
                names.add(name)
                self.charge(_NAME_BYTES + 2 * sys.getsizeof(name))

    def strings(self, *values: str) -> None:
        """Charge strings kept past the parse: a shared string or a style label."""
        self.charge(sum(sys.getsizeof(value) + 8 for value in values))

    def contract(self, *values: str | None) -> None:
        """Charge a Span or Coverage, and the strings it holds, before it is built."""
        self.charge(
            _CONTRACT_BYTES + sum(sys.getsizeof(value) for value in values if value is not None)
        )

    def cell(self, characters: int) -> None:
        """Count one cell, merged range or comment, and its text; refuse at the cap."""
        self.cells += 1
        self.characters += characters
        if self.cells > MAX_CELLS:
            raise _cells_refused(self.cells)
        if self.characters > MAX_TEXT_CHARS:
            raise WorkbookRefused("Workbook text exceeds extraction limit", Refusal.TEXT)


def _check_part(data: bytes) -> None:
    """Refuse a part by its bytes, before it is decoded or parsed."""
    # NUL bytes mean an alternate encoding (UTF-16) that could hide a declaration from this check.
    if b"\x00" in data or _DECLARATIONS.search(data):
        raise ValueError("DTD/entity declarations are not supported")
    declared = _DECLARATION.match(data)
    if declared and declared.group(1).lower() not in {b"utf-8", b"utf8"}:
        raise WorkbookRefused("Workbook part is not UTF-8", Refusal.ENCODING)
    if _LONG_NAMESPACE.search(data) or _CROWDED_TAG.search(data):
        raise WorkbookRefused("Workbook structure exceeds extraction limit", Refusal.STRUCTURE)


def _started(
    parser: "ET.XMLPullParser[ET.Element]", budget: WorkbookBudget, names: set[str]
) -> ET.Element | None:
    """Charge every element the parser has built since the last call; the first one, or None."""
    first: ET.Element | None = None
    for event in parser.read_events():
        element = event[-1]
        if isinstance(element, ET.Element):
            budget.start(element, names)
            first = first if first is not None else element
    return first


def xml_part(archive: ZipFile, path: str, budget: WorkbookBudget) -> ET.Element:
    """One part's root element, charged to `budget` before it is read, before it is parsed and
    before each chunk is fed; the whole book's cell tags were counted before any part is parsed."""
    budget.charge(2 * archive.getinfo(path).file_size)
    data = archive.read(path)
    _check_part(data)
    budget.part(data)
    parser: ET.XMLPullParser[ET.Element] = ET.XMLPullParser(events=("start",))
    names: set[str] = set()
    root: ET.Element | None = None
    view = memoryview(data)
    utf8 = codecs.getincrementaldecoder("utf-8")()
    for offset in range(0, len(view), _CHUNK):
        try:
            utf8.decode(view[offset : offset + _CHUNK], final=offset + _CHUNK >= len(view))
        except UnicodeDecodeError:
            raise WorkbookRefused("Workbook part could not be parsed", Refusal.UNPARSABLE) from None
        budget.chunk(data[offset : offset + _CHUNK])
        parser.feed(view[offset : offset + _CHUNK])
        found = _started(parser, budget, names)
        root = root if root is not None else found
    parser.close()
    found = _started(parser, budget, names)
    root = root if root is not None else found
    if root is None:
        raise ET.ParseError("no element found")
    return root


def _cell_address(stated: str | None, row_number: int, previous: int) -> tuple[str, int]:
    """A cell's address and 1-based column index: the stated `r`, or, when the cell has none (or
    an empty one), the column after the row's previous cell (`previous`) in row `row_number`
    (ECMA-376 18.3.1.4)."""
    if stated and not _CELL_REF.fullmatch(stated):
        raise ValueError("Invalid cell reference")
    if not stated:
        column, letters = previous + 1, ""
        while column:
            column, rest = divmod(column - 1, 26)
            letters = chr(65 + rest) + letters
        return f"{letters}{row_number}", previous + 1
    index = 0
    for char in stated:
        if char.isalpha():
            index = index * 26 + ord(char.upper()) - 64
    return stated, index


def _sheet_status(spans: list[Span]) -> Literal["retained", "empty"]:
    """A sheet's coverage: retained when a cell holds non-blank text or a formula. Blank styled
    cells and merged-range metadata are no content (S15-C06)."""
    content = any(
        span.data_type != "metadata" and (span.text.strip() or span.formula) for span in spans
    )
    return "retained" if content else "empty"


def _bounded(text: str) -> str:
    """`text`, or a refusal when it is longer than Excel allows in one cell."""
    if len(text) > MAX_CELL_CHARS:
        raise ValueError("Workbook text exceeds the 32,767 character cell limit")
    return text


def _label(text: str) -> str:
    """`text`, or a refusal when a number format code or author is longer than the label cap."""
    if len(text) > MAX_LABEL_CHARS:
        raise ValueError("Workbook label exceeds the 255 character limit")
    return text


def _row_number(stated: str | None, previous: int) -> int:
    if stated is None:
        return previous + 1
    if not _ROW_REF.fullmatch(stated):
        raise ValueError("Invalid row number")
    return int(stated)


def _hidden_columns(columns: list[ET.Element]) -> tuple[list[int], list[int]]:
    """The hidden `<col>` ranges, merged and sorted: their starts and ends, for one lookup each."""
    if len(columns) > MAX_COLUMNS:
        raise WorkbookRefused(
            "Worksheet column definitions exceed extraction limit", Refusal.COLUMNS
        )
    hidden = sorted(
        (int(item.attrib["min"]), int(item.attrib["max"]))
        for item in columns
        if item.get("hidden") in {"1", "true"}
    )
    merged: list[list[int]] = []
    for low, high in hidden:
        if merged and low <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], high)
        else:
            merged.append([low, high])
    return [low for low, _ in merged], [high for _, high in merged]


def _column_hidden(ranges: tuple[list[int], list[int]], index: int) -> bool:
    starts, ends = ranges
    position = bisect_right(starts, index) - 1
    return position >= 0 and index <= ends[position]


def _shared_strings(root: ET.Element, budget: WorkbookBudget) -> list[str]:
    if len(root) > MAX_CELLS:
        if budget.tags > MAX_CELLS:  # the whole-book cell count chooses the refusal
            raise _cells_refused(budget.tags)
        raise WorkbookRefused(
            "Workbook shared strings exceed extraction limit", Refusal.SHARED_STRINGS
        )
    strings: list[str] = []
    for item in root:
        text = _bounded(
            "".join(
                node.text or "" for node in (*item.findall("s:t", NS), *item.findall("s:r/s:t", NS))
            )
        )
        budget.strings(text)
        strings.append(text)
    return strings


def _worksheet_path(relationship: ET.Element) -> str:
    """One worksheet's part path: absolute and relative targets land on one normalised path."""
    target = relationship.attrib["Target"]
    path = posixpath.normpath(target.lstrip("/") if target.startswith("/") else "xl/" + target)
    if not path.startswith("xl/"):
        raise ValueError("Worksheet relationship escapes workbook")
    return path


def _worksheet_paths(workbook: ET.Element, relationships: dict[str, ET.Element]) -> list[str]:
    """Every listed worksheet's path, in order; a part listed twice is refused before any
    worksheet part is opened."""
    paths: list[str] = []
    seen: set[str] = set()
    for sheet in workbook.findall("s:sheets/s:sheet", NS):
        path = _worksheet_path(relationships[sheet.attrib[REL]])
        if path in seen:
            raise ValueError("Worksheet part is referenced more than once")
        seen.add(path)
        paths.append(path)
    return paths


def _count_cells(archive: ZipFile, paths: list[str]) -> int:
    """The `<c` tags over every distinct worksheet part, counted on the bytes before any is
    parsed."""
    tags = 0
    members = set(archive.namelist())
    for path in paths:
        if path not in members:
            continue
        with archive.open(path) as stream:
            tail = b""
            while chunk := stream.read(_CHUNK):
                data = tail + chunk
                # a tag is at most 3 bytes: hold back the last 2 so no match straddles a chunk
                # and none is counted twice (a match ends before the held-back bytes begin)
                end = max(len(data) - 2, 0)
                tags += sum(1 for match in _CELL_TAG.finditer(data) if match.start() < end)
                tail = data[end:]
    return tags


def xlsx_content(raw: bytes, budget: WorkbookBudget | None = None) -> Extraction:
    """Read OOXML lexemes."""
    return _xlsx_content(raw, budget)


def _xlsx_content(raw: bytes, budget: WorkbookBudget | None) -> Extraction:  # noqa: C901, PLR0912, PLR0915 - pre-existing (C901 21, 21 branches, 72 statements at base)
    """Read OOXML lexemes, never calculate formulas, execute macros or follow links."""
    if raw.count(b"PK\x01\x02") > MAX_MEMBERS:
        raise WorkbookRefused("Workbook member count exceeds extraction limit", Refusal.MEMBERS)
    if budget is None:
        budget = WorkbookBudget()
    with ZipFile(io.BytesIO(raw)) as archive:
        infos = archive.infolist()
        budget.charge(sum(_MEMBER_BYTES + 2 * sys.getsizeof(info.filename) for info in infos))
        if len({info.filename for info in infos}) != len(infos):
            raise ValueError("Duplicate ZIP members")
        if any(len(info.filename) > MAX_MEMBER_NAME for info in infos):
            raise ValueError("Workbook member name exceeds the 255 character limit")
        if sum(info.file_size for info in infos) > MAX_EXPANDED_BYTES:
            raise WorkbookRefused("Expanded workbook exceeds extraction limit", Refusal.EXPANDED)
        workbook = xml_part(archive, "xl/workbook.xml", budget)
        rels = xml_part(archive, "xl/_rels/workbook.xml.rels", budget)
        relationships = {item.attrib["Id"]: item for item in rels}
        budget.tags = _count_cells(archive, _worksheet_paths(workbook, relationships))
        strings: list[str] = []
        if "xl/sharedStrings.xml" in archive.namelist():
            mark = budget.live
            shared = xml_part(archive, "xl/sharedStrings.xml", budget)
            tree_cost = budget.live - mark
            strings = _shared_strings(shared, budget)
            del shared
            budget.release(tree_cost)
        formats: dict[str, str] = {}
        styles: list[str] = []
        if "xl/styles.xml" in archive.namelist():
            style = xml_part(archive, "xl/styles.xml", budget)
            for item in style.findall("s:numFmts/s:numFmt", NS):
                formats[item.attrib["numFmtId"]] = _label(item.attrib["formatCode"])
                budget.strings(formats[item.attrib["numFmtId"]])
            for item in style.findall("s:cellXfs/s:xf", NS):
                label = _label(
                    formats.get(item.get("numFmtId", "0"), "builtin:" + item.get("numFmtId", "0"))
                )
                budget.strings(label)
                styles.append(label)
        spans: list[Span] = []
        coverage: list[Coverage] = []
        limitations = [
            (
                "Workbook values are raw stored lexemes, not Excel display values. Formula caches "
                "may be absent or stale; no recalculation. Charts, drawings and embedded objects "
                "require separate visual review."
            )
        ]
        date_system = workbook.find("s:workbookPr", NS)
        epoch = (
            "1904"
            if date_system is not None and date_system.get("date1904") in {"1", "true"}
            else "1900"
        )
        limitations.append(
            f"Workbook date system: {epoch}; date serials are retained without conversion."
        )
        for sheet in workbook.findall("s:sheets/s:sheet", NS):
            name = sheet.attrib["name"]
            if len(name) > MAX_SHEET_NAME:
                raise ValueError("Worksheet name exceeds the 31 character limit")
            prefix = "sheet:" + quote(name, safe="")
            relationship = relationships[sheet.attrib[REL]]
            if relationship.get("TargetMode") == "External":
                raise ValueError("External worksheet relationship is unsupported")
            path = _worksheet_path(relationship)
            mark = budget.live
            tree = xml_part(archive, path, budget)
            tree_cost = budget.live - mark
            hidden_sheet = sheet.get("state", "visible") != "visible"
            hidden_columns = _hidden_columns(tree.findall("s:cols/s:col", NS))
            before = len(spans)
            row_number = 0
            for row in tree.findall("s:sheetData/s:row", NS):
                # `r` is optional on a row and on a cell: one without it follows the previous
                row_number = _row_number(row.get("r"), row_number)
                column_index = 0
                for cell in row.findall("s:c", NS):
                    address, column_index = _cell_address(cell.get("r"), row_number, column_index)
                    kind = cell.get("t", "n")
                    value = cell.find("s:v", NS)
                    stored = None if value is None or value.text is None else _bounded(value.text)
                    formula_node = cell.find("s:f", NS)
                    formula = (
                        None
                        if formula_node is None
                        else _bounded(ET.tostring(formula_node, encoding="unicode"))
                    )
                    if kind == "s":
                        string_index = int(stored or "-1")
                        if not 0 <= string_index < len(strings):
                            raise ValueError("Invalid shared-string index")
                        text = strings[string_index]
                    elif kind == "inlineStr":
                        text = _bounded(
                            "".join(
                                node.text or ""
                                for node in (
                                    *cell.findall("s:is/s:t", NS),
                                    *cell.findall("s:is/s:r/s:t", NS),
                                )
                            )
                        )
                    else:
                        text = stored or ""
                    if formula_node is not None:
                        formula_label = (
                            formula_node.text or "[shared/array formula; see formula metadata]"
                        )
                        cache_label = stored if stored is not None else "[absent]"
                        text = f"Formula: {formula_label}\nStored cache: {cache_label}"
                    budget.cell(len(text) + len(formula or ""))
                    style_index = int(cell.get("s", "0"))
                    if style_index < 0 or (styles and style_index >= len(styles)):
                        raise ValueError("Invalid cell style index")
                    locator = prefix + "!" + address
                    number_format = styles[style_index] if styles else None
                    budget.contract(locator, text, formula, stored, number_format)
                    spans.append(
                        Span(
                            locator=locator,
                            text=text,
                            formula=formula,
                            cached_value=stored if formula_node is not None else None,
                            data_type=kind,
                            number_format=number_format,
                            hidden=hidden_sheet
                            or row.get("hidden") in {"1", "true"}
                            or _column_hidden(hidden_columns, column_index),
                        )
                    )
            for merged in tree.findall("s:mergeCells/s:mergeCell", NS):
                budget.cell(0)
                locator = prefix + "!merged:" + merged.attrib["ref"]
                budget.contract(locator)
                spans.append(
                    Span(
                        locator=locator,
                        text="",
                        note="Merged range; only anchor cell carries the stored value",
                        data_type="metadata",
                        hidden=hidden_sheet,
                    )
                )
            del tree
            budget.release(tree_cost)
            budget.contract(prefix, path)
            coverage.append(Coverage(locator=prefix, status=_sheet_status(spans[before:])))
        # Keep cell comments with their native XML identity; no linked source is fetched.
        for name in sorted(archive.namelist()):
            if ("/comments/" in name and name.endswith(".xml")) or (
                name.startswith("xl/comments") and name.endswith(".xml")
            ):
                comments = xml_part(archive, name, budget)
                authors = [
                    _label(item.text or "") for item in comments.findall("s:authors/s:author", NS)
                ]
                for item in comments.findall("s:commentList/s:comment", NS):
                    text = _bounded(
                        "".join(node.text or "" for node in item.findall("s:text//s:t", NS))
                    )
                    budget.cell(len(text))
                    locator = "part:" + quote(name, safe="") + "!" + item.attrib["ref"]
                    author = authors[int(item.get("authorId", "0"))] if authors else None
                    budget.contract(locator, text, author)
                    spans.append(Span(locator=locator, text=text, note=author))
        return Extraction(
            spans=tuple(spans), coverage=tuple(coverage), limitations=tuple(limitations)
        )


def _xlsx_read(raw: bytes) -> Extraction:
    """`xlsx_content`, with the one `OSError` zipfile raises for a damaged member read as damaged
    input: `bz2` signals "Invalid data stream" as a bare `OSError`. Only this call is covered, so
    an `OSError` from the PDF reader's own tools still stops the run."""
    try:
        return xlsx_content(raw)
    except OSError as error:
        raise BadZipFile(str(error)) from error


def _error_name(error: Exception) -> str:
    """The class a limitation names: `ValueError` for a typed `WorkbookRefused`, so the text
    stays as it was before the refusals were typed."""
    return "ValueError" if isinstance(error, WorkbookRefused) else type(error).__name__


def prepare_source(
    request: SourceRequest, raw: bytes | None, settings: OcrSettings | None = None
) -> Source:
    if raw is None:
        return Source(
            source_id=request.source_id,
            name=request.path,
            media_type=request.media_type,
            status="missing",
            extraction_status="blocked",
            limitation="Requested file is absent",
        )
    digest = hashlib.sha256(raw).hexdigest()
    extractor = {
        "text/plain": "utf8-lines/1",
        "application/pdf": "pypdf/" + version("pypdf"),
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "ooxml-lexemes/1",
    }[request.media_type]
    try:
        require_size(raw)
        if request.media_type == "application/pdf" and settings is not None:
            extraction = pdf_content(raw, settings)
        else:
            extraction = {
                "text/plain": text_content,
                "application/pdf": pdf_content,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": _xlsx_read,
            }[request.media_type](raw)
    # Damaged input in any of the three readers is an unreadable source, never a crash of the
    # whole pack: zlib.error, EOFError and RuntimeError (an encrypted member) come from zipfile,
    # PyPdfError (LimitReachedError, PdfReadError) from pypdf outside a single page.
    except (
        ValueError,
        UnicodeError,
        PyPdfError,
        DependencyError,
        BadZipFile,
        zlib.error,
        lzma.LZMAError,
        EOFError,
        RuntimeError,
        ET.ParseError,
        KeyError,
        IndexError,
        TypeError,
        NotImplementedError,
    ) as error:
        return Source(
            source_id=request.source_id,
            name=request.path,
            media_type=request.media_type,
            status="unreadable",
            sha256=digest,
            extractor=extractor,
            extraction_status="blocked",
            limitation=f"{PREPARE_FAILED}{_error_name(error)}): {error}",
        )
    if extraction.ocr_version:
        extractor += f"+tesseract/{extraction.ocr_version}"
    usable = any(span.text.strip() for span in extraction.spans)
    gaps = [
        item.limitation or f"{item.locator}: {item.status}"
        for item in extraction.coverage
        if item.status != "retained"
    ]
    limitations = list(extraction.limitations) + gaps
    if not usable:
        limitations.append("No extractable content; source cannot supply readiness evidence")
    return Source(
        source_id=request.source_id,
        name=request.path,
        media_type=request.media_type,
        status="ready" if usable else "unreadable",
        sha256=digest,
        extractor=extractor,
        spans=extraction.spans,
        coverage=extraction.coverage,
        extraction_status="blocked" if not usable else "degraded" if limitations else "complete",
        limitation="; ".join(limitations) or None,
    )


def prepare(
    request: PreparationRequest, root: Path, destination: Path, settings: OcrSettings | None = None
) -> PreparedPack:
    """New snapshot only: preserve original bytes and source hashes; no directory scan."""
    root = root.resolve(strict=True)
    originals: dict[str, bytes] = {}
    sources: list[Source] = []
    for item in request.sources:
        path = (root / item.path).resolve()
        if Path(item.path).is_absolute() or not path.is_relative_to(root):
            raise ValueError("Source path must resolve inside the explicitly selected pack root")
        try:
            with path.open("rb") as stream:
                raw = stream.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                sources.append(
                    Source(
                        source_id=item.source_id,
                        name=item.path,
                        media_type=item.media_type,
                        status="unreadable",
                        extraction_status="blocked",
                        limitation="Source exceeds snapshot limit; no original bytes/hash captured",
                    )
                )
                continue
        except FileNotFoundError:
            raw = None
        except OSError as error:
            sources.append(
                Source(
                    source_id=item.source_id,
                    name=item.path,
                    media_type=item.media_type,
                    status="unreadable",
                    extraction_status="blocked",
                    limitation=f"Original could not be captured: {type(error).__name__}",
                )
            )
            continue
        source = (
            prepare_source(item, raw, settings)
            if settings is not None
            else prepare_source(item, raw)
        )
        sources.append(source)
        if raw is not None and source.sha256 is not None:
            originals[source.sha256] = raw
    pack = PreparedPack(run=request.run, sources=tuple(sources))
    # A completion marker is written last. An interrupted directory is never a valid pack.
    destination.mkdir(parents=True, exist_ok=False)
    (destination / "originals").mkdir()
    for digest, raw in originals.items():
        (destination / "originals" / digest).write_bytes(raw)
    payload = pack.model_dump_json(indent=2) + "\n"
    (destination / "pack.json").write_text(payload, encoding="utf-8")
    (destination / "complete.json").write_text(
        json.dumps({"pack_sha256": pack.content_hash()}), encoding="utf-8"
    )
    return pack


def load_pack(directory: Path) -> PreparedPack:
    pack = PreparedPack.model_validate_json((directory / "pack.json").read_bytes())
    complete = json.loads((directory / "complete.json").read_bytes())
    if complete != {"pack_sha256": pack.content_hash()}:
        raise ValueError("Prepared pack hash mismatch")
    for source in pack.sources:
        if source.sha256 is not None:
            raw = (directory / "originals" / source.sha256).read_bytes()
            if hashlib.sha256(raw).hexdigest() != source.sha256:
                raise ValueError("Original source hash mismatch")
    return pack
