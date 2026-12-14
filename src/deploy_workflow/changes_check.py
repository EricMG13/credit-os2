"""The check of CP-8's handoff against its comparison pack (`deploy_workflow.changes`, schemas
`cpos-changes/3` and `cpos-changes/4`). Pure: no I/O, no provider.

CP-8 explains and never calculates (owner, 2026-11-11). The check reads no sentence for its
meaning: it tests structure, lists and numbers only. Beside the prose checks every handoff meets,
it refuses, naming the line, a CP-8 handoff in which:

- one of the three registers (`### What changed: the issuer`, `### What changed: the analysis`,
  `### Limitations ledger`) is missing, repeated, has other columns, or has no table (K1);
- a Status or Cause is not from its fixed list, an issuer row has an analysis-only cause (but
  `Correction` and `Method change` on a measure of one period with two values), a `Presentation`
  cause is not on an `Unchanged` row, or a `None` cause is not on `Unchanged`, on the single
  `No material change` row or on a measure row of zero difference (K2);
- a module of the pack has no analysis row, has two, or the row's Status contradicts the pack (K3);
- the ledger names a ref the pack does not hold, holds a ref in the wrong column, holds a pack ref
  in no row or in more than one, has a Status that contradicts its refs (an `E` and a `C` ref:
  `Remaining`; only `E`: `Closed` or `No longer stated`; only `C`: `New`), has no limitation in
  words, or closes a limitation without naming a module of the current run as evidence; or a ref
  is written anywhere but the two ref columns (K4);
- a row of a pack measure does not hold, in its Earlier and Current cells, exactly the pack's value,
  unit and period (`6.01x (FY2024)`, `6261 US$m (2024-09-30)`; `Not stated` for a null value) (K5);
- a measure the pack marks `judge` is said neither or both of `Same definition` and
  `Not comparable`, or one the pack marks `no` is not said `Not comparable` (K6);
- a measure the two runs state for one period with different values is given the cause
  `New period` or `New source`, or is neither `Not comparable` nor `Same definition` with the
  cause `Correction` or `Method change` (K7);
- a measure the pack gives a difference of zero, and that the row does not say `Not comparable`,
  has a Cause other than `None`: nothing changed, so `Unresolved` is refused for it (K2);
- a `New` or `Not run this time` module, when the pack says both runs' modules were the pathway's
  preset (`current.selection` and `prior.selection` both `preset`), has a Cause other than
  `Method change`; when the earlier run records no selection (null) the Cause is `Method change`
  or `Unresolved` (K12); with either run `explicit`, or a pack of the earlier shape (no
  `selection` key), nothing is required;
- a `Basis: ` item is not `Run comparison`, `<plain module name> (<code>)` or `<plain module
  name> (<code>), earlier run`, or names a handoff of a module that did not run in the run it
  names (K13);
- a difference printed anywhere (a figure after `by`, or after a direction word) is not a pack
  difference, or its direction word contradicts the pack's sign, or it carries a sign after a
  direction word (K8);
- the difference of a measure that is `no`, said `Not comparable` or of one period with two values
  is printed in a checked line (K9). The one exception is the Effect cell of that measure's own
  issuer row, said `Same definition` with the cause `Correction` or `Method change`; no other
  register cell (the analysis register's Why, the ledger's) prints it. A difference equal to the
  measure's own value is no difference;
- a figure of a checked line is held in no evidence (K10): the pack's values, the figures of its
  definition texts, the handoffs CP-8 was sent (this run's) and the earlier run's. Checked lines
  are all but the `## Request`, `## Sources`, `## Calculations` and `## Next module` sections; of
  an issuer row of a pack measure only the Effect cell, while a fact row (its first cell not a
  pack label) is read in every cell by the bare reading. No figure is rounded or worked out;
- a fact row (a row naming no pack measure) prints a figure equal to a pack measure's earlier or
  current value, or one held in no evidence (K11);
- a pack measure has no row of its own in the issuer register: every pack measure needs exactly
  one, its first cell the pack's label (K14);
- a pack with `credit_direction` has no single readable Credit Direction row under Findings,
  the row does not copy both views (or `Not stated`), its Comparability is outside the closed
  list or contradicts the pack's missing view or pathways, or its Reason is a gap (K15);
- while a difference is withheld, a number word directly followed by a listed unit word
  (`thirty million`, `two hundred bps`) is written in a checked passage (W). Only that form is
  refused; a size in words with any other wording is not read (see the limit at `_WORDED`).

A "figure" is a number that is not a date, a period label, a year or (in a passage) a whole number
below 100 without a unit (a count); in a measure's Earlier and Current cells every number counts.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any, NamedTuple

from deploy_vii.period_order import PeriodClass, parse_period
from deploy_workflow.changes import (
    CHART_MEASURES,
    FISCAL_YEAR_PERIOD,
    decimal,
    number,
    same_period,
)
from deploy_workflow.credit_os.source import parse_source
from deploy_workflow.credit_os_catalogue import definition_key, period_order
from deploy_workflow.credit_os_chips import (
    BASIS_COMPARISON,
    BASIS_EARLIER_RUN,
    module_names,
)
from deploy_workflow.handoff_delivery import hide_comments, hide_fenced, physical_lines
from deploy_workflow.handoff_delivery import table as read_pipe_table
from deploy_workflow.method_scripts import currency_of, scale_of
from deploy_workflow.reader_summary import cells, crlf_lines

ISSUER = "What changed: the issuer"
ANALYSIS = "What changed: the analysis"
LEDGER = "Limitations ledger"
_CREDIT_DIRECTION = "Credit direction comparison"
_DIRECTION_COLUMNS = ("Assessment", "Earlier", "Current", "Comparability", "Reason")
_DIRECTION_STATES = ("Comparable", "Not comparable", "Not assessed")
COLUMNS = {
    ISSUER: ("Measure or fact", "Earlier", "Current", "Cause", "Effect on the credit view"),
    ANALYSIS: ("Module", "Status", "Cause", "Why"),
    LEDGER: ("Earlier ref", "Current ref", "Limitation", "Status", "What closed it"),
}
STATUSES = ("Unchanged", "Strengthened", "Weakened", "Reversed", "New", "Not run this time")
CAUSES = ("New period", "New source", "Method change", "Correction", "Presentation", "Unresolved")
ISSUER_CAUSES = ("New period", "New source", "Unresolved")
LEDGER_STATUSES = ("Closed", "Remaining", "New", "No longer stated")
NO_CHANGE = "No material change"
NOT_PASSAGES = ("Request", "Sources", "Calculations", "Next module")  # H2s that are no prose
SAME_PERIOD_CAUSES = ("Correction", "Method change")
COUNT_BELOW = 100  # a whole number below this, without a unit, is a count
SAME = "same definition"
NOT_COMPARABLE = "not comparable"
_MODULE = re.compile(r"\bCP-[A-Z0-9]+\b")
_MODULE_CELL = re.compile(r"\((CP-[A-Z0-9]+)\)$")  # the code ends the cell, in brackets
_REF = re.compile(r"\b[EC]\d+\b")
_REF_ANY_CASE = re.compile(r"\b[EC]\d+\b", re.IGNORECASE)
_HEADING = re.compile(r"#{1,6}\s")
# A year is a figure beside a currency only for a currency code (`USD 1913`), never another
# capitalised word (`AND 2023`).
_CODES = (
    "USD|EUR|GBP|JPY|CHF|CAD|AUD|NZD|SEK|NOK|DKK|PLN|CZK|HUF|TRY|ZAR|BRL|MXN|CNY|CNH|HKD|SGD|INR"
    "|KRW|TWD|THB|IDR|MYR|PHP|SAR|AED|QAR|KWD|ILS|EGP|NGN|CLP|COP|PEN|ARS"
)
# A comma is part of a number only as a thousands separator (`1,234`): a 19xx/20xx number before any
# other comma is a bare year (`In 2024, the issuer`), read alone. A number starts after no letter,
# digit or dot, or directly after a currency code that itself follows none of them (`EUR437m`;
# `XEUR437`, `ABC123` are identifiers).
_FIGURE = re.compile(
    rf"(?:(?<![\w.])|(?<=(?<![\w.])(?:{_CODES})))"
    r"(?:(?:19|20)\d{2}(?=,(?!\d{3}(?!\d)))"
    r"|(?:\d{1,3}(?:,\d{3})+(?!\d)|\d{1,2}(?:,\d{2})+,\d{3}(?!\d)|\d+)(?:\.\d+)?|\.\d+)"
)
_MONTH = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?"
    r"|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\b\.?"
)
# Dates and period labels are not figures (a month count of 1M to 12M is masked beside it, see
# `_MONTH_COUNT`). A year is none either when a month name or a period marker stands before it
# (`September 2024`, `FY 2024`, `Q3 2024`, `fiscal 2024`); any other 19xx/20xx number is read by
# `_is_year`. An ISO date (`2024-09-30`) is exempt as a whole, also after such a
# marker (`Q3 2024-09-30`).
_EXEMPT = re.compile(
    rf"\b(?:(?:FY|CY|LTM|[QH][1-4])\s?|(?i:fiscal\s+|{_MONTH}\s+))(?:19|20)\d{{2}}\b(?![.,]\d|-\d)"
    r"|\d{4}-\d{2}(?:-\d{2}|(?!\d))|\b(?:FY|CY)\d{2,4}E?\b|\b[QH][1-4]\b|\bLTM\b"
)
# A month count (`9M`), not the end of a decimal (`7.5M`); after a currency it is an amount in
# millions (`US$7M`, `USD 7M`, `$ 7M`, `USD -7M`, `USD (7M)`: `_MONEY_BEFORE`, used for month counts
# only). A count directly before a benchmark-rate name (`3M LIBOR`, `1MSOFR`) is a tenor and stays
# exempt even after a currency (`_TENOR`).
_MONTH_COUNT = re.compile(r"(?<![\d.])\b(?:[1-9]|1[0-2])M\b")
_TENOR = re.compile(
    r"(?<![\d.])\b(?:[1-9]|1[0-2])M\s?(?=(?i:LIBOR|SOFR|EURIBOR|SONIA|[E€]STR|TONA|BBSW|CDOR)\b)"
)
_HS = r"[^\S\r\n]*"
_CURR_TOKEN = rf"(?-i:(?<![\w.])(?:[A-Z]{{1,3}})?[$€£¥]|(?<![\w.])(?:{_CODES})(?![A-Za-z_]))"
_PREFIX_LOOKBACK = 32


def _prefix_pattern(sign: str, *, named: bool = False) -> str:
    def g(name: str, body: str) -> str:
        return f"(?P<{name}>{body})" if named else f"(?:{body})"

    return (
        rf"{g('m_out', rf'(?<![\w.]){sign}')}?{g('c_out', _CURR_TOKEN + _HS)}?"
        rf"{g('open', r'\(')}{_HS}"
        rf"(?:{g('m_in1', sign)}{_HS}{g('c_in1', _CURR_TOKEN)}{_HS}"
        rf"|{g('c_in2', _CURR_TOKEN)}{_HS}(?:{g('m_in2', sign)}{_HS})?"
        rf"|{g('m_in3', sign)}{_HS})?"
        rf"|{g('m_pre', rf'(?<![\w.]){sign}')}?{g('c_bare', _CURR_TOKEN)}{_HS}"
        rf"|{g('c_signed', _CURR_TOKEN)}{_HS}{g('m_after', sign)}"
        rf"|{g('m_bare', rf'(?<![\w.]){sign}')}"
    )


_MONEY_BEFORE = re.compile(
    rf"(?:(?:(?<![\w.])[-−])?{_CURR_TOKEN}{_HS}(?:\({_HS}(?:[-−]{_HS})?|[-−])?"
    rf"|(?:(?<![\w.])[-−])?\({_HS}(?:[-−]{_HS}{_CURR_TOKEN}{_HS}|{_CURR_TOKEN}{_HS}(?:[-−]{_HS})?))$",
)
_YEAR_TOKEN = re.compile(r"(?:19|20)\d{2}")
# A unit ends its word: no letter, digit or `&` after it, and no hyphen or slash and a letter
# (`m&a`, `k-shaped`, `m/m`, `millionaires` are words, not units).
_END = r"(?![\w&]|[-\u2010-\u2015/][A-Za-z])"
_SCALE_WORD = rf"(?:(?i:million|billion|thousand)|mn|bn|mln|bln|[mk]){_END}"
# After a currency code or sign a scale may be of any case or plural (`US$M`, `USD mn`).
_CURRENCY_SCALE = (
    rf"(?i:millions?|billions?|thousands?|mn|bn|mln|bln|tn|mm|['\u2019]000|m|k|b){_END}"
)
# The one unit that makes a 19xx/20xx number a figure, directly after it: `%`, `x`, `bp(s)`, `pp`,
# `percent` or a scale (`2010m`, `1913 million`), or a currency code or sign carrying a scale
# (`2010 USDm`, `2010 US$ millions`). A currency alone (`2024 USD strengthened`) or a plural scale
# word alone (`2024 millions of customers`) is none.
_YEAR_UNIT = re.compile(
    rf"\s*(?:%|(?:x|bps?|pp|(?i:percent)){_END}|{_SCALE_WORD}"
    rf"|(?:{_CODES}|[A-Z]{{1,3}}[$€£¥]|[$€£¥])\s*{_CURRENCY_SCALE})"
)
# A 19xx/20xx number directly followed by `s` and no letter or digit is a bond or decade name (`EUR
# 2029s, 480bp`, `the 1990s`), a year in every reading.
_BOND_NAME = re.compile(r"s(?![^\W_])")
_SUFFIX_CURR = (
    rf"(?-i:(?:[A-Z]{{1,3}})?[$€£¥](?:{_HS}{_CURRENCY_SCALE})?"
    rf"|(?:{_CODES})(?:{_HS}{_CURRENCY_SCALE}|(?![A-Za-z_])))"
)
# Any unit or currency after a number below 100 makes it a figure, not a count (`30m`, `30 USD`).
_UNITED = re.compile(
    rf"{_HS}(?:%|(?:x|bps?|pp|(?i:million|billion|thousand|percent))\b"
    rf"|(?:mn|bn|mln|bln|[mk])\b"
    rf"|{_SUFFIX_CURR})"
)
_PREFIX = re.compile(rf"(?:{_prefix_pattern(r'[-−]', named=True)})$")
_CURR_SCALE_AFTER = re.compile(rf"{_HS}{_CURRENCY_SCALE}")
_NOT_EVIDENCE = frozenset({"", "-", "—", "–", "n/a", "none", "not stated"})
_DASHES = frozenset({"", "-", "—", "–"})
_UP = r"rose|rise|risen|rises|increased?|increases|grew|grown|up|higher|gained|added"
_DOWN = r"fell|fall|fallen|falls|decreased?|decreases|declined?|dropped|down|lower|reduced|shrank"
_DIRECTION = re.compile(rf"\b(?:(?P<up>{_UP})|(?P<down>{_DOWN}))\b", re.IGNORECASE)
_SENTENCE_END = re.compile(r"[.;:!?]\s")
# A figure written as a difference: after `by` or a direction word, with an optional sign or opening
# bracket, up to its first digit or leading dot (the text must end there).
_AS_DIFFERENCE = re.compile(
    rf"\b(?:by|{_UP}|{_DOWN})\s+(?:by\s+)?(?:about\s+|roughly\s+|nearly\s+)?"
    rf"(?:{_prefix_pattern(r'[-+−]')})?[\d.]$",
    re.IGNORECASE,
)


class Figure:
    """A figure of a text: its signed value, where it stands, and whether a minus was written."""

    def __init__(self, signed: Decimal, start: int, end: int, *, minus: bool) -> None:
        self.signed = signed
        self.start = start
        self.end = end
        self.minus = minus

    @property
    def size(self) -> Decimal:
        return abs(self.signed)


def _is_year(masked: str, match: re.Match[str], *, header: bool, currency: bool = False) -> bool:
    """Whether the number `match` of `masked` is a year and no figure. A 19xx/20xx number with no
    decimal part or thousands separator is a year, except when a currency stands before it (`USD
    1913`), or a unit (`_YEAR_UNIT`) directly after it (`2010m`, `1913 million`, `2010 USDm`); a
    currency counts only when it carries a scale. In a table header row
    (`header`) it is always a year. A bare year is always one."""
    if not _YEAR_TOKEN.fullmatch(match[0]):
        return False
    if header or _BOND_NAME.match(masked, match.end()):
        return True
    if currency:
        return False
    return not _YEAR_UNIT.match(masked, match.end())


def _figure_context(
    masked: str, match: re.Match[str]
) -> tuple[bool, bool, bool, re.Match[str] | None]:
    """Parse sign, enclosing brackets, currency, and trailing unit/scale around `match`."""
    prefix = _PREFIX.search(masked, max(0, match.start() - _PREFIX_LOOKBACK), match.start())
    groups: Mapping[str, str | None] = prefix.groupdict() if prefix is not None else {}
    inner_curr = any(groups.get(k) is not None for k in ("c_in1", "c_in2", "c_bare", "c_signed"))
    outer_curr = groups.get("c_out") is not None
    scale = _CURR_SCALE_AFTER.match(masked, match.end()) if inner_curr or outer_curr else None
    united = _UNITED.match(masked, match.end())
    if scale is not None and masked[scale.end() : scale.end() + 1] == ")":
        close_end = scale.end()
    elif united is not None and masked[united.end() : united.end() + 1] == ")":
        close_end = united.end()
    else:
        close_end = match.end()
    bracket = groups.get("open") is not None and masked[close_end : close_end + 1] == ")"
    currency = inner_curr or (bracket and outer_curr)
    if currency and scale is not None and united is None:
        united = scale
    minus = any(
        groups.get(k) is not None
        for k in ("m_out", "m_in1", "m_in2", "m_in3", "m_pre", "m_after", "m_bare")
    )
    return minus, bracket, currency, united


def _figures(cell: str, *, counts: bool = True, header: bool = False) -> list[Figure]:
    """The figures of a cell. A number is not one if it is part of a date, a period label or a year
    (`_EXEMPT`, `_is_year`), nor a month count or benchmark tenor (`_MONTH_COUNT`, `_TENOR`); with
    `counts` False a whole number below 100 is a count and not a figure unless it carries a unit
    or a currency. A minus (`-` or U+2212, not inside a word or number) or enclosing brackets
    make the figure negative. `header`: the cell is of a table header row."""
    masked = _EXEMPT.sub(lambda m: " " * len(m[0]), cell)
    masked = _TENOR.sub(lambda m: " " * len(m[0]), masked)

    def _month_count(m: re.Match[str]) -> str:
        if _MONEY_BEFORE.search(masked, max(0, m.start() - _PREFIX_LOOKBACK), m.start()):
            return m[0]
        return " " * len(m[0])

    masked = _MONTH_COUNT.sub(_month_count, masked)
    found = []
    for match in _FIGURE.finditer(masked):
        token = match[0]
        small = "." not in token and "," not in token and int(token) < COUNT_BELOW
        minus, bracket, currency, united = _figure_context(masked, match)
        if _is_year(masked, match, header=header, currency=currency) or (
            not counts and small and not united and not currency
        ):
            continue
        value = decimal(token)
        found.append(
            Figure(-value if minus or bracket else value, match.start(), match.end(), minus=minus)
        )
    return found


def _section(lines: list[str], title: str) -> tuple[list[str], list[list[str]]] | str:
    """(header, rows) of the one table under `### title`, or why there is none."""
    starts = [i for i, line in enumerate(lines) if line.strip() == f"### {title}"]
    if len(starts) != 1:
        return f"`### {title}` must appear exactly once (found {len(starts)})."
    rows: list[list[str]] = []
    for line in lines[starts[0] + 1 :]:
        if _HEADING.match(line):
            break
        text = line.strip()
        if text.startswith("|") and text.endswith("|"):
            row = cells(text)
            if not set("".join(row)) <= set("-: "):
                rows.append(row)
    if not rows:
        return f"`### {title}` holds no table."
    return rows[0], rows[1:]


def _plain(text: str) -> str:
    """A cell as `page_verdicts` reads it: without bold or code marks, with every run of white space
    (a non-breaking space too) one space."""
    return " ".join(text.replace("**", "").replace("`", "").split())


class _CreditDirectionRow(NamedTuple):
    cells: list[str]
    line: int


def _direction_table(text: str) -> _CreditDirectionRow | str:
    """Check the launch table shape and keep the store's cells and physical line locator."""
    try:
        sections = parse_source(text.removeprefix("\ufeff"))
    except ValueError as error:
        return f"K15a: Could not read the `### {_CREDIT_DIRECTION}` heading ({error})."
    headings = [
        i
        for i, section in enumerate(sections)
        if section["level"] == 3 and section["heading"] == _CREDIT_DIRECTION
    ]
    if len(headings) != 1:
        return f"K15a: The `### {_CREDIT_DIRECTION}` heading must appear exactly once."
    at = headings[0]
    parent = next((s for s in reversed(sections[:at]) if s["level"] <= 2), None)
    if parent is None or (parent["level"], parent["heading"]) != (2, "Findings"):
        return f"K15a: The `### {_CREDIT_DIRECTION}` heading belongs under `## Findings`."
    tables = [b for b in sections[at]["blocks"] if b["type"] in ("table", "tableError")]
    table = tables[0] if len(tables) == 1 and tables[0]["type"] == "table" else None
    if table is None or tuple(table["headers"]) != _DIRECTION_COLUMNS:
        columns = " | ".join(_DIRECTION_COLUMNS)
        return f"K15a: `### {_CREDIT_DIRECTION}` needs one readable table with columns {columns}."
    if len(table["rows"]) != 1:
        return "K15b: The Credit direction comparison needs exactly one data row."
    row = table["rows"][0]
    start = table["line"]
    shown = physical_lines(text)
    result: _CreditDirectionRow | str
    try:
        shown = hide_fenced(hide_comments(shown, "handoff"))
        read_pipe_table(list(enumerate(shown[start - 1 : row["line"]], start)))
    except ValueError as error:
        result = f"K15a: {error}"
    else:
        result = _CreditDirectionRow([_plain(cell) for cell in row["cells"]], row["line"])
    return result


