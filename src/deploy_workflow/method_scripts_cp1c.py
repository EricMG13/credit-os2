"""CP-1C's method script, `peer_statistics.py`, run on T4.6 and T4.10 (harness:
`deploy_workflow.method_scripts`).

Validates T4.6 peer statistics under minimum-N gates (median 3, quartile 4, average 5),
T4.10 dual-EV separation (`T4.8` Public Trading vs `T4.9` Precedent M&A), component EV and
EV/EBITDA cross-checks, comparability contradictions (`T4.2`, `T4.5`, `T4.8`, `T4.9`), and
Tier-2 press-reported precedent deal disclosure.
"""

import calendar
import re
import types
from dataclasses import dataclass, replace
from datetime import date
from typing import Any

from deploy_workflow import method_scripts as core
from deploy_workflow import method_scripts_cp3_ev as cp3_ev
from deploy_workflow.method_scripts import (
    Loaded,
    Outcome,
    Table,
    Upstream,
    _label,
    _plain,
    blank,
    currency_of,
    figure,
    half,
    register_table,
    said_none,
    scale_of,
)

PEER_STATISTICS = cp3_ev.PEER_STATISTICS
BENCHMARKS = ("T4.3", "T4.4", "T4.5", "T4.8", "T4.9")
STATS = {"Avg": "average", "Median": "median", "Min": "minimum", "Max": "maximum"}
QUARTILE_STATS = {"Q1": "q1", "Q3": "q3"}
EV_CASES = {"Low": "Min", "Base": "Median", "High": "Max"}
ABBREVIATIONS = {
    "lev": "leverage",
    "rev": "revenue",
    "int": "interest",
    "adj": "adjusted",
    "sr": "senior",
    "sec": "secured",
    "cov": "coverage",
}
NOT_METRICS = ("entity", "txn name", "period", "currency", "source", "date", "type", "metric def")
STATS_FORMULA = (
    "Peer statistics over the comparable peers T4.3 to T4.5, T4.8 and T4.9 state for the metric "
    "(Comp Status Comparable or Comparable with Limitations; Calc Status not Provisional), with or "
    "without T4.7's outliers as T4.6's N says, under the method's gates: median 3, average 5, "
    "none below 2 (peer_statistics.py)"
)
EV_FORMULA = (
    "Implied EV Low / Median / High = T4.6's Min / Median / Max peer multiple x the borrower "
    "metric (REF_CP-1C_06C; peer_statistics.py implied_ev)"
)
QUARTILE_FORMULA = (
    "Peer Q1 and Q3 over the comparable peers by inclusive linear interpolation (Excel "
    "PERCENTILE.INC), from 4 peers (peer_statistics.py)"
)
EV_IDENTITY_FORMULA = "Enterprise Value = Market Cap + Total Debt - Cash"
EV_MULTIPLE_FORMULA = "EV / EBITDA = Enterprise Value / EBITDA"
CP1C_NOTE = (
    "Python checks T4.6 and T4.10 after you answer, with the method's own `peer_statistics.py` "
    "(you cannot run it): each metric's Peer Avg, Median, Min and Max from the peer rows of T4.3 "
    "to T4.5, T4.8 and T4.9 (their Comp Status and Calc Status, T4.7's outliers) under the "
    "method's minimum-N gates, and each T4.10 Low, Median and High as T4.6's Min, Median and Max "
    "multiple times the borrower metric. Q1 and Q3 are inclusive (Excel PERCENTILE.INC). So "
    "name each T4.6 metric as its column is named, write "
    "each value with its unit (`11.5x`, `24.0%`), mark the borrower's own row `(borrower)`, and "
    "state as N the peers the statistics use. A figure that disagrees is sent back for repair; "
    "one whose input is missing is not checked, never read as zero. "
    "Keep Public Trading (T4.8) and Precedent M&A (T4.9) in separate T4.6/T4.10 rows, never "
    "blended. Python cross-checks `EV = market_cap + debt - cash` and `EV/EBITDA`, refuses "
    "unqualified `Comparable` with IFRS 16/US GAAP, Adjusted/Reported EBITDA, or >6-month lag "
    "vs CP-1 LTM end, and requires Tier-2 disclosure for press-reported T4.9 deals.\n\n"
)

_BLENDED_TERMS = re.compile(r"\b(?:blended|combined|mixed|pooled)\b")
_TRADING_CUES = re.compile(r"\bt4\.8\b|\btrading\b|\bpublic\s+(?:trading|comps?|peers?)\b")
_TXN_CUES = re.compile(
    r"\bt4\.9\b|\bprecedent\b|\btransactions?\b|\bm\s*&\s*a\b|\btv/(?:ebitda|rev|revenue)\b"
)
_POOL_WORDS = re.compile(
    r"\b(?:public|trading|precedent|transactions?|m\s*&\s*a|comps?|comparables?"
    r"|peers?|multiples?|method|implied\s+ev|deal)\b"
)
_T49_ALIAS = {
    "tv/ebitda": "ev/ebitda",
    "ev/ebitda": "tv/ebitda",
    "tv/revenue": "ev/revenue",
    "ev/revenue": "tv/revenue",
}
_GAP_TOKENS = ("-", "—", "–")


def _contradiction(fig: str, reg: str, entity: str, stated: str, reason: str) -> Outcome:
    st, r = stated, reason
    return Outcome("CP-1C", PEER_STATISTICS, fig, reg, entity, "contradicted", stated=st, reason=r)


def _is_missing(cell: str, tables: types.ModuleType) -> bool:
    text = _plain(cell)
    return not text or blank(cell, tables) or said_none(cell) or text in _GAP_TOKENS


def _strip_unit(cell: str) -> str:
    return re.sub(r"\s*[x×%]\s*(?=\)?$)", "", _plain(cell), flags=re.IGNORECASE)


def _benchmark_source(text: str) -> str | None:
    lower = _plain(text).casefold()
    has_tr, has_tx = bool(_TRADING_CUES.search(lower)), bool(_TXN_CUES.search(lower))
    if _BLENDED_TERMS.search(lower) or (has_tr and has_tx):
        return "blended"
    return "T4.8" if has_tr else ("T4.9" if has_tx else None)


def _key(name: str) -> str:
    text = re.sub(r"\s*\((?:x|%|times|percent)\)\s*$", "", _label(name))
    return " ".join(ABBREVIATIONS.get(w, w) for w in text.split())


def _base_metric(cell: str) -> str:
    stripped = re.sub(r"\(\s*t4\.\d+\s*\)|\bt4\.\d+\b", " ", _plain(cell), flags=re.IGNORECASE)
    text = re.sub(r"\(\s*\)", " ", _POOL_WORDS.sub(" ", _key(stripped)))
    return re.sub(r"\s+", " ", text).strip()


def _t49_alt(base: str) -> str | None:
    head, sep, tail = base.partition(" ")
    return f"{s}{sep}{tail}".strip() if (s := _T49_ALIAS.get(head)) else None


