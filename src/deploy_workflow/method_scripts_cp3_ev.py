"""The enterprise value of each case in CP-3's `### Recovery waterfall` (harness:
`deploy_workflow.method_scripts`; the waterfall itself is `method_scripts_cp3`).

Owner, 2026-11-15: "1. yes 2. yes 3. yes". Each case's `Enterprise value` states its `EV multiple`,
`EV metric` and `EV basis`; it is recomputed as multiple x metric by CP-1C's own
`peer_statistics.implied_ev`. A basis that begins `CP-1C T4.10` (optionally followed by the method,
`EV/EBITDA`) claims to have copied CP-1C's implied EV range; only that leading token is read, never
the prose after it, so a basis that mentions T4.10 to set it aside is not a copy. For a copy, the
multiple CP-3 states is compared with T4.10's for the case (its Low, Median or High implied EV over
its borrower metric): a multiple needs no unit, and CP-3 may rightly apply it to another metric. A
T4.10 that states no figure for the case leaves the copy not checked; CP-3's own arithmetic still
stands or falls by itself.
"""

import re
import types
from dataclasses import dataclass

from deploy_workflow import method_scripts as core
from deploy_workflow.method_scripts import (
    AMOUNT_STEP,
    ARCHIVE,
    Loaded,
    Outcome,
    Table,
    Upstream,
    _Claim,
    _judged,
    _label,
    _NotChecked,
    _plain,
    _Where,
    blank,
    column,
    currency_of,
    figure,
    half,
    quotient_slack,
    register_table,
    said_none,
    scale_of,
)

PEER_STATISTICS = ARCHIVE + "skills/cp-1c-peer-benchmark/scripts/peer_statistics.py"
EV, MULTIPLE, METRIC, BASIS = "Enterprise value", "EV multiple", "EV metric", "EV basis"
T410_CASES = {"Low": ("Low",), "Base": ("Median", "Base"), "High": ("High",)}
RATIO_STEP = 1e-9
EV_FORMULA = (
    "Enterprise value = EV multiple x EV metric (CP-1C's Implied EV formula; peer_statistics.py "
    "implied_ev, which gives none on a metric at or below zero)"
)
COPY_FORMULA = (
    "A case copied from CP-1C's T4.10 uses its multiple: T4.10's Low, Median or High implied EV "
    "over T4.10's borrower metric, as the CP-1C handoff CP-3 was sent states them"
)
_COPY = re.compile(
    r"^cp 1c t4\.10\b(?P<head>"
    r"(?:[\s():;—–,]*(?:"
    r"t4\.8|t4\.9|public\s+(?:trading|comps?|peers?)|trading(?:\s+comps?)?|comps?|"
    r"precedent(?:\s+(?:m\s*&\s*a|transactions?))?|transactions?|m\s*&\s*a|"
    r"base|low|high|median|peer\s+median|"
    r"ev/ebitda|ev/revenue|ev/rev|tv/ebitda|tv/revenue|tv/rev"
    r")\b)*)"
)
_METHOD_TOKEN = re.compile(r"\b(ev/ebitda|ev/revenue|ev/rev|tv/ebitda|tv/revenue|tv/rev)\b")
_METHOD_ALIASES = {"ev/rev": "ev/revenue", "tv/rev": "tv/revenue"}
_T49_METHOD_SWAP = {
    "ev/ebitda": "tv/ebitda",
    "tv/ebitda": "ev/ebitda",
    "ev/revenue": "tv/revenue",
    "tv/revenue": "ev/revenue",
}
_TRADING_CUES = re.compile(r"\bt4\.8\b|\btrading\b|\bpublic\s+(?:trading|comps?|peers?)\b")
_TXN_CUES = re.compile(
    r"\bt4\.9\b|\bprecedent\b|\btransactions?\b|\bm\s*&\s*a\b|\btv/(?:ebitda|revenue|rev)\b"
)
_LABELLED_PART = re.compile(r"^(low|median|base|high)\s*(?:[:=]\s*|\s+)(.+)$", re.IGNORECASE)
_CASE_KEY = {"low": "Low", "median": "Base", "base": "Base", "high": "High"}
_FIGURE = re.compile(r"\(?-?\d[\d,]*(?:\.\d+)?\)?")
_Y = r"(?:19|20)\d{2}"
_MONTH = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
    r"|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
