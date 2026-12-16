"""The CP-2G forecast rows contract's reading and comparison (D659, D-A4, D-C5): the T2H tables, a
row against the figure the inputs block publishes, and the `rate_increase_base` check. Shared by
CP-OS acceptance (`cpos_launch_forecast_check`) and the delivery hook (`cpos_forecast.model_files`);
it takes plain values so that it imports neither."""

import re
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from typing import NamedTuple

from deploy_workflow import method_scripts
from deploy_workflow.prose_checks import ISO_4217

Cases = dict[str, list[dict[str, dict[str, str | None]]]]  # case -> year cells, as published
ONE = Decimal(1)
_SCALE = {1: "m", 1000: "k"}
_SCALE_NAME = {"m": "millions", "k": "thousands", "bn": "billions", "units": "units"}
_RELATIVE = Decimal("0.001")


class Unit(NamedTuple):
    currency: str | None
    scale: int


class Metric(NamedTuple):
    label: str
    key: str
    amount: bool
    relative: Decimal = Decimal(0)


_Spec = tuple[Metric, ...]
_Column = tuple[str, str, _Spec]
_COLUMNS: tuple[_Column, ...] = (
    ("T2H.4", "fcf", (Metric("FCF", "fcf", True, _RELATIVE),)),
    ("T2H.5", "interest", (Metric("interest", "interest", True),)),
    (
        "T2H.5",
        "closing debt/cash",
        (
            Metric("closing debt", "closing_debt", True),
            Metric("closing cash", "closing_cash", True, _RELATIVE),
        ),
    ),
    (
        "T2H.6",
        "gross/net leverage",
        (
            Metric("gross leverage", "total_leverage", False),
            Metric("net leverage", "net_leverage", False),
        ),
    ),
    ("T2H.6", "coverage", (Metric("coverage", "coverage", False),)),
)
_FIGURE = re.compile(r"\d+(?:,\d{3})*(?:\.(\d+))?")
_ANNUAL = re.compile(r"(?:fy\s*)?(\d{4})e?", re.IGNORECASE)
# Keep these local: the other method scripts read their own units.
_GLUED_UNIT = re.compile(r"(?<![A-Za-z])(?:[A-Z]{3}|US\$|[€£$])(?=(?i:mn|mm|bn|m|k)\b|['’]000s?\b)")
_US_DOLLAR = re.compile(r"us\$", re.IGNORECASE)
_THOUSANDS = re.compile(
    r"(?<![\w.,])(?:['’]000s?|000s)\b"
    rf"|(?:(?<=[$€£])|(?<![A-Za-z])(?P<code>{'|'.join(sorted(ISO_4217))}))"
    r"\s*000\b(?![.,]\d)"
    # Bare 000 needs a heading before the note. A cell of (000) is zero.
    r"|(?<=.\()\s*000(?=\s*\))|(?<=.\[)\s*000(?=\s*\])",
    re.IGNORECASE,
)
_UNIT_WORD = re.compile(r"\w+")
_UNIT_PREFIX = re.compile(r"^([(+\-−–]?\s*)([a-z]+)\s+(?=[(+\-−–\d])", re.IGNORECASE)
_BRACKETED_NOTE = r"\([^()]*\)|\[[^\[\]]*\]"
_COLUMN_NOTE = re.compile(rf"\s*(?:{_BRACKETED_NOTE})$")
# The lookahead lets finditer see a square note nested in a round note, or vice versa.
_PERCENT_NOTE = re.compile(rf"(?=({_BRACKETED_NOTE}))")
_NOTE_CURRENCY = re.compile(
    rf"[$€£]|(?<![A-Za-z])(?:{'|'.join(sorted(ISO_4217))})"
    r"(?:(?![A-Za-z])|(?=(?i:mn|mm|bn|m|k)\b))"
)
# The slash in n/a and n/m belongs to the null word, even when used in a pair.
_PAIR_MARK = re.compile(r"[()\[\]]|(?<!\bn)/|(?<=\bn)/(?![am]\b)", re.IGNORECASE)
_NULL_WORDS = (*method_scripts.NOT_MEANINGFUL, "n/a")
_NO_DOWNSIDE = "the block states no downside case, but T2H.4, T2H.5 or T2H.6 holds Downside figures"
NO_FORWARD_INTEREST = (
    "the first forecast year's cash interest is not calculable: set `downside_shock` to null "
    "and state the downside in `downside_drivers`"
)