def _canonical_metric(base: str, register: str | None) -> str:
    head, _, _ = base.partition(" ")
    return (_t49_alt(base) or base) if register == "T4.9" and head.startswith("tv/") else base


def _unit(cell: str, header: str) -> str:
    t = _plain(cell).rstrip(") ")
    if t.endswith("%") or "(%)" in header:
        return "%"
    return (
        "x"
        if re.search(r"\d\s*[x×]$", t, re.IGNORECASE) or re.search(r"\((?:x|×)\)", header)
        else ""
    )


@dataclass(frozen=True)
class _Peer:
    entity: str
    cell: str
    unit: str
    comparability: str
    status: str


@dataclass(frozen=True)
class _Series:
    register: str
    peers: tuple[_Peer, ...]


def _status_columns(header: list[str]) -> tuple[int | None, int | None]:
    comp = [i for i, h in enumerate(header) if "comp" in _label(h).split("/")[-1]]
    calc = [i for i, h in enumerate(header) if _label(h).startswith("calc")]
    return (comp[0] if len(comp) == 1 else None), (calc[0] if len(calc) == 1 else None)


def _statuses(row: list[str], comp: int | None, calc: int | None) -> tuple[str, str]:
    if comp is None:
        return "", ""
    cell = _plain(row[comp])
    if comp == calc and "/" in cell:
        first, _, second = cell.partition("/")
        return second.strip(), first.strip()
    return cell, _plain(row[calc]) if calc is not None else ""


def _columns(table: Table) -> dict[str, list[tuple[int, int | None, str]]]:
    header, rows = table
    out: dict[str, list[tuple[int, int | None, str]]] = {}
    for i, name in enumerate(header):
        if _label(name).startswith(NOT_METRICS) or "status" in _label(name):
            continue
        out.setdefault(_key(name), []).append((i, None, name))
        parts = [p.strip() for p in _plain(name).split("/")]
        cells = [_plain(r[i]) for r in rows if _plain(r[i])]
        if len(parts) > 1 and cells and all(len(c.split("/")) == len(parts) for c in cells):
            tail = parts[-1].split()[-1]
            for n, part in enumerate(parts):
                for spelt in {part, f"{part} {tail}"}:
                    out.setdefault(_key(spelt), []).append((i, n, name))
    return out


def _series(text: str, metric: str, register: str | None = None) -> _Series | str:
    registers = (register,) if register in ("T4.8", "T4.9") else BENCHMARKS
    found: list[_Series] = []
    base = _base_metric(metric)
    for ident in registers:
        if isinstance(table := register_table(text, ident), str):
            continue
        cols = _columns(table)
        slots = (
            cols.get(_key(metric))
            or cols.get(base)
            or (cols.get(alt, []) if ident == "T4.9" and (alt := _t49_alt(base)) else [])
        )
        comp, calc = _status_columns(table[0])
        for at, part, header in slots:
            peers = []
            for row in table[1]:
                pcs = _plain(row[at]).split("/")
                cell = row[at] if part is None else (pcs[part] if part < len(pcs) else "")
                peers.append(
                    _Peer(_plain(row[0]), cell, _unit(cell, header), *_statuses(row, comp, calc))
                )
            found.append(_Series(ident, tuple(peers)))
    return (
        found[0]
        if len(found) == 1
        else f"{'no' if not found else len(found)} benchmark columns hold `{metric}`"
    )


@dataclass(frozen=True)
class _Stated:
    metric: str
    borrower: str
    stats: dict[str, str]
    quartiles: dict[str, str]
    n: str


def _t46_rows(text: str) -> list[_Stated] | str:
    if isinstance(table := register_table(text, "T4.6"), str):
        return table
    header = [_label(h) for h in table[0]]

    def at(*names: str) -> int | None:
        found = [i for i, h in enumerate(header) if h in names]
        return found[0] if len(found) == 1 else None

    joined = next((i for i, h in enumerate(header) if "avg/median/min/max" in h), None)
    own = {s: at(f"peer {s.casefold()}", s.casefold()) for s in STATS}
    own["Avg"] = own["Avg"] if own["Avg"] is not None else at("peer average", "average")
    metric, borrower, n = at("metric"), at("borrower value"), at("n")
    if metric is None or n is None or (joined is None and None in own.values()):
        return "T4.6 has no Metric, N or peer statistic columns"
    both = next((i for i, h in enumerate(header) if h.replace(" ", "") == "q1/q3"), None)
    apart = {q: at(q.casefold(), f"peer {q.casefold()}") for q in QUARTILE_STATS}
    rows = []
    for row in table[1]:
        if joined is not None:
            parts = [p.strip() for p in _plain(row[joined]).split("/")]
            cells = dict(zip(STATS, parts, strict=False)) if len(parts) == 4 else {}
        else:
            cells = {s: row[i] for s, i in own.items() if i is not None}
        q_cells = {q: row[i] for q, i in apart.items() if i is not None}
        if both is not None:
            qp = [p.strip() for p in _plain(row[both]).split("/")]
            q_cells = (
                dict(zip(QUARTILE_STATS, qp, strict=True))
                if len(qp) == 2
                else ({} if _states_number(row[both]) else dict.fromkeys(QUARTILE_STATS, row[both]))
            )
        rows.append(
            _Stated(
                _plain(row[metric]),
                row[borrower] if borrower is not None else "",
                cells,
                q_cells,
                row[n],
            )
        )
    return rows


def _issuer(text: str) -> set[str]:
    head = text.lstrip("\ufeff").split("\n---", 1)[0] if text.lstrip().startswith("---") else ""
    pat = r"^issuer_(?:name|id):\s*[\"']?(.+?)[\"']?\s*$"
    return {_label(f) for f in re.findall(pat, head, re.MULTILINE) if f.strip()}


COMPARABILITY: tuple[str, ...] = (
    "comparable with limitations",
    "not comparable",
    "insufficient information",
    "comparable",
)
CALCULATION: tuple[str, ...] = (
    "reported",
    "calculated",
    "derived",
    "provisional",
    "not comparable",
    "insufficient information",
)


def _closed(cell: str, words: tuple[str, ...]) -> str:
    text = _label(cell)
    return next((w for w in words if re.match(rf"{re.escape(w)}\b", text)), _plain(cell))


def _value(cell: str) -> str | None:
    text = _plain(cell)
    if (
        not text
        or text in core.NOT_APPLICABLE
        or said_none(text)
        or text.casefold().startswith(core.GAP_WORDS)
    ):
        return None
    return _strip_unit(text)


def _payloads(
    series: _Series, stated: _Stated, text: str, outliers: set[str]
) -> list[list[dict[str, Any]]]:
    issuer = _issuer(text)

    def marked(entity: str) -> bool:
        name = _label(entity)
        return "borrower" in name or name in issuer

    def payload(peers: list[_Peer]) -> list[dict[str, Any]]:
        return [
            {
                "name": p.entity,
                "value": _value(p.cell),
                "comparability": _closed(p.comparability, COMPARABILITY),
                "calculation_status": _closed(p.status, CALCULATION) or None,
                "outlier": _label(p.entity) in outliers,
            }
            for p in peers
        ]

    peers = list(series.peers)
    if any(marked(p.entity) for p in peers):
        return [payload([p for p in peers if not marked(p.entity)])]
    same = [p for p in peers if _label(core.bare(p.cell)) == _label(core.bare(stated.borrower))]
    return [payload(peers), *([payload([p for p in peers if p not in same])] if same else [])]


