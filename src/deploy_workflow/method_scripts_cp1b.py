"""CP-1B's method script, `credit_metrics.py` (`growth`), run on T4.6 and T4.4 (harness:
`deploy_workflow.method_scripts`).

CP-1B's SKILL: `./scripts/credit_metrics.py` "owns the numeric columns of T4.4/T4.6 — absolute and
percentage change". The archive holds no CP-1B scripts folder; cp-os b57a344's
`skills/cp-1b-earnings-delta/scripts/credit_metrics.py` (the staged byte copy in this repository's
history at 86b9466, SHA256SUMS checked) is byte-identical to the archived CP-1 copy (sha256
`8f90ad05`), so that registered file runs. The script computes the percentage change only
(`growth`: current / prior - 1, none on a zero prior); the absolute change is not one of its
functions, so it is not checked.

T4.6 (`Metric | Comparison Basis | Prior Value | Current Value | Abs Change | % Change | ...`, or
the SKILL's joined `Metric | Basis | Prior/Current | Abs/% | ...`): each row's % Change against
`growth(Current Value, Prior Value)`. A joined row is read only when `Prior/Current` holds one
`<prior> / <current>` (money unit words may follow) and `Abs/%` ends in its one percentage
(at most one absolute figure before it; `+608 (20.8%)` takes the absolute figure's sign); several
pairs, other trailing words, a change in points, or unit words that are not money (`%`, `x`,
`times`, `bps`, `pp`, `points`) or name two scales or currencies are not checked. A figure
followed only by `reported` or `calculated` is read as that figure (`20.6% reported`). T4.4
(`Line Item | Period 1...N | YoY Change (Abs) | YoY Change (%) | ...`, or the SKILL's joined
`YoY Abs/%`): each row's YoY % against the latest period and the same period one year before it,
when the headers name both (`FY2024` and `FY2023`, `Q3 2024` and `Q3 2023`); otherwise not checked.

Not checked: a metric whose values are percentages or multiples (a margin's change may be stated in
percentage points or as a relative change, and the column does not say which), a change written in
`pp` or `bps`, a prior below zero (a change on a negative base has more than one convention), values
in different currencies or scales (also those named by the unit words of a joined `Prior/Current`
cell), a bare figure of 1 or less in a % column (it could be a decimal or a small percentage).
A figure stated over a zero prior disagrees: the script gives none.
"""

import re
import types
from dataclasses import dataclass, replace
from functools import partial

from deploy_workflow import method_scripts as core
from deploy_workflow.method_scripts import (
    ARCHIVE,
    Loaded,
    Outcome,
    Status,
    Table,
    Upstream,
    _Claim,
    _label,
    _NotChecked,
    _plain,
    _Where,
    blank,
    currency_of,
    figure,
    half,
    quotient_slack,
    register_table,
    said_none,
    scale_of,
    share,
)
from deploy_workflow.method_specs import METHOD_MARK
from deploy_workflow.prose_checks import ISO_4217

CREDIT_METRICS = ARCHIVE + "skills/cp-1-canonical-data-foundation/scripts/credit_metrics.py"
# T4.4's cost lines (REF_CP-1B_05: COGS, SG&A, D&A, cash interest and taxes, capex) and any other.
_COST = re.compile(
    r"\b(?:cogs|cost|costs|sg&a|sga|expense|expenses|interest|tax|taxes|capex|d&a|depreciation|"
    r"amorti[sz]ation)\b",
    re.IGNORECASE,
)
# A line that is a profit, income, coverage or margin is no cost even where it names tax or
# interest (`Net income after tax`, `Interest income`); `income tax` is itself a cost.
_NOT_COST = re.compile(
    r"\b(?:net\s+income|operating\s+income|gross\s+profit|(?:profit|profits|income|earnings)\s+"
    r"(?:before|after)|(?:after|before)[- ]tax|interest\s+coverage|coverage|margin|"
    r"retained\s+earnings|adjusted\s+ebitda)\b",
    re.IGNORECASE,
)
# `Interest income` alone is income; a name that also says expense or cost is a cost line
# (`Interest expense after interest income`).
_INTEREST_INCOME = re.compile(r"\binterest\s+income\b", re.IGNORECASE)
_EXPENSE_WORD = re.compile(r"\b(?:expenses?|costs?|paid|charges?)\b", re.IGNORECASE)
_INCOME_TAX = re.compile(r"\bincome\s+tax(?:es)?\b", re.IGNORECASE)
GROWTH_FORMULA = (
    "% Change = Current / Prior - 1, in percent; none on a zero prior (credit_metrics.py growth, "
    "which CP-1B's SKILL names for T4.4 and T4.6)"
)
# A period header (`FY2024`, `FY24`, `Q3 2024`, `2024A`, `LTM 2024`), compared without spaces.
_PERIOD = re.compile(
    r"^(?:fy|cy|ltm|ytd|[hq][1-4]|[1-4][hq]|\d{1,2}m)?\s*(?:fy)?\s*'?(?:19|20)?\d{2}[a-z]?$"
)
_YEAR = re.compile(r"^(?P<pre>.*?)(?P<year>(?:19|20)\d{2}|\d{2})(?P<post>[a-z]?)$")
# Header kinds that name a fiscal year under the pin: `FY2024`, a bare `2024`, a `CY2024`.
_FISCAL_KINDS = frozenset({"fy", "cy", ""})
# The period columns contract (G-28): its sentence in `CP1B_NOTE` is the pin the launcher reads.
PERIOD_COLUMNS_PIN = "Period columns contract G28 v1"