class Unread(Exception):
    """A table, column or cell the comparison cannot read, and why."""


def _excerpt(text: str) -> str:
    return text if len(text) <= 80 else text[:80] + "..."


def plain(cell: str) -> str:
    return method_scripts._plain(cell).strip("_").strip()


# A Share as cp2g writes one: 0, 1, 0.d to 0.dddd or 1.0 to 1.0000, and nothing numeric after it
# (so 20%, 0.31606, 1.5000, +0.30 and **0.20** are not read).
_SHARE_CELL = re.compile(r"^(?:0\.\d{1,4}|1\.0{1,4}|0|1)(?![\d.%])")
_PERCENT = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)%")


def share(cell: str) -> str | None:
    """The Share a cell opens with, as written, or None when it does not read as one."""
    found = _SHARE_CELL.match(cell)
    if found is None:
        return None
    percent = Decimal(found.group(0)) * 100
    rest = _PERCENT.sub(lambda m: "" if Decimal(m[1]) == percent else "0", cell[found.end() :])
    return None if re.search(r"\d", rest) else found.group(0)


def _normalise_unit(cell: str) -> str:
    text = _GLUED_UNIT.sub(
        lambda mark: mark[0] + " " if mark[0] in ISO_4217 or not mark[0].isalpha() else mark[0],
        _US_DOLLAR.sub("US$", plain(cell)),
    )
    return _THOUSANDS.sub(lambda mark: f"{mark['code'].upper()} k" if mark["code"] else "k", text)


def _money_figure(cell: str) -> str:
    text = _normalise_unit(cell)
    bare = method_scripts.bare(text)
    prefix = _UNIT_PREFIX.match(bare)
    if (
        prefix
        and prefix[2].casefold() in method_scripts._SCALES
        and method_scripts._CODE.search(text)
    ):
        return prefix[1] + bare[prefix.end() :]
    return bare


def figure(cell: str, *, amount: bool = True) -> tuple[Decimal, int] | None:
    """The signed figure and its displayed decimal places, or None for a non-number."""
    text = _money_figure(cell) if amount else plain(cell)
    if not amount:
        text = re.sub(r"[xX×]$", "", text).strip()
    negative = text.startswith("(") and text.endswith(")")
    if negative:
        text = text[1:-1].strip()
        if not amount:
            text = re.sub(r"[xX×]$", "", text).strip()
    elif text[:1] in ("+", "-", "−", "–"):
        negative, text = text[0] != "+", text[1:].strip()
    match = _FIGURE.fullmatch(text)
    if match is None:
        return None
    number = Decimal(text.replace(",", ""))
    return (number.copy_negate() if negative else number), len(match[1] or "")


def shown(value: Decimal, places: int, multiple: bool = False) -> str:
    """Render a half-even rounded value, bounding precision in repair messages."""
    places = min(places, 38)
    with localcontext() as context:
        context.prec = max(context.prec, value.adjusted() + max(0, places) + 2)
        rounded = value.quantize(ONE.scaleb(-places), rounding=ROUND_HALF_EVEN)
    text = _excerpt(f"{rounded:,.{max(0, places)}f}")
    return f"{text}x" if multiple else text


def _read_unit(cell: str, *, heading: bool) -> tuple[str | None, str | None]:
    text = _normalise_unit(cell)
    currencies = set()
    for mark in method_scripts._CODE.finditer(text):
        code = method_scripts.currency_of(mark[0])
        if code is None:
            continue
        currencies.add(code)
        token = _UNIT_WORD.match(text[mark.end() :].lstrip())
        if (
            token
            and token[0].casefold() not in method_scripts._SCALES
            and (heading or not token[0][0].isdigit() or figure(text) is None)
        ):
            raise Unread(f"`{_excerpt(cell)}` has an unreadable unit")
    scales = {
        method_scripts._SCALES[word]
        for word in re.findall(r"[a-z]+", method_scripts.unscaled_periods(text, heading=heading))
        if word in method_scripts._SCALES
    }
    if len(currencies) > 1 or len(scales) > 1:
        raise Unread(f"`{_excerpt(cell)}` has an unreadable unit")
    return method_scripts.currency_of(text), method_scripts.scale_of(text, heading=heading)


