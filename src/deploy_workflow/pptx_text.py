"""A PowerPoint deck's (.pptx) text, for an issuer folder.

Slides are returned in true deck order (``ppt/presentation.xml`` ``p:sldIdLst`` +
``ppt/_rels/presentation.xml.rels``), not ZIP filename order. Each slide includes shape text,
tables (`` | `` separated cells), linked chart titles and cached data tables aligned by
``c:pt/@idx``, and linked speaker notes.

Non-extracted OOXML objects:
- Embedded OLE objects (``p:oleObj``) emit ``[Embedded object not extracted]``.
- Images and SmartArt without text fallbacks are not OCR'd or rendered.
- Formula-only charts without cached values emit ``[Chart: <title> (no cached data)]`` (or
  ``[Chart (no cached data)]`` when untitled).
- Comments, slide-master/layout boilerplate, and external hyperlinks are not followed.

Standard library only (plus ``MAX_EXPANDED_BYTES``): streams every ZIP member in fixed chunks
against a shared expanded-byte budget, validates ZIP paths and ``.rels`` targets against traversal
or external references, bounds XML nesting depth, and refuses DTD/entity declarations.
"""

from __future__ import annotations

import hashlib
import io
import posixpath
import zlib
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from deploy_vii.preparation import MAX_EXPANDED_BYTES

P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"

MAX_ZIP_MEMBERS = 10_000
MAX_SLIDES = 1_000
MAX_XML_DEPTH = 32
MAX_CHART_POINTS = 10_000
MAX_CHART_SERIES = 100
GENERAL_FORMAT = "General"
MAX_CHART_CELLS = 50_000
MAX_MULTI_LVL_DEPTH = 16
MAX_OUTPUT_CHARS = 20_000_000
READ_CHUNK_BYTES = 64 * 1024

_PARA_PROPERTIES = frozenset({f"{A}pPr", f"{A}rPr", f"{A}endParaRPr"})
_SLIDE_SKIP_PH = frozenset({"sldNum"})
_NOTES_SKIP_PH = frozenset({"sldNum", "sldImg"})
_OLE_NOTICE = "[Embedded object not extracted]"
_ALLOWED_ZIP_COMPRESSION = frozenset({ZIP_STORED, ZIP_DEFLATED})


@dataclass(frozen=True)
class SlideText:
    """Extracted text and metadata for a single slide in deck order."""

    number: int
    text: str
    hidden: bool = False


@dataclass(frozen=True)
class _MultiLvlCache:
    """Lazy forward-filled multi-level chart cache."""

    levels: tuple[dict[int, str], ...]
    indices: tuple[int, ...]

    def __bool__(self) -> bool:
        return bool(self.indices)


type _ChartPoints = dict[int, str] | _MultiLvlCache


@dataclass(frozen=True)
class _ChartSeries:
    name: str
    values: _ChartPoints
    number_format: str = GENERAL_FORMAT
    point_formats: dict[int, str] = field(default_factory=dict)


@dataclass(frozen=True)
class _ChartGroup:
    categories: _ChartPoints
    series: list[_ChartSeries]


class _ZipBudget:
    """Streaming ZIP reader enforcing expanded-byte limits and caching rendered parts."""

    def __init__(self, archive: ZipFile) -> None:
        self._archive = archive
        self._by_lower = {info.filename.lower(): info for info in archive.infolist()}
        self._bytes_read = 0
        self._chart_cache: dict[str, list[str]] = {}
        self._notes_cache: dict[str, list[str]] = {}

    def has_member(self, path: str) -> bool:
        return path.lower() in self._by_lower

    def canonical_path(self, path: str) -> str:
        info = self._by_lower.get(path.lower())
        return path if info is None else info.filename

    def read_xml(self, path: str) -> ET.Element:
        info = self._by_lower.get(path.lower())
        if info is None:
            raise ValueError(f"missing ZIP member: {path}")
        raw_part = self._read_member_bytes(info)
        return _decode_xml(raw_part, info.filename)

    def chart_lines(self, path: str, *, char_limit: int | None = None) -> list[str]:
        limit = MAX_OUTPUT_CHARS if char_limit is None else char_limit
        key = path.lower()
        cached = self._chart_cache.get(key)
        if cached is not None:
            if _joined_char_len(cached) > limit:
                raise ValueError("extracted presentation text exceeds limit")
            return cached
        lines = _chart_lines(self.read_xml(path), char_limit=limit)
        self._chart_cache[key] = lines
        return lines

    def notes_lines(self, path: str, *, char_limit: int | None = None) -> list[str]:
        limit = MAX_OUTPUT_CHARS if char_limit is None else char_limit
        key = path.lower()
        cached = self._notes_cache.get(key)
        if cached is not None:
            if _joined_char_len(cached) > limit:
                raise ValueError("extracted presentation text exceeds limit")
            return cached
        lines = _sp_tree_lines(self.read_xml(path), _NOTES_SKIP_PH)
        if _joined_char_len(lines) > limit:
            raise ValueError("extracted presentation text exceeds limit")
        self._notes_cache[key] = lines
        return lines

    def _read_member_bytes(self, info: ZipInfo) -> bytes:
        chunks: list[bytes] = []
        try:
            with self._archive.open(info, "r") as stream:
                while chunk := stream.read(READ_CHUNK_BYTES):
                    self._bytes_read += len(chunk)
                    if self._bytes_read > MAX_EXPANDED_BYTES:
                        raise ValueError("expanded document exceeds the extraction limit")
                    chunks.append(chunk)
        except (zlib.error, EOFError) as exc:
            raise ValueError(f"corrupted ZIP member: {info.filename}") from exc
        return b"".join(chunks)