def _outliers(text: str, metric: str, register: str | None = None) -> set[str]:
    if isinstance(table := register_table(text, "T4.7"), str):
        return set()
    header = [_label(h) for h in table[0]]
    if "entity" not in header or "metric" not in header:
        return set()
    e, m = header.index("entity"), header.index("metric")
    want = _canonical_metric(_base_metric(metric), register)
    out: set[str] = set()
    for row in table[1]:
        src = _benchmark_source(row[m])
        if register in ("T4.8", "T4.9") and src in ("T4.8", "T4.9") and src != register:
            continue
        if (
            _key(row[m]) == _key(metric)
            or _canonical_metric(_base_metric(row[m]), register) == want
        ):
            out.add(_label(row[e]))
    return out


def _statistics(
    stated: _Stated, text: str, loaded: Loaded, register: str | None = None
) -> tuple[dict[str, Any], float, str, str]:
    series = _series(text, stated.metric, register=register)
    if isinstance(series, str):
        raise core._NotChecked(series)
    if isinstance(n := figure(stated.n, loaded.tables), str):
        raise core._NotChecked(f"T4.6 states no N for `{stated.metric}` ({n})")
    found: list[dict[str, Any]] = []
    outliers = _outliers(text, stated.metric, register=series.register)
    for peers in _payloads(series, stated, text, outliers):
        try:
            result = loaded.script.analyse({"metric": stated.metric, "peers": peers})
        except ValueError as error:
            raise core._NotChecked(f"the script refused the peer rows: {error}") from error
        for key in ("statistics_including_outliers", "statistics_excluding_outliers"):
            if (ver := result.get(key)) is not None and ver["n"] == n[0] and ver not in found:
                found.append(ver)
    if len(found) != 1:
        why = "no" if not found else f"{len(found)} different"
        raise core._NotChecked(f"{why} peer sets in {series.register} give T4.6's N of {stated.n}")
    units = {p.unit for p in series.peers if not blank(p.cell, loaded.tables)}
    rnd = [
        0.0 if isinstance(r := figure(_strip_unit(p.cell), loaded.tables), str) else half(r[1])
        for p in series.peers
    ]
    return (
        found[0],
        max(rnd, default=0.0),
        (units.pop() if len(units) == 1 else ""),
        series.register,
    )


def _states_number(cell: str) -> bool:
    return bool(re.match(r"^\s*\(?\s*[-+]?\s*\d", re.sub(r"^([(\s]*)[–−]", r"\1-", _plain(cell))))


def _stat(
    where: core._Where,
    cell: str,
    found: tuple[float | None, int],
    basis: tuple[str, float],
    tables: types.ModuleType,
) -> Outcome:
    (val, n), (unit, slack) = found, basis
    if blank(cell, tables) or not _states_number(cell):
        if val is None and said_none(cell):
            return where("agreed", stated=cell, reason=STATS_FORMULA)
        msg = (
            f"`{cell}` states no figure where the method's gate gives none at N={n}"
            if val is None
            else f"`{cell}` states no figure where the script computes one"
        )
        return where("not checked", stated=cell, recomputed=val, reason=msg)
    if _unit(cell, "") not in (unit, "") or not unit:
        return where(
            "not checked",
            stated=cell,
            reason=f"`{cell}` and its peer values are not both in `x` or `%`",
        )
    if val is None:
        return where(
            "disagreed",
            stated=cell,
            recomputed_label="Not Calculable",
            reason=f"{STATS_FORMULA}; at N={n} the method's gate gives none",
        )
    return core._judged(
        core._Claim(where, _strip_unit(cell), val, 1e-9, unit, STATS_FORMULA, slack=slack), tables
    )


def _t46(stated: _Stated, text: str, loaded: Loaded) -> tuple[list[Outcome], str | None]:
    if (source := _benchmark_source(stated.metric)) == "blended":
        why = (
            "T4.6 blends Public Trading (T4.8) and Precedent M&A (T4.9) multiples into one pool; "
            "report T4.8 and T4.9 in separate T4.6 rows"
        )
        fig = f"Benchmark separation: {stated.metric}"
        return [_contradiction(fig, "T4.6", stated.metric, stated.metric, why)], None

    def where(stat: str) -> core._Where:
        return core._Where("CP-1C", PEER_STATISTICS, f"Peer {stat}: {stated.metric}", "T4.6")

    def unread(why: str) -> list[Outcome]:
        return [
            where(q)("not checked", stated=stated.quartiles.get(q, ""), reason=why)
            for q in QUARTILE_STATS
        ]

    if len(stated.stats) != 4:
        why = "the joined peer statistic cell is not four figures"
        return [*(where(s)("not checked", reason=why) for s in STATS), *unread(why)], source
    try:
        version, slack, unit, register = _statistics(stated, text, loaded, register=source)
    except core._NotChecked as error:
        cause = str(error)
        return [
            *(where(s)("not checked", stated=stated.stats[s], reason=cause) for s in STATS),
            *unread(cause),
        ], source
    basis = ((unit, slack), loaded.tables)
    outcomes = [
        _stat(where(s), stated.stats[s], (version[k], version["n"]), *basis)
        for s, k in STATS.items()
    ]
    for q, k in QUARTILE_STATS.items():
        if (cell := stated.quartiles.get(q)) is None:
            outcomes.append(where(q)("not checked", reason="T4.6 gives no cell for this quartile"))
        else:
            out = _stat(where(q), cell, (version[k], version["n"]), *basis)
            outcomes.append(
                replace(out, reason=out.reason.replace(STATS_FORMULA, QUARTILE_FORMULA))
            )
    return outcomes, register


# --- T4.10 -------------------------------------------------------------------------------------

_T46ByKey = dict[tuple[str, str | None], list[_Stated]]
_T46ByBase = dict[str, list[tuple[str | None, _Stated]]]


def _build_t46_index(
    rows: list[_Stated], resolved: dict[int, str | None]
) -> tuple[_T46ByKey, _T46ByBase]:
    by_key: _T46ByKey = {}
    by_base: _T46ByBase = {}
    for idx, r in enumerate(rows):
        if (src := _benchmark_source(r.metric)) == "blended":
            continue
        reg = src or resolved.get(idx)
        if base := _canonical_metric(_base_metric(r.metric), reg):
            by_key.setdefault((base, reg), []).append(r)
            by_base.setdefault(base, []).append((reg, r))
    return by_key, by_base