def stated_unit(cell: str, *headers: str) -> tuple[str | None, str | None]:
    """A cell's currency and scale, each inherited from the first heading that states it."""
    currency, scale = _read_unit(cell, heading=False)
    for header in headers:
        head_currency, head_scale = _read_unit(header, heading=True)
        currency = currency or head_currency
        scale = scale or head_scale
    return currency, scale


def _check_unit(cell: str, header: str, unit: Unit) -> None:
    currency, scale = stated_unit(cell, header)
    expected = _SCALE[unit.scale]
    if (unit.currency and currency and currency != unit.currency) or (scale and scale != expected):
        written_currency = currency or unit.currency or "unspecified currency"
        written = f"{written_currency} {_SCALE_NAME[scale or expected]}"
        raise Unread(
            f"`{_excerpt(cell)}` uses {written}; the block uses "
            f"{unit.currency or 'unspecified currency'} {_SCALE_NAME[expected]}"
        )


def _said_none(cell: str) -> bool:
    cell = plain(cell)
    return method_scripts.said_none(cell) or bool(
        re.match(r"n/a(?:$|[\s:(,;\-—–])", cell, re.IGNORECASE)
    )


def _agrees(
    cell: str, python: Decimal | None, metric: Metric, header: str, unit: Unit
) -> str | None:
    """Return the published figure to display only when the cell differs."""
    multiple = not metric.amount
    if metric.amount and python is not None:
        python *= unit.scale
    if _said_none(cell):
        return None if python is None else shown(python, 1, multiple)
    if metric.amount:
        _check_unit(cell, header, unit)
    stated = figure(cell, amount=metric.amount)
    if stated is None:
        raise Unread(f"`{_excerpt(cell)}` is not a figure")
    if python is None:
        return "Not calculable"
    if abs(stated[0] - python) <= max(ONE.scaleb(-stated[1]), abs(python) * metric.relative):
        return None
    return shown(python, stated[1], multiple)


def _published_at(cases: Cases, case: str, index: int, key: str) -> Decimal | None:
    amount = cases[case][index][key]["amount"]
    return None if amount is None else Decimal(amount)


def _head_index(text: str, start: int) -> int:
    end = len(text)
    while start < end and (text[start].isspace() or text[start] in "*_`"):
        start += 1
    return start


def _last_non_space(text: str, start: int, end: int) -> int:
    pos = end - 1
    while pos >= start and text[pos].isspace():
        pos -= 1
    return pos


def _after_said_none(cell: str, pos: int) -> bool:
    head = _head_index(cell, pos)
    if head >= len(cell) or cell[head] not in "nN":
        return False
    tail = cell[head:] if len(cell) - head <= 64 else cell[head : head + 64]
    return _said_none(tail)


def _segment_is_reason(cell: str, start: int, head: int, at: int, tail_pos: int) -> bool:
    """Whether `cell[start:at]` opens with a reasoned null phrase rather than a bare null word."""
    if tail_pos < head or tail_pos - head < 120:
        before = cell[start:at].strip()
        return _said_none(before) and plain(before).casefold() not in _NULL_WORDS
    return _said_none(cell[head : head + 64])


def _reason_continues(cell: str, at: int, start: int, tail_pos: int, last_slash: int) -> bool:
    """Whether a slash at `at` stays inside a null reason rather than starting a second part."""
    spaced = at > 0 and cell[at - 1].isspace() and cell[at + 1 : at + 2].isspace()
    separates = spaced or (tail_pos >= start and cell[tail_pos] in ")]")
    if not separates:
        return True
    if _after_said_none(cell, at + 1):
        return False
    return not (at == last_slash and _figure_written(cell[at + 1 :].strip()))


