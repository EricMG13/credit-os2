"""The selected methods' own scripts, run by Python on a module's returned handoff.

The methods ship calculators (`skills/<skill>/scripts/*.py`) that the model cannot run in this
transport (TRANSPORT_RULES). After a module answers, Python runs the registered script on the
inputs the handoff's own registers state and compares the script's result with the figure the
handoff states. Owner, 2026-11-15: "wire the scripts in as checks".

Loading: a script runs only from bytes whose sha256 is the one `manifest.json` registers for its
archive path (the shared `cp_tables.py` and `validate_handoff.py` it imports by name included);
other bytes are refused. The verified bytes are compiled in memory, so no bytecode is written
into the archive, and `sys.path`, `sys.modules` and `sys.dont_write_bytecode` are restored after.

Comparison: a stated figure agrees when it is within one unit of its last displayed decimal place
of the script's result (or of the script's own rounding, if coarser); currency and scale are read
from the register and must match before anything is compared. A missing input is "not checked"
with the input named, never zero; a figure the handoff does not state is not a finding. Only a
disagreement is an acceptance issue (it names the register, row, both values and the formula);
anything the check cannot read, and any failure inside a script, is "not checked" with its
reason, so a script can never crash or block a run.
"""

import hashlib
import json
import logging
import re
import sys
import threading
import types
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from functools import cache, partial
from pathlib import Path
from typing import Any, Literal

from deploy_workflow.owners.cpos_launch_methods import judged_instruction_contains
from deploy_workflow.platform_io import runtime_asset_path
from deploy_workflow.prose_checks import ISO_4217

_LOG = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
ARCHIVE = "docs/reuse/selected-methods/"
MANIFEST = ARCHIVE + "manifest.json"
SHARED = ARCHIVE + "scripts/"
# Imported by name by every calculator, in load order: cp_tables imports validate_handoff.
SHARED_MODULES = ("validate_handoff", "cp_tables")
LIQUIDITY_BRIDGE = ARCHIVE + "skills/cp-2d-liquidity-cash-flow-bridge/scripts/liquidity_bridge.py"
FUNDING_GAP = ARCHIVE + "skills/cp-3c-refinancing-lme-risk/scripts/funding_gap.py"
RECORD_KIND = "method-script-checks/1"
RECORD_SUFFIX = ".method-checks.json"  # beside a request folder's `<attempt>.review.json`

# `contradicted`: two stated inputs contradict each other and the script refuses them, so nothing
# is recomputed; an acceptance issue like a disagreement (owner, 2026-11-15, CP-2E's hedged debt
# above gross: "approved"). Every other refusal is "not checked".
# `missing`: a table the module is asked for is absent, with no statement in its place (owner,
# 2026-11-15, CP-3's recovery waterfall: "yes"); sent back. Every other gap is "not checked".
# `noted`: a finding recorded and not sent back (a placeholder in a column the method calls
# critical, a register shorter than the method's minimum): in this transport an explicit gap is the
# required answer for missing evidence, so such a cell classifies the run, it does not refuse it.
Status = Literal[
    "agreed", "present", "disagreed", "not checked", "contradicted", "missing", "noted"
]
SENT_BACK = ("disagreed", "contradicted", "missing")
# The handoffs a module was sent, by module id, as text: a check may read what it copied from.
Upstream = Mapping[str, str]


class ScriptRefused(ValueError):
    """A script, or a module it imports, is not registered or its bytes are not the registered."""


@dataclass(frozen=True)
class Outcome:
    """One figure's check: the script that recomputed it, where the handoff states it, and what
    came of it. ``reason`` is the formula in words for a disagreement and the cause for a figure
    not checked. ``recomputed_label`` is the script's result when it is a name, not a figure (a
    fulcrum class)."""

    module: str
    script: str
    figure: str
    register: str
    row: str
    status: Status
    stated: str | None = None
    recomputed: float | None = None
    tolerance: float | None = None
    unit: str | None = None
    reason: str = ""
    recomputed_label: str | None = None


@dataclass(frozen=True)
class Loaded:
    """A registered script, executed from its verified bytes, and the `cp_tables` it imported."""

    script: types.ModuleType
    tables: types.ModuleType
    sha256: str


# --- loading ------------------------------------------------------------------------------------

_LOCK = threading.Lock()


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def registered(root: Path | None = None) -> dict[str, str]:
    """The sha256 `manifest.json` registers for each archive path."""
    manifest = runtime_asset_path(MANIFEST, root=ROOT if root is None else root)
    return read_manifest(manifest)


def read_manifest(manifest: Path) -> dict[str, str]:
    """Read the path-to-digest mapping from a selected method manifest."""
    data = json.loads(manifest.read_text(encoding="utf-8"))
    return {entry["archive_path"]: entry["sha256"] for entry in data["files"]}


def _verified_source(root: Path, path: str, hashes: dict[str, str]) -> tuple[Path, bytes]:
    if path not in hashes:
        raise ScriptRefused(f"{path} is not registered in {MANIFEST}")
    source = runtime_asset_path(path, root=root)
    raw = source.read_bytes()
    if _sha(raw) != hashes[path]:
        raise ScriptRefused(f"{path}: its bytes are not the registered ones ({hashes[path][:12]})")
    return source, raw


def _verified(root: Path, path: str, hashes: dict[str, str]) -> bytes:
    return _verified_source(root, path, hashes)[1]


@contextmanager
def _isolated(names: tuple[str, ...]) -> Iterator[None]:
    """Restore the import state a script changes: `sys.path` (each script puts its own folder
    first), the named `sys.modules` entries and `sys.dont_write_bytecode`."""
    path, bytecode = list(sys.path), sys.dont_write_bytecode
    held = {name: sys.modules.get(name) for name in names}
    sys.dont_write_bytecode = True
    try:
        yield
    finally:
        sys.path[:] = path
        sys.dont_write_bytecode = bytecode
        for name, module in held.items():
            if module is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module


def _execute(name: str, file: Path, raw: bytes) -> types.ModuleType:
    module = types.ModuleType(name)
    module.__file__ = str(file)
    sys.modules[name] = module  # a dataclass in the script looks its module up while executing
    exec(compile(raw, str(file), "exec", dont_inherit=True), module.__dict__)  # noqa: S102
    return module


def load(path: str, root: Path | None = None) -> Loaded:
    """Execute the registered script at ``path`` (an archive path) from its verified bytes, with
    the shared modules it imports by name; refuse any file whose bytes are not registered."""
    root = ROOT if root is None else root
    hashes = registered(root)
    shared = {name: _verified_source(root, f"{SHARED}{name}.py", hashes) for name in SHARED_MODULES}
    source, own = _verified_source(root, path, hashes)
    name = f"_method_script_{Path(path).stem}"
    with _LOCK, _isolated((*SHARED_MODULES, name)):
        modules = {n: _execute(n, *verified) for n, verified in shared.items()}
        script = _execute(name, source, own)
    return Loaded(script, modules["cp_tables"], _sha(own))


_load_cached = cache(load)


def _loaded(path: str) -> Loaded:
    return _load_cached(path, ROOT)


# --- reading a register -------------------------------------------------------------------------

_HEADING = re.compile(r"^#{1,6}\s")
_FENCE = re.compile(r"^\s*(```|~~~)")
_TABLE_TAG = re.compile(r"^\s*<!-- table-id: ")
_SEPARATOR = re.compile(r":?-{3,}:?")
Table = tuple[list[str], list[list[str]]]


def _plain(cell: str) -> str:
    return re.sub(r"[*`]", "", cell).strip()


def is_gap_cell(cell: str, *, extra: tuple[str, ...] = ()) -> bool:
    """Whether a cell starts with a gap marker or consists only of dashes or whitespace."""
    text = re.sub(r"[*_`]", "", cell).strip()
    words = (
        r"none|n/a|n\.a\.?+|not (?:applicable|supplied|stated|available|established)"
        r"|insufficient information"
    )
    marker = "(?:" + "|".join((words, *map(re.escape, extra))) + ")"
    bracketed = re.match(rf"\[\s*{marker}\s*\]|\(\s*{marker}\s*\)", text, re.IGNORECASE)
    if bracketed is not None:
        return re.match(r"\w", text[bracketed.end() :]) is None
    if text[:1] + text[-1:] in ("[]", "()"):
        text = text[1:-1].strip()
    return re.match(rf"{marker}(?!\w)|[-–—]*$", text, re.IGNORECASE) is not None