def period_columns_pinned(instructions: bytes) -> bool:
    """Whether the instructions before METHOD_MARK carry the period columns pin (G-28): only an
    answer written to them is held to the fiscal-year pair."""
    head = instructions.partition(METHOD_MARK.encode())[0]
    return f"\n\n{PERIOD_COLUMNS_PIN}.".encode() in head


# Sent to CP-1B (owner, 2026-11-16: fix all): the check reads only these two cell shapes.
CP1B_NOTE = (
    "Python checks T4.6 after you answer: write `Prior/Current` as two plain figures in the "
    "table's stated unit (`6585 / 7940`) and `Abs/%` as the change then the percentage "
    "(`1355; 20.6%`). A row written another way is not checked.\n\n"
    f"{PERIOD_COLUMNS_PIN}. Write quarterly and LTM columns only where the sources hold them; "
    "never pad one. T4.4's YoY column is the fiscal-year pair; put quarter-on-quarter and LTM "
    "comparisons in T4.6 and `Chart data: prior and current results`.\n\n"
)


# `20.6% reported`, `22.9% calculated`: the figure with only the method's source qualifier after it.
_REPORTED = re.compile(r"(?<=\d%)\s+(?:reported|calculated)\s*$", re.IGNORECASE)
_NUMBER = r"[-+−–]?\d[\d,]*(?:\.\d+)?"
# T4.6's joined `Prior/Current`: one `<prior> / <current>`, then at most unit words.
_PAIR = re.compile(
    rf"^\s*(?P<prior>{_NUMBER}\s*[x×%]?)\s+/\s+(?P<current>{_NUMBER}\s*[x×%]?)\s*(?:,\s*(?P<unit>[^\d/;]+))?$"
)
# Unit words after the comma that make a joined row not one of money: a percentage or a multiple
# (`%`, `x`, `times`), a change in points, or the two scales or currencies of a mixed pair.
_UNIT_NOT_MONEY = re.compile(r"%|×|\b(?:x|times|bps?|pp|ppt|points?)\b", re.IGNORECASE)
_QUALIFIER = r"(?:\s+(?:reported|calculated))?\s*$"
# A range in an Abs/% cell: two unsigned figures, the low one first, the cell holding nothing before
# them. An explicit form only: `to`; an en dash or minus-sign character (`20 –21%`, `20–21 %`);
# an unspaced hyphen (`20-21%`, `20%-21%`); a spaced hyphen with `%` on both figures (`20% - 21%`).
# A plain hyphen after a space and before the figure (`10 -20.0%`, `20 - 21%`) is a change then a
# signed percentage, read as on base, as are a signed first figure and a first figure ending on a
# comma. A character dash after the pair's own absolute change is that change (`10 –20.0%` beside
# `50 / 40`). Only a cell of `_CELL_MAX` characters is read (a longer one is not an Abs/% figure
# and would only cost the patterns time).
_CELL_MAX = 200
_RANGE = re.compile(
    r"^\s*(?P<low>\d+(?:,\d{3})*(?:\.\d+)?)(?P<p1>\s*%)?(?P<pre>\s*)(?P<sep>\bto\b|[-–−])"
    r"(?P<post>\s*)(?P<high>\d+(?:,\d{3})*(?:\.\d+)?)(?P<p2>\s*%)",
    re.IGNORECASE,
)