def _read_credit_direction(
    text: str, pack: Mapping[str, Any]
) -> tuple[_CreditDirectionRow | None, list[str]]:
    """Read and check the one row for both acceptance and publication."""
    row = _direction_table(text)
    if isinstance(row, str):
        return None, [row]
    assessment, earlier, current, comparability, reason = row.cells
    entry = pack["credit_direction"]
    issues = []
    if assessment != "Credit Direction":
        issues.append("K15b: Assessment must be `Credit Direction`.")
    for column, cell, side in (("Earlier", earlier, "prior"), ("Current", current, "current")):
        view = entry[side]["view"]
        expected = "Not stated" if view is None else view
        if cell != expected:
            issues.append(f"K15c: {column} must copy `{expected}` from the comparison pack.")
    if comparability not in _DIRECTION_STATES:
        issues.append(
            "K15d: Comparability must be `Comparable`, `Not comparable` or `Not assessed`."
        )
    if entry["comparable"] == "no" and comparability != "Not assessed":
        issues.append("K15e: Comparability must be `Not assessed` when a run states no view.")
    if comparability == "Comparable" and pack["prior"]["pathway"] != pack["current"]["pathway"]:
        issues.append("K15f: Comparability cannot be `Comparable` across different pathways.")
    if reason.casefold() in _NOT_EVIDENCE:
        issues.append("K15g: Reason must state why the two views can or cannot be compared.")
    return row, issues