def _match_t46_row(
    method: str, row_source: str | None, by_key: _T46ByKey, by_base: _T46ByBase
) -> tuple[_Stated | None, str | None]:
    base = _canonical_metric(_base_metric(method), row_source)
    if not base:
        return None, None
    if row_source in ("T4.8", "T4.9"):
        matches = by_key.get((base, row_source), [])
        return (matches[0] if len(matches) == 1 else None), None
    t49_base = _canonical_metric(base, "T4.9")
    if by_key.get((base, "T4.8")) and by_key.get((t49_base, "T4.9")):
        return None, (
            "T4.10 must state whether it uses T4.8 (Public Trading) or T4.9 (Precedent M&A) "
            "when both T4.8 and T4.9 multiples exist in T4.6"
        )
    candidates = [r for _, r in by_base.get(base, [])]
    if not candidates and t49_base != base:
        candidates = [r for reg, r in by_base.get(t49_base, []) if reg == "T4.9"]
    return (candidates[0] if len(candidates) == 1 else None), None


def _t410(
    text: str, rows: list[_Stated], loaded: Loaded, resolved: dict[int, str | None]
) -> list[Outcome]:
    if isinstance(table := register_table(text, "T4.10"), str):
        return []
    src_col = next(
        (i for i, h in enumerate(table[0]) if _label(h).startswith("multiple source")), None
    )
    by_key, by_base = _build_t46_index(rows, resolved)
    out: list[Outcome] = []
    for row in table[1]:
        label = _plain(row[0])
        src_cell = _plain(row[src_col]) if src_col is not None else ""
        row_src = _benchmark_source(f"{label} {src_cell}")
        if row_src == "blended":
            why = (
                "T4.10 blends Public Trading (T4.8) and Precedent M&A (T4.9) multiples; report "
                "Public Trading EV (T4.8) and Precedent M&A EV (T4.9) as separate T4.10 rows"
            )
            out.append(
                _contradiction(f"Implied EV separation: {label}", "T4.10", label, label, why)
            )
            continue
        stated, conflict = _match_t46_row(label, row_src, by_key, by_base)
        if conflict is not None:
            out.append(
                _contradiction(f"Implied EV separation: {label}", "T4.10", label, label, conflict)
            )
            continue
        for case in EV_CASES:
            where = core._Where("CP-1C", PEER_STATISTICS, f"Implied EV {case}: {label}", "T4.10")
            out.append(_ev(where, case, (table, row), stated, loaded))
    return out


def _ev(
    where: core._Where,
    case: str,
    t410: tuple[Table, list[str]],
    stated: _Stated | None,
    loaded: Loaded,
) -> Outcome:
    (table, row), tables = t410, loaded.tables
    try:
        cell, header = cp3_ev._t410_cell(table, row, case, tables)
        if stated is None:
            raise core._NotChecked("the Method names no single T4.6 multiple")
        multiple = stated.stats.get(EV_CASES[case], "")
        if _is_missing(cell, tables) or _is_missing(multiple, tables):
            raise core._NotChecked(f"no implied EV or T4.6 multiple is stated for {case}")
        metric_cell = row[core.column(table, "Borrower Metric", "T4.10")[0]]
        metric = cp3_ev.borrower_metric(metric_cell, tables)
        if _unit(multiple, "") != "x":
            raise core._NotChecked(
                f"T4.6's `{stated.metric}` {EV_CASES[case]} is not a multiple (`x`)"
            )
        if isinstance(m := figure(_strip_unit(multiple), tables), str):
            raise core._NotChecked(m)
        if len({(currency_of(c), scale_of(c)) for c in (f"{cell} {header}", metric_cell)}) != 1:
            raise core._NotChecked("the implied EV and the borrower metric state different units")
    except core._NotChecked as error:
        return where("not checked", reason=str(error))
    if (value := cp3_ev._implied(m[0], metric[0])) is None:
        return where(
            "disagreed",
            stated=cell,
            recomputed_label="Not Calculable",
            reason=f"{EV_FORMULA}; the borrower metric is not above zero, so there is none",
        )
    slack = abs(m[0]) * half(metric[1]) + abs(metric[0]) * half(m[1])
    return core._judged(
        core._Claim(where, core.bare(cell), value, core.AMOUNT_STEP, "", EV_FORMULA, slack=slack),
        tables,
    )


# --- Component EV & EV/EBITDA cross-checks -----------------------------------------------------


@dataclass(frozen=True)
class _Operand:
    value: float
    dp: int
    cell: str
    currency: str | None
    scale: str | None
    period_raw: str
    period_end: date | None


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", _plain(name).casefold())


_MONTHS = (
    {m.casefold(): i for i, m in enumerate(calendar.month_name) if m}
    | {m.casefold(): i for i, m in enumerate(calendar.month_abbr) if m}
    | {"sept": 9}
)
_M_RE = "|".join(sorted(_MONTHS, key=len, reverse=True))
_ISO_DATE = re.compile(r"\b((?:19|20)\d{2})-(\d{2})-(\d{2})\b")
_DMY_DATE = re.compile(rf"\b(\d{{1,2}})\s+({_M_RE})\s+((?:19|20)\d{{2}})\b", re.IGNORECASE)
_MDY_DATE = re.compile(rf"\b({_M_RE})\s+(\d{{1,2}}),?\s+((?:19|20)\d{{2}})\b", re.IGNORECASE)
_MY_DATE = re.compile(rf"\b({_M_RE})[\s\-]+((?:19|20)\d{{2}})\b", re.IGNORECASE)
_QUARTER_DATE = re.compile(r"\bQ([1-4])[\s\-']*(?:FY[\s\-']*)?(\d{2,4})\b", re.IGNORECASE)
_HALF_DATE = re.compile(r"\b(H[12]|9M)[\s\-']*(?:FY[\s\-']*)?(\d{2,4})\b", re.IGNORECASE)
_FY_DATE = re.compile(r"\bFY[\s\-']*(\d{2,4})\b", re.IGNORECASE)


def _parse_period_end(cell: str) -> date | None:
    """Parse common financial period labels (`YYYY-MM-DD`, `Q3 FY2024`, `FY2024`) to a date."""
    if not (text := _plain(cell)):
        return None
    ymd: tuple[int, int, int] | None = None
    if m := _ISO_DATE.search(text):
        ymd = (int(m[1]), int(m[2]), int(m[3]))
    elif m := _DMY_DATE.search(text):
        ymd = (int(m[3]), _MONTHS[m[2].casefold()], int(m[1]))
    elif m := _MDY_DATE.search(text):
        ymd = (int(m[3]), _MONTHS[m[1].casefold()], int(m[2]))
    elif m := _MY_DATE.search(text):
        mo, yr = _MONTHS[m[1].casefold()], int(m[2])
        ymd = (yr, mo, calendar.monthrange(yr, mo)[1])
    elif m := _QUARTER_DATE.search(text):
        mo, yr = int(m[1]) * 3, 2000 + int(m[2]) if len(m[2]) == 2 else int(m[2])
        ymd = (yr, mo, calendar.monthrange(yr, mo)[1])
    elif m := _HALF_DATE.search(text):
        yr = 2000 + int(m[2]) if len(m[2]) == 2 else int(m[2])
        mo, day = {"h1": (6, 30), "h2": (12, 31), "9m": (9, 30)}[m[1].casefold()]
        ymd = (yr, mo, day)
    elif m := _FY_DATE.search(text):
        ymd = (2000 + int(m[1]) if len(m[1]) == 2 else int(m[1]), 12, 31)
    if ymd is None:
        return None
    try:
        return date(*ymd)
    except ValueError:
        return None