# A year is a period only when marked as one: after FY/CY/LTM/NTM/fiscal/a half or quarter/a month
# name, before E/A/F, or inside a date; a bare 2000 (or `2000m`) is an amount.
_YEAR = re.compile(
    rf"(?<![\d,.])(?:\b(?:fy|cy|ltm|ntm|fiscal(?:\s+year)?|h[12]|q[1-4]|{_MONTH})(?![a-z])[\s\-'/]*{_Y}"
    rf"(?![\d,.])(?!\s?(?:bn|mn|m|k)\b)"
    rf"|{_Y}[eaf]\b|\d{{1,2}}[/.\-]\d{{1,2}}[/.\-]{_Y}(?!\d)|{_Y}[/\-]\d{{1,2}}[/\-]\d{{1,2}})",
    re.IGNORECASE,
)
_ATTACHED_SCALE = re.compile(
    r"\s?(bn|mn|mm|m|k|millions?|billions?|thousands?)(?![\w&\-])", re.IGNORECASE
)
_BEFORE_CURRENCY = re.compile(r"(US\$|[$€£]|(?<![A-Za-z])[A-Za-z]{3})\s*$")
_SCALE_FACTOR = {"k": 1e3, "m": 1e6, "bn": 1e9, "units": 1.0}
_HEADING = "`### Recovery waterfall`"


@dataclass(frozen=True)
class Case:
    """One case's EV cells as written (None: the row is absent)."""

    name: str  # Low, Base or High
    ev: str
    multiple: str | None
    metric: str | None
    basis: str | None
    unit: str


def _where(figure_name: str) -> _Where:
    return _Where("CP-3", PEER_STATISTICS, figure_name, _HEADING)


def multiple_figure(cell: str, tables: types.ModuleType) -> tuple[float, int] | str:
    """A multiple as written: `8.5x`, `8.5×` or `8.5x (peer median)` is 8.5."""
    text = re.sub(r"\s*\([^)]*\)\s*$", "", _plain(cell))
    return figure(re.sub(r"\s*[x×]$", "", text, flags=re.IGNORECASE), tables)


def _stated(cell: str | None, tables: types.ModuleType) -> bool:
    return cell is not None and not blank(cell, tables)


def ev_figure(case: Case, loaded: Loaded) -> Outcome:
    """The case's EV against the method's own arithmetic: multiple x metric (CP-1C's script)."""
    where = _where(f"{EV} ({case.name})")
    tables = loaded.tables
    if not (_stated(case.multiple, tables) and _stated(case.metric, tables)):
        reason = f"the {EV} for {case.name} states no {MULTIPLE} and {METRIC} to recompute it from"
        return where("not checked", stated=case.ev, reason=reason)
    read_m = multiple_figure(str(case.multiple), tables)
    read_b = figure(str(case.metric), tables)
    if isinstance(read_m, str) or isinstance(read_b, str):
        unread = read_m if isinstance(read_m, str) else read_b
        return where("not checked", stated=case.ev, reason=str(unread))
    value = _implied(read_m[0], read_b[0])
    if value is None:
        why = f"{EV_FORMULA}; the {METRIC} {read_b[0]:g} is not above zero, so there is none"
        return where("disagreed", stated=case.ev, recomputed_label="Not Calculable", reason=why)
    slack = abs(read_m[0]) * half(read_b[1]) + abs(read_b[0]) * half(read_m[1])  # a product
    claim = _Claim(where, case.ev, value, AMOUNT_STEP, case.unit, EV_FORMULA, slack=slack)
    return _judged(claim, tables)