def _pair_parts(cell: str) -> list[str]:
    parts: list[str] = []
    start = depth = 0
    head = _head_index(cell, 0)
    last_slash = cell.rfind("/")
    for mark in _PAIR_MARK.finditer(cell):
        ch = mark[0]
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth = max(depth - 1, 0)
        elif depth == 0:
            at = mark.start()
            tail_pos = _last_non_space(cell, start, at)
            if _segment_is_reason(cell, start, head, at, tail_pos) and _reason_continues(
                cell, at, start, tail_pos, last_slash
            ):
                continue
            parts.append(cell[start:at].strip())
            start = mark.end()
            head = _head_index(cell, start)
    return [*parts, cell[start:].strip()]


def _halves(cell: str, count: int) -> list[str]:
    if count == 1:
        return [cell]
    parts = _pair_parts(cell)
    if len(parts) == count:
        return parts
    if len(parts) == 1 and (_said_none(cell) or cell in ("", "-", "–", "—", "−")):
        return [cell] * count
    raise Unread(f"`{_excerpt(cell)}` does not hold {count} figures")


def _column_name(header: str, *, metric: bool) -> str:
    if metric and any(
        "%" in note[1] and not _NOTE_CURRENCY.search(note[1])
        for note in _PERCENT_NOTE.finditer(header)
    ):
        return ""
    while True:
        if note := _COLUMN_NOTE.search(header):
            header = header[: note.start()]
            continue
        name, _, tail = header.rpartition(",")
        if not name:
            return method_scripts._label(header)
        unit = _normalise_unit(tail).split()
        if not (
            len(unit) == 2
            and method_scripts._CODE.fullmatch(unit[0])
            and unit[1].casefold() in method_scripts._SCALES
        ):
            return method_scripts._label(header)
        header = name.rstrip()


def _column(table: method_scripts.Table, name: str, ident: str, *, metric: bool = False) -> int:
    wanted = method_scripts._label(name)
    headers = [plain(cell) for cell in table[0]]
    names = [_column_name(cell, metric=metric) for cell in headers]
    exact = [i for i, label in enumerate(names) if label == wanted]
    if len(exact) == 1:
        return exact[0]
    if len(exact) > 1:
        raise Unread(f"{ident} has {len(exact)} `{name}` columns")
    eligible = [cell if label else "" for cell, label in zip(headers, names, strict=True)]
    try:
        return method_scripts.column((eligible, table[1]), name, ident)[0]
    except method_scripts._NotChecked as error:
        raise Unread(str(error)) from error


def _case(cell: str) -> str:
    return " ".join(plain(cell).casefold().split()).removesuffix(" case")


def _row_of(table: method_scripts.Table, at: tuple[int, int], year: int, case: str) -> list[str]:
    found = [
        row
        for row in table[1]
        if (match := _ANNUAL.fullmatch(plain(row[at[0]])))
        and int(match[1]) == year
        and _case(row[at[1]]) == case.casefold()
    ]
    if len(found) != 1:
        raise Unread(f"the table has {len(found)} FY{year} {case} rows")
    return found[0]


def _wanted_cases(cases: Cases) -> dict[str, str]:
    """The published case each module case row is compared with."""
    downside = next((c for c in ("DOWNSIDE", "DOWNSIDE_DRIVERS") if c in cases), None)
    return {"Base": "REFERENCE"} | ({} if downside is None else {"Downside": downside})


def _compare_cell(
    cell: str, header: str, spec: _Spec, values: list[Decimal | None], unit: Unit
) -> tuple[list[str], list[str]]:
    differing, unread = [], []
    for part, metric, value in zip(_halves(cell, len(spec)), spec, values, strict=True):
        try:
            wrong = _agrees(part, value, metric, header, unit)
        except Unread as error:
            unread.append(f"{metric.label}: {error}")
        else:
            if wrong is not None:
                differing.append(f"{metric.label} {_excerpt(part)} against {wrong}")
    return differing, unread


def _figure_written(part: str) -> bool:
    return figure(part.removesuffix("%")) is not None or figure(part, amount=False) is not None


def _has_downside_figures(table: method_scripts.Table, period: int, case: int) -> bool:
    return any(
        _figure_written(part)
        for row in table[1]
        if _case(row[case]) == "downside"
        for index, cell in enumerate(row)
        if index not in (period, case)
        for part in _pair_parts(cell)
    )