def _joined_char_len(lines: list[str]) -> int:
    if not lines:
        return 0
    return sum(len(line) for line in lines) + len(lines) - 1


def pptx_slides(raw: bytes) -> list[SlideText]:
    """Return one ``SlideText`` per slide in true deck order; raises on invalid files."""
    with ZipFile(io.BytesIO(raw)) as archive:
        _validate_archive(archive)
        budget = _ZipBudget(archive)
        slide_paths = _slide_targets(budget)
        slides: list[SlideText] = []
        total_chars = 0
        for number, slide_path in enumerate(slide_paths, start=1):
            slide = _extract_slide(budget, slide_path, number, MAX_OUTPUT_CHARS - total_chars)
            total_chars += len(slide.text)
            if total_chars > MAX_OUTPUT_CHARS:
                raise ValueError("extracted presentation text exceeds limit")
            slides.append(slide)
        return slides


def pptx_text(raw: bytes) -> str:
    """Return non-empty slides formatted with ``Slide N`` headers joined by blank lines."""
    blocks: list[str] = []
    for slide in pptx_slides(raw):
        if not slide.text.strip():
            continue
        header = f"Slide {slide.number} [hidden]" if slide.hidden else f"Slide {slide.number}"
        blocks.append(f"{header}\n{slide.text}")
    return "\n\n".join(blocks)


def _validate_archive(archive: ZipFile) -> None:
    infos = archive.infolist()
    if len(infos) > MAX_ZIP_MEMBERS:
        raise ValueError("too many ZIP members")
    for info in infos:
        if info.compress_type not in _ALLOWED_ZIP_COMPRESSION:
            raise ValueError("unsupported ZIP compression method")
        name = info.filename
        if "\\" in name or "\x00" in name or name.startswith("/") or ".." in name.split("/"):
            raise ValueError("unsafe ZIP member path")
    if len({info.filename.lower() for info in infos}) != len(infos):
        raise ValueError("duplicate ZIP members")
    if sum(info.file_size for info in infos) > MAX_EXPANDED_BYTES:
        raise ValueError("expanded document exceeds the extraction limit")


def _decode_xml(raw_part: bytes, path: str) -> ET.Element:
    try:
        text = raw_part.decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError as exc:
        raise ValueError(f"invalid UTF-8 in {path}") from exc
    upper = text.upper()
    if "\x00" in text or "<!DOCTYPE" in upper or "<!ENTITY" in upper:
        raise ValueError("DTD/entity declarations are not supported")
    try:
        return ET.fromstring(text)
    except ET.ParseError as exc:
        raise ValueError(f"invalid XML in {path}") from exc


def _resolve_target(base_dir: str, target: str, target_mode: str | None) -> str:
    if (target_mode or "").strip().lower() == "external":
        raise ValueError("external relationship target is not supported")
    if (
        not target
        or not target.strip()
        or "\\" in target
        or "\x00" in target
        or any(ord(ch) < 32 or ord(ch) == 127 for ch in target)
        or ":" in target.split("/", 1)[0]
    ):
        raise ValueError("unsafe relationship target")
    joined = target.lstrip("/") if target.startswith("/") else posixpath.join(base_dir, target)
    norm = posixpath.normpath(joined)
    if norm in ("", ".", "..") or norm.startswith("../") or not norm.lower().startswith("ppt/"):
        raise ValueError("relationship target escapes ppt/")
    return norm