def _is_range(cell: str, change: float | None = None) -> bool:
    """Whether the cell states a range of percentages; `change` is the pair's own absolute change
    (None where unread)."""
    if len(cell) > _CELL_MAX or (read := _RANGE.match(cell)) is None:
        return False
    low_text = read["low"].replace(",", "")
    low, high = float(low_text), float(read["high"].replace(",", ""))
    if low >= high:
        return False
    sep, spaced = read["sep"], bool(read["pre"])
    if sep == "-":
        return not spaced or bool(read["p1"] and read["post"])
    if sep in "–−" and change is not None:
        decimals = len(low_text.partition(".")[2])
        return bool(abs(low - abs(change)) > 10**-decimals / 2)
    return True


# T4.6's joined `Abs/%`, read only when the percentage ends it: at most one absolute figure and a
# separator before it, `reported` or `calculated` alone after it. `+608 (20.8%)` annotates the
# absolute figure (its sign); a lone `(5.0%)` is the accounting negative.
_ANNOTATED = re.compile(
    rf"^\s*(?P<abs>{_NUMBER})\s*\(\s*(?P<pct>{_NUMBER}\s*%)\s*\){_QUALIFIER}", re.IGNORECASE
)
_ENDING = re.compile(
    rf"^\s*(?:(?P<abs>{_NUMBER})(?:\s*(?P<sep>[;,/])\s*|\s+))?(?P<pct>\(?{_NUMBER}\s*%\)?){_QUALIFIER}",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class _Pair:
    """One stated change and the two values it rests on, as written."""

    register: str
    name: str
    prior: str
    current: str
    stated: str
    skip: str = ""  # why the row's pair or percentage cannot be read; set, the row is not checked


def _where(pair: _Pair) -> _Where:
    return _Where("CP-1B", CREDIT_METRICS, f"% Change: {pair.name}", pair.register)


def _amount(cell: str, tables: types.ModuleType) -> tuple[float, int, str] | None:
    """A value and its unit (currency and scale, or ``""``); None for a cell that states none.
    `_NotChecked` for a percentage or a multiple (a margin's change is ambiguous)."""
    text = _plain(cell)
    if blank(text, tables) or said_none(text) or text in core.NOT_APPLICABLE:
        return None
    if re.search(r"(?:%|\d\s*[x×])\)?$", text, re.IGNORECASE):
        raise _NotChecked(f"`{cell}` is a percentage or a multiple; its change may be in points")
    unit = " ".join(filter(None, (currency_of(text), scale_of(text))))
    read = figure(core.bare(text), tables)
    if isinstance(read, str):
        raise _NotChecked(read)
    return read[0], read[1], unit


def _dash(text: str) -> str:
    """A leading en dash or minus sign as the minus it is (`–7.3%`, `−600`)."""
    return re.sub(r"^([(\s]*)[–−]", r"\1-", text)


def states_figure(cell: str) -> bool:
    """Whether a change cell states a figure: it starts with one, its bracketed notes aside
    (`N/A (zero base)` and `New` state none; `(10.0%)` and `7.1% (organic)` state one)."""
    text = _dash(_plain(cell))
    return bool(re.match(r"^\s*\(?\s*[-+]?\s*\d", text))


def _stated(cell: str) -> str:
    """The % Change cell as a share the harness reads: `%` kept; a bare figure in a % column is
    percent when above 1, and not read when 1 or less (a decimal or a small percentage)."""
    text = _REPORTED.sub("", _dash(_plain(cell)))
    if re.search(r"\b(?:pp|bps?|ppt|points?)\b", text, re.IGNORECASE):
        raise _NotChecked(f"`{cell}` is a change in points, not a percentage change")
    if "%" in text:
        return text
    read = re.fullmatch(r"\(?[-+]?(\d[\d,]*(?:\.\d+)?)\)?", text.strip())
    if read and float(read[1].replace(",", "")) > 1:
        return f"{text}%"
    raise _NotChecked(f"`{cell}` states no `%` figure above 1 (a decimal or a small percentage)")


def _check(pair: _Pair, loaded: Loaded) -> Outcome:
    where, tables = _where(pair), loaded.tables
    if pair.skip:
        return where("not checked", stated=pair.stated, reason=pair.skip)
    if blank(pair.stated, tables):
        return where("not checked", stated=pair.stated, reason="no change is stated")
    try:
        prior, current = _amount(pair.prior, tables), _amount(pair.current, tables)
        if prior is None or current is None:
            raise _NotChecked("a prior or current value is not stated (missing, not zero)")
        if prior[2] != current[2]:  # one stated unit beside a bare figure is no match either
            raise _NotChecked(f"prior and current are in different units: {prior[2]}, {current[2]}")
        if prior[0] < 0:
            raise _NotChecked(
                "the prior is below zero: a change on a negative base is a convention"
            )
        value = loaded.script.growth(current[0], prior[0])
        if value is None:  # a zero prior: the script gives none; only a stated figure disagrees
            if not states_figure(pair.stated):
                status: Status = "agreed" if said_none(pair.stated) else "not checked"
                why = f"{GROWTH_FORMULA}; the prior is zero and the cell states no figure"
                return where(status, stated=pair.stated, reason=why)
            why = f"{GROWTH_FORMULA}; the prior is zero"
            return where(
                "disagreed", stated=pair.stated, recomputed_label="Not Calculable", reason=why
            )
        if not states_figure(pair.stated):
            raise _NotChecked("the change states no figure where the script computes one")
        text = _stated(pair.stated)
        if _is_cost(pair.name) and _sign(text) != (value >= 0):
            # A cost may carry either sign: the method fixes none (SKILL: "absolute and
            # percentage change"), so a cost's rise may be written as an unfavourable (10.0%).
            text = text.replace("(", "").replace(")", "").lstrip("-+ ")
            value = abs(value)
    except _NotChecked as error:
        return where("not checked", stated=pair.stated, reason=str(error))
    slack = quotient_slack(current[0], half(current[1]), prior[0], half(prior[1]))
    claim = _Claim(where, text, value, 1e-6, "", GROWTH_FORMULA, slack=slack)
    return share(claim, tables)


def _is_cost(name: str) -> bool:
    """Whether a line is a cost, whose change the method fixes no sign for."""
    if not _COST.search(name):
        return False
    income = bool(_INTEREST_INCOME.search(name)) and not _EXPENSE_WORD.search(name)
    return not (income or _NOT_COST.search(_INCOME_TAX.sub("tax", name)))


def _sign(text: str) -> bool:
    """Whether a stated change is zero or more."""
    return not re.match(r"^\s*(?:\(|-)", text)


def _column(table: Table, *names: str) -> int | None:
    header = [_label(h) for h in table[0]]
    found = [i for i, h in enumerate(header) if h in names]
    return found[0] if len(found) == 1 else None


def _t46(text: str) -> list[_Pair] | str:
    table = register_table(text, "T4.6")
    if isinstance(table, str):
        return table
    cols = [_column(table, n) for n in ("metric", "prior value", "current value", "% change")]
    if None not in cols:
        m, p, c, g = (int(i) for i in cols if i is not None)
        return [_Pair("T4.6", _plain(r[m]), r[p], r[c], r[g]) for r in table[1]]
    joined = [_column(table, n) for n in ("metric", "prior/current", "abs/%")]
    if None in joined:
        return (
            "T4.6 has no Metric, Prior Value, Current Value or % Change column "
            "(nor Metric, Prior/Current, Abs/%)"
        )
    m, pc, ap = (int(i) for i in joined if i is not None)
    return [_joined(_plain(r[m]), r[pc], r[ap]) for r in table[1]]


def _two_units(unit: str) -> bool:
    """Whether unit words name more than one scale (`m` then `bn`) or currency (`USD`, `EUR`)."""
    words = re.findall(r"[a-z]+", core.unscaled_periods(unit, heading=True).replace("us$", " "))
    scales = {core._SCALES[w] for w in words if w in core._SCALES}
    codes = {c for c in re.findall(r"(?<![A-Za-z])[A-Z]{3}(?![A-Z])", unit) if c in ISO_4217}
    codes |= {code for symbol, code in core._SYMBOLS.items() if symbol in unit.casefold()}
    return len(scales) > 1 or len(codes) > 1


def _not_one_percentage(cell: str, change: float | None = None) -> str:
    """Why an Abs/% cell is not one percentage (points, a range, too long), or ``""``."""
    if len(cell) > _CELL_MAX:
        return f"is over {_CELL_MAX} characters, too long to read"
    if re.search(r"\b(?:pp|bps?|ppt|points?)\b", cell, re.IGNORECASE):
        return "states a change in points, not only a percentage"
    return f"`{cell}` states a range, not one percentage" if _is_range(cell, change) else ""


def _change(prior: str, current: str) -> float | None:
    """The absolute change of a pair's two figures, None where either is not a plain number."""
    try:
        return abs(
            float(_dash(_plain(current)).replace(",", "").strip("x×% "))
            - float(_dash(_plain(prior)).replace(",", "").strip("x×% "))
        )
    except ValueError:
        return None


def _joined(name: str, pair_cell: str, change_cell: str) -> _Pair:
    """A T4.6 row of the method's `Prior/Current` and `Abs/%` cells, read only when each holds one
    pair and one percentage; otherwise the row carries why it is not (never a guess)."""
    row = _Pair("T4.6", name, "", "", change_cell)
    text = _plain(pair_cell)
    found = _PAIR.match(text)
    if found is None:
        several = len(re.findall(r"\d\s*/\s*[-+−–]?\d", text)) > 1
        why = (
            "holds several prior / current pairs"
            if several
            else "is not one `prior / current` pair"
        )
        return replace(row, skip=f"the Prior/Current cell {why}")
    unit = found["unit"] or ""
    if _UNIT_NOT_MONEY.search(unit):
        return replace(
            row, skip=f"the Prior/Current cell's unit words `{unit.strip()}` are not money"
        )
    if _two_units(unit):
        return replace(
            row, skip=f"the Prior/Current cell's unit words `{unit.strip()}` name two units"
        )
    stated, skip = _abs_pct(_plain(change_cell), _change(found["prior"], found["current"]))
    if skip:
        return replace(row, skip=skip)
    return replace(row, prior=found["prior"], current=found["current"], stated=stated)


def _abs_pct(cell: str, change: float | None) -> tuple[str, str]:
    """A joined `Abs/%` cell's one percentage as stated, and why it is not read (else ``""``)."""
    if not_one := _not_one_percentage(cell, change):
        return "", f"the Abs/% cell {not_one}"
    annotated, ending = _ANNOTATED.match(cell), _ENDING.match(cell)
    if annotated:
        own = annotated["pct"]  # a sign written inside the brackets is kept, else the figure's
        negative = _dash(annotated["abs"]).lstrip().startswith("-")
        return own if re.match(r"[-+−–]", own) else ("-" if negative else "") + own, ""
    if ending:
        own = ending["pct"]  # after `;` or `,` the percentage takes the absolute figure's sign too
        punctuated = ending["sep"] in (";", ",") or (ending["abs"] or "").endswith(",")
        if punctuated and not re.match(r"[(\-+−–]", own):  # `(5.0%)` is the accounting negative
            negative = _dash(ending["abs"]).lstrip().startswith("-")
            return ("-" if negative else "") + own, ""
        return own, ""
    why = "holds no percentage" if "%" not in cell else "does not end in its one percentage"
    return "", f"the Abs/% cell {why}"


def _compact(label: str) -> str:
    return _label(label).replace(" ", "").replace("'", "")


def _kind(label: str) -> str:
    """A period header without its year (`Q3 2024` -> `q3`, `FY2024` -> `fy`)."""
    found = _YEAR.match(_compact(label))
    return found["pre"] if found else _compact(label)


def _year(label: str) -> int:
    found = _YEAR.match(_compact(label))
    year = int(found["year"]) if found else 0
    return year + 2000 if year < 100 else year


def _year_earlier(label: str, labels: list[str]) -> int | None:
    """The one column whose header is ``label`` one year earlier (`FY2024` -> `FY2023`)."""
    found = _YEAR.match(_compact(label))
    if found is None:
        return None
    year = found["year"]
    want = f"{found['pre']}{str(int(year) - 1).zfill(len(year))}{found['post']}"
    same = [i for i, h in enumerate(labels) if h and _compact(h) == want]
    return same[0] if len(same) == 1 else None


def _year_pairs(
    header: list[str], periods: list[int], labels: list[str], *, fy_pairs: bool
) -> list[tuple[int, int]]:
    """Each (column, its year-earlier column) at the latest year: the table's, or with
    ``fy_pairs`` each period kind's own latest year (G-28)."""
    kinds = {_kind(header[i]) for i in periods} if fy_pairs else {None}
    found = []
    for kind in kinds:
        own = [i for i in periods if kind is None or _kind(header[i]) == kind]
        top = max(_year(header[i]) for i in own)
        found += [
            (i, j)
            for i in own
            if _year(header[i]) == top and (j := _year_earlier(header[i], labels)) is not None
        ]
    return sorted(found)


def _t44(text: str, tables: types.ModuleType, *, fy_pairs: bool = False) -> list[_Pair] | str:
    table = register_table(text, "T4.4")
    if isinstance(table, str):
        return table
    pct = _column(table, "yoy change (%)", "yoy %", "yoy change %")
    joined = _column(table, "yoy abs/%", "yoy change (abs/%)")
    line = _column(table, "line item")
    if line is None or (pct is None and joined is None):
        return "T4.4 has no Line Item or YoY % column"
    periods = [i for i, h in enumerate(table[0]) if _PERIOD.match(_label(h))]
    if not periods:
        return "T4.4 names no period columns"
    labels = [table[0][i] if i in periods else "" for i in range(len(table[0]))]
    pairs = _year_pairs(table[0], periods, labels, fy_pairs=fy_pairs)
    if not pairs:
        return "T4.4 has no period column one year before its latest"
    fiscal = [p for p in pairs if _kind(table[0][p[0]]) in _FISCAL_KINDS] if fy_pairs else []
    if fiscal:  # G-28: the fiscal-year pair is the YoY column whatever else pairs
        pairs = fiscal
    elif len({_kind(table[0][i]) for i, _ in pairs}) > 1:  # `Q3 2024` and `9M 2024` both pair
        return (
            "T4.4 has more than one period kind with a year-earlier column; its YoY pair is unsaid"
        )
    latest, earlier = pairs[-1]
    out = []
    for row in table[1]:
        if pct is not None:
            stated, skip = row[pct], ""
        else:
            stated, skip = _joined_yoy(row[int(joined or 0)], row[earlier], row[latest], tables)
        out.append(_Pair("T4.4", _plain(row[line]), row[earlier], row[latest], stated, skip))
    return out


def _joined_yoy(cell: str, prior: str, current: str, tables: types.ModuleType) -> tuple[str, str]:
    """A T4.4 `YoY Abs/%` cell's percentage as stated, and why it is not read (else ``""``): the
    `<abs> / <pct>` form, else T4.6's joined reading (`1355; 20.6%`, `+1,355 (20.6%)`)."""
    text = _plain(cell)
    parts = re.split(r"\s+/\s+", text)
    if len(parts) > 1:
        return parts[1], ""
    if blank(text, tables):
        return "", ""
    ending = _ENDING.match(text)
    spaced = ending and ending["abs"] and not ending["sep"] and not ending["abs"].endswith(",")
    if spaced and not _ANNOTATED.match(text):  # BASE: an absolute figure and a percentage, a space
        return "", "the Abs/% cell has no separator between its absolute figure and percentage"
    return _abs_pct(text, _change(prior, current))


def check(
    text: str, loaded: Loaded, _upstream: Upstream, *, fy_pairs: bool = False
) -> list[Outcome]:
    """Each T4.6 % Change and T4.4 YoY %, recomputed by the script's `growth`. ``fy_pairs``: the
    instructions carried `PERIOD_COLUMNS_PIN`."""
    out: list[Outcome] = []
    for ident, read in (
        ("T4.6", _t46(text)),
        ("T4.4", _t44(text, loaded.tables, fy_pairs=fy_pairs)),
    ):
        if isinstance(read, str):
            where = _Where("CP-1B", CREDIT_METRICS, "% Change: all", ident)
            out.append(where("not checked", reason=read))
            continue
        out += [_check(pair, loaded) for pair in read]
    return out


# Sent `CP1B_NOTE`: the owner raised the `earnings_update` instruction ceiling by its length.
core.register("CP-1B", CREDIT_METRICS, check, CP1B_NOTE)
core.register_fy_pairs("CP-1B", partial(check, fy_pairs=True))