def _implied(multiple: float, metric: float) -> float | None:
    """CP-1C's script's implied EV for one multiple (its Low, Median and High all that one)."""
    peers = core._loaded(PEER_STATISTICS).script
    stats = {
        "statistics_including_outliers": dict.fromkeys(("minimum", "median", "maximum"), multiple)
    }
    implied = peers.implied_ev(
        {"borrower_metric": metric}, stats | {"meaningful_as_sector_multiple": True}
    )
    return None if implied is None else implied["median"]


# --- the copy from CP-1C's T4.10 ---------------------------------------------------------------


@dataclass(frozen=True)
class DualEvInfo:
    """Dual-EV availability in CP-1C's T4.10 and the alternative EV in CP-3's waterfall unit."""

    has_both: bool
    anchored_pool: str | None = None
    alt_pool: str | None = None
    alt_ev: float | None = None
    alt_slack: float = 0.0
    reason: str = ""


def _normalize_method(method: str | None) -> str | None:
    if method is None:
        return None
    norm = _label(method)
    return _METHOD_ALIASES.get(norm, norm)


def _classify_benchmark(text: str) -> str | None:
    norm = _label(text)
    has_tr = bool(_TRADING_CUES.search(norm))
    has_tx = bool(_TXN_CUES.search(norm))
    if has_tr and has_tx:
        return "blended"
    return "T4.8" if has_tr else ("T4.9" if has_tx else None)


def _parse_copy_basis(basis: str | None) -> tuple[str | None, str | None] | None:
    """Return `(method, source)` when `basis` begins `CP-1C T4.10`, else None."""
    claim = _COPY.match(_label(basis or ""))
    if claim is None:
        return None
    head = claim["head"]
    found_method = _METHOD_TOKEN.search(head)
    method = _normalize_method(found_method[1]) if found_method else None
    source = _classify_benchmark(head)
    if source is None and method is not None and method.startswith("tv/"):
        source = "T4.9"
    return method, source


def _t410_source_col(table: Table) -> int | None:
    src = next((i for i, h in enumerate(table[0]) if _label(h).startswith("multiple source")), None)
    if src is not None:
        return src
    return next((i for i, h in enumerate(table[0]) if _label(h) == "source"), None)


def _row_pool(row: list[str], src_col: int | None) -> str | None:
    src_cell = row[src_col] if src_col is not None and src_col < len(row) else ""
    return _classify_benchmark(f"{row[0]} {src_cell}")


def _row_matches_method(
    method_cell: str, req_method: str, pool: str | None, *, allow_cross_pool: bool = False
) -> bool:
    text = re.sub(r"\b(ev|tv)/rev\b", r"\1/revenue", _label(method_cell))
    candidates = {req_method}
    if (allow_cross_pool or pool == "T4.9") and req_method in _T49_METHOD_SWAP:
        candidates.add(_T49_METHOD_SWAP[req_method])
    return any(re.search(rf"\b{re.escape(c)}\b", text) for c in candidates)


def _row_populated(table: Table, row: list[str], case: str, tables: types.ModuleType) -> bool:
    cell, _ = _t410_cell(table, row, case, tables)
    return not (blank(cell, tables) or said_none(cell))


def _select_t410_pool(
    rows: list[tuple[list[str], str | None]], source: str | None
) -> list[tuple[list[str], str | None]]:
    if source is not None:
        return rows
    pools = {pool for _, pool in rows}
    if "T4.8" in pools and "T4.9" in pools:
        return [(r, p) for r, p in rows if p == "T4.8"]
    return rows