def _parse_rels(budget: _ZipBudget, rels_path: str) -> list[tuple[str, str, str, str | None]]:
    rels_root = budget.read_xml(rels_path)
    entries: list[tuple[str, str, str, str | None]] = []
    for rel in rels_root.findall(f"{REL}Relationship"):
        rel_id = rel.attrib.get("Id", "")
        rel_type = rel.attrib.get("Type", "")
        target = rel.attrib.get("Target", "")
        target_mode = rel.attrib.get("TargetMode")
        entries.append((rel_id, rel_type, target, target_mode))
    return entries


def _slide_targets(budget: _ZipBudget) -> list[str]:
    if not budget.has_member("ppt/presentation.xml"):
        raise ValueError("not a PowerPoint presentation: missing ppt/presentation.xml")
    pres_root = budget.read_xml("ppt/presentation.xml")
    sld_id_lst = pres_root.find(f"{P}sldIdLst")
    slide_ids = [] if sld_id_lst is None else sld_id_lst.findall(f"{P}sldId")
    if not slide_ids:
        raise ValueError("the presentation has no slides")
    if len(slide_ids) > MAX_SLIDES:
        raise ValueError("presentation exceeds slide limit")
    rels_path = "ppt/_rels/presentation.xml.rels"
    if not budget.has_member(rels_path):
        raise ValueError("missing ppt/_rels/presentation.xml.rels")
    rels_by_id = _index_rels(_parse_rels(budget, rels_path))
    return _resolve_slide_list(budget, slide_ids, rels_by_id)


def _index_rels(
    entries: list[tuple[str, str, str, str | None]],
) -> dict[str, tuple[str, str | None]]:
    indexed: dict[str, tuple[str, str | None]] = {}
    for rel_id, _rel_type, target, target_mode in entries:
        if not rel_id:
            continue
        if rel_id in indexed:
            raise ValueError(f"duplicate relationship id: {rel_id}")
        indexed[rel_id] = (target, target_mode)
    return indexed


def _resolve_slide_list(
    budget: _ZipBudget,
    slide_ids: list[ET.Element],
    rels_by_id: dict[str, tuple[str, str | None]],
) -> list[str]:
    paths: list[str] = []
    seen: set[str] = set()
    for sld_id in slide_ids:
        rel_id = sld_id.attrib.get(f"{R}id")
        if not rel_id or rel_id not in rels_by_id:
            raise ValueError(f"missing slide relationship: {rel_id}")
        target, target_mode = rels_by_id[rel_id]
        slide_path = _resolve_target("ppt", target, target_mode)
        lowered = slide_path.lower()
        if lowered in seen:
            raise ValueError("duplicate slide reference")
        if not budget.has_member(slide_path):
            raise ValueError(f"missing slide part: {slide_path}")
        seen.add(lowered)
        paths.append(budget.canonical_path(slide_path))
    return paths


def _slide_relations(budget: _ZipBudget, slide_path: str) -> tuple[list[str], list[str]]:
    posix_path = PurePosixPath(slide_path)
    base_dir = posix_path.parent.as_posix()
    rels_path = f"{base_dir}/_rels/{posix_path.name}.rels"
    if not budget.has_member(rels_path):
        return [], []
    charts: list[str] = []
    notes: list[str] = []
    for _rel_id, rel_type, target, target_mode in _parse_rels(budget, rels_path):
        if rel_type.endswith("/chart"):
            _append_unique_target(budget, base_dir, target, target_mode, charts)
        elif rel_type.endswith("/notesSlide"):
            _append_unique_target(budget, base_dir, target, target_mode, notes)
    return charts, notes


def _append_unique_target(
    budget: _ZipBudget,
    base_dir: str,
    target: str,
    target_mode: str | None,
    dest: list[str],
) -> None:
    resolved = _resolve_target(base_dir, target, target_mode)
    if not budget.has_member(resolved):
        raise ValueError(f"missing related part: {resolved}")
    canonical = budget.canonical_path(resolved)
    if canonical.lower() not in {item.lower() for item in dest}:
        dest.append(canonical)


