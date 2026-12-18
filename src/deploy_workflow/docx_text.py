"""A Word document's (.docx) text, for an issuer folder.

Body paragraphs in document order, each table row as its cells joined by `` | ``, tabs and line
breaks kept. A text box is read once (its ``mc:Choice``, else its fallback); a
non-breaking hyphen is ``-``.
Text a tracked change deleted (``w:del``, ``w:moveFrom``) is left out; headers, footers, footnotes
and comments are not read. Standard library only, using a guarded bounded XML parse (supported
ZIP compression, no DTD or entity declaration) and the workbook reader's expanded-size limit.
Nothing in the file is run or followed.
"""

from __future__ import annotations

import io
from collections.abc import Iterator
from xml.etree import ElementTree as ET
from xml.etree.ElementTree import Element
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from deploy_vii.preparation import MAX_EXPANDED_BYTES

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_BOX = "\0"  # marks a text-box paragraph's edges; NUL cannot occur in parsed XML text
_BREAKS = frozenset({f"{W}br", f"{W}cr"})
# Paragraph and run properties hold formatting, including <w:tab> tab stops, never text.
_DELETED = frozenset({f"{W}del", f"{W}moveFrom"})  # tracked-change deletions, read as absent
_PROPERTIES = frozenset({f"{W}pPr", f"{W}rPr"})


def _read_bounded_xml(archive: ZipFile, path: str, limit: int) -> Element:
    if archive.getinfo(path).compress_type not in (ZIP_STORED, ZIP_DEFLATED):
        raise ValueError("unsupported ZIP compression method in document")
    chunks: list[bytes] = []
    total = 0
    with archive.open(path) as stream:
        while total <= limit:
            chunk = stream.read(min(65_536, limit + 1 - total))
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
    if total > limit:
        raise ValueError("expanded document exceeds the extraction limit")
    raw = b"".join(chunks)
    # Reject alternate encodings before the declaration check: UTF-16 NUL bytes
    # must not hide an entity declaration from this boundary.
    text = raw.decode("utf-8-sig", errors="strict")
    if "\x00" in text or "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():
        raise ValueError("DTD/entity declarations are not supported")
    return ET.fromstring(text)


def docx_text(raw: bytes) -> str:
    """The text of the Word document ``raw``; raises on a file that is not one."""
    with ZipFile(io.BytesIO(raw)) as archive:
        infos = archive.infolist()
        if len({info.filename for info in infos}) != len(infos):
            raise ValueError("duplicate ZIP members")
        if sum(info.file_size for info in infos) > MAX_EXPANDED_BYTES:
            raise ValueError("expanded document exceeds the extraction limit")
        if "word/document.xml" not in archive.namelist():
            raise ValueError("the file has no word/document.xml part")
        body = _read_bounded_xml(archive, "word/document.xml", MAX_EXPANDED_BYTES).find(f"{W}body")
    if body is None:
        raise ValueError("the document has no body")
    return "\n".join(_lines(body))


def _through(parent: Element) -> Iterator[Element]:
    """The children of ``parent``, looking through custom-XML and content-control wrappers."""
    for child in parent:
        if child.tag == f"{W}customXml":
            yield from _through(child)
        elif child.tag == f"{W}sdt":
            if (content := child.find(f"{W}sdtContent")) is not None:
                yield from _through(content)
        else:
            yield child


def _lines(parent: Element) -> Iterator[str]:
    for child in _through(parent):
        if child.tag == f"{W}p":
            yield _paragraph(child)
        elif child.tag == f"{W}tbl":
            for row in (r for r in _through(child) if r.tag == f"{W}tr"):
                cells = [c for c in _through(row) if c.tag == f"{W}tc"]
                yield " | ".join(" ".join(_paragraph(p) for p in _paragraphs(c)) for c in cells)


def _paragraphs(node: Element) -> Iterator[Element]:
    """The paragraphs under ``node`` that are not inside another paragraph, in document order
    (a text box's paragraphs are read as part of the paragraph that holds the box)."""
    pending = [iter(node)]
    while pending:
        for child in pending[-1]:
            if child.tag == f"{W}p":
                yield child
            else:
                pending.append(iter(child))
                break
        else:
            pending.pop()


def _paragraph(paragraph: Element) -> str:
    """The paragraph's text. Paragraphs inside its text boxes are joined to the anchor text and to
    each other by one space (none where whitespace is already there), so the host stays one line."""
    parts: list[str] = []
    _collect(paragraph, parts)
    text = ""
    for piece in "".join(parts).split(_BOX):
        if piece:
            joined = text and not (text[-1].isspace() or piece[0].isspace())
            text += (" " if joined else "") + piece
    return text


def _collect(node: Element, parts: list[str]) -> None:
    for child in node:
        if child.tag in _DELETED:
            continue
        if child.tag == f"{W}p":
            parts.append(_BOX)
            _collect(child, parts)
            parts.append(_BOX)
        elif child.tag == f"{W}t":
            parts.append(child.text or "")
        elif child.tag in (f"{W}tab", f"{W}ptab"):  # ptab: absolute-position tab
            parts.append("\t")
        elif child.tag in _BREAKS:
            parts.append("\n")
        elif child.tag == f"{W}noBreakHyphen":
            parts.append("-")  # plain ASCII, as tabs and breaks are plain \t and \n
        elif child.tag == f"{MC}AlternateContent":
            # The Choice is the current rendering, the Fallback a copy of it for old readers.
            chosen = child.find(f"{MC}Choice")
            _collect(chosen if chosen is not None else child, parts)
        elif child.tag not in _PROPERTIES:
            _collect(child, parts)