_PAREN_MULT_RE = re.compile(r"^\(\s*(\d[\d,]*(?:\.\d+)?)\s*([x×])\s*\)$", re.IGNORECASE)


def _parse_operand(
    cell: str,
    period_raw: str,
    tables: types.ModuleType,
    *,
    unit: tuple[str | None, str | None] = (None, None),
    is_multiple: bool = False,
) -> _Operand | None:
    if _is_missing(cell, tables):
        return None
    if is_multiple:
        m = _PAREN_MULT_RE.match(_plain(cell))
        mult_cell = f"-{m.group(1)}{m.group(2)}" if m else cell
        read = cp3_ev.multiple_figure(mult_cell, tables)
    else:
        read = figure(core.bare(cell), tables)
    if isinstance(read, str):
        return None
    c, s = (None, None) if is_multiple else unit
    return _Operand(read[0], read[1], cell, c, s, period_raw, _parse_period_end(period_raw))


def _col_index(header: list[str], names: tuple[str, ...]) -> int | None:
    labels = [_label(h) for h in header]
    return next((labels.index(name) for name in names if name in labels), None)


def _tdr4_aliases(cpdr: str) -> dict[str, set[str]]:
    aliases: dict[str, set[str]] = {}
    if isinstance(table := register_table(cpdr, "TDR.4"), str):
        return aliases
    hdr = [_label(h) for h in table[0]]
    if "peer_id" not in hdr or "name" not in hdr:
        return aliases
    pid_col, name_col = hdr.index("peer_id"), hdr.index("name")
    for row in table[1]:
        if (s_id := _slug(row[pid_col])) and (s_name := _slug(row[name_col])):
            aliases.setdefault(s_name, set()).add(s_id)
            aliases.setdefault(s_id, set()).add(s_id)
    return aliases


def _tdr6_operands(cpdr: str, tables: types.ModuleType) -> dict[str, dict[str, list[_Operand]]]:
    out: dict[str, dict[str, list[_Operand]]] = {}
    needed = ("peer_id.operand", "amount", "unit", "currency", "period_end")
    if isinstance(table := register_table(cpdr, "TDR.6"), str) or any(
        col not in (hdr := [_label(h) for h in table[0]]) for col in needed
    ):
        return out
    idx = {col: hdr.index(col) for col in needed}
    for row in table[1]:
        if "." not in (peer_op := _plain(row[idx["peer_id.operand"]])):
            continue
        pid, _, op_name = peer_op.partition(".")
        p_slug, op_key = _slug(pid), op_name.strip().casefold()
        unit = (currency_of(row[idx["currency"]]), scale_of(row[idx["unit"]]))
        op = _parse_operand(
            row[idx["amount"]],
            _plain(row[idx["period_end"]]),
            tables,
            unit=unit,
            is_multiple=(op_key == "ev_ebitda"),
        )
        if op is not None and p_slug:
            out.setdefault(p_slug, {}).setdefault(op_key, []).append(op)
    return out


_EV_ALIASES: dict[str, tuple[str, ...]] = {
    "market_cap": ("mkt cap", "market cap", "market capitalization"),
    "debt": ("debt", "total debt"),
    "cash": ("cash", "cash and equivalents", "cash & equivalents", "cash & cash equivalents"),
    "ebitda": ("ebitda",),
}
_T48_EV = ("ev", "enterprise value")
_T49_EV = ("tv", "total value", "transaction value", "deal ev", "ev", "enterprise value")
_UNIT_COLS = ("currency", "scale", "unit", "currency and scale", "reporting currency")


def _row_operands(
    table: Table,
    row: list[str],
    tables: types.ModuleType,
    *,
    ev_aliases: tuple[str, ...] | None = None,
    mult_aliases: tuple[str, ...] = (),
) -> tuple[dict[str, _Operand | None], set[str]]:
    hdr = table[0]
    p_col = _col_index(hdr, ("period", "period used"))
    period_raw = _plain(row[p_col]) if p_col is not None else ""
    u_c: str | None = None
    u_s: str | None = None
    for h, cell in zip(hdr, row, strict=False):
        if _label(h) in _UNIT_COLS:
            u_c, u_s = u_c or currency_of(cell), u_s or scale_of(cell)
    aliases = {**_EV_ALIASES, "ev": ev_aliases} if ev_aliases else _EV_ALIASES
    ops: dict[str, _Operand | None] = {}
    present: set[str] = set()
    for key, names in aliases.items():
        if (idx := _col_index(hdr, names)) is not None:
            present.add(key)
            unit = (
                currency_of(row[idx]) or currency_of(hdr[idx]) or u_c,
                scale_of(row[idx]) or scale_of(hdr[idx]) or u_s,
            )
            ops[key] = _parse_operand(row[idx], period_raw, tables, unit=unit)
    if mult_aliases and (m_idx := _col_index(hdr, mult_aliases)) is not None:
        present.add("ev_ebitda")
        ops["ev_ebitda"] = _parse_operand(row[m_idx], period_raw, tables, is_multiple=True)
    return ops, present


def _aux_table_operands(
    text: str, tables: types.ModuleType
) -> dict[str, dict[str, list[_Operand]]]:
    out: dict[str, dict[str, list[_Operand]]] = {}
    for ident in ("T4.3", "T4.4", "T4.5"):
        if isinstance(table := register_table(text, ident), str):
            continue
        for row in table[1]:
            if p_slug := _slug(row[0]):
                for op_key, op in _row_operands(table, row, tables)[0].items():
                    if op is not None:
                        out.setdefault(p_slug, {}).setdefault(op_key, []).append(op)
    return out


def _periods_compatible(a: _Operand, b: _Operand) -> bool:
    if a.period_end is not None and b.period_end is not None:
        return a.period_end == b.period_end
    return bool(a.period_raw and b.period_raw and _label(a.period_raw) == _label(b.period_raw))


def _units_compatible(ops: list[_Operand], *, same_table: bool) -> bool:
    currencies, scales = {op.currency for op in ops}, {op.scale for op in ops}
    if len(currencies) != 1 or len(scales) != 1:
        return False
    return same_table or (next(iter(currencies)) is not None and next(iter(scales)) is not None)


def _find_external_operand(
    slugs: set[str],
    op_key: str,
    anchor: _Operand,
    sources: tuple[dict[str, dict[str, list[_Operand]]], ...],
) -> _Operand | None:
    for src in sources:
        for slug in slugs:
            for op in src.get(slug, {}).get(op_key, []):
                if _periods_compatible(anchor, op) and _units_compatible(
                    [anchor, op], same_table=False
                ):
                    return op
    return None