def _cells(line: str, *, plain: bool = True) -> list[str]:
    body = line.strip().removeprefix("|").removesuffix("|")
    cells = [c.strip() for c in re.split(r"(?<!\\)\|", body)]
    return [_plain(c) for c in cells] if plain else cells


def _unfenced(text: str) -> list[str]:
    lines, fenced = [], False
    for line in text.splitlines():
        if _FENCE.match(line):
            fenced = not fenced
            line = ""
        lines.append("" if fenced else line)
    return lines


def _register_start(ident: str) -> re.Pattern[str]:
    """A register's heading starts with its id (after an optional `1.`, the id may be in bold or
    backticks), or a `<!-- table-id: ... -->` tag ends with it: the launcher's `_has_register`."""
    wrap = r"(?:\*\*|`)?"
    heading = rf"#{{2,6}} (?:\d+[.)] )?{wrap}{re.escape(ident)}{wrap}(?!\w|\.\d)"
    tag = rf"<!-- table-id: (?:\S*\.)?{re.escape(ident)} -->\s*$"
    return re.compile(rf"^(?:{heading}|{tag})")


def launcher_register_start(ident: str) -> re.Pattern[str]:
    """Match the launcher's register headings (including lists of ids) and table-id tags."""
    wrap = r"(?:\*\*|`)?"
    identifier = r"(?:[A-Z]+\d\w*(?:\.\w+)*|[A-Z][A-Za-z]*(?:\.\w+)+|[a-z]+(?:_[a-z]+)+)"
    lead = rf"{wrap}{identifier}{wrap}(?:\s*[,&/]\s*|\s+and\s+)"
    heading = rf"^#{{2,6}} (?:\d+[.)] )?(?:{lead})*{wrap}{re.escape(ident)}(?!\w|\.\w)"
    tag = rf"^<!-- table-id: (?:\S*\.)?{re.escape(ident)} -->\s*$"
    return re.compile(rf"{tag}|{heading}", re.MULTILINE)


def _continues(lines: list[str], end: int, columns: int) -> bool:
    """Whether the register goes on after the table that ends before line ``end``: a pipe-less
    row with the table's cells, or, after blank lines, more pipe rows (a new header and separator
    start another table; a heading or tag ends the register)."""
    first = lines[end] if end < len(lines) else ""
    if first.strip():
        plain = not (_HEADING.match(first) or _TABLE_TAG.match(first))
        return plain and len(re.split(r"(?<!\\)\|", first)) >= columns
    at = next((i for i in range(end, len(lines)) if lines[i].strip()), len(lines))
    if at >= len(lines) or not lines[at].lstrip().startswith("|"):
        return False
    under = _cells(lines[at + 1]) if at + 1 < len(lines) else []
    return not (under and all(_SEPARATOR.fullmatch(c) for c in under))  # a header starts a table


def _table_after(
    lines: list[str],
    start: int,
    name: str,
    *,
    raw_cells: bool = False,
    own: re.Pattern[str] | None = None,
) -> Table | str:
    """The first pipe table after line ``start`` and before the next heading or the next
    `<!-- table-id: ... -->` tag (a tag ``own`` matches is the register's own, not a boundary).
    A table the register goes on with after a blank line, or in a row with no leading pipe, is
    not read."""
    at = None
    for i in range(start + 1, len(lines)):
        line = lines[i]
        if line.lstrip().startswith("|"):
            at = i
            break
        if _HEADING.match(line) or (
            _TABLE_TAG.match(line) and (own is None or own.match(line) is None)
        ):
            break
    if at is None:
        return f"{name} has no table"
    header = _cells(lines[at], plain=not raw_cells)
    separator = _cells(lines[at + 1], plain=not raw_cells) if at + 1 < len(lines) else []
    if not separator or not all(_SEPARATOR.fullmatch(c) for c in separator):
        return f"{name}'s table has no separator row under its header"
    rows: list[list[str]] = []
    end = at + 2
    while end < len(lines) and lines[end].lstrip().startswith("|"):
        rows.append(_cells(lines[end], plain=not raw_cells))
        if len(rows[-1]) != len(header):
            return f"{name}'s table has a row of {len(rows[-1])} cells under {len(header)} columns"
        end += 1
    if _continues(lines, end, len(header)):
        return f"{name}'s table continues after a blank line or in a row with no leading pipe"
    return header, rows


def _one_start_each(lines: list[str], starts: list[int]) -> list[int]:
    """A register's heading and its `<!-- table-id: ... -->` tag, with no table or other heading
    between them, are one start (the heading's, whichever comes first, so the table is looked for
    after it); a start after a table, a heading, or another start of the same kind is another."""
    kept: list[int] = []
    paired = False
    for at in starts:
        between = lines[kept[-1] + 1 : at] if kept else []
        if (
            kept
            and not paired
            and bool(_HEADING.match(lines[kept[-1]])) != bool(_HEADING.match(lines[at]))
            and not any(_HEADING.match(x) or x.lstrip().startswith("|") for x in between)
        ):
            if _HEADING.match(lines[at]):
                kept[-1] = at
            paired = True
            continue
        kept.append(at)
        paired = False
    return kept


def register_table(
    text: str, ident: str, *, raw_cells: bool = False, start_pattern: re.Pattern[str] | None = None
) -> Table | str:
    """The table of the register ``ident`` (a method id such as `T2E.5`), or why it is not read."""
    lines = _unfenced(text)
    pattern = _register_start(ident) if start_pattern is None else start_pattern
    found = _one_start_each(lines, [i for i, line in enumerate(lines) if pattern.match(line)])
    if not found:
        return f"the handoff has no {ident} register"
    if len(found) > 1:
        return f"the handoff has {len(found)} {ident} registers"
    start = found[0]
    if start_pattern is not None and lines[start].startswith("<!-- table-id: "):
        # A tag directly above a heading can identify the register when the title omits its id.
        following = next((i for i in range(start + 1, len(lines)) if lines[i].strip()), start)
        if _HEADING.match(lines[following]):
            start = following
    return _table_after(lines, start, ident, raw_cells=raw_cells, own=pattern)


def register_table_lines(text: str, ident: str) -> list[str]:
    """The pipe lines of the one table the register ``ident`` starts, read or not; empty when
    the register is absent, repeated or has no table before the next heading."""
    lines = _unfenced(text)
    pattern = _register_start(ident)
    found = _one_start_each(lines, [i for i, line in enumerate(lines) if pattern.match(line)])
    if len(found) != 1:
        return []
    rest = lines[found[0] + 1 :]
    at = next((i for i, line in enumerate(rest) if line.lstrip().startswith("|")), None)
    if at is None or any(_HEADING.match(line) for line in rest[:at]):
        return []
    table: list[str] = []
    for line in rest[at:]:
        if not line.lstrip().startswith("|"):
            break
        table.append(line)
    return table


def heading_table(text: str, heading: str, *, raw_cells: bool = False) -> Table | str:
    """The table under the `###` (or deeper) heading named exactly ``heading``, or why not."""
    lines = _unfenced(text)
    want = heading.casefold()
    found = [i for i, line in enumerate(lines) if _heading_name(line) == want]
    if len(found) != 1:
        count = "no" if not found else str(len(found))
        return f"the handoff has {count} `### {heading}` table{'s' if found else ''}"
    return _table_after(lines, found[0], f"`### {heading}`", raw_cells=raw_cells)


def _heading_name(line: str) -> str | None:
    match = re.match(r"^#{3,6}\s+(.*?)\s*#*\s*$", line)
    return _plain(match[1]).casefold() if match else None


def _label(cell: str) -> str:
    """A row label as compared: case, spacing, hyphens and the -isation spelling ignored."""
    text = _plain(cell).casefold().replace("amortisation", "amortization")
    text = re.sub(r"\s*/\s*", "/", text.replace("-", " "))
    return re.sub(r"\s+", " ", text).strip(" :")