def _extract_slide(
    budget: _ZipBudget,
    slide_path: str,
    number: int,
    remaining_chars: int,
) -> SlideText:
    slide_root = budget.read_xml(slide_path)
    hidden = slide_root.attrib.get("show", "1").strip().lower() in {"0", "false"}
    lines = _sp_tree_lines(slide_root, _SLIDE_SKIP_PH)
    used_chars = _joined_char_len(lines)
    if used_chars > remaining_chars:
        raise ValueError("extracted presentation text exceeds limit")
    chart_paths, notes_paths = _slide_relations(budget, slide_path)
    for chart_path in chart_paths:
        sep = 1 if lines else 0
        chart_limit = max(0, remaining_chars - used_chars - sep)
        lines.extend(budget.chart_lines(chart_path, char_limit=chart_limit))
        used_chars = _joined_char_len(lines)
        if used_chars > remaining_chars:
            raise ValueError("extracted presentation text exceeds limit")
    notes_lines: list[str] = []
    notes_used = 0
    sep = 1 if lines else 0
    notes_prefix_len = sep + len("Notes:\n")
    for notes_path in notes_paths:
        note_sep = 1 if notes_lines else 0
        notes_limit = max(
            0, remaining_chars - used_chars - notes_prefix_len - notes_used - note_sep
        )
        part_lines = budget.notes_lines(notes_path, char_limit=notes_limit)
        if not part_lines:
            continue
        notes_used += note_sep + _joined_char_len(part_lines)
        if used_chars + notes_prefix_len + notes_used > remaining_chars:
            raise ValueError("extracted presentation text exceeds limit")
        notes_lines.extend(part_lines)
    if notes_lines:
        lines.append("Notes:\n" + "\n".join(notes_lines))
    return SlideText(number=number, text="\n".join(lines), hidden=hidden)


def _sp_tree_lines(root: ET.Element, skip_placeholders: frozenset[str]) -> list[str]:
    c_sld = root.find(f"{P}cSld")
    if c_sld is None:
        return []
    sp_tree = c_sld.find(f"{P}spTree")
    if sp_tree is None:
        return []
    return _walk_shape_container(sp_tree, 0, skip_placeholders)


def _walk_shape_container(
    container: ET.Element,
    depth: int,
    skip_placeholders: frozenset[str],
) -> list[str]:
    if depth > MAX_XML_DEPTH:
        raise ValueError("XML nesting exceeds depth limit")
    lines: list[str] = []
    for child in container:
        if child.tag == f"{P}sp":
            lines.extend(_shape_lines(child, depth + 1, skip_placeholders))
        elif child.tag == f"{P}grpSp":
            lines.extend(_walk_shape_container(child, depth + 1, skip_placeholders))
        elif child.tag == f"{P}graphicFrame":
            lines.extend(_graphic_frame_lines(child, depth + 1))
        elif child.tag == f"{MC}AlternateContent":
            lines.extend(
                _alternate_content_lines(
                    child,
                    depth + 1,
                    lambda branch, d: _walk_shape_container(branch, d, skip_placeholders),
                )
            )
    return lines


def _shape_lines(shape: ET.Element, depth: int, skip_placeholders: frozenset[str]) -> list[str]:
    ph = shape.find(f"{P}nvSpPr/{P}nvPr/{P}ph")
    if ph is not None and ph.attrib.get("type", "") in skip_placeholders:
        return []
    tx_body = shape.find(f"{P}txBody")
    if tx_body is None:
        tx_body = shape.find(f"{A}txBody")
    if tx_body is None:
        return []
    return _tx_body_lines(tx_body, depth)


def _graphic_frame_lines(frame: ET.Element, depth: int) -> list[str]:
    return _walk_graphic_node(frame, depth)


def _walk_graphic_node(node: ET.Element, depth: int) -> list[str]:
    if depth > MAX_XML_DEPTH:
        raise ValueError("XML nesting exceeds depth limit")
    lines: list[str] = []
    for child in node:
        if child.tag == f"{A}tbl":
            lines.extend(_table_lines(child, depth + 1))
        elif child.tag == f"{P}oleObj":
            lines.append(_OLE_NOTICE)
        elif child.tag == f"{MC}AlternateContent":
            lines.extend(_alternate_content_lines(child, depth + 1, _walk_graphic_node))
        else:
            lines.extend(_walk_graphic_node(child, depth + 1))
    return lines