def ev_identity_outcome(
    register: str,
    entity: str,
    operands: tuple[_Operand, _Operand, _Operand, _Operand],
    tables: types.ModuleType,
) -> Outcome:
    """Verify `EV = market_cap + debt - cash` with propagated half-ULP rounding slack."""
    mkt, debt, cash, ev = operands
    exp = mkt.value + debt.value - cash.value
    slack = half(mkt.dp) + half(debt.dp) + half(cash.dp)
    unit = f"{ev.currency} {ev.scale}".strip() if ev.currency and ev.scale else ""
    where = core._Where("CP-1C", PEER_STATISTICS, f"EV identity: {entity}", register)
    return core._judged(
        core._Claim(
            where, core.bare(ev.cell), exp, core.AMOUNT_STEP, unit, EV_IDENTITY_FORMULA, slack=slack
        ),
        tables,
    )


def ev_multiple_outcome(
    register: str,
    entity: str,
    mult_label: str,
    operands: tuple[_Operand, _Operand, _Operand],
    tables: types.ModuleType,
) -> Outcome:
    """Verify `EV / EBITDA` with 4-corner interval rounding slack; non-positive EBITDA disagrees."""
    ev, ebitda, mult = operands
    where = core._Where("CP-1C", PEER_STATISTICS, f"{mult_label} cross-check: {entity}", register)
    if ebitda.value <= 0:
        why = f"{EV_MULTIPLE_FORMULA}; non-positive EBITDA cannot yield a numeric multiple"
        return where(
            "disagreed", stated=mult.cell, recomputed_label="Not Calculable", unit="x", reason=why
        )
    exp = ev.value / ebitda.value
    h_ev, h_eb = half(ev.dp), half(ebitda.dp)
    if ebitda.value > h_eb:
        slack = max(
            abs(exp - (ev.value + sv * h_ev) / (ebitda.value + sb * h_eb))
            for sv in (-1, 1)
            for sb in (-1, 1)
        )
    else:
        slack = (h_ev + abs(exp) * h_eb) / abs(ebitda.value)
    claim = core._Claim(
        where,
        f"{mult.value:.{mult.dp}f}",
        exp,
        cp3_ev.RATIO_STEP,
        "x",
        EV_MULTIPLE_FORMULA,
        slack=slack,
    )
    return core._judged(claim, tables)


def _ev_crosschecks(
    text: str, loaded: Loaded, cpdr: str, tdr4: dict[str, set[str]]
) -> list[Outcome]:
    tdr6 = _tdr6_operands(cpdr, loaded.tables) if cpdr else {}
    ext = (_aux_table_operands(text, loaded.tables), tdr6)
    outcomes: list[Outcome] = []
    for reg in ("T4.8", "T4.9"):
        if isinstance(table := register_table(text, reg), str):
            continue
        m_col = _col_index(table[0], ("ev/ebitda", "tv/ebitda"))
        m_lbl = _plain(table[0][m_col]) if m_col is not None else "EV/EBITDA"
        ev_al, m_al = (
            (_T48_EV, ("ev/ebitda",)) if reg == "T4.8" else (_T49_EV, ("tv/ebitda", "ev/ebitda"))
        )
        for row in table[1]:
            if _is_missing(entity := _plain(row[0]), loaded.tables):
                continue
            slugs = {_slug(entity)} | tdr4.get(_slug(entity), set())
            own, cols = _row_operands(
                table, row, loaded.tables, ev_aliases=ev_al, mult_aliases=m_al
            )
            anchor = own.get("ev") or own.get("market_cap")
            ev_op, ev_loc = own.get("ev"), own.get("ev") is not None
            if ev_op is None and "ev" not in cols and anchor is not None:
                ev_op = _find_external_operand(
                    slugs, "enterprise_value" if reg == "T4.8" else "ev", anchor, ext
                )
            if ev_op is not None:
                outcomes.extend(
                    _check_ev_row(
                        reg, entity, m_lbl, (ev_op, ev_loc, own, cols, slugs, ext), loaded.tables
                    )
                )
    return outcomes


def _check_ev_row(
    register: str,
    entity: str,
    mult_label: str,
    row_info: tuple[
        _Operand, bool, dict[str, _Operand | None], set[str], set[str], tuple[Any, ...]
    ],
    tables: types.ModuleType,
) -> list[Outcome]:
    ev_op, ev_local, own, cols, slugs, ext = row_info

    def res(k: str) -> tuple[_Operand | None, bool]:
        if (val := own.get(k)) is not None:
            return val, True
        return (None, False) if k in cols else (_find_external_operand(slugs, k, ev_op, ext), False)

    out: list[Outcome] = []
    parts = [res(k) for k in ("market_cap", "debt", "cash")]
    c_ops = [op for op, _ in parts if op is not None]
    if len(c_ops) == 3 and _units_compatible(
        [*c_ops, ev_op], same_table=ev_local and all(loc for _, loc in parts)
    ):
        out.append(
            ev_identity_outcome(register, entity, (c_ops[0], c_ops[1], c_ops[2], ev_op), tables)
        )
    eb, eb_loc = res("ebitda")
    mult = own.get("ev_ebitda")
    if mult is None and "ev_ebitda" not in cols:
        mult = next(
            (
                op
                for s in slugs
                for op in ext[1].get(s, {}).get("ev_ebitda", [])
                if _periods_compatible(ev_op, op)
            ),
            None,
        )
    if eb and mult and _units_compatible([ev_op, eb], same_table=ev_local and eb_loc):
        out.append(ev_multiple_outcome(register, entity, mult_label, (ev_op, eb, mult), tables))
    return out


# --- Comparability contradictions & Tier-2 disclosure ------------------------------------------

_IFRS_RE = re.compile(r"\bifrs(?:\s*16)?\b", re.IGNORECASE)
_GAAP_RE = re.compile(r"\b(?:(?<!non-)(?<!non )(?:us|u\.s\.)\s+gaap|asc\s*842)\b", re.IGNORECASE)
_ADJ_EBITDA_RE = re.compile(
    r"\b(?:adjusted|adj\.?)\s+ebitda\b|\bebitda\s*\(\s*(?:adjusted|adj\.?)\s*\)", re.IGNORECASE
)
_REP_EBITDA_RE = re.compile(
    r"\b(?:reported|unadjusted)\s+ebitda\b"
    r"|\bebitda\s*\(\s*(?:reported|unadjusted)\s*\)"
    r"|(?<!adjusted )(?<!adj\. )(?<!adj )\bebitda\s*"
    r"\(\s*(?:(?:us|u\.s\.)\s+)?(?:gaap|ifrs(?:\s*16)?)\s*\)"
    r"|(?<!non-)(?<!non )\b(?:(?:us|u\.s\.)\s+)?(?:gaap|ifrs(?:\s*16)?)\s+ebitda\b",
    re.IGNORECASE,
)
_ADJ_WORD = re.compile(r"\b(?:adjusted|adj\.?)\b", re.IGNORECASE)
_REP_WORD = re.compile(r"\b(?:reported|unadjusted)\b", re.IGNORECASE)
_TIER2_CUE = re.compile(
    r"\b(?:tier2_open|tier[- ]?2|reuters|bloomberg|financial\s+times|wsj|"
    r"wall\s+street\s+journal|press|news|media|article)\b",
    re.IGNORECASE,
)
_TIER2_DISCLOSURE = re.compile(
    r"tier[- ]?2|tier2_open|press[- ]reported|news[- ]reported|press/news|"
    r"secondary\s+(?:press|news|media)",
    re.IGNORECASE,
)
_BASIS_SKIP_COLS = frozenset(
    {
        "entity",
        "txn name",
        "peer entity",
        "peer entity/value/period",
        "peer value/period",
        "borrower value/period",
        "comp status",
        "comparability status",
        "calc status",
        "calc/comp status",
        "source",
        "currency",
        "scale",
        "unit",
        "period",
        "period used",
        "peer period",
        "borrower period",
        "date",
        "mkt cap date",
    }
)
_TIER2_SCAN_COLS = ("source", "note", "status", "basis", "trust_tier", "trust tier", "limitation")