def _t410_row(
    table: Table,
    method: str | None,
    case: str,
    tables: types.ModuleType,
    source: str | None = None,
) -> list[str]:
    """The T4.10 row the copy names (by method and optional T4.8/T4.9 source), preferring T4.8
    Public Trading over T4.9 Precedent M&A when both are populated and neither is named."""
    if source == "blended":
        raise _NotChecked(
            "CP-3's EV basis names both Public Trading (T4.8) and Precedent M&A (T4.9)"
        )
    src_col = _t410_source_col(table)
    tagged = [(r, _row_pool(r, src_col)) for r in table[1]]
    if method is not None:
        tagged = [(r, p) for r, p in tagged if _row_matches_method(r[0], method, p)]
    if source in ("T4.8", "T4.9"):
        tagged = [(r, p) for r, p in tagged if p == source]
    if method is None or len(tagged) > 1:
        tagged = [(r, p) for r, p in tagged if _row_populated(table, r, case, tables)]
        tagged = _select_t410_pool(tagged, source)
    if len(tagged) != 1:
        named = f"`{method}` " if method else "with a figure for the case "
        raise _NotChecked(f"CP-1C's T4.10 has {len(tagged) or 'no'} rows {named}")
    if tagged[0][1] == "blended":
        raise _NotChecked("CP-1C's T4.10 row blends Public Trading (T4.8) and Precedent M&A (T4.9)")
    return tagged[0][0]


def _split_labelled(text: str) -> list[str]:
    """Split a combined `Low ...; Median ...; High ...` cell without splitting `/` in parens."""
    parts: list[str] = []
    start = depth = 0
    for i, ch in enumerate(text):
        if ch == "(":
            depth += 1
        elif ch == ")" and depth > 0:
            depth -= 1
        elif depth == 0 and (
            ch in ";/"
            or (
                ch == ","
                and re.match(r"\s*(?:low|median|base|high)\b", text[i + 1 :], re.IGNORECASE)
            )
        ):
            parts.append(text[start:i])
            start = i + 1
    parts.append(text[start:])
    return parts


def _parse_labelled_cell(cell: str) -> dict[str, str]:
    """Parse `Low ...; Median ...; High ...` (or `,` / `/`) into `{Low|Base|High: value}`."""
    text = re.sub(r"^(?:implied\s+)?ev\s*:\s*", "", _plain(cell), flags=re.IGNORECASE)
    labelled: dict[str, str] = {}
    for seg in _split_labelled(text):
        match = _LABELLED_PART.match(seg.strip())
        if match is None:
            continue
        key = _CASE_KEY[match[1].casefold()]
        if key in labelled:
            return {}
        labelled[key] = match[2].strip()
    return labelled


def _t410_cell(
    table: Table, row: list[str], case: str, tables: types.ModuleType
) -> tuple[str, str]:
    """T4.10's implied EV for the case in the row, from its own column (`Low`, `Median` or `Base`,
    `High`) or the SKILL's combined `Implied EV/Low/Median/High` column (slash- or
    semicolon-labelled). A combined cell with fewer than three parts is returned only when it
    states no figure (blank, or says none); any other is not read as every case's figure."""
    for name in T410_CASES[case]:
        try:
            index, header = column(table, name, "CP-1C's T4.10")
            return row[index], header
        except _NotChecked:
            continue
    found = [
        i
        for i, h in enumerate(table[0])
        if "low/median/high" in _label(h) or "low/base/high" in _label(h)
    ]
    if len(found) != 1:
        raise _NotChecked(f"CP-1C's T4.10 has no `{T410_CASES[case][0]}` column")
    cell, header = row[found[0]], table[0][found[0]]
    labelled = _parse_labelled_cell(cell)
    if {"Low", "Base", "High"} <= labelled.keys():
        return labelled[case], header
    parts = [p.strip() for p in _plain(cell).split("/")]
    if len(parts) < 3:
        if blank(cell, tables) or said_none(cell):
            return cell, header
        raise _NotChecked(f"CP-1C's T4.10 cell `{cell}` states no Low, Median and High")
    return parts[-3:][("Low", "Base", "High").index(case)], header


