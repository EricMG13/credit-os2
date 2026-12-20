"""Private-source figure warning scanner for public IQ turns (spec line 840)."""

from __future__ import annotations

import io
import logging
import re
import sqlite3
import zipfile
import zlib
from pathlib import Path
from typing import Final, NamedTuple

from deploy_workflow import docx_text, html_text, pptx_text
from deploy_workflow.iq import files

MAX_FILES: Final = 50
MAX_EXTRACTED_BYTES: Final = 2 * 1024 * 1024
MAX_TOTAL_BYTES: Final = 20 * 1024 * 1024
FLAG: Final = "private_figure_warning"
_LOG = logging.getLogger(__name__)
_TEXT = frozenset({".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".yaml", ".yml"})
_SUPPORTED = _TEXT | frozenset({".xml", ".log", ".docx", ".pptx", ".html", ".htm"})
_IO_ERR = (files.DamagedFile, EOFError, OSError, UnicodeDecodeError, ValueError)
_PARSE_ERR = (RecursionError, RuntimeError, SyntaxError, zipfile.BadZipFile, zlib.error)
_UNREADABLE = _IO_ERR + _PARSE_ERR
_NUM_RE = re.compile(
    r"(?<![0-9A-Za-z.])(?P<cur>[$€£])?"
    r"(?P<num>(?:[0-9]{1,3}(?:,[0-9]{3}){1,4}|[0-9]{1,15})(?:\.[0-9]{1,12})?)"
    r"(?P<unit>%|bps|mm|bn|[xmb])?(?![0-9A-Za-z]|\.[0-9])",
    re.ASCII | re.IGNORECASE,
)


class WarningResult(NamedTuple):
    matched_count: int
    scan_incomplete: bool


def _figures(text: str) -> frozenset[str]:
    out: set[str] = set()
    for m in _NUM_RE.finditer(text):
        w, sep, f = m.group("num").replace(",", "").partition(".")
        w, f = w.lstrip("0") or "0", f.rstrip("0") if sep else ""
        norm = f"{w}.{f}" if f else w
        if len(norm.replace(".", "").lstrip("0")) >= 2 or m.group("cur") or m.group("unit"):
            out.add(norm)
    return frozenset(out)


def _check_zip(raw: bytes, limit: int) -> None:
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        infos = zf.infolist()
        if len(infos) > 10_000 or sum(max(0, i.file_size) for i in infos) > limit:
            raise ValueError("ZIP expanded size exceeds limit.")
        total = 0
        for info in infos:
            with zf.open(info) as stream:
                while chunk := stream.read(65_536):
                    if (total := total + len(chunk)) > limit:
                        raise ValueError("ZIP expanded size exceeds limit.")


def _extract(suffix: str, raw: bytes, limit: int) -> str:
    if suffix in (".docx", ".pptx"):
        _check_zip(raw, limit)
        text = docx_text.docx_text(raw) if suffix == ".docx" else pptx_text.pptx_text(raw)
    else:
        html = suffix in (".html", ".htm")
        text = html_text.convert_html(raw).text if html else raw.decode("utf-8")
    if len(text.encode("utf-8")) > limit:
        raise ValueError("Extracted text exceeds size limit.")
    return text


def _read_verified(root: Path, stored: files.StoredFile) -> bytes:
    sid, sha = stored.session_id, stored.sha256
    if not files._SESSION_ID.fullmatch(sid) or not files._SHA256.fullmatch(sha):
        raise files.DamagedFile("Invalid stored file identifier.")
    if root.is_symlink():
        raise files.DamagedFile("Files root cannot be a symlink.")
    root_real, fdir = root.resolve(strict=True), root / files.FILES
    parts = (fdir, fdir / sid, fdir / sid / sha)
    tgt = parts[2].resolve(strict=True)
    if any(p.is_symlink() for p in parts) or not tgt.is_relative_to(root_real):
        raise files.DamagedFile("Stored file path invalid or escapes root.")
    return files.stored_bytes(root, stored)


def scan(db: sqlite3.Connection, files_root: Path, owner_id: int, text: str) -> WarningResult:
    """Scan up to 50 latest attached private files of ``owner_id`` for numeric matches."""
    if type(owner_id) is not int or owner_id < 1:
        raise ValueError("owner_id must be a positive integer.")
    if type(text) is not str:
        raise TypeError("text must be a string.")
    if not (targets := _figures(text)):
        return WarningResult(0, False)
    sql = (
        "SELECT f.id, f.session_id, f.name, f.sha256, f.size, f.mark, f.replaces, f.state "
        "FROM files AS f JOIN sessions AS s ON s.id = f.session_id "
        "WHERE s.owner_id = ? AND f.mark = 'private' AND f.state = 'attached' "
        "ORDER BY f.id DESC LIMIT ?"
    )
    rows = db.execute(sql, (owner_id, MAX_FILES + 1)).fetchall()
    incomplete, total_bytes = len(rows) > MAX_FILES, 0
    matched: set[str] = set()
    for row in rows[:MAX_FILES]:
        stored = files._stored(row)
        if (suffix := Path(stored.name).suffix.lower()) not in _SUPPORTED:
            continue
        if total_bytes >= MAX_TOTAL_BYTES:
            incomplete = True
            break
        try:
            raw = _read_verified(files_root, stored)
            body = _extract(suffix, raw, min(MAX_EXTRACTED_BYTES, MAX_TOTAL_BYTES - total_bytes))
        except _UNREADABLE as exc:
            _LOG.warning("IQ private warning skipped unreadable file (%s).", type(exc).__name__)
            incomplete = True
            continue
        total_bytes += len(body.encode("utf-8"))
        matched.update(targets & _figures(body))
    return WarningResult(len(matched), incomplete)