def _columns(table: Table, wanted: tuple[str, ...], name: str) -> dict[str, int] | str:
    header = [_label(c) for c in table[0]]
    missing = [w for w in wanted if _label(w) not in header]
    if missing:
        return f"{name} has no {', '.join(f'`{m}`' for m in missing)} column"
    return {w: header.index(_label(w)) for w in wanted}


# --- reading a figure ---------------------------------------------------------------------------

_SCALES = {
    "m": "m",
    "mn": "m",
    "mm": "m",
    "million": "m",
    "millions": "m",
    "bn": "bn",
    "billion": "bn",
    "billions": "bn",
    "k": "k",
    "thousand": "k",
    "thousands": "k",
    "units": "units",
    "unit": "units",
}
_SYMBOLS = {"us$": "USD", "€": "EUR", "£": "GBP"}


# A cell that states a gap instead of a figure, by its first words: one vocabulary for every check.
GAP_WORDS = (
    *("not supplied", "not provided", "not available", "not disclosed"),
    *("[insufficient information]", "insufficient"),
)


# A null word followed by its explanation: `N/A (zero base)`, `n/a: no sales`, `not applicable - x`.
_NULL_EXPLAINED = re.compile(r"(?:n/a|na|not applicable)\s*(?:[:(,;\-—–])")


def blank(cell: str, tables: types.ModuleType) -> bool:
    """A cell that states no figure: the transport's `Not supplied: <reason>`, the method's
    `[Insufficient Information]` and the script's own null words, bare or with their explanation
    (`N/A (zero base)`). Never a zero."""
    text = _plain(cell).casefold()
    return (
        text.startswith(GAP_WORDS)
        or bool(tables.is_null(text))
        or _NULL_EXPLAINED.match(text) is not None
    )


NOT_MEANINGFUL = ("not calculable", "not meaningful", "n.m.", "n/m", "nm", "n.c.")


def said_none(cell: str | None) -> bool:
    """A cell that says there is no figure to compute: one of the null words (`Not Calculable`,
    `Not meaningful`, `n.m.`), alone or followed by its explanation (`Not meaningful (negative
    EBITDA)`, `Not calculable: no sales`). One vocabulary for every check."""
    text = _plain(cell or "").casefold()
    return any(re.match(rf"{re.escape(w)}(?:$|[\s:(,;\-—–])", text) for w in NOT_MEANINGFUL)


def figure(cell: str, tables: types.ModuleType, suffix: str = "") -> tuple[float, int] | str:
    """The cell as the script's own `parse_figure` reads it, with its displayed decimal places;
    ``suffix`` is a unit word the cell may end with (`months`, `years`)."""
    text = _plain(cell)
    if suffix:
        text = re.sub(rf"\s*{suffix}s?\.?$", "", text, flags=re.IGNORECASE)
    try:
        value = tables.parse_figure(text)
    except ValueError as error:
        return f"`{cell}` is not a figure ({error})"
    if value is None:
        return f"`{cell}` states no figure"
    digits = re.sub(r"[^0-9.,]", "", text)
    decimal = max(digits.rfind("."), digits.rfind(",") if "." in digits else -1)
    return float(value), (len(digits) - decimal - 1 if decimal >= 0 else 0)


_MONTHS = re.compile(r"(?<![\d.,])(?:1|3|6|9|12|15|18|24|36)\s?m(?![a-z])", re.IGNORECASE)
_AMOUNT_LEAD = re.compile(r"\s*[(+\-−–]*\s*")  # what may stand between a currency and its figure
_UNIT_END = re.compile(r"[,;]\s+$")


def unscaled_periods(text: str, *, heading: bool = False) -> str:
    """The casefolded text without the month counts (`12m`) that are periods, not millions. One
    written against a currency (`EUR 12m`, `12m EUR`) is an amount. Any other is a period when the
    text names a currency apart from it or ends a unit with a comma before it, and always in a
    column ``heading``, which is never an amount; else it is the cell's amount (`LTM 12m`)."""
    marks = [c.span() for c in _CODE.finditer(text) if not c[0].isalpha() or c[0] in ISO_4217]

    def period(found: re.Match[str]) -> str:
        start, end = found.span()
        led = any(b <= start and _AMOUNT_LEAD.fullmatch(text[b:start]) for _, b in marks)
        if led or any(a >= end and not text[end:a].strip() for a, _ in marks):
            return found[0]
        apart = heading or bool(marks) or _UNIT_END.search(text[:start]) is not None
        return "|" if apart else found[0]

    return _MONTHS.sub(period, text).casefold()


def scale_of(cell: str, *, heading: bool = False) -> str | None:
    """`m`, `bn`, `k` or `units` as a Scale cell (or the end of a currency-and-scale cell, or a
    column ``heading``) states it; None when it states none of them. A period states no scale."""
    text = unscaled_periods(_plain(cell), heading=heading)
    words = re.findall(r"[a-z]+", text.replace("us$", " "))
    found = {_SCALES[w] for w in words if w in _SCALES}
    glued = re.search(r"(?:[$€£]|\b[a-z]{3})(m|mn|bn|k)$", text.replace(" ", ""))
    found |= {_SCALES[glued[1]]} if glued else set()
    return found.pop() if len(found) == 1 else None


def currency_of(cell: str) -> str | None:
    """The ISO 4217 code a cell states (`USD`, or `US$`, `€`, `£`), or None when it states none or
    more than one. A bare `$` names no currency."""
    text = _plain(cell)
    codes = {c for c in re.findall(r"(?<![A-Za-z])[A-Z]{3}(?![A-Z])", text) if c in ISO_4217}
    codes |= {code for symbol, code in _SYMBOLS.items() if symbol in text.casefold()}
    return codes.pop() if len(codes) == 1 else None


def _unit(cell: str) -> str | None:
    currency, scale = currency_of(cell), scale_of(cell)
    return f"{currency} {scale}" if currency and scale else None


def _tolerance(places: int, script_step: float) -> float:
    return max(10.0**-places, script_step)


def half(places: int) -> float:
    """Half a unit in a displayed figure's last place: the most its rounding can have moved it."""
    return 0.5 * 10.0**-places


def quotient_slack(n: float, hn: float, d: float, hd: float) -> float:
    """The first-order bound the rounding of n (by up to hn) and d (by up to hd) puts on n / d."""
    return 0.0 if d == 0 else (hn + abs(n / d) * hd) / abs(d)


def compare(
    stated: tuple[float, int], recomputed: float, script_step: float, slack: float = 0.0
) -> tuple[bool, float]:
    """Whether the stated figure agrees with the script's, and the tolerance applied: one unit in
    the stated figure's last displayed place (or the script's own rounding step if coarser), plus
    ``slack``, the bound the half-last-place rounding of the displayed inputs puts on the
    recomputed figure. A figure computed from unrounded inputs may differ from one recomputed
    from their displayed values by that much and still be right."""
    tolerance = _tolerance(stated[1], script_step) + slack
    close = abs(stated[0] - recomputed) <= tolerance + 1e-9 * max(1.0, abs(recomputed))
    return close, tolerance


@dataclass(frozen=True)
class _Where:
    """Where one figure is stated, and the script that recomputes it; called, an outcome."""

    module: str
    script: str
    figure: str
    register: str

    def __call__(self, status: Status, **rest: Any) -> Outcome:
        return Outcome(
            self.module, self.script, self.figure, self.register, self.figure, status, **rest
        )


@dataclass(frozen=True)
class _Claim:
    """A stated figure and the script's result for it."""

    where: _Where
    stated: str  # the cell as written
    recomputed: float
    step: float  # the script's own rounding step for this figure
    unit: str
    formula: str
    suffix: str = ""  # a unit word the cell may end with
    others: tuple[str, ...] = ()  # rows outside the formula, which may explain a difference
    slack: float = 0.0  # the bound the inputs' displayed rounding puts on ``recomputed``


def _judged(claim: _Claim, tables: types.ModuleType) -> Outcome:
    where = claim.where
    read = figure(claim.stated, tables, claim.suffix)
    if isinstance(read, str):
        return where("not checked", stated=claim.stated, reason=read)
    close, tolerance = compare(read, claim.recomputed, claim.step, claim.slack)
    values = {"stated": claim.stated, "recomputed": claim.recomputed, "tolerance": tolerance}
    values |= {"unit": claim.unit}
    if close:
        return where("agreed", **values, reason=claim.formula)
    if claim.others:
        rows = ", ".join(f"`{r}`" for r in claim.others)
        cause = (
            f"{where.register} has rows outside the method's formula ({rows}) that may explain it"
        )
        return where("not checked", **values, reason=cause)
    return where("disagreed", **values, reason=claim.formula)