def _row_multiple(
    table: Table, row: list[str], case: str, tables: types.ModuleType
) -> tuple[float, float, tuple[float, int], tuple[str, str], str]:
    """Return `(multiple, slack, ev_fig, ev_pair, metric_cell)` for one T4.10 row."""
    cell, header = _t410_cell(table, row, case, tables)
    if blank(cell, tables) or said_none(cell):
        raise _NotChecked(f"CP-1C's T4.10 states no figure for {case} (`{cell}`)")
    metric_index, metric_header = column(table, "Borrower Metric", "CP-1C's T4.10")
    metric_cell = row[metric_index]
    ev, metric = figure(core.bare(cell), tables), borrower_metric(metric_cell, tables)
    if isinstance(ev, str) or metric[0] <= 0:
        raise _NotChecked("CP-1C's T4.10 implied EV or borrower metric is not read")
    factor = _scale_factor((cell, header), (metric_cell, metric_header))
    value, half_unit = metric[0] * factor, half(metric[1]) * factor
    mult = ev[0] / value
    return (
        mult,
        quotient_slack(ev[0], half(ev[1]), value, half_unit),
        ev,
        (cell, header),
        metric_cell,
    )


def _t410_multiple(
    text: str,
    method: str | None,
    case: str,
    tables: types.ModuleType,
    source: str | None = None,
) -> tuple[float, float]:
    """T4.10's multiple for the case (its implied EV over its borrower metric) and the bound their
    displayed rounding puts on it; `_NotChecked` when T4.10 states none or cannot be read."""
    table = register_table(text, "T4.10")
    if isinstance(table, str):
        raise _NotChecked(f"CP-1C's handoff: {table}")
    row = _t410_row(table, method, case, tables, source=source)
    mult, slack, _, _, _ = _row_multiple(table, row, case, tables)
    return mult, slack


@dataclass(frozen=True)
class _Cp3Context:
    """CP-3's Base case unit, metric and anchored T4.10 family for alternative EV conversion."""

    is_copy: bool
    base_metric: str | None
    unit: str
    anchored_family: str | None
    anchored_row: list[str] | None


@dataclass(frozen=True)
class _RebaseContext:
    """Parsed CP-3 metric figure, unit and anchored T4.10 metadata for metric rebasing."""

    cp3_m: tuple[float, int]
    cp3_curr: str | None
    cp3_scale: str | None
    anchored_family: str | None
    anchored_row: list[str] | None


def _metric_family(method_text: str | None, metric_text: str | None = None) -> str | None:
    """Classify a T4.10 row or basis as `'ebitda'`, `'revenue'`, or None."""
    for raw in (method_text, metric_text):
        text = _label(raw or "")
        if re.search(r"\bebitda\b", text):
            return "ebitda"
        if re.search(r"\brev(?:enue)?\b", text):
            return "revenue"
    return None


def _metric_in_cp3_unit(
    table: Table,
    row: list[str],
    cp3_unit: tuple[str | None, str | None],
    tables: types.ModuleType,
) -> tuple[tuple[float, int], float]:
    metric_index, metric_header = column(table, "Borrower Metric", "CP-1C's T4.10")
    m_cell = row[metric_index]
    t410_m = borrower_metric(m_cell, tables)
    cell_curr, cell_scale = metric_unit(m_cell)
    m_curr = cell_curr or currency_of(metric_header)
    m_scale = cell_scale or scale_of(metric_header, heading=True)
    cp3_curr, cp3_scale = cp3_unit
    if m_curr and cp3_curr and m_curr != cp3_curr:
        raise _NotChecked(
            f"CP-1C T4.10's borrower metric is in {m_curr} while CP-3's waterfall is in {cp3_curr}"
        )
    m_factor = _SCALE_FACTOR[m_scale] / _SCALE_FACTOR[cp3_scale] if m_scale and cp3_scale else 1.0
    return t410_m, m_factor


def _same_cp3_metric(
    table: Table, row: list[str], ctx: _RebaseContext, tables: types.ModuleType
) -> bool | None:
    try:
        t410_m, m_factor = _metric_in_cp3_unit(table, row, (ctx.cp3_curr, ctx.cp3_scale), tables)
    except _NotChecked:
        return None
    tol = half(ctx.cp3_m[1]) + half(t410_m[1]) * m_factor
    return abs(ctx.cp3_m[0] - t410_m[0] * m_factor) <= tol