EFFECT = 4  # the column of an issuer row that holds the verdict (`Effect on the credit view`)


def _says(row: Sequence[str], word: str) -> bool:
    """Whether the Effect cell of an issuer row starts with the verdict word; the word anywhere else
    in that cell, or at the start of another cell (`_misplaced`), is no verdict."""
    return len(row) > EFFECT and _plain(row[EFFECT]).lower().startswith(word)


def _misplaced(where: str, row: Sequence[str], word: str) -> list[str]:
    """A verdict word at the start of a cell of the row other than the Effect cell: refused, naming
    the cell, never silently read as the verdict."""
    return [
        f"{where}: `{word}` starts the {COLUMNS[ISSUER][i]} cell, where it is no verdict; write it "
        "first in the Effect cell."
        for i, cell in enumerate(row)
        if i != EFFECT and _plain(cell).lower().startswith(word)
    ]


def _signed(value: Any) -> Decimal | None:
    return decimal(value) if isinstance(value, str) and number(value) is not None else None


def _present(values: Sequence[Decimal | None]) -> set[Decimal]:
    return {v for v in values if v is not None}


def _measure_values(measure: Mapping[str, Any]) -> set[Decimal]:
    return _present(
        [
            _signed(measure["difference"]),
            *(_signed((measure[side] or {}).get("value")) for side in ("prior", "current")),
        ]
    )


def _unchanged(measure: Mapping[str, Any]) -> bool:
    """The pack gives this measure a difference of zero: nothing changed between the runs."""
    difference = _signed(measure["difference"])
    return difference is not None and difference == 0


def _flagged(measure: Mapping[str, Any]) -> bool:
    """A measure of one period with two values: the issuer did not change, so a difference is a
    difference of definition or a correction (rule 3 of the method)."""
    difference = _signed(measure["difference"])
    return bool(measure["same_period"]) and difference is not None and difference != 0


# The net debt change's two differences, each a measure's difference (`change_in_cash` is the
# difference of the cash the pack reads from the same table; it is no measure of the pack).
_CHANGE_KEYS = (("change_in_gross_debt", "gross_debt"), ("change_in_cash", "net_debt_cash"))


def _net_debt_cash(pack: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The net debt change's cash as a measure-shaped record (key, label, difference, values,
    same_period), so that it is withheld by the rules that withhold a measure; none when the pack
    has no net debt change or it is of two periods."""
    change = pack.get("net_debt_change")
    if not change or not change.get("same_period"):
        return []
    return [
        {
            "key": "net_debt_cash",
            "label": "Cash",
            "comparable": "yes",
            "difference": change.get("change_in_cash"),
            "prior": {"value": change.get("prior_cash")},
            "current": {"value": change.get("current_cash")},
            "same_period": True,
        }
    ]


def _pack_differences(
    pack: Mapping[str, Any], *, without: frozenset[str] = frozenset()
) -> set[Decimal]:
    """Every difference the pack gives (signed), but those of the measures named in `without`."""
    change = pack.get("net_debt_change") or {}
    rows = (pack.get("maturity_profile") or {}).get("rows", ())
    return _present(
        [
            *(_signed(m["difference"]) for m in pack["measures"] if m["key"] not in without),
            *(_signed(change.get(field)) for field, key in _CHANGE_KEYS if key not in without),
            *(_signed(row["difference"]) for row in rows),
        ]
    )


def _pack_values(pack: Mapping[str, Any]) -> set[Decimal]:
    """Every value the pack holds (signed): measures, net debt change, maturity rows."""
    change = pack.get("net_debt_change") or {}
    rows = (pack.get("maturity_profile") or {}).get("rows", ())
    found = _pack_differences(pack) | _present(
        [
            _signed(change.get(k))
            for k in (
                "prior_net_debt",
                "current_net_debt",
                "prior_gross_debt",
                "current_gross_debt",
                "prior_cash",
                "current_cash",
            )
        ]
        + [_signed(row[k]) for row in rows for k in ("prior", "current")]
    )
    for measure in pack["measures"]:
        found |= _measure_values(measure)
    return found


def _columns(table: tuple[list[str], list[list[str]]], title: str) -> list[str]:
    header, rows = table
    issues = []
    if tuple(header) != COLUMNS[title]:
        issues.append(
            f"`### {title}` needs exactly these columns: " + " | ".join(COLUMNS[title]) + "."
        )
    issues += [
        f"`### {title}`: a row has {len(r)} cells, not {len(header)}."
        for r in rows
        if len(r) != len(header)
    ]
    return issues


def _direction_issues(text: str, differences: set[Decimal], where: str) -> list[str]:
    """The figures of `text` written as differences (after `by` or a direction word) must be pack
    differences, in the pack's direction: a direction word before the figure agrees with the sign of
    the difference; a sign written after a direction word is refused (write the size and the
    word)."""
    issues = []
    text = _DATE.sub(_blanks, text)
    for figure in _figures(text, counts=False):
        if not _AS_DIFFERENCE.search(text, max(0, figure.start - 60), figure.start + 1):
            continue
        lead = text[max(0, figure.start - 60) : figure.start]
        sizes = {d for d in differences if abs(d) == figure.size}
        if not sizes:
            issues.append(
                f"{where}: the figure {figure.size} is written as a difference but is not a "
                "difference in the comparison pack; CP-8 never calculates."
            )
            continue
        words = list(_DIRECTION.finditer(_SENTENCE_END.split(lead)[-1]))
        if words and (figure.minus or figure.signed < 0):
            issues.append(
                f"{where}: the difference {figure.signed} carries a sign after a direction word; "
                "write its size with the word (fell by 0.60x) or the signed value alone."
            )
        elif words and not any((d > 0) == bool(words[-1]["up"]) for d in sizes):
            issues.append(
                f"{where}: the direction of the difference {figure.size} contradicts the pack's "
                f"sign ({', '.join(str(d) for d in sorted(sizes))})."
            )
        elif not words and (figure.minus or figure.signed < 0) and figure.signed not in differences:
            issues.append(
                f"{where}: the difference {figure.signed} is not a pack difference (sign)."
            )
    return issues


def _value_cell(held: Mapping[str, Any] | None) -> str:
    """The cell a measure's Earlier or Current column holds, built from the pack alone: the value,
    the unit (attached for `x` and `%`, after a space otherwise), then the period in brackets; a
    part the pack gives as null is left out, and a null value is `Not stated`."""
    record = held or {}
    if record.get("value") is None:
        return "Not stated"
    unit, period = record.get("unit"), record.get("period")
    joined = "" if unit is None else (unit if unit in ("x", "%") else f" {unit}")
    value = str(record["value"]).replace(",", "")  # cp8.md: "no grouping comma"
    return f"{value}{joined}" + ("" if period is None else f" ({period})")


def _value_cell_issues(
    where: str, side: str, cell: str, held: Mapping[str, Any] | None
) -> list[str]:
    """An Earlier or Current cell of a measure's row is exactly the pack's value cell."""
    expected = _plain(_value_cell(held))  # the cell is read plain, so the text to write is too
    if _plain(cell) == expected:
        return []
    return [
        (
            f"{where}, {side.capitalize()} cell: write exactly `{expected}` (the pack's value, "
            f"unit and period); it is `{cell}`."
        )
    ]


def _definition_issues(where: str, row: Sequence[str], measure: Mapping[str, Any]) -> list[str]:
    """The row's statement on whether the two values share a definition."""
    text = " ".join(_plain(cell) for cell in row).lower()
    issues = []
    for word in (SAME, NOT_COMPARABLE):
        if measure["comparable"] == "no" or word not in text:
            continue
        elsewhere = f"{where}: `{word}` is a verdict only at the start of the Effect cell."
        issues += _misplaced(where, row, word) or ([] if _says(row, word) else [elsewhere])
    if measure["comparable"] == "judge":
        said = [word for word in (SAME, NOT_COMPARABLE) if word in text]
        if len(said) != 1:
            issues.append(
                f"{where}: the pack leaves the definition to CP-8; write for this row either "
                f"`Same definition` or `Not comparable` (only one of the two; found {len(said)})."
            )
    elif measure["comparable"] == "no" and NOT_COMPARABLE not in text:
        issues.append(
            f"{where}: the pack marks this measure not comparable ({measure['reason']}); say "
            '"not comparable" and give no difference.'
        )
    return issues


def _measure_row_issues(name: str, row: Sequence[str], measure: Mapping[str, Any]) -> list[str]:
    where = f"Issuer register, {name!r}"
    issues = _value_cell_issues(where, "earlier", row[1], measure["prior"])
    issues += _value_cell_issues(where, "current", row[2], measure["current"])
    return issues + _definition_issues(where, row, measure)


def _same_period_issues(name: str, row: Sequence[str], cause: str) -> list[str]:
    """A measure the two runs state for one period, with different values: the issuer did not
    change. The row says `Not comparable`, or `Same definition` with the cause `Correction` or
    `Method change`; never `New period` or `New source`."""
    where = f"Issuer register, {name!r}"
    if cause in ("New period", "New source"):
        return [
            (
                f"{where}: both runs state this measure for the same period, so the issuer did "
                f"not change and the cause is not `{cause}`; it is a definition "
                "(`Not comparable`), a `Correction` or a `Method change`."
            )
        ]
    if _says(row, NOT_COMPARABLE) or (_says(row, SAME) and cause in SAME_PERIOD_CAUSES):
        return []
    return [
        (
            f"{where}: both runs state this measure for the same period with different values; "
            "write `Not comparable`, or `Same definition` with the cause `Correction` or "
            "`Method change`."
        )
    ]


