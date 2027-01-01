"""Tesseract's second reading of every PDF page (owner decision D1119): a record, never content.

After a pack is prepared, each PDF page is OCR'd with the fallback's own settings (`_ocr_page`)
and its figures are compared with the parser's text for the same page. The record says, for each
file and page, which figures both readings have, which only the parser has, which only OCR has,
and which pages were not read and why. It is written beside `pack.json` as `second-reading.json`:
the pack, its hash and the parser's text are never changed, and no module prompt reads it. A
figure only OCR saw is a prompt to look at the original, not proof of a parser error: OCR misreads
digits (1,003.0 as 4,003.0). A missing tool, a failure or a limit never stops preparation; it is
logged and recorded as not checked.
"""

import io
import json
import logging
import os
import re
import shutil
import tempfile
import time
import uuid
import zlib
from collections import Counter
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from pypdf import PdfReader
from pypdf.errors import DependencyError, PyPdfError

from deploy_vii import preparation
from deploy_vii.contracts import Source
from deploy_vii.ocr_runtime import OcrReadiness, OcrSettings
from deploy_vii.ocr_selection import check_ocr, limitation
from deploy_vii.pdf_text import (
    ENCRYPTED_PDF_ERROR,
    check_pypdf_encryption,
    extract_pdf_page_sizes,
    is_pypdf_encryption_error,
    ocr_numeric_warnings,
    pypdf_reader_context,
)
from deploy_vii.platform_io import flags