def _table_lines(tbl: ET.Element, depth: int) -> list[str]:
    rows: list[str] = []
    for tr in tbl.findall(f"{A}tr"):
        cell_texts: list[str] = []
        for tc in tr.findall(f"{A}tc"):
            tx_body = tc.find(f"{A}txBody")
            if tx_body is None:
                tx_body = tc.find(f"{P}txBody")
            cell_lines = _tx_body_lines(tx_body, depth + 1) if tx_body is not None else []
            cell_texts.append(" ".join(cell_lines))
        if any(cell.strip() for cell in cell_texts):
            rows.append(" | ".join(cell_texts))
    return rows


def _tx_body_lines(tx_body: ET.Element, depth: int) -> list[str]:
    if depth > MAX_XML_DEPTH:
        raise ValueError("XML nesting exceeds depth limit")
    lines: list[str] = []
    for child in tx_body:
        if child.tag == f"{A}p":
            text = _paragraph_text(child, depth + 1)
            if text.strip():
                lines.append(text)
        elif child.tag == f"{MC}AlternateContent":
            lines.extend(_alternate_content_lines(child, depth + 1, _tx_body_lines))
    return lines


def _alternate_content_lines(
    alt: ET.Element,
    depth: int,
    extract: Callable[[ET.Element, int], list[str]],
) -> list[str]:
    if depth > MAX_XML_DEPTH:
        raise ValueError("XML nesting exceeds depth limit")
    ole_fallback: list[str] | None = None
    for branch in (*alt.findall(f"{MC}Choice"), *alt.findall(f"{MC}Fallback")):
        lines = extract(branch, depth + 1)
        if any(line.strip() and line != _OLE_NOTICE for line in lines):
            return lines
        if ole_fallback is None and _OLE_NOTICE in lines:
            ole_fallback = lines
    return ole_fallback or []


def _paragraph_text(paragraph: ET.Element, depth: int) -> str:
    parts: list[str] = []
    _collect_paragraph_parts(paragraph, parts, depth)
    return "".join(parts)


def _collect_paragraph_parts(node: ET.Element, parts: list[str], depth: int) -> None:
    if depth > MAX_XML_DEPTH:
        raise ValueError("XML nesting exceeds depth limit")
    for child in node:
        if child.tag == f"{A}t":
            parts.append(child.text or "")
        elif child.tag == f"{A}tab":
            parts.append("\t")
        elif child.tag == f"{A}br":
            parts.append("\n")
        elif child.tag == f"{MC}AlternateContent":
            _collect_alternate_text(child, parts, depth + 1)
        elif child.tag not in _PARA_PROPERTIES:
            _collect_paragraph_parts(child, parts, depth + 1)


def _collect_alternate_text(alt: ET.Element, parts: list[str], depth: int) -> None:
    if depth > MAX_XML_DEPTH:
        raise ValueError("XML nesting exceeds depth limit")
    for branch in (*alt.findall(f"{MC}Choice"), *alt.findall(f"{MC}Fallback")):
        branch_parts: list[str] = []
        _collect_paragraph_parts(branch, branch_parts, depth + 1)
        branch_text = "".join(branch_parts)
        if branch_text.strip():
            parts.append(branch_text)
            return


class _PointCursor:
    """Single-pass monotonic cursor over flat or multi-level chart points."""

    def __init__(self, points: _ChartPoints) -> None:
        if isinstance(points, _MultiLvlCache):
            self._flat: dict[int, str] | None = None
            self._levels = points.levels
            self._indices = points.indices
            self._active = [""] * len(points.levels)
        else:
            self._flat = points
            self._levels = ()
            self._indices = ()
            self._active = []
        self._pos = 0

    def _advance_levels(self, idx: int) -> None:
        for lvl_i in range(1, len(self._levels)):
            if idx in self._levels[lvl_i]:
                self._active[lvl_i] = self._levels[lvl_i][idx]

    def _parts_at(self, idx: int) -> list[str]:
        while self._pos < len(self._indices) and self._indices[self._pos] < idx:
            self._advance_levels(self._indices[self._pos])
            self._pos += 1
        if self._pos >= len(self._indices) or self._indices[self._pos] != idx:
            return []
        self._advance_levels(idx)
        self._pos += 1
        first = self._levels[0].get(idx, "")
        return [part for part in (first, *self._active[1:]) if part]

    def label_at(self, idx: int) -> str:
        if self._flat is not None:
            return self._flat.get(idx, "")
        parts = self._parts_at(idx)
        return " / ".join(parts) if parts else ""

    def label_len_at(self, idx: int) -> int:
        if self._flat is not None:
            return len(self._flat.get(idx, ""))
        parts = self._parts_at(idx)
        return sum(len(part) for part in parts) + 3 * max(len(parts) - 1, 0)


