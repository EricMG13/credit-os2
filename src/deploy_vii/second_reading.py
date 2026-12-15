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
import re
import shutil
import tempfile
import time
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from deploy_vii import preparation
from deploy_vii.contracts import Source

LOGGER = logging.getLogger(__name__)
SECOND_READING_FILE = "second-reading.json"
SCHEMA = "second-reading/1"
# A figure: digits with thousands commas and one decimal part. "1,003.0" counts as "1003.0".
_FIGURE = re.compile(r"(?<![\d.])\d[\d,]*(?:\.\d+)?")
_ADDED = f"\n\n{preparation.OCR_ADDED_HEADER}\n"


@dataclass(frozen=True)
class Limits:
    """The second reading's own limits, separate from the fallback's `OCR_PAGE_CAP`. A trial
    read 189 pages in 224 seconds four at a time, so the defaults read about 500 pages per
    document; a page left unread is recorded with the limit that stopped it."""

    pages: int = 500  # pages read per document
    seconds: float = 600.0  # per document; a page not started by then is not read
    workers: int = 4  # pages read at once, one pdftoppm and tesseract pair each


def figures(text: str) -> Counter[str]:
    """Every figure in `text`, counted per occurrence, thousands commas removed."""
    return Counter(found.rstrip(",").replace(",", "") for found in _FIGURE.findall(text))


def compare(parser: str, ocr: str) -> dict[str, dict[str, int]]:
    """The figures both readings have, only the parser has and only OCR has, with counts."""
    ours, theirs = figures(parser), figures(ocr)
    return {
        "both": dict(sorted((ours & theirs).items())),
        "parser_only": dict(sorted((ours - theirs).items())),
        "ocr_only": dict(sorted((theirs - ours).items())),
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


def _read_page(
    path: Path, number: int, dpi: int, deadline: float, clock: Callable[[], float]
) -> str:
    """OCR text of one page, or raises; `TimeoutError` when the document's time is spent."""
    if clock() >= deadline:
        raise TimeoutError("time limit reached")
    return preparation._ocr_page(path, number, dpi)


def read_source(
    source: Source,
    raw: bytes,
    limits: Limits,
    clock: Callable[[], float] = time.monotonic,
) -> dict[str, Any]:
    """The second reading of one PDF source."""
    entry: dict[str, Any] = {"source_id": source.source_id, "name": source.name, "pages": []}
    try:
        pages = PdfReader(io.BytesIO(raw)).pages
        dpis = [preparation._dpi(page) for page in pages]
    except (PyPdfError, ValueError, TypeError, AttributeError, KeyError) as error:
        LOGGER.warning("Second reading skipped %s: %s", source.source_id, type(error).__name__)
        entry["not_checked"] = f"PDF not readable: {type(error).__name__}"
        return entry
    locators = [f"page:{n}" for n in range(1, len(dpis) + 1)]
    if not (shutil.which("pdftoppm") and shutil.which("tesseract")):
        LOGGER.warning("Second reading skipped %s: OCR unavailable", source.source_id)
        entry["not_read"] = [
            {"locator": loc, "reason": preparation.OCR_MISSING} for loc in locators
        ]
        return entry
    entry["not_read"] = [
        {"locator": loc, "reason": "page limit reached"} for loc in locators[limits.pages :]
    ]
    deadline = clock() + limits.seconds
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "in.pdf"
        path.write_bytes(raw)
        with ThreadPoolExecutor(max_workers=limits.workers) as pool:
            futures = [
                pool.submit(_read_page, path, n, dpis[n - 1], deadline, clock)
                for n in range(1, min(len(dpis), limits.pages) + 1)
            ]
            for locator, future in zip(locators, futures, strict=False):
                try:
                    ocr = future.result()
                except TimeoutError:
                    entry["not_read"].append({"locator": locator, "reason": "time limit reached"})
                    continue
                except preparation.OCR_ERRORS as error:
                    name = type(error).__name__
                    LOGGER.warning(
                        "Second reading failed for %s %s: %s", source.source_id, locator, name
                    )
                    entry["not_read"].append({"locator": locator, "reason": f"OCR failed: {name}"})
                    continue
                entry["pages"].append(
                    {"locator": locator, **compare(parser_text(source, locator), ocr)}
                )
    entry["not_read"].sort(key=lambda item: int(item["locator"].removeprefix("page:")))
    return entry


def record(
    pack: preparation.PreparedPack,
    originals: Callable[[str], bytes],
    limits: Limits,
    clock: Callable[[], float] = time.monotonic,
) -> dict[str, Any]:
    """The second reading of every PDF source of `pack`; `originals` gives a source's bytes by
    their sha256."""
    version = None
    if shutil.which("tesseract"):
        try:
            version = preparation._tesseract_version()
        except preparation.OCR_ERRORS as error:
            LOGGER.warning("tesseract --version failed: %s", type(error).__name__)
    sources = [
        read_source(source, originals(source.sha256), limits, clock)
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


def write(destination: Path, limits: Limits | None = None) -> None:
    """Write `second-reading.json` beside the `pack.json` of the pack `prepare` wrote to
    `destination`, reading its originals there. A failure is logged and leaves no record: it
    never fails preparation."""
    try:
        pack = preparation.load_pack(destination)
        originals = destination / "originals"
        found = record(pack, lambda sha: (originals / sha).read_bytes(), limits or Limits())
        payload = json.dumps(found, indent=2, sort_keys=True) + "\n"
        (destination / SECOND_READING_FILE).write_text(payload, encoding="utf-8")
    except (OSError, ValueError, RuntimeError) as error:
        LOGGER.warning("Second reading not recorded: %s: %s", type(error).__name__, error)