def _fact_row_issues(
    name: str, row: Sequence[str], pack: Mapping[str, Any], held: frozenset[Decimal]
) -> list[str]:
    """A row naming no pack measure: no cell prints a difference of the pack, its label, Earlier and
    Current cells print no value of a pack measure (that is the measure's own row) and only figures
    held in the evidence."""
    own = {
        abs(value)
        for measure in pack["measures"]
        for side in ("prior", "current")
        if (value := _signed((measure[side] or {}).get("value"))) is not None
    }
    differences = _pack_differences(pack)
    sizes = {abs(d) for d in differences if d != 0}
    issues = []
    for index in (0, 1, 2, 4):
        cell = _DATE.sub(_blanks, row[index])
        for figure in dict.fromkeys(f.size for f in _figures(cell, counts=False)):
            if figure in sizes and figure not in own:
                issues.append(
                    f"Issuer register, {name!r}: the figure {figure} is a difference of the pack; "
                    "a difference belongs to its measure's own row, not to a fact row."
                )
            elif index == 4:
                continue
            elif figure in own:
                issues.append(
                    f"Issuer register, {name!r}: the figure {figure} is a value of a pack measure; "
                    "name a pack measure by its exact label in that measure's own row."
                )
            elif figure not in held | _evidence(pack):
                issues.append(_not_held(f"Issuer register, {name!r}", figure))
        if index != 4:
            issues += _direction_issues(cell, differences, f"Issuer register, {name!r}")
    return issues


def _rows_by_measure(
    rows: Sequence[list[str]], pack: Mapping[str, Any]
) -> dict[str, list[list[str]]]:
    """The issuer rows of each pack measure (by key), a row's label read through `_plain`: the one
    reading of which row is a measure's, shared by the check and the page's verdicts."""
    keys = {m["label"]: m["key"] for m in pack["measures"]}
    found: dict[str, list[list[str]]] = {}
    for row in rows:
        key = keys.get(_plain(row[0]))
        if key is not None:
            found.setdefault(key, []).append(row)
    return found


def _module_code(cell: str) -> str | None:
    """The module code a cell of the analysis register ends with, in brackets (`Name (CP-2)`)."""
    named = _MODULE_CELL.search(_plain(cell))
    return named[1] if named else None


def _rows_by_module(rows: Sequence[list[str]]) -> dict[str, list[list[str]]]:
    """The analysis rows of each module code their first cell names."""
    found: dict[str, list[list[str]]] = {}
    for row in rows:
        code = _module_code(row[0])
        if code is not None:
            found.setdefault(code, []).append(row)
    return found


def _alnum(text: str) -> str:
    """A label as it looks: NFKC, only letters and digits, case folded."""
    return "".join(c for c in unicodedata.normalize("NFKC", text) if c.isalnum()).casefold()


def _issuer_issues(
    rows: list[list[str]], pack: Mapping[str, Any], held: frozenset[Decimal]
) -> list[str]:
    issues: list[str] = []
    if not rows:
        return [
            (
                f"`### {ISSUER}` needs a row: one row per pack measure, then, if nothing "
                f"changed, one `{NO_CHANGE}` row after them."
            )
        ]
    labels = {m["label"]: m for m in pack["measures"]}
    looks_like = {_alnum(label) for label in labels}
    first = {key: found[0] for key, found in _rows_by_measure(rows, pack).items()}
    for row in rows:
        name, cause = row[0], row[3]
        if name.strip().strip("*") == NO_CHANGE:
            if cause != "None":
                issues.append(f"The `{NO_CHANGE}` row's Cause is `None`.")
            continue
        measure = labels.get(_plain(name))
        if measure is None and _alnum(name) in looks_like:
            issues.append(
                f"Issuer register, {name!r}: the label looks like a pack measure's but is not "
                "its exact label (a hidden character?); name a pack measure by its exact label."
            )
            continue
        if measure is not None and first[measure["key"]] is not row:
            issues.append(
                f"Issuer register, {name!r}: a second row for this pack measure; write one "
                "row per measure."
            )
            continue
        flagged = measure is not None and _flagged(measure)
        unchanged = measure is not None and _unchanged(measure) and not _says(row, NOT_COMPARABLE)
        causes = (*ISSUER_CAUSES, *(SAME_PERIOD_CAUSES if flagged else ()))
        if unchanged:
            if cause != "None":
                issues.append(
                    f"Issuer register, {name!r}: Cause {cause!r} is not `None`; the pack's "
                    "difference is zero, so nothing changed (`Unresolved` is for a change whose "
                    "cause is not known)."
                )
        elif cause not in causes:
            issues.append(
                f"Issuer register, {name!r}: Cause {cause!r} is not one of "
                + ", ".join(f"`{c}`" for c in causes)
                + " (an analysis change belongs in the analysis register)."
            )
        if measure is None:
            issues += _fact_row_issues(name, row, pack, held)
            continue
        issues += _measure_row_issues(name, row, measure)
        if flagged:
            issues += _same_period_issues(name, row, cause)
    named = {_plain(row[0]) for row in rows}
    issues += [
        f"Issuer register: the pack measure `{label}` has no row; write exactly one row for every "
        "pack measure, its first cell the pack's label, its Earlier and Current cells the pack's "
        "values."
        for label in labels
        if label not in named
    ]
    return issues


def _preset_issues(code: str, cause: str, status: str | None) -> list[str]:
    """A module that ran in one run only, between two runs of the pathway's own module set: the
    pathway's module set changed, so the cause is known (`Method change`)."""
    if cause == "Method change":
        return []
    reason = (
        f"Analysis register, {code}: both runs used the pathway's own modules, so the "
        "pathway's module set changed between them"
    )
    if cause == "Presentation" and status:
        return [f"{reason}. Keep Status `{status}` and write the Cause `Method change`."]
    return [f"{reason}: write the Cause `Method change`, not {cause!r}."]


def _unrecorded_issues(code: str, cause: str) -> list[str]:
    """A module that ran in one run only, when the earlier run records no selection: the pack
    cannot say which modules that run was asked for."""
    if cause in ("Method change", "Unresolved"):
        return []
    return [
        (
            f"Analysis register, {code}: the earlier run records no selection, so write the Cause "
            f"`Method change` or `Unresolved`, not {cause!r}."
        )
    ]


def _scope_issues(pack: Mapping[str, Any], code: str, cause: str, status: str | None) -> list[str]:
    prior, current = pack.get("prior") or {}, pack.get("current") or {}
    if pack.get("schema") == "cpos-changes/4" and prior.get("pathway") != current.get("pathway"):
        if cause == "Unresolved":
            return []
        return [f"Analysis register, {code}: the pathway scope differs; write Unresolved."]
    if prior.get("selection") == "preset" == current.get("selection"):
        return _preset_issues(code, cause, status)
    if "selection" in prior and prior["selection"] is None and current.get("selection") == "preset":
        return _unrecorded_issues(code, cause)
    return []


def _analysis_issues(rows: list[list[str]], pack: Mapping[str, Any]) -> list[str]:
    issues = []
    ran = {m["module"]: (m["ran_prior"], m["ran_current"]) for m in pack["modules"]}
    seen = {code: len(found) for code, found in _rows_by_module(rows).items() if code in ran}
    for module, status, cause, _why in rows:
        code = _module_code(module)
        if code is None or code not in ran:
            issues.append(
                f"Analysis register: {module!r} does not name one module of the pack; the cell "
                "ends with its code in brackets, as `Credit view (CP-2)`."
            )
            continue
        before, now = ran[code]
        expected = "New" if now else "Not run this time"
        once = bool(before) != bool(now)
        if status not in ((expected,) if once else STATUSES):
            detail = (
                f"write Status `{expected}`"
                if once
                else f"Status {status!r} is not one of {STATUSES}"
            )
            issues.append(f"Analysis register, {code}: {detail}.")
        elif status == "New" and (before or not now):
            issues.append(
                f"Analysis register, {code}: `New` is only for a module that ran now, not before."
            )
        elif status == "Not run this time" and (now or not before):
            issues.append(
                f"Analysis register, {code}: `Not run this time` is only for a module that ran "
                "before and not now."
            )
        elif status not in {"New", "Not run this time"} and not (before and now):
            issues.append(
                f"Analysis register, {code}: the module did not run in both runs, so its Status "
                "is `New` or `Not run this time`."
            )
        scope = []
        if status in ("New", "Not run this time"):
            scope = _scope_issues(
                pack, code, cause, status if before != now and status == expected else None
            )
            issues += scope
        if cause not in (*CAUSES, "None"):
            issues.append(f"Analysis register, {code}: Cause {cause!r} is not one of {CAUSES}.")
        elif cause == "Presentation" and status != "Unchanged":
            if before == now:
                issues.append(
                    f"Analysis register, {code}: a `Presentation` difference is not a finding; "
                    "the Status is `Unchanged`."
                )
            elif not scope:
                issues.extend(
                    _scope_issues(pack, code, cause, None)
                    or [f"Analysis register, {code}: use `Unresolved` as Cause for the scope edit."]
                )
        elif cause == "None" and status != "Unchanged":
            issues.append(f"Analysis register, {code}: only an `Unchanged` row has Cause `None`.")
    issues += [
        f"Analysis register: {c} needs exactly one row (found {seen.get(c, 0)})."
        for c in ran
        if seen.get(c, 0) != 1
    ]
    return issues


def _refs_of(cell: str, letter: str, column: str) -> tuple[list[str], list[str]]:
    """(refs, issues) of a ref cell: refs separated by commas, spaces, `&` or `and`, or a dash."""
    text = cell.strip()
    if text in _DASHES:
        return [], []
    tokens = [t for t in re.split(r"[,\s&]+|\band\b", text) if t]
    bad = [t for t in tokens if not re.fullmatch(r"[EC]\d+", t)]
    wrong = [t for t in tokens if t not in bad and not t.startswith(letter)]
    issues = [
        f"Limitations ledger: the {column} cell holds {t!r}, which is not a ref." for t in bad
    ]
    issues += [
        f"Limitations ledger: {t} is in the {column} column, which takes only {letter} refs."
        for t in wrong
    ]
    return [t for t in tokens if t not in bad and t not in wrong], issues


def _ledger_status_issues(
    label: str, status: str, stated: tuple[bool, bool], closed: str, ran: set[str]
) -> list[str]:
    """The Status of one ledger row against its refs (`stated`: an earlier, a current ref)."""
    earlier, current = stated
    expected = (
        ("Remaining",)
        if earlier and current
        else ("New",)
        if current
        else ("Closed", "No longer stated")
    )
    if status not in LEDGER_STATUSES:
        return [f"Limitations ledger, {label}: Status {status!r} is not one of {LEDGER_STATUSES}."]
    if status not in expected:
        return [
            f"Limitations ledger, {label}: its refs say {' or '.join(expected)}, not {status!r}."
        ]
    if status == "Closed" and not (
        closed.strip().lower() not in _NOT_EVIDENCE and set(_MODULE.findall(closed)) & ran
    ):
        return [
            (
                f"Limitations ledger, {label}: `Closed` needs evidence in the current run: name "
                "the module whose handoff shows it and say what it shows; otherwise "
                "`No longer stated`."
            )
        ]
    return []