def _point_keys(points: _ChartPoints) -> Iterable[int]:
    return points.indices if isinstance(points, _MultiLvlCache) else points


def _sorted_point_keys(points: _ChartPoints) -> tuple[int, ...]:
    if isinstance(points, _MultiLvlCache):
        return points.indices
    return tuple(sorted(points))


def _points_char_len(points: _ChartPoints) -> int:
    if isinstance(points, _MultiLvlCache):
        cursor = _PointCursor(points)
        return sum(cursor.label_len_at(idx) for idx in points.indices)
    return sum(len(label) for label in points.values())


def _fast_points_equal(a: _ChartPoints, b: _ChartPoints) -> bool:
    if a is b:
        return True
    if isinstance(a, dict) and isinstance(b, dict):
        return a == b
    if isinstance(a, _MultiLvlCache) and isinstance(b, _MultiLvlCache):
        return a == b
    return False


def _points_digest(points: _ChartPoints) -> bytes:
    hasher = hashlib.blake2b(digest_size=16)
    cursor = _PointCursor(points)
    for idx in _sorted_point_keys(points):
        label = cursor.label_at(idx)
        hasher.update(f"{idx}:{len(label)}:".encode("ascii"))
        hasher.update(label.encode("utf-8"))
    return hasher.digest()


def _points_equal(a: _ChartPoints, b: _ChartPoints) -> bool:
    if _fast_points_equal(a, b):
        return True
    keys_a = _sorted_point_keys(a)
    if keys_a != _sorted_point_keys(b):
        return False
    cursor_a = _PointCursor(a)
    cursor_b = _PointCursor(b)
    return all(cursor_a.label_at(idx) == cursor_b.label_at(idx) for idx in keys_a)


def _measure_chart_chars(
    header: str,
    group_tables: list[tuple[_ChartGroup, list[int]]],
    char_limit: int,
) -> None:
    emitted_chars = len(header)
    if emitted_chars > char_limit:
        raise ValueError("extracted presentation text exceeds limit")
    for group, indices in group_tables:
        sep_len = 3 * len(group.series)
        header_len = len("Category") + sum(len(_series_header(s)) for s in group.series) + sep_len
        emitted_chars += 1 + header_len
        if emitted_chars > char_limit:
            raise ValueError("extracted presentation text exceeds limit")
        cat_cursor = _PointCursor(group.categories)
        val_cursors = [_PointCursor(s.values) for s in group.series]
        for idx in indices:
            row_len = (
                cat_cursor.label_len_at(idx)
                + sum(
                    cursor.label_len_at(idx) + len(_point_format_note(s, idx))
                    for s, cursor in zip(group.series, val_cursors, strict=True)
                )
                + sep_len
            )
            emitted_chars += 1 + row_len
            if emitted_chars > char_limit:
                raise ValueError("extracted presentation text exceeds limit")


def _series_header(series: _ChartSeries) -> str:
    if series.number_format == GENERAL_FORMAT:
        return series.name
    return f"{series.name} (format {series.number_format})"


def _point_format_note(series: _ChartSeries, idx: int) -> str:
    point_format = series.point_formats.get(idx)
    if point_format is None or point_format == series.number_format:
        return ""
    return f" (format {point_format})"


def _render_chart_lines(
    header: str,
    group_tables: list[tuple[_ChartGroup, list[int]]],
) -> list[str]:
    """Render the chart header and one `Category | series...` table per group.

    Cached values are kept exactly as stored. A series whose number format is
    not `General` states it in its column header (`EBITDA margin (format 0.0%)`);
    a point whose own format differs from its series format states it after the
    value (`0.5 (format 0.00)`). The value-axis title, if any, is on the chart
    header (`[Chart: Margin; value axis: GBP millions]`).
    """
    lines = [header]
    for group, indices in group_tables:
        header_row = ["Category", *(_series_header(s) for s in group.series)]
        lines.append(" | ".join(header_row))
        cat_cursor = _PointCursor(group.categories)
        val_cursors = [_PointCursor(s.values) for s in group.series]
        for idx in indices:
            row = [
                cat_cursor.label_at(idx),
                *(
                    cursor.label_at(idx) + _point_format_note(s, idx)
                    for s, cursor in zip(group.series, val_cursors, strict=True)
                ),
            ]
            lines.append(" | ".join(row))
    return lines