def _copied_metric_ev(
    table: Table,
    alt_row: list[str],
    ctx: _RebaseContext,
    tables: types.ModuleType,
) -> tuple[tuple[float, float] | None, str]:
    """Rebase `alt_row` onto CP-3's metric only when families match; surface unreadable errors."""
    try:
        metric_index, _ = column(table, "Borrower Metric", "CP-1C's T4.10")
    except _NotChecked as err:
        return None, str(err)
    alt_family = _metric_family(alt_row[0], alt_row[metric_index])
    if ctx.anchored_family is None or alt_family != ctx.anchored_family:
        return None, ""
    try:
        mult, m_slack, _, _, _ = _row_multiple(table, alt_row, "Base", tables)
        t410_m, m_factor = _metric_in_cp3_unit(
            table, alt_row, (ctx.cp3_curr, ctx.cp3_scale), tables
        )
    except _NotChecked as err:
        same = (
            _same_cp3_metric(table, ctx.anchored_row, ctx, tables)
            if ctx.anchored_row is not None
            else None
        )
        return (None, "") if same is True else (None, str(err))
    tol = half(ctx.cp3_m[1]) + half(t410_m[1]) * m_factor
    if abs(ctx.cp3_m[0] - t410_m[0] * m_factor) <= tol:
        return None, ""
    slack = abs(mult) * half(ctx.cp3_m[1]) + abs(ctx.cp3_m[0]) * m_slack
    return (mult * ctx.cp3_m[0], slack), ""


def _alt_ev_in_cp3_unit(
    table: Table,
    alt_row: list[str],
    alt_pool: str,
    cp3_context: _Cp3Context,
    tables: types.ModuleType,
) -> tuple[float | None, float, str]:
    """Convert `alt_row`'s Base implied EV to `cp3_unit` (or multiply by `cp3_base_metric`)."""
    cell, header = _t410_cell(table, alt_row, "Base", tables)
    ev = figure(core.bare(cell), tables)
    if isinstance(ev, str):
        return None, 0.0, f"CP-1C T4.10's {alt_pool} Base EV (`{cell}`) could not be read"
    ev_curr = currency_of(cell) or currency_of(header)
    ev_scale = scale_of(cell) or scale_of(header, heading=True)
    cp3_curr, cp3_scale = currency_of(cp3_context.unit), scale_of(cp3_context.unit)
    if ev_curr and cp3_curr and ev_curr != cp3_curr:
        why = f"CP-1C T4.10's {alt_pool} EV is in {ev_curr} while CP-3's waterfall is in {cp3_curr}"
        return None, 0.0, why
    cp3_m = (
        figure(core.bare(str(cp3_context.base_metric)), tables)
        if _stated(cp3_context.base_metric, tables)
        else None
    )
    if cp3_context.is_copy and isinstance(cp3_m, tuple):
        rebase_ctx = _RebaseContext(
            cp3_m, cp3_curr, cp3_scale, cp3_context.anchored_family, cp3_context.anchored_row
        )
        rebased, err = _copied_metric_ev(table, alt_row, rebase_ctx, tables)
        if err:
            return None, 0.0, err
        if rebased is not None:
            return rebased[0], rebased[1], ""
    ev_factor = (
        _SCALE_FACTOR[ev_scale] / _SCALE_FACTOR[cp3_scale] if ev_scale and cp3_scale else 1.0
    )
    return ev[0] * ev_factor, half(ev[1]) * ev_factor, ""


def _pick_alt_row(rows: list[list[str]], method: str | None, alt_pool: str) -> list[str] | None:
    if len(rows) == 1:
        return rows[0]
    if method is not None:
        matched = [
            r for r in rows if _row_matches_method(r[0], method, alt_pool, allow_cross_pool=True)
        ]
        if len(matched) == 1:
            return matched[0]
    return None


def _populated_base_row(table: Table, row: list[str], tables: types.ModuleType) -> bool:
    try:
        cell, _ = _t410_cell(table, row, "Base", tables)
    except _NotChecked:
        return False
    return not (blank(cell, tables) or said_none(cell)) and not isinstance(
        figure(core.bare(cell), tables), str
    )