def _ledger_issues(rows: list[list[str]], pack: Mapping[str, Any]) -> list[str]:
    issues: list[str] = []
    wanted = {item["ref"] for side in ("earlier", "current") for item in pack["limitations"][side]}
    ran_now = {m["module"] for m in pack["modules"] if m["ran_current"]}
    seen: dict[str, int] = {}
    for earlier_cell, current_cell, text, status, closed in rows:
        earlier, bad_e = _refs_of(earlier_cell, "E", "Earlier ref")
        current, bad_c = _refs_of(current_cell, "C", "Current ref")
        refs = earlier + current
        unknown = [r for r in refs if r not in wanted]
        issues += bad_e + bad_c
        issues += [f"Limitations ledger: {r} is not a ref of the comparison pack." for r in unknown]
        for ref in refs:
            seen[ref] = seen.get(ref, 0) + 1
        if bad_e or bad_c or unknown:
            continue
        if not refs:
            issues.append(f"Limitations ledger: the row {text[:60]!r} names no ref.")
            continue
        if text.strip().lower() in _NOT_EVIDENCE or _REF.fullmatch(text.strip()):
            issues.append(
                f"Limitations ledger, {', '.join(refs)}: the Limitation cell must state the "
                "limitation in plain words."
            )
        issues += _ledger_status_issues(
            ", ".join(refs), status, (bool(earlier), bool(current)), closed, ran_now
        )
    issues += [
        f"Limitations ledger: {ref} needs exactly one row (found {seen.get(ref, 0)})."
        for ref in sorted(wanted, key=lambda r: (r[0], int(r[1:])))
        if seen.get(ref, 0) != 1
    ]
    return issues


def _outside_ref_issues(lines: list[str], pack: Mapping[str, Any]) -> list[str]:
    """A pack ref written anywhere but the two ref columns of the ledger."""
    refs = {item["ref"] for side in ("earlier", "current") for item in pack["limitations"][side]}
    in_ledger = False
    found: dict[str, None] = {}
    for line in lines:
        if _HEADING.match(line):
            in_ledger = line.strip() == f"### {LEDGER}"
        text = line
        stripped = line.strip()
        if in_ledger and stripped.startswith("|") and stripped.endswith("|"):
            text = " ".join(re.split(r"(?<!\\)\|", stripped[1:-1])[2:])
        found.update(
            dict.fromkeys(r.upper() for r in _REF_ANY_CASE.findall(text) if r.upper() in refs)
        )
    return [
        f"{ref} appears outside the ledger's ref columns; a ref may be written only in the "
        "Earlier ref and Current ref columns, never in a sentence or another cell. "
        f"If `{ref}` is a calculation ID, describe the calculation in words; a limitation ref is "
        "written only in the two ref columns."
        for ref in found
    ]


TRAJECTORY = "Cross-run trajectory & summary"


def _trajectory_basis(row: Mapping[str, Any]) -> str:
    return f"Cross-run trajectory ({row['as_of']}, {row['pathway']})"


def _prose_paragraphs(lines: Sequence[str]) -> list[tuple[list[int], list[str]]]:
    """Keep each prose paragraph with its own following Basis, including wrapped text."""
    paragraphs: list[tuple[list[int], list[str]]] = []
    indices: list[int] = []
    section = ""
    separated = False
    for i, raw in enumerate((*lines, "# End")):
        line = raw.strip()
        if not line:
            separated = True
            continue
        if line.startswith("Basis: "):
            items = line.removeprefix("Basis: ").removesuffix(".").split("; ")
            if indices:
                paragraphs.append((indices, items))
            indices = []
            continue
        prose = not _HEADING.match(line) and not line.startswith("|")
        if indices and (separated or not prose):
            paragraphs.append((indices, []))
            indices = []
        if line.startswith("## "):
            section = line[3:].strip()
        if prose and section not in NOT_PASSAGES:
            indices.append(i)
        separated = False
    return paragraphs


_RUN_SCOPE = re.compile(r"(?i)^(?:the )?(current|earlier|previous|prior) (?:run['’]s )?")
_LIST_MARKER = re.compile(r"^(?:[-*+]|\d{1,2}[.)])\s+")
_VALUE_JOINS = (": ", " is ", " was ", " stood at ")
_CHANGE_JOINS = (" rose by ", " fell by ", " increased by ", " decreased by ")
_DIRECTION_FORMS = ("rose", "fell", "was unchanged")
_RUN_WORD = {"prior": "earlier", "current": "current"}


def _slashed(text: str) -> str:
    """`Total debt/EBITDA` and `Total debt / EBITDA` are one name."""
    return re.sub(r"\s*/\s*", "/", text)


def _measure_names(measure: Mapping[str, Any]) -> set[str]:
    """What a sentence may call a pack measure or series: its label or its key in words."""
    names = (measure["label"], measure["key"].replace("_", " "))
    return {_slashed(name).casefold() for name in names}


class _Named(NamedTuple):
    """What the pack holds under one name: each immediate run's cells, and each difference size
    with its unit."""

    cells: dict[str, list[Mapping[str, Any]]]
    changes: dict[Decimal, str]


def _named_cells(pack: Mapping[str, Any]) -> dict[str, _Named]:
    found: dict[str, _Named] = {}
    for record in (*pack["measures"], *pack["measure_series"]):
        if "points" in record:
            cells = dict(zip(("prior", "current"), record["points"][-2:], strict=True))
        else:
            cells = {side: record[side] for side in _RUN_WORD if record[side]}
        change = _signed(record.get("difference"))
        for name in _measure_names(record):
            held = found.setdefault(name, _Named({side: [] for side in _RUN_WORD}, {}))
            for side, cell in cells.items():
                held.cells[side].append(cell)
            if change is not None:
                held.changes[abs(change)] = record["unit"] or ""
    return found


def _known_sizes(pack: Mapping[str, Any]) -> frozenset[Decimal]:
    """Every size the pack ties to a measure: values of both runs, history points, differences."""
    points = (point for series in pack["measure_series"] for point in series["points"])
    history = {abs(decimal(p["value"])) for p in points if p.get("value") is not None}
    return frozenset({abs(value) for value in _pack_values(pack)} | history)


def _bare_directions(pack: Mapping[str, Any], withheld: frozenset[str]) -> set[str]:
    """`<name> rose`, `fell` or `was unchanged`, as the sign of each pack difference this handoff
    does not withhold."""
    statements: set[str] = set()
    for m in pack["measures"]:
        change = _signed(m["difference"])
        if change is None or m["key"] in withheld:
            continue
        word = "rose" if change > 0 else "fell" if change < 0 else "was unchanged"
        statements.update(f"{name} {word}" for name in _measure_names(m))
    return statements


class _Facts(NamedTuple):
    """The pack's names, sizes and supported figure-free directions, read once per handoff."""

    named: Mapping[str, _Named]
    sizes: frozenset[Decimal]
    directions: set[str]
    supported: set[str]


def _facts(pack: Mapping[str, Any], withheld: frozenset[str]) -> _Facts:
    directions = {
        f"{name} {word}"
        for measure in pack["measures"]
        for name in _measure_names(measure)
        for word in _DIRECTION_FORMS
    }
    return _Facts(
        _named_cells(pack), _known_sizes(pack), directions, _bare_directions(pack, withheld)
    )


def _unit_text(unit: str | None) -> str:
    return "" if not unit else unit if unit in ("x", "%") else f" {unit}"


class _Written(NamedTuple):
    """The currency written before a figure (empty: none) and the text after the figure."""

    currency: str
    after: str


def _written(rest: str, first: Figure) -> _Written | None:
    """How `first` opens `rest`: nothing but a sign, a bracket and at most one currency before its
    digits (None: other text stands there)."""
    lead = rest[: first.start]
    found = re.search(_CURR_TOKEN, lead)
    currency = found[0] if found else ""
    if lead.replace(currency, "", 1).strip(" -−("):
        return None
    after = rest[first.end :]
    return _Written(currency, after.replace(")", "", 1) if currency and "(" in lead else after)


def _after_unit(written: _Written, unit: str | None) -> str | None:
    """The text after the unit, when what is written around the figure is `unit`: after a currency,
    that currency and its scale (a bare `$` is USD); else the unit's own text."""
    if not written.currency:
        text = _slashed(_unit_text(unit))
        return written.after[len(text) :] if written.after.startswith(text) else None
    scale = _CURR_SCALE_AFTER.match(written.after)
    currency = "USD" if written.currency == "$" else currency_of(written.currency)
    if (
        not unit
        or not scale
        or (currency, scale_of(scale[0])) != (currency_of(unit), scale_of(unit))
    ):
        return None
    return written.after[scale.end() :]


def _cell_matches(first: Figure, written: _Written, cell: Mapping[str, Any]) -> bool:
    """`first` is this cell's signed value and unit, and a following bracket is its period."""
    if cell.get("value") is None or first.signed != decimal(cell["value"]):
        return False
    rest = _after_unit(written, cell.get("unit"))
    if rest is None:
        return False
    if not rest.lstrip().startswith("("):
        return True
    period = cell.get("period")
    return period is not None and rest.startswith(_slashed(f" ({period})"))


def _contradicted_direction(text: str, facts: _Facts) -> str | None:
    """The exact form `[Current ]<name> rose`, `fell` or `was unchanged` that the pack difference's
    sign contradicts, or whose difference is withheld. No other wording is judged."""
    claim = _slashed(text).casefold().removeprefix("current ")
    if claim not in facts.directions or claim in facts.supported:
        return None
    return (
        f"`{text}` is not the direction of a difference the comparison pack gives and this "
        "handoff does not withhold."
    )


def _wrong_figure(text: str, facts: _Facts) -> str | None:
    """A sentence that opens `[Current |Earlier ]<name><join><figure>`, the figure a size the pack
    ties to a measure, gives that name's value of a run it may mean (sign, unit and any bracketed
    period) or its difference with its unit. Any other sentence is left to the passage checks."""
    scope = _RUN_SCOPE.match(text)
    sides: tuple[str, ...] = tuple(_RUN_WORD)
    if scope:
        sides = ("current",) if scope[1].lower() == "current" else ("prior",)
    claim = _slashed(text[scope.end() :] if scope else text)
    for name, held in facts.named.items():
        for join in (*_VALUE_JOINS, *_CHANGE_JOINS):
            if not claim.casefold().startswith(name + join):
                continue
            rest = claim[len(name) + len(join) :]
            figures = _figures(rest)
            if not figures or figures[0].size not in facts.sizes:
                return None
            first = figures[0]
            written = _written(rest, first)
            if written is None:
                return None
            if join in _VALUE_JOINS and any(
                _cell_matches(first, written, cell) for side in sides for cell in held.cells[side]
            ):
                return None
            unit = held.changes.get(first.size)
            if unit is not None and not first.minus and _after_unit(written, unit) is not None:
                return None
            runs = " or ".join(f"{_RUN_WORD[side]} run" for side in sides)
            return (
                f"`{text}` gives {name} a figure that is neither its {runs} value, unit and "
                "period in the comparison pack nor its difference."
            )
    return None