def _chart_lines(chart_root: ET.Element, *, char_limit: int | None = None) -> list[str]:
    limit = MAX_OUTPUT_CHARS if char_limit is None else char_limit
    chart_el = chart_root if chart_root.tag == f"{C}chart" else chart_root.find(f"{C}chart")
    if chart_el is None:
        return []
    title = _chart_title(chart_el)
    extracted: list[tuple[_ChartSeries, _ChartPoints]] = []
    for index, ser in enumerate(chart_el.iter(f"{C}ser"), start=1):
        if index > MAX_CHART_SERIES:
            raise ValueError("chart exceeds series limit")
        extracted.append(_extract_series(ser, index))
    if not extracted or not any(series.values for series, _ in extracted):
        no_data = f"[Chart: {title} (no cached data)]" if title else "[Chart (no cached data)]"
        if len(no_data) > limit:
            raise ValueError("extracted presentation text exceeds limit")
        return [no_data]
    groups = _group_chart_series(extracted, char_limit=limit)
    group_tables = [
        (
            group,
            sorted(
                set(_point_keys(group.categories)).union(
                    *(_point_keys(s.values) for s in group.series)
                )
            ),
        )
        for group in groups
    ]
    total_cells = sum(len(indices) * len(group.series) for group, indices in group_tables)
    if total_cells > MAX_CHART_CELLS:
        raise ValueError("chart exceeds cell limit")
    axis = _value_axis_title(chart_el)
    parts = [f"Chart: {title}" if title else "Chart"]
    if axis:
        parts.append(f"value axis: {axis}")
    header = f"[{'; '.join(parts)}]"
    _measure_chart_chars(header, group_tables, limit)
    return _render_chart_lines(header, group_tables)


def _find_matching_group(
    bucket: list[_ChartGroup],
    ser_cats: _ChartPoints,
    digests: dict[int, bytes],
) -> _ChartGroup | None:
    for group in bucket:
        if _fast_points_equal(group.categories, ser_cats):
            return group
    ser_digest: bytes | None = None
    for group in bucket:
        group_digest = digests.get(id(group))
        if group_digest is None:
            group_digest = _points_digest(group.categories)
            digests[id(group)] = group_digest
        if ser_digest is None:
            ser_digest = _points_digest(ser_cats)
        if group_digest == ser_digest and _points_equal(group.categories, ser_cats):
            return group
    return None


def _group_chart_series(
    extracted: list[tuple[_ChartSeries, _ChartPoints]],
    *,
    char_limit: int,
) -> list[_ChartGroup]:
    groups: list[_ChartGroup] = []
    ungrouped: list[_ChartSeries] = []
    buckets: dict[tuple[tuple[int, ...], int], list[_ChartGroup]] = {}
    digests: dict[int, bytes] = {}
    cat_chars_used = 0
    for series, ser_cats in extracted:
        if not ser_cats:
            if groups:
                groups[0].series.append(series)
            else:
                ungrouped.append(series)
            continue
        cat_chars = _points_char_len(ser_cats)
        if cat_chars > char_limit:
            raise ValueError("extracted presentation text exceeds limit")
        bucket_key = (_sorted_point_keys(ser_cats), cat_chars)
        bucket = buckets.get(bucket_key)
        matched = _find_matching_group(bucket, ser_cats, digests) if bucket is not None else None
        if matched is not None:
            matched.series.append(series)
            continue
        cat_chars_used += cat_chars
        if cat_chars_used > char_limit:
            raise ValueError("extracted presentation text exceeds limit")
        new_series = [*ungrouped, series] if not groups else [series]
        ungrouped.clear()
        group = _ChartGroup(categories=ser_cats, series=new_series)
        groups.append(group)
        buckets.setdefault(bucket_key, []).append(group)
    if not groups and ungrouped:
        groups.append(_ChartGroup(categories={}, series=ungrouped))
    return groups


def _value_axis_title(chart_el: ET.Element) -> str:
    titles = []
    for axis in chart_el.iter(f"{C}valAx"):
        text = _title_text(axis.find(f"{C}title"))
        if text:
            titles.append(text)
    return " / ".join(titles)


def _chart_title(chart_el: ET.Element) -> str:
    return _title_text(chart_el.find(f"{C}title"))


