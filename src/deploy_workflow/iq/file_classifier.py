"""Classify attachment text for Research Notes without sending any file data out."""

from __future__ import annotations

import logging
import re
from collections.abc import Iterator
from contextlib import contextmanager
from io import BytesIO
from lzma import LZMAError
from pathlib import Path
from typing import Protocol
from urllib.parse import unquote
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile
from zlib import error as ZlibError

from pypdf import PdfReader
from pypdf.errors import DependencyError, PyPdfError

from deploy_vii import preparation
from deploy_vii.pdf_text import (
    MAX_PDF_BYTES,
    MAX_PDF_PAGES,
    MAX_PDF_TEXT_CHARS,
    pypdf_reader_context,
)
from deploy_vii.preparation import MAX_EXPANDED_BYTES, MAX_MEMBERS, NS, _worksheet_paths
from deploy_workflow import docx_text
from deploy_workflow.storage_core.publications import ScanStatus

type ScanResult = tuple[ScanStatus, tuple[str, ...]]

MNPI_MARKERS = (
    "CONFIDENTIAL",
    "MNPI",
    "MATERIAL NON-PUBLIC",
    "RESTRICTED — DO NOT DISTRIBUTE",
    "RESTRICTED - DO NOT DISTRIBUTE",
    "RESTRICTED – DO NOT DISTRIBUTE",
    "PRIVATE SIDE",
)
_PATTERNS = tuple(
    (marker, re.compile(r"\s+".join(map(re.escape, marker.split())), re.IGNORECASE))
    for marker in MNPI_MARKERS
)
_PLAIN_TEXT = frozenset(
    {".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".yaml", ".yml", ".xml", ".log"}
)
_SCAN_SUFFIXES = _PLAIN_TEXT | {".pdf", ".docx", ".xlsx"}
# Document parsers use several exception types for damaged or unsupported file structures.
DOCUMENT_PARSE_ERRORS = (
    BadZipFile,
    EOFError,
    LookupError,
    LZMAError,
    OSError,
    RuntimeError,
    SyntaxError,
    TypeError,
    ValueError,
    ZlibError,
)
_PDF_ERRORS = (AttributeError, DependencyError, OverflowError, PyPdfError)
_LOG = logging.getLogger(__name__)
_ASCII_LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")


class _XmlElement(Protocol):
    tag: str
    text: str | None

    def get(self, key: str, default: str) -> str: ...
    def iter(self) -> Iterator[_XmlElement]: ...


def _pdf_fragments(data: bytes) -> Iterator[str]:
    with pypdf_reader_context():
        reader = PdfReader(BytesIO(data), strict=True)
    if reader.is_encrypted or not 1 <= len(reader.pages) <= MAX_PDF_PAGES:
        raise ValueError("Encrypted PDF or invalid page count")
    total = 0
    for page in reader.pages:
        stream = page.get_contents()
        content = stream.get_data() if stream is not None else b""
        if len(content) > MAX_PDF_BYTES:
            raise ValueError("PDF page content exceeds the extraction limit")
        text = page.extract_text()
        total += len(text)
        if total > MAX_PDF_TEXT_CHARS:
            raise ValueError("PDF text exceeds the extraction limit")
        yield text
        if content and text.strip() and preparation._visible(text) < preparation.OCR_TEXT_LIMIT:
            get_inherited = getattr(page, "get_inherited", None)
            resources = (
                get_inherited("/Resources") if callable(get_inherited) else page.get("/Resources")
            )
            pixels = preparation._largest_image(preparation._deref(resources), content, set())
            if pixels >= preparation.OCR_IMAGE_PIXELS:
                yield ""  # A small text layer can sit on a page that still needs OCR.


@contextmanager
def checked_ooxml_archive(data: bytes) -> Iterator[ZipFile]:
    """Preflight every member before any OOXML reader decompresses it."""
    if data.count(b"PK\x01\x02") > MAX_MEMBERS:
        raise ValueError("OOXML member count exceeds the extraction limit")
    with ZipFile(BytesIO(data)) as archive:
        infos = archive.infolist()
        names = {name.translate(_ASCII_LOWER) for name in archive.namelist()}
        if len(infos) > MAX_MEMBERS or len(names) != len(infos):
            raise ValueError("OOXML member count exceeds the limit or contains duplicates")
        if sum(info.file_size for info in infos) > MAX_EXPANDED_BYTES:
            raise ValueError("Expanded OOXML exceeds the extraction limit")
        if any(info.compress_type not in (ZIP_STORED, ZIP_DEFLATED) for info in infos):
            raise ValueError("Unsupported OOXML ZIP compression method")
        yield archive


def _xml_fragments(root: _XmlElement) -> Iterator[str]:
    """Read text runs across formatting boundaries, including hidden Word text."""
    runs: list[str] = []
    for node in root.iter():
        tag = node.tag.rpartition("}")[2]
        if tag == "p":
            yield "".join(runs)
            runs.clear()
        elif tag in {"t", "delText", "instrText", "delInstrText"}:
            runs.append(node.text or "")
        elif tag in {"tab", "ptab", "br", "cr"}:
            runs.append(" ")
        elif tag == "noBreakHyphen":
            runs.append("-")
        elif tag == "textpath":
            yield node.get("string", "")
        elif node.text and not node.text.isspace():
            yield node.text
    yield "".join(runs)


def _package_fragments(
    archive: ZipFile, prefixes: tuple[str, ...], budget: preparation.WorkbookBudget
) -> Iterator[str]:
    for name in archive.namelist():
        key = name.translate(_ASCII_LOWER)
        if not key.startswith(prefixes) or not key.endswith(".xml"):
            continue
        mark = budget.live
        root = preparation.xml_part(archive, name, budget)
        if key.startswith("word/"):
            word = root.find(f"{docx_text.W}body") if key == "word/document.xml" else root
            if word is None:
                raise ValueError("The Word document has no body")
            yield from docx_text._lines(word)
            del word
        yield from _xml_fragments(root)
        del root
        budget.release(budget.live - mark)


def _workbook_xml_fragments(archive: ZipFile) -> Iterator[str]:
    budget = preparation.WorkbookBudget()
    workbook_name = "workbook.xml"
    workbook = preparation.xml_part(archive, f"xl/{workbook_name}", budget)
    relationships = preparation.xml_part(archive, f"xl/_rels/{workbook_name}.rels", budget)
    for name in workbook.findall("s:definedNames/s:definedName", NS):
        yield name.get("name", "")
        yield from name.itertext()
    for path in _worksheet_paths(workbook, {item.attrib["Id"]: item for item in relationships}):
        mark = budget.live
        sheet = preparation.xml_part(archive, path, budget)
        yield from (
            text for child in sheet.findall("s:headerFooter/*", NS) for text in child.itertext()
        )
        del sheet
        budget.release(budget.live - mark)
    yield from _package_fragments(archive, ("xl/drawings/", "xl/charts/"), budget)


def _workbook_fragments(data: bytes) -> Iterator[str]:
    with checked_ooxml_archive(data) as archive:
        yield from _workbook_xml_fragments(archive)
    extraction = preparation.xlsx_content(data)
    if not extraction.coverage:
        raise ValueError("Workbook has no readable sheets")
    for sheet in extraction.coverage:
        yield unquote(sheet.locator.removeprefix("sheet:"))
    for span in extraction.spans:
        yield span.text
        if span.note is not None:
            yield span.note
        if span.number_format is not None:
            yield span.number_format


def _docx_fragments(data: bytes) -> Iterator[str]:
    with checked_ooxml_archive(data) as archive:
        if not any(n.translate(_ASCII_LOWER) == "word/document.xml" for n in archive.namelist()):
            raise KeyError("word/document.xml")
        yield from _package_fragments(archive, ("word/",), preparation.WorkbookBudget())


def _fragments(suffix: str, data: bytes) -> Iterator[str]:
    if suffix == ".pdf":
        yield from _pdf_fragments(data)
    elif suffix == ".xlsx":
        yield from _workbook_fragments(data)
    elif suffix == ".docx":
        yield from _docx_fragments(data)
    else:
        yield data.decode("utf-8-sig")


def classify_bytes(name: str, data: bytes) -> ScanResult:
    """Return canonical markers in declaration order, preserving hits after a parse failure."""
    suffix = Path(name).suffix.lower()
    if suffix not in _SCAN_SUFFIXES:
        return "unreadable", ()
    found: set[str] = set()
    status: ScanStatus = "clean"
    try:
        for text in _fragments(suffix, data):
            if suffix == ".pdf" and not text.strip():
                status = "partial_ocr"
            found.update(marker for marker, pattern in _PATTERNS if pattern.search(text))
    except DOCUMENT_PARSE_ERRORS + _PDF_ERRORS as error:
        _LOG.warning("IQ attachment scan could not read the document (%s).", type(error).__name__)
        if not found:
            return "unreadable", ()
    if found:
        return "marker_hit", tuple(marker for marker in MNPI_MARKERS if marker in found)
    return status, ()