class _NotChecked(Exception):
    """A figure that cannot be checked, and why."""


# --- money cells in a register with no currency or scale column ------------------------------

_CODE = re.compile(r"(?<![A-Za-z])[A-Z]{3}(?![A-Za-z])|US\$|[€£$]")
_SCALE_WORD = re.compile(
    r"(?<=[\d\s)])(?:m|mn|mm|bn|k|million|millions|billion|billions|thousand|thousands)\.?$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Amount:
    """A money cell as read: its figure (None when it states none) and its unit."""

    value: float | None
    unit: str | None  # `<currency> <scale>`; None for a cell that states no figure
    cell: str
    half: float = 0.0  # half a unit in its last displayed place


def column(table: Table, name: str, where: str) -> tuple[int, str]:
    """The column named ``name`` (its header may add a unit: `Amount (USD m)`) and the header."""
    found = [
        i
        for i, c in enumerate(table[0])
        if re.fullmatch(rf"{re.escape(_label(name))}\b.*", _label(c))
    ]
    if len(found) != 1:
        raise _NotChecked(f"{where} has {len(found) or 'no'} `{name}` column{'s' * (found != [])}")
    return found[0], table[0][found[0]]


def money(cell: str, header: str, tables: types.ModuleType) -> Amount:
    """A money cell: its unit is the cell's own currency and scale, else the column header's."""
    if blank(cell, tables):
        return Amount(None, None, cell)
    text = _plain(cell)
    own = (currency_of(text), scale_of(text))
    head = (currency_of(header), scale_of(header, heading=True))
    currency, scale = own[0] or head[0], own[1] or head[1]
    if currency is None or scale is None:
        raise _NotChecked(f"`{cell}` states no currency and scale, nor does its column")
    read = figure(bare(cell), tables)
    if isinstance(read, str):
        raise _NotChecked(read)
    return Amount(read[0], f"{currency} {scale}", cell, half(read[1]))


def bare(cell: str) -> str:
    """A money cell's figure without its currency and scale (`USD 1,250m` -> `1,250`). A whole
    cell in brackets is a negative amount, as a bracketed figure is (`(USD 30m)` -> `(30)`)."""
    text = _plain(cell)
    if text.startswith("(") and text.endswith(")") and text.count("(") == 1:
        return f"({bare(text[1:-1])})"
    return _SCALE_WORD.sub("", _CODE.sub("", text)).strip()


DECIMAL_STEP = 1e-6  # the scripts round a share or a recovery, a decimal, to six places


def share(claim: _Claim, tables: types.ModuleType) -> Outcome:
    """A share stated with `%`, or as a decimal no larger than 1 (the methods store percentages as
    decimals), against the script's decimal (``claim.recomputed``; ``claim.slack`` is the inputs'
    rounding bound on it, in the same decimal); a bare figure above 1 has no readable unit."""
    where, cell = claim.where, claim.stated
    text = _plain(cell)
    percent = text.rstrip(") ").endswith("%")  # `(4.2%)` is a negative percentage
    read = figure(cell, tables)
    if not percent and not isinstance(read, str) and abs(read[0]) > 1:
        reason = f"`{cell}` has no `%` and is above 1, so it is not a decimal share"
        return where("not checked", stated=cell, reason=reason)
    scale, unit = (100.0, "%") if percent else (1.0, "")
    stated = text.replace("%", "").strip()
    scaled = (claim.recomputed * scale, DECIMAL_STEP * scale, claim.slack * scale)
    shown = replace(claim, stated=stated, recomputed=scaled[0], step=scaled[1], unit=unit)
    return _judged(replace(shown, slack=scaled[2]), tables)


# --- CP-2D: liquidity_bridge.py on T2E.5 and T2E.6 ---------------------------------------------

# The script's input field -> the T2E.5 row names the method gives it (REF_CP-2D_05 step 2 and
# the formula of its step 5 and of REF_CP-2D_LabelsAndCalc).
BRIDGE_ROWS: dict[str, tuple[str, ...]] = {
    "beginning_accessible_liquidity": ("Beginning accessible liquidity",),
    "operating_cash_flow": ("Operating cash inflow/outflow",),
    "working_capital_movement": ("Working-capital impact", "WC impact"),
    "cash_interest": ("Cash interest",),
    "cash_taxes": ("Cash taxes",),
    "mandatory_capex": ("Mandatory capex",),
    "debt_amortisation_and_maturities": ("Debt amortization/maturities",),
    "other_cash_uses": ("Other cash uses",),
    "committed_inflows": ("Committed inflows",),
}
ENDING = "Ending accessible liquidity"
MTE = "Months to Empty"
# Required rows that build the beginning figure; the script does not read them.
BEGINNING_PARTS = ("Beginning cash", "Accessible revolver availability")
BRIDGE_COLUMNS = ("Bridge Item", "Amount", "Currency and Scale")
MTE_COLUMNS = ("Calculation", "Result", "Formula / Inputs", "Cash-Burn Basis")
BRIDGE_MONTHS = 12  # REF_CP-2D_05: the 12-month liquidity bridge
AMOUNT_STEP = 1e-6  # the scripts round amounts to six places
MONTHS_STEP = 0.01  # liquidity_bridge.py rounds Months to Empty to two places
BRIDGE_FORMULA = (
    "Ending accessible liquidity = Beginning accessible liquidity + Operating cash inflow/outflow "
    "+ Working-capital impact - Cash interest - Cash taxes - Mandatory capex - Debt "
    "amortization/maturities - Other cash uses + Committed inflows (REF_CP-2D_05 step 5); a cash "
    "use is a positive amount the formula subtracts, so one written negative is added"
)
MTE_FORMULA = (
    "Months to Empty = Beginning accessible liquidity / average monthly cash burn, the burn being "
    "the T2E.5 bridge's net outflow over its 12 months; with no net outflow there is no runway "
    "to exhaust and the Result is Not Calculable (REF_CP-2D_06)"
)
CP2D_NOTE = (
    "Python checks two of your figures after you answer, with the method's own "
    "`liquidity_bridge.py` (you cannot run it): Ending accessible liquidity, recomputed from the "
    "T2E.5 rows by the method's formula, and the Months to Empty Result in T2E.6 when its "
    "Cash-Burn Basis is the T2E.5 bridge. So write T2E.5 with these row names, once each: "
    f"{', '.join(names[0] for names in BRIDGE_ROWS.values())} (0 when there are none) and "
    f"{ENDING}, every row in the same Currency and Scale. Write each cash use (cash interest, "
    "cash taxes, mandatory capex, debt amortization/maturities, other cash uses) as a positive "
    "amount: the formula subtracts it. A figure that disagrees with the recomputation is sent "
    "back for repair; one whose input is missing is recorded as not checked, never read as "
    "zero.\n\n"
)
_CP2D_ENDING = _Where("CP-2D", LIQUIDITY_BRIDGE, ENDING, "T2E.5")
_CP2D_MTE = _Where("CP-2D", LIQUIDITY_BRIDGE, MTE, "T2E.6")


@dataclass(frozen=True)
class _Bridge:
    """T2E.5 as the script reads it."""

    inputs: dict[str, float | None]  # every field; None is absent or blank, never zero
    gap: str | None  # the absent or blank inputs, named
    others: tuple[str, ...]  # rows outside the formula
    ending: str  # the Ending row's Amount cell, as written
    unit: str
    halves: dict[str, float]  # each read input's half-last-place rounding


def _bridge_rows(table: Table, cols: dict[str, int]) -> dict[str, list[str]] | str:
    item, unit = cols["Bridge Item"], cols["Currency and Scale"]
    names = {_label(n): field for field, all_names in BRIDGE_ROWS.items() for n in all_names}
    names |= {_label(ENDING): "ending"} | {_label(n): "part:" + n for n in BEGINNING_PARTS}
    rows: dict[str, list[str]] = {}
    for row in table[1]:
        key = names.get(_label(row[item]), "other:" + row[item])
        if key.startswith("other:") and not any(
            c for at, c in enumerate(row) if at not in (item, unit)
        ):
            continue  # a spacer or a section header states no amount: not a row of the bridge
        if key in rows:
            return f"T2E.5 has two `{row[item]}` rows"
        rows[key] = row
    if "ending" not in rows:
        return f"T2E.5 has no `{ENDING}` row"
    return rows


def _bridge_gap(absent: list[str], blanks: list[str]) -> str | None:
    if absent:
        return f"T2E.5 has no {', '.join(f'`{n}`' for n in absent)} row (absent, not zero)"
    if blanks:
        return (
            f"T2E.5 states no amount for {', '.join(f'`{n}`' for n in blanks)} (missing, not zero)"
        )
    return None


def _read_bridge(table: Table, tables: types.ModuleType) -> _Bridge | str:
    cols = _columns(table, BRIDGE_COLUMNS, "T2E.5")
    rows = cols if isinstance(cols, str) else _bridge_rows(table, cols)
    if isinstance(cols, str) or isinstance(rows, str):
        return str(rows)
    units = {rows[k][cols["Currency and Scale"]] for k in (*BRIDGE_ROWS, "ending") if k in rows}
    keys = {_unit(u) for u in units}
    if None in keys or len(keys) != 1:
        return f"T2E.5's rows state different or unread currency and scale: {'; '.join(units)}"
    inputs: dict[str, float | None] = dict.fromkeys(BRIDGE_ROWS)
    halves: dict[str, float] = {}
    absent: list[str] = []
    blanks: list[str] = []
    for field, names in BRIDGE_ROWS.items():
        cell = rows[field][cols["Amount"]] if field in rows else None
        read = None if cell is None or blank(cell, tables) else figure(cell, tables)
        if isinstance(read, str):
            return f"T2E.5 `{names[0]}`: {read}"
        inputs[field] = None if read is None else read[0]
        halves[field] = 0.0 if read is None else half(read[1])
        (absent if cell is None else blanks).extend([names[0]] if read is None else [])
    others = tuple(k.removeprefix("other:") for k in rows if k.startswith("other:"))
    ending = rows["ending"][cols["Amount"]]
    gap = _bridge_gap(absent, blanks)
    return _Bridge(inputs, gap, others, ending, str(keys.pop()), halves)


def _cp2d(text: str, loaded: Loaded, _upstream: Upstream) -> list[Outcome]:
    table = register_table(text, "T2E.5")
    bridge = table if isinstance(table, str) else _read_bridge(table, loaded.tables)
    if isinstance(bridge, str):
        return [_CP2D_ENDING("not checked", reason=bridge), _CP2D_MTE("not checked", reason=bridge)]
    result = loaded.script.compute(bridge.inputs, period_months=BRIDGE_MONTHS)
    return [_ending(bridge, result, loaded.tables), _months(text, bridge, result, loaded.tables)]


def _ending(bridge: _Bridge, result: dict[str, Any], tables: types.ModuleType) -> Outcome:
    if blank(bridge.ending, tables):
        return _CP2D_ENDING("not checked", reason=f"T2E.5 states no {ENDING} figure")
    if bridge.gap is not None:
        return _CP2D_ENDING("not checked", stated=bridge.ending, reason=bridge.gap)
    recomputed = result["ending_accessible_liquidity"]
    claim = _Claim(
        _CP2D_ENDING, bridge.ending, recomputed, AMOUNT_STEP, bridge.unit, BRIDGE_FORMULA
    )
    slack = sum(bridge.halves.values())  # a sum: its inputs' rounding adds up
    return _judged(replace(claim, others=bridge.others, slack=slack), tables)


def _mte_result(text: str) -> str:
    """T2E.6's Months to Empty Result when its burn basis is the T2E.5 bridge; else why not."""
    table = register_table(text, "T2E.6")
    cols = table if isinstance(table, str) else _columns(table, MTE_COLUMNS, "T2E.6")
    if isinstance(table, str) or isinstance(cols, str):
        raise _NotChecked(str(cols))
    rows = [r for r in table[1] if _label(r[cols["Calculation"]]) == _label(MTE)]
    if len(rows) != 1:
        raise _NotChecked(f"T2E.6 has {len(rows) or 'no'} `{MTE}` rows")
    basis = f"{rows[0][cols['Cash-Burn Basis']]} {rows[0][cols['Formula / Inputs']]}".casefold()
    if "t2e.5" not in basis and "bridge" not in basis:
        raise _NotChecked(
            "T2E.6's cash-burn basis is not the T2E.5 bridge, and the script's burn is that "
            "bridge's net outflow over its 12 months"
        )
    return rows[0][cols["Result"]]


def _months(
    text: str, bridge: _Bridge, result: dict[str, Any], tables: types.ModuleType
) -> Outcome:
    try:
        stated = _mte_result(text)
    except _NotChecked as why:
        return _CP2D_MTE("not checked", reason=str(why))
    none = said_none(stated)
    if blank(stated, tables) and not none:
        return _CP2D_MTE("not checked", stated=stated, reason=f"T2E.6 states no {MTE} figure")
    if bridge.gap is not None:
        return _CP2D_MTE("not checked", stated=stated, reason=bridge.gap)
    months = result["months_to_empty"]
    no_runway = months is None and result["average_monthly_burn"] is not None
    if months is None and not no_runway:  # beginning accessible liquidity is missing
        return _CP2D_MTE("not checked", stated=stated, reason=result["months_to_empty_note"])
    if none or no_runway:
        status: Status = "agreed" if none and no_runway else "disagreed"
        recomputed = None if no_runway else months
        note = (
            ""
            if recomputed is not None
            else f"; recomputed: Not Calculable ({result['months_to_empty_note']})"
        )
        return _CP2D_MTE(status, stated=stated, recomputed=recomputed, reason=MTE_FORMULA + note)
    claim = _Claim(_CP2D_MTE, stated, months, MONTHS_STEP, "months", MTE_FORMULA, suffix="month")
    return _judged(replace(claim, slack=_months_slack(bridge, result)), tables)


def _months_slack(bridge: _Bridge, result: dict[str, Any]) -> float:
    """Months to Empty is beginning liquidity over the burn (the other inputs' sum over 12): the
    first-order bound their displayed rounding puts on it."""
    begin = "beginning_accessible_liquidity"
    flows = sum(h for k, h in bridge.halves.items() if k != begin)
    liquidity = float(bridge.inputs[begin] or 0.0)
    burn = float(result["average_monthly_burn"])
    return quotient_slack(liquidity, bridge.halves[begin], burn, flows / BRIDGE_MONTHS)


# --- CP-3C: funding_gap.py on T3D.2 and `### Funding gap` ---------------------------------------

FUNDING_HEADING = "Funding gap"
FUNDING_COLUMNS = ("Line", "Amount", "Drawn", "Years", "Committed", "Currency", "Scale")
WALL_COLUMNS = ("Instrument", "Amount", "Currency", "Scale", "Years to Maturity")
NOT_APPLICABLE = ("—", "–", "-")
# Each stated line -> (the script's view, its key, the formula in words).
FUNDING_RESULTS: dict[str, tuple[str, str, str]] = {
    "Maturities due": (
        "maturity_wall",
        "total_due",
        (
            "Maturities due = the T3D.2 Amounts whose Years to Maturity are within the Horizon; an "
            "instrument without an amount or a maturity makes the total not calculable"
        ),
    ),
    "Available liquidity": (
        "liquidity",
        "total_available",
        (
            "Available liquidity = Cash + (Amount - Drawn) of each facility with Committed "
            "`Yes` whose Years to expiry are not less than the Horizon; an uncommitted facility, "
            "or one expiring inside the Horizon, adds nothing"
        ),
    ),
    "Funding gap": (
        "gap",
        "funding_gap",
        (
            "Funding gap = Maturities due - (Available liquidity + Forecast free cash flow), or 0 "
            "when that is negative; a Forecast free cash flow not supplied adds nothing"
        ),
    ),
}
# D954: the pin of the row kind rule sent to CP-3C; only an answer written to it is held to it.
ROW_KIND_PIN = "T3D.2 row kind contract D954 v1"
ROW_KINDS = ("drawn", "undrawn", "memo", "adjustment", "subtotal", "total")
_KIND_WORDS = ", ".join(f"`{k}`" for k in ROW_KINDS)
DRAWN_DUE_FORMULA = (
    "Maturities due = the T3D.2 Amounts of `drawn` rows whose Years to Maturity are within the "
    "Horizon (a row of any other Row kind is not read); an instrument without an amount or a "
    "maturity makes the total not calculable"
)
CP3C_NOTE = (
    "Python checks the funding gap after you answer, with the method's own `funding_gap.py` (you "
    f"cannot run it). Write it in `## Findings` as a `### {FUNDING_HEADING}` register with the "
    f"columns `{' | '.join(FUNDING_COLUMNS)}`, on the T3D.2 as-of-balance-sheet-date basis and in "
    "one currency and scale: a `Horizon` row (Years: the window, in years from the balance-sheet "
    "date); `Cash`; one `Facility: <name>` row per credit facility (Amount its commitment, Drawn "
    "its drawn amount, Years its years to expiry, Committed `Yes` or `No`); `Forecast free cash "
    "flow` over the window (or `Not supplied: <reason>`); then `Maturities due` (the T3D.2 "
    "Amounts of `drawn` rows whose Years to Maturity are within the window), `Available "
    "liquidity` (cash plus the undrawn amount of each committed facility that does not expire "
    "inside the window) and "
    "`Funding gap` (maturities due less available liquidity and forecast free cash flow, or 0 "
    "when they cover it). A cell that does not apply is `—`. Python recomputes the last three "
    "from this table and T3D.2; one that disagrees is sent back for repair.\n\n"
    f"{ROW_KIND_PIN}. Give T3D.2 a `Row kind` column holding one of {_KIND_WORDS} on each row: "
    "`drawn` is principal owed at the balance-sheet date; `undrawn` a commitment not borrowed; "
    "`memo` a line shown for information and already counted in another row; `adjustment` fees, "
    "discounts and similar; `subtotal` and `total` sums of other rows. A row has one kind. A loan "
    "with an amount due earlier than the rest has a `drawn` row for each part with its own "
    "maturity (30 this year and 270 later, not 300); the full amount, if shown too, is `memo`. A "
    "part-drawn facility has one `drawn` row for the drawn amount and one `undrawn` row for what "
    "is left, not the whole commitment. Python adds only `drawn` rows to `Maturities due`; a row "
    "without a kind, or with another word, is sent back.\n\n"
)


def _funding_where(line: str) -> _Where:
    return _Where("CP-3C", FUNDING_GAP, line, f"`### {FUNDING_HEADING}`")


@dataclass(frozen=True)
class _Funding:
    """`### Funding gap` and T3D.2 as the script reads them."""

    payload: dict[str, Any]
    stated: dict[str, str]  # result line -> its Amount cell as written
    unit: str
    halves: dict[str, float]  # `cash`, `fcf`, `instrument:<name>`, `facility:<name>` rounding
    unread: tuple[str, ...] = ()  # a committed facility's cells the liquidity needs and lacks
    by_kind: bool = False  # T3D.2 states each row's kind: only `drawn` rows are due (D954)


def _no_figure(cell: str, tables: types.ModuleType) -> bool:
    """A cell that states no figure: a stated gap, a null word or `—`."""
    return blank(cell, tables) or said_none(cell) or _plain(cell) in NOT_APPLICABLE


def _value(cell: str, tables: types.ModuleType, suffix: str = "") -> float | None:
    """A figure, or None for a cell that states none (never zero); raises `_NotChecked`."""
    if _no_figure(cell, tables):
        return None
    read = figure(cell, tables, suffix)
    if isinstance(read, str):
        raise _NotChecked(read)
    return read[0]


def _funding_rows(table: Table, line: int) -> dict[str, list[str]]:
    rows: dict[str, list[str]] = {}
    for row in table[1]:
        name = _plain(row[line])
        head, colon, rest = name.partition(":")
        key = f"facility:{rest.strip()}" if colon and _label(head) == "facility" else _label(name)
        if key in rows:
            raise _NotChecked(f"`### {FUNDING_HEADING}` has two `{name}` rows")
        rows[key] = row
    known = {_label(n) for n in ("Horizon", "Cash", "Forecast free cash flow", *FUNDING_RESULTS)}
    others = [k for k in rows if k not in known and not k.startswith("facility:")]
    if others:  # a row the script is not given would make a difference that is not the model's
        raise _NotChecked(f"`### {FUNDING_HEADING}` has rows the check does not read: {others}")
    return rows


def _money_unit(rows: list[list[str]], cols: dict[str, int], name: str) -> tuple[str, str]:
    pairs = {(currency_of(r[cols["Currency"]]), scale_of(r[cols["Scale"]])) for r in rows}
    currency, scale = next(iter(pairs)) if len(pairs) == 1 else (None, None)
    if currency is None or scale is None:
        shown = "; ".join(sorted({f"{r[cols['Currency']]} {r[cols['Scale']]}" for r in rows}))
        raise _NotChecked(f"{name} rows state different or unread currencies or scales: {shown}")
    return currency, scale


def _facility(
    name: str, row: list[str], cols: dict[str, int], tables: types.ModuleType
) -> dict[str, Any]:
    committed = re.match(r"(yes|no)\b", _label(row[cols["Committed"]]))
    return {
        "facility": name,
        "commitment": _value(row[cols["Amount"]], tables),
        "drawn": _value(row[cols["Drawn"]], tables),
        "years_to_expiry": _value(row[cols["Years"]], tables, "year"),
        "committed": None if committed is None else committed[1] == "yes",  # else: not asserted
    }


def _expires_inside(years: float | None, horizon: float | None) -> bool:
    """Whether a facility's read Years fall below the Horizon (the script leaves it out)."""
    return years is not None and horizon is not None and years < horizon


def _unread_cells(
    facilities: list[dict[str, Any]], horizon: float | None = None
) -> tuple[str, ...]:
    """The cells of each committed facility that the liquidity total needs and the table does not
    state (the script would drop the facility, so the reduced total is not the model's). A facility
    whose read Years are below the Horizon is not in the totals; its blank cells change nothing."""
    needed = (("commitment", "Amount"), ("drawn", "Drawn"), ("years_to_expiry", "Years"))
    return tuple(
        f"`Facility: {f['facility']}` {column}"
        for f in facilities
        if f["committed"] and not _expires_inside(f["years_to_expiry"], horizon)
        for key, column in needed
        if f[key] is None
    )


class _KindSentBack(_NotChecked):
    """T3D.2's `Row kind` is missing or wrong in an answer written to the pinned instruction."""


_TOTAL_NAME = re.compile(
    r"sub ?total.*|total( (drawn|gross|net))*( (debt|borrowings|indebtedness|principal))?"
)
_UNDRAWN_NAME = re.compile(r"undrawn|unused|unutili[sz]ed")


def _wall_kinds(text: str, *, pinned: bool | None) -> list[str] | None:
    """T3D.2's `Row kind` of each row (D954); None when it has no such column or the run's
    instructions lacked the pin (pinned False: read exactly as before the rule). Pinned True: a
    missing column, an unknown word or a `drawn` row named as a total or as undrawn is sent back;
    None (a standalone check) reads the column if it is there."""
    table = register_table(text, "T3D.2")
    header = [] if isinstance(table, str) else [_label(c) for c in table[0]]
    if pinned is False or isinstance(table, str) or "instrument" not in header:
        return None  # no table of instruments: `_instruments` says so when it reads the columns
    fail = _KindSentBack if pinned else _NotChecked
    if "row kind" not in header:
        if pinned:
            raise fail(f"T3D.2 has no `Row kind` column: add it, each row one of {_KIND_WORDS}")
        return None
    at = header.index("row kind")
    name_at = header.index("instrument")
    kinds = [_label(row[at]).rstrip(". :") for row in table[1]]
    for row, kind in zip(table[1], kinds, strict=True):
        name = _plain(row[name_at])
        if kind not in ROW_KINDS:
            raise fail(f"T3D.2 row `{name}` has Row kind `{_plain(row[at])}`: use {_KIND_WORDS}")
        label = _label(name).rstrip(". :")
        if (
            pinned
            and kind == "drawn"
            and (_TOTAL_NAME.fullmatch(label) or _UNDRAWN_NAME.search(label))
        ):
            raise fail(
                f"T3D.2 row `{name}` is `drawn` but its name reads as a total or as undrawn: give "
                f"the right kind ({_KIND_WORDS}), or, if the amount really is drawn principal, "
                "name the row without that word"
            )
    return kinds


def _instruments(
    text: str, scale: str, tables: types.ModuleType, kinds: list[str] | None = None
) -> list[dict[str, Any]]:
    table = register_table(text, "T3D.2")
    cols = table if isinstance(table, str) else _columns(table, WALL_COLUMNS, "T3D.2")
    if isinstance(table, str) or isinstance(cols, str):
        raise _NotChecked(str(cols))
    out: list[dict[str, Any]] = []
    for at, row in enumerate(table[1]):
        if kinds is not None and kinds[at] != "drawn":
            continue
        name = row[cols["Instrument"]]
        if scale_of(row[cols["Scale"]]) != scale:
            raise _NotChecked(
                f"T3D.2 `{name}` is in scale `{row[cols['Scale']]}`, the funding gap in `{scale}`"
            )
        out.append(
            {
                "instrument": name,
                "amount": _value(row[cols["Amount"]], tables),
                "years_to_maturity": _value(row[cols["Years to Maturity"]], tables, "year"),
                # an unread currency stays as written, so the script's own guard refuses to total it
                "currency": currency_of(row[cols["Currency"]]) or row[cols["Currency"]],
            }
        )
    return out


def _read_funding(text: str, tables: types.ModuleType, *, pinned: bool | None = None) -> _Funding:
    kinds = _wall_kinds(text, pinned=pinned)  # first: a bad kind is told even if the rest is not
    table = heading_table(text, FUNDING_HEADING)
    cols = (
        table
        if isinstance(table, str)
        else _columns(table, FUNDING_COLUMNS, f"`### {FUNDING_HEADING}`")
    )
    if isinstance(table, str) or isinstance(cols, str):
        raise _NotChecked(str(cols))
    rows = _funding_rows(table, cols["Line"])
    money = [
        r for k, r in rows.items() if k != "horizon" and not _no_figure(r[cols["Amount"]], tables)
    ]
    currency, scale = _money_unit(money, cols, f"`### {FUNDING_HEADING}`")

    def single(line: str, column: str, suffix: str = "") -> float | None:
        row = rows.get(_label(line))
        return None if row is None else _value(row[cols[column]], tables, suffix)

    facilities = [
        _facility(k.split(":", 1)[1], r, cols, tables)
        for k, r in rows.items()
        if k.startswith("facility:")
    ]
    horizon = single("Horizon", "Years", "year")
    payload = {
        "horizon_years": horizon,
        "currency": currency,
        "cash": single("Cash", "Amount"),
        "forecast_fcf": single("Forecast free cash flow", "Amount"),
        "facilities": facilities,
        "instruments": _instruments(text, scale, tables, kinds),
    }
    stated = {
        line: rows[_label(line)][cols["Amount"]] for line in FUNDING_RESULTS if _label(line) in rows
    }
    halves = _funding_halves(text, rows, cols, tables, kinds)
    unread = _unread_cells(facilities, horizon)
    return _Funding(payload, stated, f"{currency} {scale}", halves, unread, kinds is not None)


def _cell_half(cell: str | None, tables: types.ModuleType) -> float:
    """Half a unit in the last place a figure cell displays; 0 for a cell that states none."""
    read = None if cell is None else figure(cell, tables)
    return 0.0 if read is None or isinstance(read, str) else half(read[1])


def _instrument_key(name: str, amount: float | None) -> str:
    """The `halves` key of a maturity row: its name and amount, since a name may repeat."""
    return f"instrument:{name}:{amount!r}"


def _funding_halves(
    text: str,
    rows: dict[str, list[str]],
    cols: dict[str, int],
    tables: types.ModuleType,
    kinds: list[str] | None = None,
) -> dict[str, float]:
    amount = cols["Amount"]

    def line(name: str) -> float:
        row = rows.get(_label(name))
        return 0.0 if row is None else _cell_half(row[amount], tables)

    out = {"cash": line("Cash"), "fcf": line("Forecast free cash flow")}
    for key, row in rows.items():
        if key.startswith("facility:"):
            both = _cell_half(row[amount], tables) + _cell_half(row[cols["Drawn"]], tables)
            out[key] = both
    wall = register_table(text, "T3D.2")
    wall_cols = wall if isinstance(wall, str) else _columns(wall, WALL_COLUMNS, "T3D.2")
    if not isinstance(wall, str) and not isinstance(wall_cols, str):
        for at, row in enumerate(wall[1]):
            if kinds is not None and kinds[at] != "drawn":
                continue
            key = _instrument_key(
                row[wall_cols["Instrument"]], _value(row[wall_cols["Amount"]], tables)
            )
            half_here = _cell_half(row[wall_cols["Amount"]], tables)
            out[key] = max(out.get(key, 0.0), half_here)  # one name, one amount: the wider
    return out


def _funding_slack(line: str, funding: _Funding, view: dict[str, Any]) -> float:
    """The bound the displayed rounding of the summed inputs puts on a result line: the
    instruments due inside the horizon, the cash and the counted facilities, the forecast."""
    halves = funding.halves
    due = sum(
        halves.get(_instrument_key(r["instrument"], r["amount"]), 0.0)
        for r in view["maturity_wall"].get("due_within_horizon", [])
    )
    counted = [r for r in view["liquidity"].get("facilities", []) if r.get("counted")]
    liquidity = halves["cash"] + sum(halves.get(f"facility:{r['facility']}", 0.0) for r in counted)
    by_line = {"Maturities due": due, "Available liquidity": liquidity}
    return by_line.get(line, due + liquidity + halves["fcf"])


def _cp3c(text: str, loaded: Loaded, _upstream: Upstream) -> list[Outcome]:
    try:
        funding = _read_funding(
            text, loaded.tables, pinned=judged_instruction_contains(ROW_KIND_PIN.encode())
        )
        view = loaded.script.compute(funding.payload)["as_of_balance_sheet_date"]
    except _KindSentBack as why:  # the rule was sent and the answer breaks it: sent back
        return [_funding_where("Maturities due")("missing", reason=str(why))]
    except _NotChecked as why:
        return [_funding_where(line)("not checked", reason=str(why)) for line in FUNDING_RESULTS]
    except ValueError as error:  # the script refuses: no horizon, no three-letter currency
        cause = f"the script refused the inputs: {error}"
        return [_funding_where(line)("not checked", reason=cause) for line in FUNDING_RESULTS]
    return [_funding_line(line, funding, view, loaded.tables) for line in FUNDING_RESULTS]


def _foreign_due_currencies(funding: _Funding, view: dict[str, Any]) -> list[str]:
    """The currencies, as read or as written, of the instruments due inside the horizon that
    differ from the funding table's own."""
    own = funding.payload["currency"]
    due = view["maturity_wall"].get("due_within_horizon", [])
    foreign = {r.get("currency") for r in due if r.get("currency") != own}
    return [c or "no stated currency" for c in sorted({str(c).strip() for c in foreign})]


def _funding_line(
    line: str, funding: _Funding, view: dict[str, Any], tables: types.ModuleType
) -> Outcome:
    where = _funding_where(line)
    part, key, formula = FUNDING_RESULTS[line]
    if funding.by_kind and line == "Maturities due":
        formula = DRAWN_DUE_FORMULA
    stated = funding.stated.get(line)
    if stated is None or blank(stated, tables):
        return where("not checked", stated=stated, reason=f"the handoff states no {line} figure")
    if funding.unread and line != "Maturities due":
        reason = f"the table states no {', '.join(funding.unread)}; {line} cannot be recomputed"
        return where("not checked", stated=stated, reason=reason)
    recomputed = view[part].get(key)
    if recomputed is None:
        return where("not checked", stated=stated, reason=str(view[part].get("reason")))
    if line == "Maturities due":
        foreign = _foreign_due_currencies(funding, view)
        if foreign:  # a total in another currency is never set against the stated figure
            reason = (
                f"maturities inside the horizon are in {', '.join(foreign)}, the "
                f"`### {FUNDING_HEADING}` table in {funding.payload['currency']}; "
                "convert at a disclosed rate before totalling"
            )
            return where("not checked", stated=stated, reason=reason)
    claim = _Claim(where, stated, recomputed, AMOUNT_STEP, funding.unit, formula)
    return _judged(replace(claim, slack=_funding_slack(line, funding, view)), tables)


# --- the checks, their issues and their record --------------------------------------------------

Check = Callable[[str, Loaded, Upstream], list[Outcome]]
CHECKS: dict[str, tuple[str, Check]] = {
    "CP-2D": (LIQUIDITY_BRIDGE, _cp2d),
    "CP-3C": (FUNDING_GAP, _cp3c),
}
# A module's check as it runs when its instructions carried the period columns pin (G-28).
FY_PAIR_CHECKS: dict[str, Check] = {}
# The instruction each checked module is sent before its method block (the launcher adds it).
NOTES = {"CP-2D": CP2D_NOTE, "CP-3C": CP3C_NOTE}


# Checks every module's handoff gets (`completeness_check.py`): (module, handoff) -> outcomes, none
# when the check has nothing to read for the module. `method_scripts_completeness` reads the
# launcher's method lists, so it sits in the orchestration layer and registers itself when the
# launcher or CP-OS imports it (`.importlinter`), not from here.
Shared = Callable[[str, str, str | None], list[Outcome]]
SHARED_CHECKS: dict[str, Shared] = {}


def register_shared(script: str, check: Shared) -> None:
    """Add a check that runs on every module's handoff, after the module's own."""
    SHARED_CHECKS[script] = check


def register(module: str, script: str, check: Check, note: str | None) -> None:
    """Add a module's check and its note (None: the module is not told; the check reads only what
    it writes unasked). Each later module's mapping is its own sibling module
    (`method_scripts_<module>.py`), imported at the end of this one."""
    CHECKS[module] = (script, check)
    if note is not None:
        NOTES[module] = note


def register_fy_pairs(module: str, check: Check) -> None:
    """Add the check a module runs when its instructions carried the period columns pin."""
    FY_PAIR_CHECKS[module] = check


def run(
    module: str, text: str, upstream: Upstream | None = None, *, fy_pairs: bool = False
) -> tuple[Outcome, ...]:
    """Every check the module's own method scripts make on this handoff (``upstream``: the
    handoffs it was sent, by module id); none for a module without one. A script that cannot be
    loaded or that fails is one "not checked" outcome, never a raise. ``fy_pairs``: the module's
    instructions carried the period columns pin (G-28); a module with no such check ignores it."""
    if module not in CHECKS:
        return ()
    path, check = CHECKS[module]
    if fy_pairs:
        check = FY_PAIR_CHECKS.get(module, check)
    return _guarded(module, path, lambda: check(text, _loaded(path), upstream or {}))


def shared(module: str, text: str, pathway: str | None = None) -> tuple[Outcome, ...]:
    """Every shared check's outcomes on this handoff (`completeness_check.py`), guarded as
    `run`'s. ``pathway`` is the run's: a module sent its own method in one pathway only is
    checked against that method there."""
    out: list[Outcome] = []
    for path, check in SHARED_CHECKS.items():
        out += _guarded(module, path, partial(check, module, text, pathway))
    return tuple(out)


def _guarded(module: str, path: str, check: Callable[[], list[Outcome]]) -> tuple[Outcome, ...]:
    try:
        return tuple(check())
    except Exception as error:  # noqa: BLE001 - a script failure must never stop a run
        _LOG.warning("%s: check %s could not run", module, path, exc_info=error)
        # The reason is retained with the run: an OSError's own text holds the server's path.
        said = "" if isinstance(error, OSError) else f": {error}"
        cause = f"the check could not run: {type(error).__name__}{said}"
        return (Outcome(module, path, "all", "", "", "not checked", reason=cause),)


def issue(outcome: Outcome) -> str:
    """The acceptance issue for a disagreement or a contradiction, in words the module can act
    on."""
    if outcome.status == "missing":
        return outcome.reason
    if outcome.status == "contradicted":
        return (
            f"{outcome.register} states {outcome.stated}, and the method's "
            f"`{Path(outcome.script).name}` refuses them: {outcome.reason}. Nothing can be "
            "recomputed from rows that contradict each other: correct the figure that is wrong."
        )
    unit = "" if outcome.unit in (None, "months") else f" {outcome.unit}"
    value = outcome.recomputed
    shown = "" if value is None else f"{value:.6f}".rstrip("0").rstrip(".")
    recomputed = "Not Calculable" if value is None else f"{shown}{unit}"
    recomputed = outcome.recomputed_label or recomputed
    return (
        f"{outcome.register} row `{outcome.row}` states {outcome.stated}{unit}, but the method's "
        f"`{Path(outcome.script).name}` recomputes {recomputed} from the handoff's own rows. "
        f"{outcome.reason}. Correct the figure or the rows it rests on."
    )


def issues(
    module: str, text: str, upstream: Upstream | None = None, *, fy_pairs: bool = False
) -> tuple[str, ...]:
    """The acceptance issues: one per disagreement, contradiction or missing table; a figure not
    checked is no issue."""
    return tuple(
        issue(o) for o in run(module, text, upstream, fy_pairs=fy_pairs) if o.status in SENT_BACK
    )


def shared_issues(module: str, text: str, pathway: str | None = None) -> tuple[str, ...]:
    """The shared checks' acceptance issues (a required register's declared column absent)."""
    return tuple(issue(o) for o in shared(module, text, pathway) if o.status in SENT_BACK)


def upstream_texts(handoffs: Mapping[str, bytes]) -> dict[str, str]:
    """The handoffs a module was sent, as text (one that is not UTF-8 is left out)."""
    out = {}
    for module, raw in handoffs.items():
        try:
            out[module] = raw.decode("utf-8")
        except UnicodeDecodeError:
            continue
    return out


_BLOCKED = re.compile(r"""module_status:\s*["']?blocked\b""", re.IGNORECASE)


def blocked(text: str) -> bool:
    """`module_status: Blocked` in the handoff's front matter (a byte-order mark, a note after the
    word, `Blocked - gate failed`, or a `# comment` allowed): the method's own stop, after which
    only the gate is owed. The one rule: the launcher's presence check reads it too."""
    lines = text.lstrip("\ufeff").splitlines()
    if not lines or lines[0].strip() != "---":
        return False
    head = [h.strip() for h in lines[1:]]
    head = head[: head.index("---")] if "---" in head else head
    return any(_BLOCKED.match(h) for h in head)


def record(
    module: str,
    raw: bytes,
    upstream: Mapping[str, bytes] | None = None,
    pathway: str | None = None,
    *,
    fy_pairs: bool = False,
) -> dict[str, Any] | None:
    """Every check's outcome for one response, for the run's files; None when no check applies to
    the module (in ``pathway``). ``fy_pairs`` as in ``run``: the instructions carried the pin."""
    try:
        text = raw.decode("utf-8")
        outcomes = (
            *run(module, text, upstream_texts(upstream or {}), fy_pairs=fy_pairs),
            *shared(module, text, pathway),
        )
    except UnicodeDecodeError:
        if module not in CHECKS:
            return None
        path = CHECKS[module][0]
        outcomes = (Outcome(module, path, "all", "", "", "not checked", reason="not UTF-8"),)
    if not outcomes:
        return None
    hashes = registered()
    return {
        "kind": RECORD_KIND,
        "module": module,
        "response_sha256": _sha(raw),
        "scripts": {path: hashes.get(path) for path in sorted({o.script for o in outcomes})},
        "checks": [asdict(o) for o in outcomes],
    }


# The per-module mappings register themselves when imported; imported last, after all they use.
from deploy_workflow import (  # noqa: F401
    method_scripts_cp1,
    method_scripts_cp1b,
    method_scripts_cp1c,
    method_scripts_cp1d,
    method_scripts_cp2e,
    method_scripts_cp2g,
    method_scripts_cp2h,
    method_scripts_cp3,
    method_scripts_cp3d,
    method_scripts_cp4,
    method_scripts_cp4c,
)