def _anchored_metric_family(
    table: Table, method: str | None, anchored_row: list[str] | None
) -> str | None:
    if (fam := _metric_family(method)) is not None:
        return fam
    if anchored_row is None:
        return None
    try:
        m_idx, _ = column(table, "Borrower Metric", "CP-1C's T4.10")
        m_cell = anchored_row[m_idx]
    except _NotChecked:
        m_cell = ""
    return _metric_family(anchored_row[0], m_cell)


def dual_ev_alternative(
    cp1c_text: str,
    anchored_basis: str | None,
    cp3_base_metric: str | None,
    cp3_unit: str,
    tables: types.ModuleType,
) -> DualEvInfo:
    """Inspect CP-1C's T4.10 for separate populated T4.8 and T4.9 Base EVs and return the
    alternative EV in `cp3_unit` when both exist."""
    table = register_table(cp1c_text, "T4.10")
    if isinstance(table, str):
        return DualEvInfo(has_both=False)
    src_col = _t410_source_col(table)
    by_pool: dict[str, list[list[str]]] = {"T4.8": [], "T4.9": []}
    for row in table[1]:
        pool = _row_pool(row, src_col)
        if pool in by_pool and _populated_base_row(table, row, tables):
            by_pool[pool].append(row)
    if not (by_pool["T4.8"] and by_pool["T4.9"]):
        return DualEvInfo(has_both=False)
    parsed = _parse_copy_basis(anchored_basis)
    method = parsed[0] if parsed else None
    src = parsed[1] if parsed else _classify_benchmark(anchored_basis or "")
    anchored_pool = "T4.9" if src == "T4.9" else "T4.8"
    alt_pool = "T4.8" if anchored_pool == "T4.9" else "T4.9"
    alt_row = _pick_alt_row(by_pool[alt_pool], method, alt_pool)
    if alt_row is None:
        why = f"CP-1C T4.10 has {len(by_pool[alt_pool])} populated {alt_pool} rows for comparison"
        return DualEvInfo(True, anchored_pool, alt_pool, None, 0.0, why)
    anchored_row = _pick_alt_row(by_pool[anchored_pool], method, anchored_pool)
    anchored_family = _anchored_metric_family(table, method, anchored_row)
    cp3_ctx = _Cp3Context(
        parsed is not None, cp3_base_metric, cp3_unit, anchored_family, anchored_row
    )
    alt_ev, alt_slack, reason = _alt_ev_in_cp3_unit(table, alt_row, alt_pool, cp3_ctx, tables)
    return DualEvInfo(True, anchored_pool, alt_pool, alt_ev, alt_slack, reason)


def _metric_figures(cell: str) -> list[re.Match[str]]:
    """The metric's figures after removing marked periods and one bare year beside an amount.

    Keep the matches so the amount's own currency and scale can be read at its position.
    """
    text = _YEAR.sub(" ", _plain(cell))
    hits = list(_FIGURE.finditer(text))
    if len(hits) != 2:
        return hits
    bare_years = [
        hit
        for hit in hits
        if re.fullmatch(rf"\(?{_Y}\)?", hit[0])
        and not _BEFORE_CURRENCY.search(text[: hit.start()])
        and not _ATTACHED_SCALE.match(text[hit.end() :])
    ]
    if len(bare_years) != 1:
        return hits
    return [hit for hit in hits if hit is not bare_years[0]]


def borrower_metric(cell: str, tables: types.ModuleType) -> tuple[float, int]:
    """T4.10's borrower metric: the one figure in its cell once a period (`FY2024`, `LTM Dec-2025`
    year) is set aside; `_NotChecked` when it is not one figure."""
    found = _metric_figures(cell)
    if len(found) != 1:
        raise _NotChecked(f"the borrower metric `{cell}` is not one figure")
    read = figure(found[0][0], tables)
    if isinstance(read, str):
        raise _NotChecked(read)
    return read


