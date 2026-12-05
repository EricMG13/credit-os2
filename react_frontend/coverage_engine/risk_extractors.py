"""Layer 3 risk extractors: maturities & liquidity, covenants, recovery, downside stress."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal

from deploy_workflow.credit_os.handoff_fields import STATED_GAP
from deploy_workflow.credit_os.source import structured

type SectionsArg = Sequence[Mapping[str, Any]] | None
type TableData = tuple[list[str], dict[str, int], list[list[str]]]

_GAP_PREFIX = re.compile(
    r"^(?:not (?:supplied|calculated|stated|available|applicable|calculable|determinable|assessed)"
    r"|unknown|tbd|n/a)\b",
    re.IGNORECASE,
)
_DECIMAL = r"([+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)"
_PLAIN_DEC = re.compile(_DECIMAL)
_LEAD_DEC = re.compile(_DECIMAL + r"(?:\s*\(.*\)|\s*[x%])?")
_SHOCK_DEC = re.compile(_DECIMAL + r"(?=$|[\s;(x%])")
_ANNUAL = re.compile(r"(?:[FC]Y\s*)?((?:19|20)\d{2})(?:\s*/\s*(\d{4}-\d{2}-\d{2}))?", re.IGNORECASE)
_MONEY_SCALE = r"m|millions?|k|thousands?|bn|b|billions?"
_MONEY_UNIT = re.compile(
    rf"(?P<code>US\$|[A-Z]{{3}}|€|£)\s*(?P<scale>{_MONEY_SCALE})", re.IGNORECASE
)
_HEADROOM_UNIT = re.compile(
    rf"\s+(?:bps|(?:US\$|[A-Z]{{3}}|[$€£])\s*(?:{_MONEY_SCALE}))$", re.IGNORECASE
)
_CCY = {"US$": "USD", "€": "EUR", "£": "GBP"}
_FULCRUM_RE = re.compile(r"^fulcrum class \((.+)\)$", re.IGNORECASE)
_SEN_COLS = ("seniority", "class", "debt class", "seniority/class", "seniority / class")
_T_APP = frozenset({"yes", "true", "y", "1", "applies", "active"})
_F_APP = frozenset({"no", "false", "n", "0", "does not apply", "inactive"})
_DIR_MAX = frozenset({"passes at or below", "passes below", "max", "at or below", "below"})
_DIR_MIN = frozenset({"passes at or above", "passes above", "min", "at or above", "above"})
_STRESS_META = {"notes", "period", "category", "line item", "metric", "source", "unit", "status"}
_STRESS_META |= {"reporting unit", "basis", "basis and limitation", "limitation"}


@dataclass(frozen=True)
class MaturityBar:
    period: str
    year: int | None
    amount: Decimal | None
    unit: str
    seniority: str | None
    gap_reason: str | None


@dataclass(frozen=True)
class MaturityLiquidityProfile:
    annual_bars: tuple[MaturityBar, ...]
    stacked_by_seniority: bool
    seniority_note: str | None
    total_liquidity: Decimal | None
    liquidity_unit: str | None
    coverage_24m_ratio: Decimal | None
    coverage_24m_status: str
    coverage_24m_gap: str | None


@dataclass(frozen=True)
class CovenantTest:
    name: str
    test_direction: Literal["max", "min"] | None
    threshold: Decimal | None
    current: Decimal | None
    headroom: Decimal | None
    unit: str
    test_date: str | None
    waiver_status: str | None
    applies: bool | None
    bullet_eligible: bool
    gap_reason: str | None
    financial_marker: Decimal | None
    financial_marker_label: str | None


@dataclass(frozen=True)
class CovenantProfile:
    tests: tuple[CovenantTest, ...]


@dataclass(frozen=True)
class RecoveryClass:
    class_name: str
    recovery_pct: Decimal | None
    claim: Decimal | None
    recovery_amount: Decimal | None
    unit: str
    is_fulcrum: bool
    stacked: bool
    gap_reason: str | None


@dataclass(frozen=True)
class ScenarioRecovery:
    scenario: str
    fulcrum_class: str | None
    classes: tuple[RecoveryClass, ...]


@dataclass(frozen=True)
class RecoveryProfile:
    scenarios: dict[str, ScenarioRecovery]


@dataclass(frozen=True)
class DownsideScenario:
    scenario_id: str
    name: str
    ebitda_decline: str
    interest_increase: str


@dataclass(frozen=True)
class DownsideDumbbell:
    metric: str
    base_scenario: str
    downside_scenario: str
    base_value: Decimal | None
    downside_value: Decimal | None
    gap_reason: str | None


@dataclass(frozen=True)
class DownsideProfile:
    scenarios: tuple[DownsideScenario, ...]
    dumbbells: tuple[DownsideDumbbell, ...]


def _sec(md: str | None, sections: SectionsArg) -> Sequence[Mapping[str, Any]]:
    if sections is not None:
        return sections
    return structured(md.encode("utf-8"), strict=False)[0] if md is not None else ()


def _tbl(sections: Sequence[Mapping[str, Any]], *names: str, prefix: str = "") -> TableData | None:
    targets, pf = {n.casefold() for n in names}, prefix.casefold()
    for s in sections:
        hd = str(s.get("heading", "")).strip().casefold()
        if hd not in targets and not (pf and hd.startswith(pf)):
            continue
        for b in s.get("blocks", ()):
            if isinstance(b, Mapping) and b.get("type") == "table":
                hdrs = [str(h).strip() for h in b.get("headers", ())]
                rows = [
                    [str(c).strip() for c in (r.get("cells", ()) if isinstance(r, Mapping) else r)]
                    for r in b.get("rows", ())
                ]
                return hdrs, {h.casefold(): i for i, h in enumerate(hdrs)}, rows
    return None


def _c(row: Sequence[str], idx: Mapping[str, int], *names: str) -> str:
    for n in names:
        if (pos := idx.get(n.casefold())) is not None and pos < len(row):
            return row[pos]
    return ""


def _gap(text: str) -> str | None:
    s = text.strip()
    if not s or s in {"—", "–", "-"}:
        return "Not supplied"
    ok = STATED_GAP.match(s) or _GAP_PREFIX.match(s) or s.casefold() == "na"
    return s if ok else None


def _dec(text: str, *, suffix: bool = False) -> Decimal | None:
    s = text.strip()
    if _gap(s) is not None:
        return None
    s = "-" + s[1:] if s.startswith("\u2212") else s
    if (m := (_LEAD_DEC if suffix else _PLAIN_DEC).fullmatch(s)) is None:
        return None
    val = Decimal(m.group(1).removeprefix("+").replace(",", ""))
    return val if val.is_finite() else None


def _year(period: str) -> int | None:
    match = _ANNUAL.fullmatch(period)
    return int(match[1]) if match else None


def _liquidity_date(period: str) -> date | None:
    if (match := _ANNUAL.fullmatch(period)) and match[2] is None:
        return date(int(match[1]), 12, 31)
    try:
        return date.fromisoformat(match[2] if match else period)
    except ValueError:
        return None


def _unit(unit: str) -> tuple[str, str] | None:
    cleaned = " ".join(unit.strip().split())
    if _gap(cleaned) is not None:
        return None
    if (m := _MONEY_UNIT.fullmatch(cleaned)) is None:
        return (cleaned.casefold(), "")
    code = _CCY.get(m.group("code").upper(), m.group("code").upper())
    s = m.group("scale").casefold()
    scale = "millions" if s.startswith("m") else ("billions" if s.startswith("b") else "thousands")
    return (code, scale)


def _cov_24m(
    bars: Sequence[MaturityBar],
    as_of: date | None,
    ep: str | None,
    lp: str | None,
    liq: tuple[Decimal | None, str | None],
) -> tuple[Decimal | None, str, str | None]:
    tot, lu = liq
    if as_of is None:
        return None, "withheld", "as_of date not supplied"
    if (ep is not None or lp is not None) and (
        ep is None or lp is None or ep.strip().casefold() != lp.strip().casefold()
    ):
        return None, "withheld", "Entity and liquidity perimeters do not match"
    if tot is None or lu is None:
        return None, "withheld", "Liquidity (Cash and Undrawn committed facilities) not supplied"
    if any(b.amount is not None and b.amount < 0 for b in bars):
        return None, "withheld", "Negative maturity amount"
    due, norm_liq, gap = Decimal(0), _unit(lu), None
    for yr in (as_of.year + 1, as_of.year + 2):
        yb = [b for b in bars if b.year == yr]
        if not yb:
            gap = f"Missing maturity schedule for {yr}"
        for b in yb:
            if b.amount is None or b.gap_reason is not None:
                gap = f"Incomplete maturity for {yr}: {b.gap_reason}"
                break
            if _unit(b.unit) != norm_liq:
                gap = "Currency/unit mismatch between liquidity and maturities"
                break
            due += b.amount
        if gap is not None:
            return None, "withheld", gap
    ratio = (tot / due).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if due else None
    return ratio, "computed" if due else "No maturities due within 24M", None


def extract_maturities_and_liquidity(
    *,
    markdown: str | None = None,
    sections: SectionsArg = None,
    as_of: date | None = None,
    entity_perimeter: str | None = None,
    liquidity_perimeter: str | None = None,
) -> MaturityLiquidityProfile:
    sec, bars, stacked = _sec(markdown, sections), [], False
    if (t := _tbl(sec, "Chart data: debt maturities")) is not None:
        _, idx, rows = t
        rd = [(r, _c(r, idx, *_SEN_COLS), _c(r, idx, "debt maturing", "amount")) for r in rows]
        amts = [_dec(ac) for _, _, ac in rd]
        sup = [s for (_, s, _), a in zip(rd, amts, strict=True) if a is not None]
        stacked = bool(sup) and all(_gap(s) is None for s in sup)
        for (r, s, ac), a in zip(rd, amts, strict=True):
            per, u = _c(r, idx, "period"), _c(r, idx, "reporting unit", "unit")
            gap = None if a is not None else (_gap(ac) or ac or "Unreadable")
            bars.append(MaturityBar(per, _year(per), a, u, s if stacked else None, gap))
    lv: Decimal | None = None
    lu: str | None = None
    if (lt := _tbl(sec, "Chart data: liquidity")) is not None and lt[2]:
        _, lidx, lrows = lt
        _, lr = max(
            (
                (end, r)
                for r in lrows
                if (end := _liquidity_date(_c(r, lidx, "period")))
                and (as_of is None or end.year <= as_of.year)
            ),
            key=lambda pair: pair[0],
            default=(date.min, []),
        )
        cv, uv = _dec(_c(lr, lidx, "cash")), _dec(_c(lr, lidx, "undrawn committed facilities"))
        raw_unit = _c(lr, lidx, "reporting unit", "unit")
        lu = raw_unit if _unit(raw_unit) is not None else None
        lv = cv + uv if cv is not None and uv is not None else None
    ratio, status, cgap = _cov_24m(bars, as_of, entity_perimeter, liquidity_perimeter, (lv, lu))
    note = None if stacked else "Seniority split not supplied"
    return MaturityLiquidityProfile(tuple(bars), stacked, note, lv, lu, ratio, status, cgap)


def _cov_row(row: Sequence[str], idx: Mapping[str, int], fin_lev: Decimal | None) -> CovenantTest:
    name, dr = _c(row, idx, "test"), _c(row, idx, "direction").casefold()
    d: Literal["max", "min"] | None = (
        "max" if dr in _DIR_MAX else ("min" if dr in _DIR_MIN else None)
    )
    th, cr = _dec(_c(row, idx, "threshold"), suffix=True), _c(row, idx, "current")
    cu = _dec(cr, suffix=True)
    hd = _dec(_HEADROOM_UNIT.sub("", _c(row, idx, "headroom")), suffix=True)
    u, td_raw = _c(row, idx, "reporting unit", "unit"), _c(row, idx, "test date")
    td = None if _gap(td_raw) is not None else td_raw
    wr = _c(row, idx, "waiver status", "waiver")
    wv = None if _gap(wr) else wr
    ar = _c(row, idx, "applies").casefold()
    ap = True if ar in _T_APP else (False if ar in _F_APP else None)
    missing = [
        m
        for val, m in (
            (d, "direction"),
            (th, "threshold"),
            (cu, _gap(cr) or "current"),
            (None if _gap(u) else u, "unit"),
            (td, "test_date"),
            (wv, "waiver_status"),
        )
        if val is None or val == ""
    ]
    if ap is not True:
        missing.append("does not apply" if ap is False else "applies")
    lev = "leverage" in name.casefold() and fin_lev is not None
    mk, lbl = (fin_lev, "not the tested ratio") if lev else (None, None)
    gap = "; ".join(missing) or None
    return CovenantTest(name, d, th, cu, hd, u, td, wv, ap, not missing, gap, mk, lbl)


def extract_covenants(
    *,
    markdown: str | None = None,
    sections: SectionsArg = None,
    financial_leverage: Decimal | None = None,
) -> CovenantProfile:
    sec = _sec(markdown, sections)
    if (t := _tbl(sec, "Chart data: covenant headroom")) is None:
        return CovenantProfile(())
    return CovenantProfile(tuple(_cov_row(r, t[1], financial_leverage) for r in t[2]))


def _match_fulc(scen: str, fulcra: Mapping[str, str]) -> str | None:
    key = scen.strip().casefold()
    if key in fulcra:
        return fulcra[key]
    pat = re.compile(rf"^{re.escape(key)}\b")
    hits = [v for s, v in fulcra.items() if pat.match(s)]
    return hits[0] if len(hits) == 1 else None


def extract_recovery(
    *, markdown: str | None = None, sections: SectionsArg = None
) -> RecoveryProfile:
    sec = _sec(markdown, sections)
    chart = _tbl(sec, "Chart data: recovery by class")
    if (t := chart or _tbl(sec, "Recovery by class")) is None:
        return RecoveryProfile({})
    fulcra: dict[str, str] = {}
    if (cov := _tbl(sec, "Coverage data")) is not None:
        fulcra = {
            m.group(1).strip().casefold(): val
            for r in cov[2]
            if (m := _FULCRUM_RE.fullmatch(_c(r, cov[1], "field")))
            and _gap(val := _c(r, cov[1], "value")) is None
        }
    if (t6 := _tbl(sec, "T4E.6 Fulcrum class", prefix="T4E.6")) is not None:
        for r in t6[2]:
            sc = _c(r, t6[1], "scenario/ev range", "scenario")
            fl = _c(r, t6[1], "fulcrum class/range", "fulcrum class", "fulcrum")
            if sc and _gap(fl) is None:
                fulcra[sc.casefold()] = fl
    _, idx, rows = t
    is_chart = chart is not None
    grp_t: dict[str, list[RecoveryClass]] = {}
    for r in rows:
        scen, cls_name = _c(r, idx, "scenario") or "Base", _c(r, idx, "class")
        pr = _c(r, idx, "recovery %" if is_chart else "recovery")
        pct = _dec(pr, suffix=True)
        gap = None if pct is not None else (_gap(pr) or pr or "Unreadable %")
        if pct is not None and not (Decimal(0) <= pct <= Decimal(100)):
            pct, gap = None, "Recovery % outside [0, 100]"
        clm = _dec(_c(r, idx, "claim")) if is_chart else None
        amt = _dec(_c(r, idx, "recovery")) if is_chart else None
        unit, fulc = _c(r, idx, "reporting unit", "unit"), _match_fulc(scen, fulcra)
        is_f = fulc is not None and cls_name.casefold() == fulc.casefold()
        grp_t.setdefault(scen, []).append(
            RecoveryClass(cls_name, pct, clm, amt, unit, is_f, False, gap)
        )
    scens = {s: ScenarioRecovery(s, _match_fulc(s, fulcra), tuple(v)) for s, v in grp_t.items()}
    return RecoveryProfile(scens)


def _shock(raw: str) -> Decimal:
    match = _SHOCK_DEC.match(raw.replace("−", "-", 1))
    return Decimal(match[1].replace(",", "")) if match else Decimal(0)


def _pick_stress(scens: Sequence[str], indexed: Mapping[str, DownsideScenario]) -> tuple[str, str]:
    def is_control(column: str) -> bool:
        key = column.casefold()
        info = indexed.get(key)
        return key in {"s00", "base", "control"} or (
            info is not None
            and (info.scenario_id.casefold() == "s00" or "control" in info.name.casefold())
        )

    def severity(column: str) -> tuple[Decimal, Decimal, str]:
        info = indexed.get(column.casefold())
        decline = _shock(info.ebitda_decline) if info else Decimal(0)
        increase = _shock(info.interest_increase) if info else Decimal(0)
        return decline + increase, decline, column.casefold()

    base = next((c for c in scens if is_control(c)), scens[0])
    return base, max((c for c in scens if c != base), key=severity)


def extract_downside_stress(
    *, markdown: str | None = None, sections: SectionsArg = None
) -> DownsideProfile:
    sec = _sec(markdown, sections)
    scenarios: list[DownsideScenario] = []
    if (t1 := _tbl(sec, "T2DS.1 Scenarios", prefix="T2DS.1")) is not None:
        hdrs, idx, rows = t1
        eb = next((h for h in hdrs if "ebitda decline" in h.casefold()), "")
        inc = next(
            (h for h in hdrs if "interest increase" in h.casefold().replace(" rate ", " ")), ""
        )
        for r in rows:
            sid, sn = _c(r, idx, "scenario id", "scenario"), _c(r, idx, "name")
            if "name" not in idx:
                sid, *names = re.split(r"\s+[—–-]\s+", sid, maxsplit=1)
                sn = next(iter(names), "")
            if sid:
                scenarios.append(DownsideScenario(sid, sn, _c(r, idx, eb), _c(r, idx, inc)))
    indexed = {key.casefold(): s for s in scenarios for key in (s.scenario_id, s.name) if key}
    if (t4 := _tbl(sec, "T2DS.4 Stressed flows and metrics", prefix="T2DS.4")) is None:
        return DownsideProfile(tuple(scenarios), ())
    keys = (set(indexed) if t1 is not None else {h.casefold() for h in t4[0]}) - _STRESS_META
    sc = [h for h in t4[0] if h.casefold() in keys]
    dumbbells: list[DownsideDumbbell] = []
    if len(sc) >= 2:
        bc, dc = _pick_stress(sc, indexed)
        for r in t4[2]:
            br, dr = _c(r, t4[1], bc), _c(r, t4[1], dc)
            bv, dv = _dec(br, suffix=True), _dec(dr, suffix=True)
            gaps = "; ".join(_gap(raw) or raw for raw, v in ((br, bv), (dr, dv)) if v is None)
            met = _c(r, t4[1], "metric") or (r[0] if r else "")
            dumbbells.append(DownsideDumbbell(met, bc, dc, bv, dv, gaps or None))
    return DownsideProfile(tuple(scenarios), tuple(dumbbells))