def _lags_over_six_months(peer_end: date, issuer_end: date) -> bool:
    months = (issuer_end.year - peer_end.year) * 12 + (issuer_end.month - peer_end.month)
    if months != 6:
        return months > 6
    both_eom = (
        peer_end.day == calendar.monthrange(peer_end.year, peer_end.month)[1]
        and issuer_end.day == calendar.monthrange(issuer_end.year, issuer_end.month)[1]
    )
    return not both_eom and issuer_end.day > peer_end.day


def _cp1_period_end(cp1_text: str) -> date | None:
    lines, i = core._unfenced(cp1_text), 0
    best: tuple[list[date], list[date]] = ([], [])
    fb: tuple[list[date], list[date]] = ([], [])
    while i + 1 < len(lines):
        if lines[i].lstrip().startswith("|") and lines[i + 1].lstrip().startswith("|"):
            sep = core._cells(lines[i + 1])
            if sep and all(core._SEPARATOR.fullmatch(c) for c in sep):
                hdr, rows, j = [_label(c) for c in core._cells(lines[i])], [], i + 2
                while j < len(lines) and lines[j].lstrip().startswith("|"):
                    if len(row := core._cells(lines[j])) == len(hdr):
                        rows.append(row)
                    j += 1
                i = j
                if "period" in hdr and "end" in hdr:
                    p_c, e_c = hdr.index("period"), hdr.index("end")
                    tgt = best if "start" in hdr else fb
                    for r in rows:
                        if (d := _parse_period_end(r[e_c])) is not None:
                            tgt[1].append(d)
                            if "ltm" in _label(r[p_c]) or "ttm" in _label(r[p_c]):
                                tgt[0].append(d)
                continue
        i += 1
    return next((max(b) for b in (*best, *fb) if b), None)


def _tdr5_definitions(cpdr: str) -> dict[str, str]:
    defs: dict[str, list[str]] = {}
    if isinstance(table := register_table(cpdr, "TDR.5"), str):
        return {}
    hdr = [_label(h) for h in table[0]]
    if "peer_id.dimension" not in hdr or "observation" not in hdr:
        return {}
    d_col, o_col = hdr.index("peer_id.dimension"), hdr.index("observation")
    for row in table[1]:
        peer_id, _, dim = _plain(row[d_col]).partition(".")
        if dim.strip().casefold() == "definition":
            defs.setdefault(_slug(peer_id), []).append(_plain(row[o_col]))
    return {k: " ".join(v) for k, v in defs.items()}


def _accounting_basis(text: str) -> str | None:
    norm = re.sub(r"\s+", " ", text)
    has_ifrs, has_gaap = bool(_IFRS_RE.search(norm)), bool(_GAAP_RE.search(norm))
    return (
        "both"
        if has_ifrs and has_gaap
        else ("ifrs" if has_ifrs else ("us_gaap" if has_gaap else None))
    )


def _ebitda_basis(text: str, *, allow_bare: bool) -> str | None:
    norm = re.sub(r"\s+", " ", text)
    has_eb = allow_bare or "ebitda" in norm.casefold()
    has_adj = bool(_ADJ_EBITDA_RE.search(norm)) or (has_eb and bool(_ADJ_WORD.search(norm)))
    has_rep = bool(_REP_EBITDA_RE.search(norm)) or (has_eb and bool(_REP_WORD.search(norm)))
    return (
        "both"
        if has_adj and has_rep
        else ("adjusted" if has_adj else ("reported" if has_rep else None))
    )


def _basis_text_for_row(header: list[str], row: list[str]) -> tuple[str, str]:
    general, metric_def = [], []
    for h, cell in zip(header, row, strict=False):
        if (lbl := _label(h)) in _BASIS_SKIP_COLS:
            continue
        plain = _plain(cell)
        general.append(plain)
        if lbl in ("metric def", "ebitda basis", "metric definition"):
            metric_def.append(plain)
    return " ".join(general), " ".join(metric_def)


def _table_borrower_context(
    register: str, table: Table, issuer: set[str], cp1_end: date | None
) -> tuple[str | None, str | None, date | None]:
    if register == "T4.2":
        b_col = _col_index(table[0], ("borrower period", "borrower value/period"))
        b_end = None
        if b_col is not None:
            is_combo = _label(table[0][b_col]) == "borrower value/period"
            for r in table[1]:
                raw = _plain(r[b_col]).split("/")[-1].strip() if is_combo else r[b_col]
                if (d := _parse_period_end(raw)) is not None:
                    b_end = d
                    break
        return None, None, cp1_end or b_end
    e_col = _col_index(table[0], ("entity", "peer entity")) or 0
    p_col = _col_index(table[0], ("period", "period used"))
    acct, ebitda, b_end = None, None, None
    for row in table[1]:
        if "borrower" not in (lbl := _label(row[e_col])) and lbl not in issuer:
            continue
        gen, mdef = _basis_text_for_row(table[0], row)
        acct = acct or _accounting_basis(gen)
        ebitda = (
            ebitda or _ebitda_basis(mdef, allow_bare=True) or _ebitda_basis(gen, allow_bare=False)
        )
        if p_col is not None and b_end is None:
            b_end = _parse_period_end(row[p_col])
    return acct, ebitda, cp1_end or b_end


def _peer_name_and_period(register: str, table: Table, row: list[str]) -> tuple[str, str]:
    if register == "T4.2":
        if (combo := _col_index(table[0], ("peer entity/value/period",))) is not None:
            parts = [p.strip() for p in _plain(row[combo]).split("/")]
            return (parts[0] if parts else ""), (parts[-1] if len(parts) >= 2 else "")
        e_col = _col_index(table[0], ("peer entity", "entity")) or 0
        p_col = _col_index(table[0], ("peer period", "peer value/period", "period", "period used"))
    else:
        e_col = _col_index(table[0], ("entity", "txn name")) or 0
        p_col = _col_index(table[0], ("peer period", "period", "period used"))
    if p_col is None:
        return _plain(row[e_col]), ""
    is_pv = _label(table[0][p_col]) == "peer value/period"
    raw = _plain(row[p_col]).split("/")[-1].strip() if is_pv else row[p_col]
    return _plain(row[e_col]), raw