def metric_unit(cell: str) -> tuple[str | None, str | None]:
    """The currency and scale the borrower metric's own figure carries: a code or symbol directly
    before it, a scale word or letter directly after it; never other words in the cell."""
    hits = _metric_figures(cell)
    if len(hits) != 1:
        return None, None
    amount = hits[0]
    before = _BEFORE_CURRENCY.search(amount.string[: amount.start()])
    after = _ATTACHED_SCALE.match(amount.string[amount.end() :])
    return (
        currency_of(before[1]) if before else None,
        scale_of(after[1]) if after else None,
    )


def _scale_factor(ev: tuple[str, str], metric: tuple[str, str]) -> float:
    """What the borrower metric is multiplied by to be in the implied EV's scale. Each unit is its
    cell's, else its column header's; two stated currencies that differ are `_NotChecked`; a scale
    not stated on both sides leaves the metric as written (1)."""
    metric_cell_currency, metric_cell_scale = metric_unit(metric[0])
    ev_currency = currency_of(ev[0]) or currency_of(ev[1])
    metric_currency = metric_cell_currency or currency_of(metric[1])
    if ev_currency and metric_currency and ev_currency != metric_currency:
        raise _NotChecked(
            f"the implied EV is in {ev_currency} and the borrower metric in {metric_currency}"
        )
    ev_scale = scale_of(ev[0]) or scale_of(ev[1], heading=True)
    metric_scale = metric_cell_scale or scale_of(metric[1], heading=True)
    if not (ev_scale and metric_scale):
        return 1.0
    return _SCALE_FACTOR[metric_scale] / _SCALE_FACTOR[ev_scale]


def ev_copy(case: Case, loaded: Loaded, upstream: Upstream) -> Outcome | None:
    """When the case's basis begins `CP-1C T4.10`, its multiple against T4.10's for the case in
    the CP-1C handoff CP-3 was sent; None when the basis does not claim the copy."""
    parsed = _parse_copy_basis(case.basis)
    if parsed is None:
        return None
    method, source = parsed
    where = _where(f"{MULTIPLE} ({case.name}) from CP-1C T4.10")
    stated = case.multiple
    try:
        if "CP-1C" not in upstream:
            raise _NotChecked("CP-3 was not sent CP-1C's handoff, which the basis names")
        if not _stated(stated, loaded.tables):
            raise _NotChecked(f"the case states no {MULTIPLE} to compare with T4.10's")
        sent, slack = _t410_multiple(
            upstream["CP-1C"], method, case.name, loaded.tables, source=source
        )
    except _NotChecked as why:
        return where("not checked", stated=stated, reason=str(why))
    text = re.sub(r"\s*\([^)]*\)\s*$", "", _plain(str(stated)))
    text = re.sub(r"\s*[x×]$", "", text, flags=re.IGNORECASE)
    copy = _Claim(where, text, sent, RATIO_STEP, "x", COPY_FORMULA, slack=slack)
    return _judged(copy, loaded.tables)


def outcomes(case: Case, loaded: Loaded, upstream: Upstream) -> list[Outcome]:
    """The case's EV: its basis owed, its arithmetic and, when copied, its multiple."""
    if blank(case.ev, loaded.tables) or said_none(case.ev):
        reason = f"CP-3 states no enterprise value can be supported for {case.name}: `{case.ev}`"
        return [_where(f"{EV} ({case.name})")("not checked", stated=case.ev, reason=reason)]
    if not _stated(case.basis, loaded.tables):
        why = (
            f"{_HEADING} states an {EV} for {case.name} with no {BASIS}: state the metric and "
            "period it values, the multiple or other basis, and where each came from (CP-1C "
            "T4.10, or the evidence you were given), or write the value `Not supplied: <reason>`."
        )
        return [_where(f"{BASIS} ({case.name})")("missing", stated=case.ev, reason=why)]
    copied = ev_copy(case, loaded, upstream)
    return [ev_figure(case, loaded), *([copied] if copied is not None else [])]