LOGGER = logging.getLogger(__name__)
SECOND_READING_FILE = "second-reading.json"
SCHEMA = "second-reading/1"
# A figure: digit groups joined by "." or ",", or a decimal with no leading digit (".5", but
# "p.12" is "12"), with an optional sign: "-12", a minus sign or en dash, or "(12)". A currency
# symbol or ISO code may stand between the sign and the digits ("-$12", "(US$ 12)", "(USD 1,003.0)",
# "(CAD$12m)"), and a percent sign or money scale before the closing bracket ("(12%)", "(12m)").
# A comma before exactly three digits is a thousands comma and is removed ("1,003.0" counts as
# "1003.0"); any other comma separates two figures ("2024,2025" is "2024" and "2025", as
# "2024, 2025" is).
_FIGURE = re.compile(
    r"((?<!\w)\(\s?[^\S\n]*)?"  # an opening bracket not glued to a word: "(12)", not "x(1)"
    r"((?<![\w\-\u2212\u2013])[\-\u2212\u2013])?"  # a minus, not a hyphen: "-12", not "COVID-19"
    r"("
    r"(?:[$\u20ac\u00a3\u00a5]|[A-Z]{1,3}\$)[^\S\n]*"
    r"|(?<![A-Za-z])(?:USD|EUR|GBP|CHF|JPY|CNY|CAD|AUD|HKD|NZD|SGD"
    r"|SEK|NOK|DKK|PLN|ZAR|BRL|MXN|INR|KRW|RMB)[^\S\n]+"
    r")?"
    r"((?<!\d)\d+(?:[.,]\d+)*|(?<![\w.])\.\d+)"
    r"((?:[^\S\n]*(?:%|(?i:bn|mm|mn|m|k)(?![A-Za-z])))?\s?[^\S\n]*\))?"
)
_PDF_ERRORS = (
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
_SEPARATOR = re.compile(r",(?!\d{3}(?!\d))")
_ADDED = f"\n\n{preparation.OCR_ADDED_HEADER}\n"
_APPENDED = f"\n\n{preparation.PLAIN_HEADER}\n"


@dataclass(frozen=True)
class Limits:
    """The second reading's own limits, separate from the fallback's `OCR_PAGE_CAP`. A trial
    read 189 pages in 224 seconds four at a time. A page not started within `seconds` of the
    start is not read; a page already started finishes within `_ocr_page`'s own timeouts (60 s
    for pdftoppm, 120 s for tesseract), so the reading ends at most 180 s after `seconds`. Every
    page a limit left unread is recorded with that limit, and logged."""

    pages: int = 500  # pages read per document
    seconds: float = 900.0  # for the whole pack
    workers: int = 4  # pages read at once, one pdftoppm and tesseract pair each


def figures(text: str) -> Counter[str]:
    """Every figure in `text`, counted per occurrence, thousands commas removed."""
    found: Counter[str] = Counter()
    for opening, minus, _currency, number, closing in _FIGURE.findall(text):
        sign = "-" if minus or (opening and closing) else ""
        for index, part in enumerate(_SEPARATOR.split(number)):
            found[(sign if index == 0 else "") + part.replace(",", "")] += 1
    return found


def compare(parser: str, ocr: str) -> dict[str, Any]:
    """The figures both readings have, only the parser has and only OCR has, with counts. Where
    reading-order text was appended after the layout text, each figure counts as often as the
    part holding it more often, not twice."""
    layout, _, plain = parser.partition(_APPENDED)
    ours, theirs = figures(layout) | figures(plain), figures(ocr)
    return {
        "both": dict(sorted((ours & theirs).items())),
        "parser_only": dict(sorted((ours - theirs).items())),
        "ocr_only": dict(sorted((theirs - ours).items())),
        "parser_empty": not parser.strip(),
    }


def parser_text(source: Source, locator: str) -> str:
    """The parser's own text of a page: an image page's added OCR block is left out, and a page
    with no text layer, whose text is the fallback's OCR, has none."""
    for item in source.coverage:
        if item.locator == locator and (item.limitation or "").startswith(preparation.OCR_MARK):
            return ""
    for span in source.spans:
        if span.locator == locator:
            return span.text.split(_ADDED, 1)[0]
    return ""


class _TimeUp(Exception):
    """The pack's time limit was reached before a page started; not an I/O timeout."""


def _read_page(
    path: Path, number: int, dpi: int, deadline: float, clock: Callable[[], float]
) -> str:
    """OCR text of one page, or raises; `_TimeUp` when the pack's time is spent. The page
    image is removed as soon as it is read."""
    if clock() >= deadline:
        raise _TimeUp
    try:
        return preparation._ocr_page(path, number, dpi)
    finally:
        (path.parent / f"page-{number}.png").unlink(missing_ok=True)


@dataclass(frozen=True)
class _ReadContext:
    limits: Limits
    deadline: float
    clock: Callable[[], float]
    settings: OcrSettings | None
    readiness: OcrReadiness | None


def _read_selected(path: Path, number: int, dpi: int, context: _ReadContext) -> str:
    if context.clock() >= context.deadline:
        raise _TimeUp
    try:
        return preparation._ocr_page(path, number, dpi, context.settings)
    finally:
        (path.parent / f"page-{number}.png").unlink(missing_ok=True)


def _dpis(raw: bytes) -> list[int | str]:
    """Each page's OCR resolution, or the name of the error that stopped it."""
    found: list[int | str] = []
    try:
        with pypdf_reader_context():
            reader = PdfReader(io.BytesIO(raw))
        check_pypdf_encryption(reader)
        pages = list(reader.pages)
    except (DependencyError, NotImplementedError) as error:
        if is_pypdf_encryption_error(error):
            sizes = extract_pdf_page_sizes(raw)
            if sizes is not None:
                return [preparation._dpi_from_size(w, h) for w, h in sizes]
            raise ValueError(ENCRYPTED_PDF_ERROR) from error
        raise
    for page in pages:
        try:
            found.append(preparation._dpi(page))
        except _PDF_ERRORS as error:
            found.append("ValueError" if isinstance(error, ValueError) else type(error).__name__)
    return found


def _result(
    future: Future[str] | None, dpi: int | str, settings: OcrSettings | None = None
) -> tuple[str | None, str]:
    """A page's OCR text, or None and why it was not read."""
    if future is None:
        return None, f"OCR failed: {dpi}"
    try:
        return future.result(), ""
    except _TimeUp:
        return None, "time limit reached"
    except preparation.OCR_ERRORS as error:
        return None, preparation._ocr_failure(error, settings)


def read_source(
    source: Source,
    raw: bytes,
    limits: Limits,
    deadline: float,
    clock: Callable[[], float] = time.monotonic,
) -> dict[str, Any]:
    """The second reading of one PDF source; pages not started by the deadline are not read."""
    return _read_source(source, raw, _ReadContext(limits, deadline, clock, None, None))


def _page_result(source: Source, locator: str, ocr: str, *, configured: bool) -> dict[str, Any]:
    result = {"locator": locator, **compare(parser_text(source, locator), ocr)}
    if configured:
        warnings = ocr_numeric_warnings(ocr)
        image_page = any(
            item.locator == locator
            and (item.limitation or "").startswith(
                (preparation.IMAGE_PAGE, preparation.OCR_ADDED_MARK)
            )
            for item in source.coverage
        )
        if image_page and any(float(found) > 100 for found in preparation._PERCENT.findall(ocr)):
            warnings = (*warnings, "percent-over-100")
        if warnings:
            result["numeric_warnings"] = list(warnings)
    return result


def _read_source(source: Source, raw: bytes, context: _ReadContext) -> dict[str, Any]:
    limits, deadline, clock = context.limits, context.deadline, context.clock
    entry: dict[str, Any] = {
        "source_id": source.source_id,
        "name": source.name,
        "pages": [],
        "not_read": [],
    }
    if source.status != "ready":
        LOGGER.warning("Second reading skipped %s: status %s", source.source_id, source.status)
        entry["not_checked"] = f"Source not ready: {source.status}"
        if context.readiness is not None and not context.readiness.ready:
            entry["not_checked"] += f"; {limitation(context.readiness)}"
        return entry
    try:
        dpis = _dpis(raw)
    except _PDF_ERRORS as error:
        LOGGER.warning("Second reading skipped %s: %s", source.source_id, type(error).__name__)
        entry["not_checked"] = f"PDF not readable: {type(error).__name__}"
        return entry
    locators = [f"page:{n}" for n in range(1, len(dpis) + 1)]
    unread = entry["not_read"]
    if context.readiness is not None:
        reason = None if context.readiness.ready else limitation(context.readiness)
    else:
        available = shutil.which("pdftoppm") and shutil.which("tesseract")
        reason = None if available else preparation.OCR_MISSING
    if reason is not None:
        LOGGER.warning("Second reading skipped %s: OCR unavailable", source.source_id)
        unread.extend({"locator": loc, "reason": reason} for loc in locators)
        return entry
    if context.settings is not None and clock() >= deadline:
        LOGGER.warning("Second reading skipped %s: time limit reached", source.source_id)
        unread.extend({"locator": loc, "reason": "time limit reached"} for loc in locators)
        return entry
    unread.extend(
        {"locator": loc, "reason": "page limit reached"} for loc in locators[limits.pages :]
    )
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "in.pdf"
        path.write_bytes(raw)
        with ThreadPoolExecutor(max_workers=limits.workers) as pool:
            futures = {
                n: (
                    pool.submit(_read_selected, path, n, dpi, context)
                    if context.settings is not None
                    else pool.submit(_read_page, path, n, dpi, deadline, clock)
                )
                for n, dpi in enumerate(dpis[: limits.pages], 1)
                if isinstance(dpi, int)
            }
            for n, dpi in enumerate(dpis[: limits.pages], 1):
                locator = f"page:{n}"
                ocr, reason = _result(futures.get(n), dpi, context.settings)
                if ocr is None:
                    if reason.startswith("OCR failed"):
                        LOGGER.warning(
                            "Second reading of %s %s: %s", source.source_id, locator, reason
                        )
                    unread.append({"locator": locator, "reason": reason})
                    continue
                entry["pages"].append(
                    _page_result(source, locator, ocr, configured=context.settings is not None)
                )
    unread.sort(key=lambda item: int(item["locator"].removeprefix("page:")))
    limited = Counter(item["reason"] for item in unread if "limit" in item["reason"])
    if limited:
        LOGGER.warning(
            "Second reading of %s left pages unread: %s",
            source.source_id,
            ", ".join(f"{count} by {reason}" for reason, count in sorted(limited.items())),
        )
    return entry


def record(
    pack: preparation.PreparedPack,
    originals: Callable[[str], bytes],
    limits: Limits,
    clock: Callable[[], float] = time.monotonic,
    *,
    settings: OcrSettings | None = None,
) -> dict[str, Any]:
    """The second reading of every PDF source of `pack`; `originals` gives a source's bytes by
    their sha256."""
    deadline = clock() + limits.seconds if settings is not None else None
    readiness = check_ocr(settings) if settings is not None else None
    version = None
    if readiness is not None and readiness.ready:
        version = readiness.tesseract_version or None
    elif readiness is None and shutil.which("tesseract"):
        try:
            version = preparation._tesseract_version()
        except preparation.OCR_ERRORS as error:
            LOGGER.warning("tesseract --version failed: %s", type(error).__name__)
    if deadline is None:
        deadline = clock() + limits.seconds
    context = _ReadContext(limits, deadline, clock, settings, readiness)
    sources = [
        _read_source(
            source,
            originals(source.sha256) if source.status == "ready" else b"",
            context,
        )
        for source in pack.sources
        if source.media_type == "application/pdf" and source.sha256 is not None
    ]
    return {
        "schema": SCHEMA,
        "pack_sha256": pack.content_hash(),
        "tesseract": version,
        "limits": asdict(limits),
        "sources": sources,
    }


def _write_atomic(target: Path, payload: str) -> None:
    tmp_path = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
    fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | flags("O_BINARY"), 0o666)
    try:
        handle = os.fdopen(fd, "w", encoding="utf-8")
    except BaseException:
        os.close(fd)
        tmp_path.unlink(missing_ok=True)
        raise
    try:
        with handle:
            handle.write(payload)
        os.replace(tmp_path, target)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def write(
    destination: Path, limits: Limits | None = None, *, settings: OcrSettings | None = None
) -> None:
    """Write `second-reading.json` beside the `pack.json` of the pack `prepare` wrote to
    `destination`, reading its originals there. A failure is logged and leaves no record: it
    never fails preparation."""
    try:
        pack = preparation.load_pack(destination)
        originals = destination / "originals"
        found = record(
            pack, lambda sha: (originals / sha).read_bytes(), limits or Limits(), settings=settings
        )
        payload = json.dumps(found, indent=2, sort_keys=True) + "\n"
        _write_atomic(destination / SECOND_READING_FILE, payload)
    except (
        OSError,
        RuntimeError,
        PyPdfError,
        DependencyError,
        zlib.error,
        EOFError,
        IndexError,
        ValueError,
        TypeError,
        AttributeError,
        KeyError,
    ) as error:
        LOGGER.warning("Second reading not recorded: %s: %s", type(error).__name__, error)