def _title_text(title_el: ET.Element | None) -> str:
    if title_el is None:
        return ""
    rich = title_el.find(f"{C}tx/{C}rich")
    if rich is not None:
        return " ".join(part.strip() for part in _tx_body_lines(rich, 0) if part.strip())
    str_vals = title_el.findall(f"{C}tx/{C}strRef/{C}strCache/{C}pt/{C}v")
    if str_vals:
        return " ".join((v.text or "").strip() for v in str_vals if (v.text or "").strip())
    direct_v = title_el.find(f"{C}tx/{C}v")
    return direct_v.text.strip() if direct_v is not None and direct_v.text else ""


def _extract_series(ser: ET.Element, index: int) -> tuple[_ChartSeries, _ChartPoints]:
    name = _series_name(ser, index)
    cat_el = ser.find(f"{C}cat")
    if cat_el is None:
        cat_el = ser.find(f"{C}xVal")
    val_el = ser.find(f"{C}val")
    if val_el is None:
        val_el = ser.find(f"{C}yVal")
    number_format, point_formats = _chart_formats(val_el)
    return (
        _ChartSeries(
            name=name,
            values=_extract_chart_points(val_el),
            number_format=number_format,
            point_formats=point_formats,
        ),
        _extract_chart_points(cat_el),
    )


def _chart_formats(container: ET.Element | None) -> tuple[str, dict[int, str]]:
    """Return the numCache/numLit formatCode and per-point formatCode overrides."""
    if container is None:
        return GENERAL_FORMAT, {}
    for path in (f"{C}numRef/{C}numCache", f"{C}numLit"):
        cache = container.find(path)
        if cache is None:
            continue
        code_el = cache.find(f"{C}formatCode")
        code = (code_el.text or "").strip() if code_el is not None else ""
        series_format = code or GENERAL_FORMAT
        overrides = {}
        for pt in cache.findall(f"{C}pt"):
            point_code = pt.attrib.get("formatCode", "").strip()
            if point_code:
                overrides[_parse_pt_idx(pt.attrib.get("idx"))] = point_code
        return series_format, overrides
    return GENERAL_FORMAT, {}


def _series_name(ser: ET.Element, index: int) -> str:
    tx = ser.find(f"{C}tx")
    if tx is None:
        return f"Series {index}"
    direct_v = tx.find(f"{C}v")
    if direct_v is not None and direct_v.text and direct_v.text.strip():
        return direct_v.text.strip()
    cached = [
        (v.text or "").strip()
        for v in tx.findall(f"{C}strRef/{C}strCache/{C}pt/{C}v")
        if (v.text or "").strip()
    ]
    return " ".join(cached) if cached else f"Series {index}"


def _extract_chart_points(container: ET.Element | None) -> _ChartPoints:
    if container is None:
        return {}
    for path in (
        f"{C}strRef/{C}strCache",
        f"{C}numRef/{C}numCache",
        f"{C}strLit",
        f"{C}numLit",
    ):
        cache = container.find(path)
        if cache is not None:
            return _parse_pt_cache(cache)
    multi = container.find(f"{C}multiLvlStrRef/{C}multiLvlStrCache")
    if multi is not None:
        return _parse_multi_lvl_cache(multi)
    return {}


def _parse_pt_cache(cache: ET.Element) -> dict[int, str]:
    points: dict[int, str] = {}
    for pt in cache.findall(f"{C}pt"):
        idx = _parse_pt_idx(pt.attrib.get("idx"))
        if idx in points:
            raise ValueError("duplicate chart point index")
        v = pt.find(f"{C}v")
        points[idx] = "" if v is None or v.text is None else v.text
    return points


def _parse_multi_lvl_cache(cache: ET.Element) -> _ChartPoints:
    lvl_elements = cache.findall(f"{C}lvl")
    if len(lvl_elements) > MAX_MULTI_LVL_DEPTH:
        raise ValueError("chart multi-level category exceeds depth limit")
    if not lvl_elements:
        return {}
    levels = tuple(_parse_pt_cache(lvl) for lvl in lvl_elements)
    all_indices = tuple(sorted(set().union(*levels)))
    if not all_indices:
        return {}
    return _MultiLvlCache(levels=levels, indices=all_indices)


def _parse_pt_idx(raw_idx: str | None) -> int:
    if raw_idx is None:
        raise ValueError("chart point missing idx attribute")
    try:
        idx = int(raw_idx)
    except ValueError as exc:
        raise ValueError(f"invalid chart point idx: {raw_idx!r}") from exc
    if idx < 0 or idx > MAX_CHART_POINTS:
        raise ValueError(f"chart point idx out of bounds: {idx}")
    return idx