def _statement(sentence: str) -> str:
    return _plain(_LIST_MARKER.sub("", sentence.strip())).removesuffix(".")


def _observation_issue(sentence: str, facts: _Facts) -> str | None:
    text = _statement(sentence)
    return _contradicted_direction(text, facts) or _wrong_figure(text, facts)


def _register_claims(
    tables: Mapping[str, tuple[list[str], list[list[str]]]], facts: _Facts
) -> list[str]:
    """The observation check in the last (prose) cell of every register row."""
    issues = []
    for _, rows in tables.values():
        for row in rows:
            prose = re.sub(r"^(?:Same definition|Not comparable):\s*", "", _plain(row[-1]))
            issues += [x for s in _sentences(prose) if (x := _observation_issue(s, facts))]
    return issues


def _list_items(lines: Sequence[str]) -> list[str]:
    """Each list item, and the lead-in, as one text with its wrapped lines."""
    items: list[str] = []
    for line in (raw.strip() for raw in lines):
        if items and not _LIST_MARKER.match(line):
            items[-1] += f" {line}"
        else:
            items.append(line)
    return items


def _scoped_passages(
    lines: list[str],
    pack: Mapping[str, Any],
    tables: Mapping[str, tuple[list[str], list[list[str]]]],
    facts: _Facts,
) -> tuple[list[str], list[str]]:
    """A dated paragraph is checked against its run alone and leaves the general checks (historical
    figures are evidence nowhere else); every other sentence keeps them, plus the observation
    check."""
    rows = pack["run_history"]
    by_basis = {basis: i for i, basis in enumerate(_trajectory_citations(rows))}
    ordinary = lines.copy()
    issues = _register_claims(tables, facts)
    for indices, items in _prose_paragraphs(lines):
        selected = [by_basis[item] for item in items if item in by_basis]
        if not selected:
            sentences = (
                s for item in _list_items([lines[i] for i in indices]) for s in _sentences(item)
            )
            issues += [x for s in sentences if (x := _observation_issue(s, facts))]
            continue
        paragraph = " ".join(lines[i].strip() for i in indices)
        if len(selected) > 1:
            issues.append("Give each historical paragraph one dated run Basis.")
        issues += _trajectory_paragraph([paragraph], rows[selected[0]], pack, selected[0], facts)
        for i in indices:
            ordinary[i] = ""
    return issues, ordinary


def _trajectory_sections(lines: Sequence[str]) -> tuple[list[str], list[str]]:
    """The longitudinal paragraphs have their own run-specific evidence checks."""
    trajectory: list[str] = []
    other: list[str] = []
    inside = False
    in_findings = False
    for line in lines:
        if line.startswith("## "):
            in_findings = line.strip() == "## Findings"
        if _HEADING.match(line):
            inside = in_findings and line.strip() == f"### {TRAJECTORY}"
        (trajectory if inside else other).append(line)
    return trajectory, other