def _table_findings(
    text: str, years: tuple[int, ...], cases: Cases, unit: Unit, column: _Column
) -> tuple[list[str], list[str]]:
    ident, header, spec = column
    table = method_scripts.register_table(text, ident)
    if isinstance(table, str):
        return [], [table]
    try:
        period, case = (_column(table, name, ident) for name in ("period", "case"))
    except Unread as error:
        return [], [str(error)]
    differing: list[str] = []
    unread: list[str] = []
    wanted = _wanted_cases(cases)
    if "Downside" not in wanted and _has_downside_figures(table, period, case):
        unread.append(_NO_DOWNSIDE)
    try:
        at = _column(table, header, ident, metric=True)
    except Unread as error:
        return [], [*unread, str(error)]
    for name, published in wanted.items():
        for index, year in enumerate(years):
            coordinate = f"FY{year} {name}"
            try:
                row = _row_of(table, (period, case), year, name)
                values = [_published_at(cases, published, index, metric.key) for metric in spec]
                wrong, reasons = _compare_cell(row[at], table[0][at], spec, values, unit)
            except Unread as error:
                unread.append(f"{ident} {coordinate}: {error}")
            else:
                differing.extend(f"{coordinate} {reason}" for reason in wrong)
                unread.extend(f"{ident} {coordinate}: {reason}" for reason in reasons)
    return differing, unread


def row_findings(
    text: str, years: tuple[int, ...], cases: Cases, unit: Unit
) -> tuple[list[str], list[str]]:
    """The Base and Downside figures that differ, and the reasons a row could not be checked."""
    differing: list[str] = []
    unread: list[str] = []
    for column in _COLUMNS:
        wrong, reasons = _table_findings(text, years, cases, unit, column)
        differing.extend(wrong)
        unread.extend(reasons)
    return differing, list(dict.fromkeys(unread))


def _forward_interest(cases: Cases) -> Decimal | None:
    """The stress basis's unshocked interest of the first forecast year, in millions."""
    basis = "DOWNSIDE_DRIVERS" if "DOWNSIDE_DRIVERS" in cases else "REFERENCE"
    return _published_at(cases, basis, 0, "interest")


def rate_base_problem(
    base_text: str | None, scale: int, cases: Cases, *, shock_stated: bool
) -> str | None:
    """Why the stated base does not match the first-year interest, in the block's unit."""
    if not shock_stated:
        return None
    interest = _forward_interest(cases)
    if interest is None:
        return NO_FORWARD_INTEREST
    if base_text is None:
        return "`rate_increase_base` is not stated"
    forward = interest * scale
    stated = figure(base_text)
    if stated is None:
        return f"`rate_increase_base` {_excerpt(base_text)} is not a figure"
    value, places = stated
    if abs(value - forward) <= ONE.scaleb(-places):
        return None
    places = max(1, places)
    return (
        f"`rate_increase_base` {shown(value, places)} differs from your forecast's first-year cash "
        f"interest before the shock, {shown(forward, places)}"
    )


class Block(NamedTuple):
    """What the delivery hook reads from an inputs block: its forecast years, its unit, whether it
    states a `downside_shock` and the `rate_increase_base` as written (None: absent)."""

    years: tuple[int, ...]
    unit: Unit
    shock_stated: bool
    base_text: str | None


def withhold_problems(handoff: str, block: Block, cases: Cases) -> list[str]:
    """What stops a `cpos-forecast-inputs/2` block's forecast being published: a blocked handoff,
    an absent or unlike `rate_increase_base`, a Base or Downside row that differs from the
    forecast, or a table, column or cell that cannot be read. Empty when it agrees."""
    if method_scripts.blocked(handoff):
        return ["the CP-2G handoff is blocked"]
    base = rate_base_problem(
        block.base_text, block.unit.scale, cases, shock_stated=block.shock_stated
    )
    problems = [] if base is None else [base]
    differing, unread = row_findings(handoff, block.years, cases, block.unit)
    if differing:
        problems.append(
            f"rows differ from the forecast the inputs block defines: {', '.join(differing)}"
        )
    return problems + unread