def _comparability_table_outcomes(
    register: str,
    table: Table,
    issuer: set[str],
    ctx: tuple[date | None, dict[str, set[str]], dict[str, str]],
) -> list[Outcome]:
    cp1_end, tdr4, tdr5 = ctx
    comp_col, calc_col = _status_columns(table[0])
    if comp_col is None:
        return []
    b_acct, b_ebitda, anchor_end = _table_borrower_context(register, table, issuer, cp1_end)
    tail = (
        "and cannot be marked unqualified Comparable; use Comparable with Limitations "
        "or Not Comparable"
    )
    outcomes: list[Outcome] = []
    for row in table[1]:
        peer_name, period_raw = _peer_name_and_period(register, table, row)
        if not peer_name or "borrower" in (lbl := _label(peer_name)) or lbl in issuer:
            continue
        comp_raw, _ = _statuses(row, comp_col, calc_col)
        if _closed(comp_raw, COMPARABILITY) != "comparable":
            continue
        slug = _slug(peer_name)
        tdr5_text = " ".join(tdr5[s] for s in ({slug} | tdr4.get(slug, set())) if s in tdr5)
        gen, mdef = _basis_text_for_row(table[0], row)
        combined = f"{gen} {tdr5_text}".strip()

        def flag(kind: str, detail: str, _p: str = peer_name, _c: str = comp_raw) -> None:
            why = f"{register} peer `{_p}` has {detail} {tail}"
            outcomes.append(_contradiction(f"Comparability ({kind}): {_p}", register, _p, _c, why))

        p_acct = _accounting_basis(combined)
        if p_acct == "both" or (b_acct and p_acct and b_acct != p_acct):
            flag("accounting", "an IFRS 16 vs US GAAP accounting mismatch")
        p_eb = _ebitda_basis(mdef, allow_bare=True) or _ebitda_basis(combined, allow_bare=False)
        if p_eb == "both" or (b_ebitda and p_eb and b_ebitda != p_eb):
            flag("EBITDA basis", "an Adjusted vs Reported EBITDA mismatch")
        if (
            anchor_end is not None
            and (peer_end := _parse_period_end(period_raw)) is not None
            and _lags_over_six_months(peer_end, anchor_end)
        ):
            flag(
                "period lag",
                f"a peer period end ({peer_end.isoformat()}) lagging issuer LTM end "
                f"({anchor_end.isoformat()}) by more than 6 months",
            )
    return outcomes


def _section_text(text: str, heading_pattern: str) -> str:
    pat, collecting, out = re.compile(heading_pattern, re.IGNORECASE), False, []
    for line in core._unfenced(text):
        if core._HEADING.match(line):
            collecting = bool(pat.match(line))
        if collecting:
            out.append(line)
    return "\n".join(out)


def _tier2_disclosure_outcome(text: str, tables: types.ModuleType, cpdr: str) -> list[Outcome]:
    if isinstance(t49 := register_table(text, "T4.9"), str):
        return []
    real_rows = [r for r in t49[1] if not _is_missing(r[0], tables) and _label(r[0]) != "none"]
    if not real_rows:
        return []
    tdr7_tier2 = False
    if (
        cpdr
        and not isinstance(tdr7 := register_table(cpdr, "TDR.7"), str)
        and (t_col := _col_index(tdr7[0], ("trust_tier", "trust tier"))) is not None
    ):
        tdr7_tier2 = any(_plain(r[t_col]).casefold() == "tier2_open" for r in tdr7[1])
    cue_cols = [
        i for i, h in enumerate(t49[0]) if any(tok in _label(h) for tok in _TIER2_SCAN_COLS)
    ]
    t49_press = any(
        _TIER2_CUE.search(" ".join(_plain(row[i]) for i in cue_cols if i < len(row)))
        for row in real_rows
    )
    if not (tdr7_tier2 or t49_press):
        return []
    t410 = register_table(text, "T4.10")
    table_cells = [
        " ".join(_plain(c) for r in [tbl[0], *tbl[1]] for c in r)
        for tbl in (t49, t410)
        if not isinstance(tbl, str)
    ]
    disclosed_scope = "\n".join(
        [
            *table_cells,
            _section_text(text, r"^#{2,6}\s+(?:\d+[.)]\s*)?(?:\*\*|`)?t4\.(?:9|10)\b"),
            _section_text(text, r"^#{2,6}\s+[^\n]*\blimitations\b"),
        ]
    )
    if _TIER2_DISCLOSURE.search(disclosed_scope):
        return []
    why = (
        "T4.9 uses press-reported / tier2_open precedent deal multiples without an "
        "explicit Tier-2 source-tier disclosure in T4.9, T4.10 or Limitations"
    )
    return [_contradiction("Tier-2 precedent source disclosure", "T4.9", "T4.9", "T4.9", why)]


def _comparability_checks(
    text: str, loaded: Loaded, upstream: Upstream, tdr4: dict[str, set[str]]
) -> list[Outcome]:
    issuer = _issuer(text)
    cpdr = upstream.get("CP-DR", "")
    cp1_end = _cp1_period_end(upstream["CP-1"]) if "CP-1" in upstream else None
    tdr5 = _tdr5_definitions(cpdr) if cpdr else {}
    outcomes: list[Outcome] = []
    for register in ("T4.2", "T4.5", "T4.8", "T4.9"):
        if not isinstance(table := register_table(text, register), str):
            outcomes.extend(
                _comparability_table_outcomes(register, table, issuer, (cp1_end, tdr4, tdr5))
            )
    outcomes.extend(_tier2_disclosure_outcome(text, loaded.tables, cpdr))
    return outcomes


def check(text: str, loaded: Loaded, upstream: Upstream) -> list[Outcome]:
    """T4.6's peer statistics, T4.10's dual-EV range, component EV cross-checks, and
    comparability / Tier-2 disclosure rules."""
    rows = _t46_rows(text)
    resolved: dict[int, str | None] = {}
    if isinstance(rows, str):
        where = core._Where("CP-1C", PEER_STATISTICS, "Peer statistics", "T4.6")
        t46_outcomes: list[Outcome] = [where("not checked", reason=rows)]
        t46_list: list[_Stated] = []
    else:
        t46_outcomes = []
        for idx, row in enumerate(rows):
            row_outcomes, reg = _t46(row, text, loaded)
            t46_outcomes.extend(row_outcomes)
            resolved[idx] = reg
        t46_list = rows
    cpdr = upstream.get("CP-DR", "")
    tdr4 = _tdr4_aliases(cpdr) if cpdr else {}
    return [
        *t46_outcomes,
        *_t410(text, t46_list, loaded, resolved),
        *_ev_crosschecks(text, loaded, cpdr, tdr4),
        *_comparability_checks(text, loaded, upstream, tdr4),
    ]


core.register("CP-1C", PEER_STATISTICS, check, CP1C_NOTE)