def _trajectory_citations(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    scopes = [_trajectory_basis(row) for row in rows]
    repeated = Counter(scopes)
    seen: Counter[str] = Counter()
    items: list[str] = []
    for scope in scopes:
        seen[scope] += 1
        suffix = f", entry {seen[scope]} of {repeated[scope]}" if repeated[scope] > 1 else ""
        items.append(scope + suffix)
    return items


# The balances: stated at a date, so periods of different length still compare. Every other label
# (flows and the ratios built on them, and any label not listed) needs periods that
# `_equal_length` accepts.
_STOCK_LABELS = frozenset(
    column.casefold()
    for key, _, column in CHART_MEASURES
    if key in ("cash", "undrawn", "gross_debt", "net_debt")
)


def _flow_length(period: str) -> str | None:
    """The length an actual, pro forma or forecast period's written form states: a fiscal year
    (with or without its date), or an explicit year, half or quarter. None where it states none:
    a bare date, a month label (`9M` and `3M` both read as one) or any year-to-date label.
    `_equal_length` decides LTM and year-to-date periods by their class instead."""
    if FISCAL_YEAR_PERIOD.fullmatch(period.strip()):
        return "year"
    parsed = parse_period(period)
    if parsed is None or parsed.period_class is PeriodClass.YTD:
        return None
    return None if parsed.span in ("date", "month") else parsed.span


def _equal_length(first: str, second: str) -> bool:
    """Whether two periods of one class are known to be of one length; False where either has no
    readable end. The class decides: an LTM period is twelve months however its end is written.
    Year-to-date periods match when they state the same span, other than a bare year, and end on
    the same month and day (the year may differ). Otherwise both written forms must state one
    length (`_flow_length`), and two dated fiscal years must end on the same month and day: a
    moved year-end makes a transition year."""
    a, b = parse_period(first), parse_period(second)
    if a is None or b is None or a.end is None or b.end is None:
        return False
    if a.period_class is PeriodClass.LTM:
        return True
    if a.period_class is PeriodClass.YTD:
        return a.span != "year" and (a.span, a.end[1:]) == (b.span, b.end[1:])
    years = [FISCAL_YEAR_PERIOD.fullmatch(period.strip()) for period in (first, second)]
    month_days = {year[2][5:] for year in years if year and year[2]}
    if len(month_days) > 1:
        return False
    length = _flow_length(first)
    return length is not None and length == _flow_length(second)


def _observed_trend(previous: Mapping[str, Any], point: Mapping[str, Any]) -> str | None:
    """Read direction only across distinct periods of the same stated quantity and definition
    (definitions compared as the pack compares them, `definition_key`). Two periods ending in
    one calendar month, or that `same_period` reads as one, support none; a series that is not a
    balance also needs periods of equal length (`_equal_length`)."""
    if not all(previous.get(k) == point.get(k) and point.get(k) for k in ("unit", "label")):
        return None
    definitions = (previous.get("definition"), point.get("definition"))
    if not all(definitions) or definition_key(definitions[0]) != definition_key(definitions[1]):
        return None
    periods = (previous.get("period") or "", point.get("period") or "")
    earlier, later = (period_order(period) for period in periods)
    if earlier is None or later is None or earlier[0] != later[0] or earlier[1:4] >= later[1:4]:
        return None
    unmatched = point["label"].casefold() not in _STOCK_LABELS and not _equal_length(*periods)
    # One period restated, or one month end written two ways, is no movement.
    if same_period(*periods) or earlier[1:3] == later[1:3] or unmatched:
        return None
    if previous.get("value") is None or point.get("value") is None:
        return None
    before, now = decimal(previous["value"]), decimal(point["value"])
    return "rose" if now > before else "fell" if now < before else "was unchanged"


def _trajectory_observations(pack: Mapping[str, Any], index: int) -> tuple[set[str], set[str]]:
    statements: set[str] = set()
    labels: set[str] = set()
    for series in pack["measure_series"]:
        point = series["points"][index]
        label = point.get("label") or series["label"]
        labels.update((label.casefold(), series["label"].casefold()))
        statements.add(f"{label}: {_value_cell(point)}")
        if index and (trend := _observed_trend(series["points"][index - 1], point)):
            statements.add(f"{label} {trend}")
    return statements, labels


# A figure written in words: in a dated paragraph it must not replace an observation.
_AMOUNT_LEAD = (
    r"(?:\d[\d,.]*|an?|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve"
    r"|twenty|thirty|forty|fifty|hundred|several|few|half"
    r"|(?:hundreds|tens|thousands|many|multi|(?:single|double|triple)-digit)(?:\s+of)?"
    r"|(?-i:[A-Z]{3}|US\$|[$€£]))"
)
# A unit word is a figure only beside a digit, number word or currency code ("USD 3 billion",
# "5 percent"); bare "millions of customers" is prose.
_WORDED_AMOUNT = re.compile(
    r"\b(?:zero|nil|double[ds]?|doubling|tripled?|halved|twice)\b(?!-)"
    rf"|(?<![\w]){_AMOUNT_LEAD}[\s-]*(?:millions?|billions?|trillions?|percent)\b",
    re.IGNORECASE,
)


def _metric_claim(statement: str, labels: set[str]) -> bool:
    lower = statement.casefold()
    if any(lower.startswith(f"{label}:") for label in labels) or _WORDED_AMOUNT.search(statement):
        return True
    direction = _DIRECTION.search(statement) or re.search(r"\b(?:unchanged|flat|steady)\b", lower)
    return bool(direction and any(re.search(rf"\b{re.escape(label)}\b", lower) for label in labels))


def _sentences(text: str) -> list[str]:
    """Split at a sentence end, also one closed by bold marks (`**We view ... elevated.**`)."""
    return re.split(r"(?:(?<=[.!?])|(?<=[.!?]\*\*))\s+", text)


def _trajectory_paragraph(
    lines: list[str], row: Mapping[str, Any], pack: Mapping[str, Any], index: int, facts: _Facts
) -> list[str]:
    where = _trajectory_basis(row)
    if not lines:
        return [f"{where}: the dated paragraph is missing."]
    observations, labels = _trajectory_observations(pack, index)
    labels.update(("confidence", "scorecard average"))
    observations.update(
        f"{label}: {row.get(key) or 'Not stated'}"
        for label, key in (("Confidence", "confidence"), ("Scorecard average", "scorecard_avg"))
    )
    quoted = str(row.get("bottom_line") or "")
    quotations = set(_sentences(quoted))
    # A `Lead:` line the model wrote anyway is checked as an ordinary sentence of the paragraph.
    # A terse Lead may drop the colon of a recorded observation (`Net debt 127.50 ...`).
    lead = lines[0].removeprefix("Lead:").lstrip() if lines[0].startswith("Lead:") else lines[0]
    if lead != lines[0]:
        lead = next((o for o in observations if o.replace(": ", " ", 1) == lead.rstrip(".")), lead)
    if lead != lines[0] and not lead.endswith((".", "!", "?")):
        lead += "."  # the Lead line is a sentence of its own, not the start of the next one
    body = [lead, *lines[1:]]
    sentences = _sentences(" ".join(body))
    issues = []
    for sentence in sentences:
        statement = sentence.rstrip(".")
        if statement in observations or sentence in quotations:
            continue
        if _contradicted_direction(_statement(sentence), facts) or _metric_claim(statement, labels):
            issues.append(
                f"{where}: the observation or direction differs from this run’s recorded evidence."
            )
        elif _figures(sentence):
            issues.append(
                f"{where}: a historical figure is outside this run's recorded observations."
            )
    return issues


def _trajectory_issues(lines: list[str], pack: Mapping[str, Any], facts: _Facts) -> list[str]:
    if [line.strip() for line in lines].count(f"### {TRAJECTORY}") != 1:
        return [f"`### {TRAJECTORY}` must appear exactly once."]
    rows = pack["run_history"]
    citations = _trajectory_citations(rows)
    index = 0
    paragraph: list[str] = []
    issues: list[str] = []
    for raw in lines[1:]:
        line = raw.strip()
        if line.startswith("Basis: "):
            if index >= len(rows):
                return [*issues, "The trajectory contains more runs than the comparison pack."]
            expected = citations[index]
            if line.removeprefix("Basis: ").removesuffix(".") != expected:
                issues.append(f"Trajectory paragraph {index + 1} needs Basis: {expected}.")
            issues.extend(_trajectory_paragraph(paragraph, rows[index], pack, index, facts))
            index += 1
            paragraph = []
        elif line:
            paragraph.append(line)
    if paragraph or index != len(rows):
        issues.append(
            "The trajectory must cover every run in chronological order with a dated Basis."
        )
    return issues


def _evidence(pack: Mapping[str, Any]) -> frozenset[Decimal]:
    """The sizes the pack itself holds: every value, and the figures of its definition texts."""
    sizes = {abs(v) for v in _pack_values(pack)}
    for measure in pack["measures"]:
        for side in ("prior", "current"):
            for key in ("definition", "definition_written"):
                text = (measure[side] or {}).get(key)
                sizes |= {f.size for f in _figures(text)} if isinstance(text, str) else set()
    for series in pack.get("measure_series", ()):
        points = series["points"][-2:]  # the immediate pair; older points are not evidence
        sizes |= {abs(decimal(p["value"])) for p in points if p.get("value") is not None}
    return frozenset(sizes)


def _not_held(where: str, size: Decimal) -> str:
    return (
        f"{where}: the figure {size} is held in neither the comparison pack nor a handoff of "
        "either run; CP-8 copies figures exactly and never rounds or calculates."
    )


def _withheld(pack: Mapping[str, Any], said_nc: frozenset[str]) -> frozenset[str]:
    """Measures whose difference a reader is not given: the pack marks them `no`, CP-8's row says
    `Not comparable`, or both runs state them for one period with different values."""
    return frozenset(
        m["key"]
        for m in (*pack["measures"], *_net_debt_cash(pack))
        if m["comparable"] == "no" or m["key"] in said_nc or _flagged(m)
    )


def _withheld_sizes(
    pack: Mapping[str, Any], said_nc: frozenset[str], exempt: frozenset[str] = frozenset()
) -> dict[Decimal, str]:
    """The non-zero differences a checked line may not print, with their measure's label. `exempt`
    is the keys of measures whose difference this line may print (`_may_print`), and a difference
    of one of their sizes is printable with it (the net debt change's cash beside the Cash row); a
    difference equal to a value of its own measure is no difference."""
    found: dict[Decimal, str] = {}
    measures = (*pack["measures"], *_net_debt_cash(pack))
    own = {
        abs(d)
        for m in measures
        if m["key"] in exempt and (d := _signed(m["difference"])) is not None
    }
    for measure in measures:
        difference = _signed(measure["difference"])
        barred = measure["comparable"] == "no" or measure["key"] in said_nc
        if difference is None or difference == 0 or not (barred or _flagged(measure)):
            continue
        if measure["key"] in exempt or abs(difference) in own:
            continue
        values = (_signed((measure[side] or {}).get("value")) for side in ("prior", "current"))
        if abs(difference) not in {abs(v) for v in _present(list(values))}:
            found[abs(difference)] = measure["label"]
    return found


def _may_print(
    cells: Sequence[str], pack: Mapping[str, Any], said_nc: frozenset[str]
) -> frozenset[str]:
    """The one place a withheld difference is printed: the issuer register row of a measure of one
    period with two values (not `no`, not said `Not comparable`) that says `Same definition` with
    the cause `Correction` or `Method change`. The key of that measure, else none."""
    if len(cells) != len(COLUMNS[ISSUER]):
        return frozenset()
    for measure in pack["measures"]:
        if measure["label"] == _plain(cells[0]):
            ok = (
                _flagged(measure)
                and measure["comparable"] != "no"
                and measure["key"] not in said_nc
                and _says(cells, SAME)
                and _plain(cells[3]) in SAME_PERIOD_CAUSES
            )
            return frozenset({measure["key"]}) if ok else frozenset()
    return frozenset()


_DAY = r"\d{1,2}(?:st|nd|rd|th)?\b"
_YEAR = r"(?:19|20)\d{2}\b(?![.,]\d)"
# A date is complete only with its four-digit year: `30 September 2024`, `September 30, 2024`. A day
# and month with no year is read as a number.
_DATE = re.compile(
    rf"(?<![\w.,])(?:{_DAY}\s+{_MONTH},?\s+{_YEAR}|\b{_MONTH}\s+{_DAY},?\s+{_YEAR})",
    re.IGNORECASE,
)
_COUNT_NOUN = (
    r"(?:facilit(?:y|ies)|subsidiar(?:y|ies)|(?:module|run|measure|source|period|row|item|document"
    r"|filing|page|section|table|finding|limitation|assumption|conclusion"
    r"|handoff|issuer|lender|tranche|covenant|quarter|month|year|week|day)s?)"
)
_REFERENCES = frozenset(("page", "note", "section", "table", "row", "item", "step", "appendix"))
_COUNT_AFTER = re.compile(rf"\s+{_COUNT_NOUN}(?![\u2010-\u2015\w-])", re.IGNORECASE)
_REFERENCE_BEFORE = re.compile(rf"\b(?:{'|'.join(_REFERENCES)})$", re.IGNORECASE)
_LONGEST = max(map(len, _REFERENCES))


def _counted(text: str, figure: Figure) -> bool:
    """Whether the digits of `figure` in `text` are a count: directly followed by a count noun, or
    directly after a reference word (`page 30`)."""
    if _COUNT_AFTER.match(text, figure.end):
        return True
    gap = figure.start
    while gap > 0 and text[gap - 1].isspace():
        gap -= 1
    return gap < figure.start and bool(_REFERENCE_BEFORE.search(text, max(0, gap - _LONGEST), gap))


def _blanks(match: re.Match[str]) -> str:
    return " " * len(match[0])


# Check W: when a difference is withheld, an amount, ratio or difference is written in digits with
# its unit (`two` to `nineteen`, the tens, `hundred` and `thousand` are number words). A number word
# (a run of adjacent ones) directly followed by a listed unit word is refused.
# ponytail: a withheld size written in words is refused only when a listed unit word directly
# follows it (`thirty million`). Any other wording passes: `the gap is thirty`, `fell by thirty`,
# `net debt is eighty lower`, `fell by one hundred and ten`, a hyphenated or marked-up form. The
# method text tells the model to write every amount in digits; this check does not enforce it.
# trigger: expand if Check W needs to catch unlabelled or compound worded figures in CP-8 handoffs.
_NUMBER_WORD = (
    r"(?:two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen"
    r"|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety"
    r"|hundred|thousand)"
)
_WRITTEN_UNIT = (
    r"(?:%|US\$|(?:million|billion|thousand|percent|per cent|basis points?|bps?|x|USD|EUR"
    r"|GBP|dollars|euros|pounds)\b)"
)
_WORDED = re.compile(rf"\b(?:{_NUMBER_WORD}\s+)*{_NUMBER_WORD}\s*{_WRITTEN_UNIT}", re.IGNORECASE)


def _worded_issues(line: str) -> list[str]:
    return [
        f"`{' '.join(m[0].split())}`: a difference is withheld in this handoff, so write every "
        "amount, ratio and difference in digits with its unit; a number word is only for a count "
        "of things (`three modules`). If the figure is a difference the pack withholds, leave it "
        "out."
        for m in _WORDED.finditer(line)
    ]


def _header_rows(lines: Sequence[str]) -> frozenset[int]:
    """The indices of the table header rows: a row directly above a `| --- |` separator row."""

    def separator(text: str) -> bool:
        text = text.strip()
        cells = [c.strip() for c in text.strip().split("|") if c.strip()]
        return "|" in text and bool(cells) and all(re.fullmatch(r":?-{3,}:?", c) for c in cells)

    return frozenset(
        i
        for i in range(len(lines) - 1)
        if lines[i].strip().startswith("|") and separator(lines[i + 1])
    )


def _passage_issues(
    lines: list[str],
    pack: Mapping[str, Any],
    said_nc: frozenset[str] = frozenset(),
    held: frozenset[Decimal] = frozenset(),
) -> list[str]:
    """What the handoff prints outside the registers' value cells. `held` is the sizes of the
    figures of the handoffs CP-8 was sent; the pack's own are added.

    - Differences, anywhere (K8): a figure after `by` or a direction word is a pack difference in
      the pack's direction.
    - Every checked line (all but the `## Request`, `## Sources`, `## Calculations` and
      `## Next module` sections; of an issuer row the Effect cell only): the difference of a
      withheld measure is not printed (K9) and every other figure is held in the evidence (K10)."""
    allowed = held | _evidence(pack)
    withheld = _withheld(pack, said_nc)
    barred = frozenset(
        m["key"] for m in pack["measures"] if m["comparable"] == "no" or m["key"] in said_nc
    )
    passage_differences = _pack_differences(pack, without=withheld)
    register_differences = _pack_differences(pack, without=barred)
    kept = _withheld_sizes(pack, said_nc)
    labels = {m["label"] for m in pack["measures"]}
    in_issuer, h2 = False, ""
    headers = _header_rows(lines)
    issues: list[str] = []
    for i, line in enumerate(lines):
        if _HEADING.match(line):
            in_issuer = line.strip() == f"### {ISSUER}"
            if line.startswith("## "):
                h2 = line[3:].strip()
        text = line.strip()
        row = text.startswith("|") and text.endswith("|")
        sizes = kept
        whole = None  # the row of a fact, read in every cell by the bare reading
        if in_issuer and row:
            cells = re.split(r"(?<!\\)\|", text[1:-1])
            if exempt := _may_print([c.strip() for c in cells], pack, said_nc):
                sizes = _withheld_sizes(pack, said_nc, exempt)
            if _plain(cells[0]) not in labels:
                whole = " | ".join(c.strip() for c in cells)
            line = cells[-1]
        issues += _direction_issues(
            line, register_differences if row else passage_differences, "A passage"
        )
        if h2 in NOT_PASSAGES:
            continue
        line = _DATE.sub(_blanks, line)
        figures = [f.size for f in _figures(line, counts=False, header=i in headers)]
        read = line if whole is None else _DATE.sub(_blanks, whole)
        bare_line = _MODULE.sub(_blanks, read)
        bare = [
            f.size for f in _figures(bare_line, header=i in headers) if not _counted(bare_line, f)
        ]
        if kept:
            issues += _worded_issues(read)
        for size in dict.fromkeys([*figures, *bare]):
            if size in sizes:
                issues.append(
                    f"A passage: the figure {size} is the difference of {sizes[size]}, which "
                    "this handoff withholds (not comparable, or one period with two values); a "
                    "difference of it is not printed here, with a unit or without one. A count "
                    f"that happens to equal it ({size}) is refused too: reword it."
                )
            elif size in figures and size not in allowed:
                issues.append(_not_held("A passage", size))
    return issues


# ponytail: the name `module_names(pathway)` lists for the code (the list the launcher sends the
# model) is accepted outright. Any other wording is the model's own (handoffs written before the
# list was sent), so only what cannot be a name is refused (a path, a comma list, a run or page
# word).
# trigger: tighten once legacy handoffs without module_names are no longer compared.
# Another module's name for the code (`Deep research (CP-2A)`) is accepted: a known limit.
_NOT_A_NAME = re.compile(r"[/,]|\b(?:earlier run|run comparison|page)\b", re.IGNORECASE)


def _three_forms(item: str) -> str:
    return (
        f"Basis item `{item}` is not one of the three forms this module uses: "
        f"`{BASIS_COMPARISON}` for the comparison pack, `<plain module name> (<code>)` for a "
        "handoff of this run, `<plain module name> (<code>), earlier run` for a handoff of "
        "the earlier run. Separate items with `; `, give no page and name no file."
    )


def _name_issue(item: str, code: str, name: str, earlier: bool, pathway: str) -> str | None:
    """Why the name before `(<code>)` is refused, or None: the listed name for the code is accepted
    outright; any other wording only when it cannot be something else (see `_NOT_A_NAME`). A refusal
    names the item to write when the code has a listed name."""
    listed = module_names(pathway).get(code)
    if _plain(name) == listed or not _NOT_A_NAME.search(name):
        return None
    issue = _three_forms(item)
    if listed is None:
        return issue
    return f"{issue} For `{code}` write `{listed} ({code}){', earlier run' if earlier else ''}`."


def _basis_item_issue(item: str, ran: Mapping[str, tuple[bool, bool]], pathway: str) -> str | None:
    """Why a Basis item is refused, or None: `Run comparison`, `<plain module name> (<code>)` for a
    handoff of this run, or the same with `, earlier run` for a handoff of the earlier run."""
    if item == BASIS_COMPARISON:
        return None
    earlier = BASIS_EARLIER_RUN.fullmatch(item)
    found = earlier or BASIS_EARLIER_RUN.fullmatch(f"{item}, earlier run")
    if found is None:
        return _three_forms(item)
    code = found["code"]
    name = found.string.removesuffix(", earlier run").removesuffix(f" ({code})")
    if issue := _name_issue(item, code, name, earlier is not None, pathway):
        return issue
    both = ran.get(code, (False, False))
    if both[0 if earlier else 1]:
        return None
    if not any(both):
        return f"Basis item `{item}`: `{code}` ran in neither run: remove the item."
    where, write = (
        ("the earlier run", f"{name} ({code})")
        if earlier
        else ("this run", f"{name} ({code}), earlier run")
    )
    return f"Basis item `{item}`: `{code}` did not run in {where}: write `{write}` instead."


def _basis_issues(lines: Sequence[str], pack: Mapping[str, Any]) -> list[str]:
    """CP-8's Basis items, each in one of the three forms and naming a handoff that exists."""
    ran = {m["module"]: (m["ran_prior"], m["ran_current"]) for m in pack["modules"]}
    items = (
        item.strip()
        for line in lines
        if line.strip().startswith("Basis: ")
        for item in line.strip().removeprefix("Basis: ").removesuffix(".").split("; ")
    )
    pathway = str(pack.get("current", {}).get("pathway", ""))
    history = set(_trajectory_citations(pack.get("run_history", [])))
    return [
        issue
        for item in items
        if item not in history and (issue := _basis_item_issue(item, ran, pathway))
    ]


def _held_sizes(texts: Sequence[str]) -> frozenset[Decimal]:
    """The sizes of the figures of the handoffs CP-8 was sent, read line by line (a table header
    row holds no year as a figure)."""
    found: set[Decimal] = set()
    for text in texts:
        lines = crlf_lines(text)
        headers = _header_rows(lines)
        for i, line in enumerate(lines):
            found |= {f.size for f in _figures(line, header=i in headers)}
    return frozenset(found)


def cp8_issues(
    text: str,
    pack: Mapping[str, Any],
    held: Sequence[str] = (),
) -> tuple[str, ...]:
    """Every failure of the CP-8 handoff `text` against its comparison pack (none: accepted).
    `held` is the texts CP-8 was sent beside the pack: this run's handoffs and the earlier run's."""
    lines = crlf_lines(text)
    tables: dict[str, tuple[list[str], list[list[str]]]] = {}
    issues: list[str] = []
    for title in COLUMNS:
        found = _section(lines, title)
        if isinstance(found, str):
            issues.append(found)
            continue
        problems = _columns(found, title)
        issues += problems
        if not problems:
            tables[title] = found
    if "credit_direction" in pack:
        _, direction_issues = _read_credit_direction(text, pack)
        issues.extend(direction_issues)
    sizes = _held_sizes(held)
    if ISSUER in tables:
        issues += _issuer_issues(tables[ISSUER][1], pack, sizes)
    if ANALYSIS in tables:
        issues += _analysis_issues(tables[ANALYSIS][1], pack)
    if LEDGER in tables:
        issues += _ledger_issues(tables[LEDGER][1], pack)
    issuer = tables[ISSUER][1] if ISSUER in tables else []
    said_nc = frozenset(
        key
        for key, found in _rows_by_measure(issuer, pack).items()
        if any(_says(row, NOT_COMPARABLE) for row in found)
    )
    issues += _outside_ref_issues(lines, pack)
    if pack.get("schema") == "cpos-changes/4":
        facts = _facts(pack, _withheld(pack, said_nc))
        trajectory, lines = _trajectory_sections(lines)
        issues.extend(_trajectory_issues(trajectory, pack, facts))
        scoped_issues, lines = _scoped_passages(lines, pack, tables, facts)
        issues.extend(scoped_issues)
        if f"### {TRAJECTORY}" in (line.strip() for line in lines):
            issues.append("The cross-run trajectory belongs in Findings.")
    issues += _basis_issues(lines, pack)
    issues += _passage_issues(lines, pack, said_nc, sizes)
    return tuple(dict.fromkeys(issues))


def direction_verdict(
    text: str, pack: Mapping[str, Any], *, run: str, sha256: str
) -> dict[str, Any] | None:
    """Publish CP-8's decision with the pack's two views and the store's row locator.

    A handoff changed after acceptance may fail the shared reader. Preserve the two views
    in that case and withhold the comparison, signalled by the absent source line.
    """
    if "credit_direction" not in pack:
        return None
    row, issues = _read_credit_direction(text, pack)
    if row is None or issues:
        state = "not_assessed"
        reason = "CP-8's Credit Direction comparison could not be read."
        line = None
    else:
        state = row.cells[3].lower().replace(" ", "_")
        reason = row.cells[4]
        line = row.line
    entry = pack["credit_direction"]
    return {
        "state": state,
        "reason": reason,
        "earlier": {
            "run": pack["prior"]["run"],
            "as_of": pack["prior"]["as_of"],
            "assessment": entry["prior"]["view"],
            "source": entry["prior"]["source"],
        },
        "current": {
            "run": run,
            "as_of": pack["current"]["as_of"],
            "assessment": entry["current"]["view"],
            "source": entry["current"]["source"],
        },
        "source": {"module": "CP-8", "sha256": sha256, "line": line},
    }


def _verdict(
    kind: str, label: str, reason: str | None, change: str | None = None
) -> dict[str, str | None]:
    return {"kind": kind, "label": label, "reason": reason, "analysis_change": change}


def _page_measure(measure: Mapping[str, Any], found: list[list[str]]) -> dict[str, str | None]:
    """The verdict the Changes tab shows for one pack measure, from the pack and its issuer rows
    (the first rule that applies):

    1. the pack says `no`: not comparable, with the pack's reason;
    2. a row says `Not comparable`: not comparable, with that row's Effect cell;
    3. two rows, a row the check would refuse on its definition statement, or (one period with two
       values) one it would refuse on that: not judged;
    4. one period with two values: `Same definition`, with the row's Cause as the analysis change,
       when the row says it, else not judged;
    5. the pack says `yes`: comparable;
    6. the single row says `Same definition`: comparable;
    7. otherwise not judged."""
    unjudged = _verdict("unjudged", "Comparability not judged", measure.get("reason"))
    if measure["comparable"] == "no":
        return _verdict("not_comparable", "Not comparable", measure.get("reason"))
    for said_not in found:
        if _says(said_not, NOT_COMPARABLE):
            return _verdict("not_comparable", "Not comparable", said_not[EFFECT])
    row = found[0] if found else None
    flagged = _flagged(measure)
    where = measure["label"]
    refused = row is not None and (
        _definition_issues(where, row, measure)
        or (flagged and bool(_same_period_issues(where, row, row[3])))
    )
    if len(found) > 1 or refused:
        return unjudged
    said = row is not None and _says(row, SAME)
    if flagged:
        change = row[3] or "Not stated by CP-8" if row is not None else None
        return _verdict("comparable", "Same definition", None, change) if said else unjudged
    if measure["comparable"] == "yes":
        return _verdict("comparable", "Comparable", None)
    return _verdict("comparable", "Same definition", None) if said else unjudged


def _ledger_counts(rows: list[list[str]] | None) -> list[list[Any]] | None:
    """The ledger rows counted per Status (`LEDGER_STATUSES` in order, then `Other` when any row has
    another); None when the ledger has no readable table."""
    if rows is None:
        return None
    counts: list[list[Any]] = [
        [s, sum(1 for r in rows if _plain(r[3]) == s)] for s in LEDGER_STATUSES
    ]
    if other := len(rows) - sum(n for _, n in counts):
        counts.append(["Other", other])
    return counts


def page_verdicts(text: str | None, pack: Mapping[str, Any]) -> dict[str, Any]:
    """What the Changes tab shows of CP-8's registers, read once, here: the page never parses a
    register for a verdict. `text` is CP-8's handoff (None: none is held). A register that is
    missing or malformed counts as having no rows.

    - `measures`: per pack measure key, `{kind, label, reason, analysis_change}` (`_page_measure`);
    - `modules`: per pack module whose code has exactly one analysis row, its `status`, `cause`
      and `why`;
    - `ledger`: the count of ledger rows per status (`LEDGER_STATUSES`, then `Other`), or None when
      the ledger has no readable table."""
    lines = crlf_lines(text or "")

    def rows_of(title: str) -> list[list[str]] | None:
        found = _section(lines, title)
        if isinstance(found, str) or _columns(found, title):
            return None
        return found[1]

    by_measure = _rows_by_measure(rows_of(ISSUER) or [], pack)
    measures = {m["key"]: _page_measure(m, by_measure.get(m["key"], [])) for m in pack["measures"]}
    by_module = _rows_by_module(rows_of(ANALYSIS) or [])
    modules = {}
    for m in pack["modules"]:
        once = by_module.get(m["module"], [])
        if len(once) == 1:
            modules[m["module"]] = {"status": once[0][1], "cause": once[0][2], "why": once[0][3]}
    return {"measures": measures, "modules": modules, "ledger": _ledger_counts(rows_of(LEDGER))}
