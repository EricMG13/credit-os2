"""Private-source figure warning scanner for public IQ turns (spec line 840)."""

from __future__ import annotations

import io
import logging
import posixpath
import re
import sqlite3
import zipfile
import zlib
from pathlib import Path
from typing import Final, NamedTuple

from deploy_workflow import docx_text, html_text, pptx_text
from deploy_workflow.iq import files, view_first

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
    r"(?<![0-9A-Za-z.])(?<![0-9],)(?P<cur>[$€£])?"
    r"(?P<num>(?:[0-9]{1,3}(?:,[0-9]{3}){1,4}|[0-9]{1,15})(?:\.[0-9]{1,12})?)"
    r"(?P<unit>%|bps|bp|mn|mm|bn|[xmbk])?(?![0-9A-Za-z]|\.[0-9]|,[0-9])",
    re.ASCII | re.IGNORECASE,
)
_SLIDE_REL_RE = re.compile(r"^ppt/slides/_rels/[^/]+\.xml\.rels$", re.IGNORECASE)
_REL_TAG_RE = re.compile(r"<[^>]*\bRelationship\b[^>]*>", re.IGNORECASE)
_REL_TARGET_RE = re.compile(r"""\bTarget\s*=\s*["']([^"']+)["']""", re.IGNORECASE)
_REL_TYPE_RE = re.compile(r"""\bType\s*=\s*["']([^"']+)["']""", re.IGNORECASE)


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


def _pptx_ref_bytes(
    rels: list[tuple[str, bytes]], sizes: dict[str, int], expanded: int, limit: int
) -> int:
    shared = 0
    for rels_path, raw_rels in rels:
        base_dir = posixpath.dirname(posixpath.dirname(rels_path))
        for tag_m in _REL_TAG_RE.finditer(raw_rels.decode("utf-8", errors="ignore")):
            tag = tag_m.group(0)
            if (tm := _REL_TARGET_RE.search(tag)) is None:
                continue
            if (ym := _REL_TYPE_RE.search(tag)) is not None and not ym.group(1).lower().endswith(
                ("/notesslide", "/chart")
            ):
                continue
            tgt = tm.group(1)
            joined = tgt.lstrip("/") if tgt.startswith("/") else posixpath.join(base_dir, tgt)
            shared += sizes.get(posixpath.normpath(joined).lower(), 0)
            if expanded + shared > limit:
                raise ValueError("PPTX expanded reference size exceeds limit.")
    return shared


def _check_zip(raw: bytes, limit: int, *, is_pptx: bool = False) -> int:
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        infos = zf.infolist()
        if len(infos) > 10_000 or sum(max(0, i.file_size) for i in infos) > limit:
            raise ValueError("ZIP expanded size exceeds limit.")
        expanded = 0
        sizes: dict[str, int] = {}
        rels: list[tuple[str, bytes]] = []
        for info in infos:
            member = 0
            slide_rel = is_pptx and _SLIDE_REL_RE.fullmatch(info.filename)
            chunks: list[bytes] | None = [] if slide_rel else None
            with zf.open(info) as stream:
                while chunk := stream.read(65_536):
                    member += len(chunk)
                    if (expanded := expanded + len(chunk)) > limit:
                        raise ValueError("ZIP expanded size exceeds limit.")
                    if chunks is not None:
                        chunks.append(chunk)
            sizes[info.filename.lower()] = member
            if chunks is not None:
                rels.append((info.filename, b"".join(chunks)))
    return expanded + (_pptx_ref_bytes(rels, sizes, expanded, limit) if is_pptx else 0)


def _extract(suffix: str, raw: bytes, limit: int) -> tuple[str, int]:
    if suffix in (".docx", ".pptx"):
        checked = _check_zip(raw, limit, is_pptx=suffix == ".pptx")
        text = docx_text.docx_text(raw) if suffix == ".docx" else pptx_text.pptx_text(raw)
    else:
        if len(raw) > limit:
            raise ValueError("File exceeds extracted byte limit.")
        checked, html = len(raw), suffix in (".html", ".htm")
        text = html_text.convert_html(raw).text if html else raw.decode("utf-8")
    body_bytes = len(text.encode("utf-8"))
    if body_bytes > limit:
        raise ValueError("Extracted text exceeds size limit.")
    return text, max(body_bytes, checked)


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
    view_first._pint(owner_id, "owner_id")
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
        if total_bytes >= MAX_TOTAL_BYTES:
            incomplete = True
            break
        stored = files._stored(row)
        if (suffix := Path(stored.name).suffix.lower()) not in _SUPPORTED:
            incomplete = True
            continue
        limit = min(MAX_EXTRACTED_BYTES, MAX_TOTAL_BYTES - total_bytes)
        try:
            raw = _read_verified(files_root, stored)
            body, used_bytes = _extract(suffix, raw, limit)
        except _UNREADABLE as exc:
            _LOG.warning("IQ private warning skipped unreadable file (%s).", type(exc).__name__)
            incomplete = True
            if isinstance(exc, ValueError):
                total_bytes += limit
            continue
        total_bytes += used_bytes
        matched.update(targets & _figures(body))
    return WarningResult(len(matched), incomplete)
