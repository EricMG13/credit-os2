"""The CP-2G forecast rows contract's reading and comparison (D659, D-A4, D-C5): the T2H tables, a
row against the figure the inputs block publishes, and the `rate_increase_base` check. Shared by
CP-OS acceptance (`cpos_launch_forecast_check`) and the delivery hook (`cpos_forecast.model_files`);
it takes plain values so that it imports neither."""

import re
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from typing import NamedTuple

from deploy_workflow import method_scripts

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
# The slash in n/a and n/m belongs to the null word, even when used in a pair.
_PAIR_SEPARATOR = re.compile(r"(?<!\bn)/|(?<=\bn)/(?![am]\b)", re.IGNORECASE)
_NO_DOWNSIDE = "the block states no downside case, but T2H.4, T2H.5 or T2H.6 holds Downside figures"


class Unread(Exception):
    """A table, column or cell the comparison cannot read, and why."""


def _excerpt(text: str) -> str:
    return text if len(text) <= 80 else text[:80] + "..."


def plain(cell: str) -> str:
    return method_scripts._plain(cell).strip("_").strip()


def figure(cell: str, *, amount: bool = True) -> tuple[Decimal, int] | None:
    """The signed figure and its displayed decimal places, or None for a non-number."""
    text = method_scripts.bare(plain(cell)) if amount else plain(cell)
    text = re.sub(r"[xX]$", "", text).strip()
    negative = text.startswith("(") and text.endswith(")")
    if negative:
        text = re.sub(r"[xX]$", "", text[1:-1].strip()).strip()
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


def stated_unit(cell: str, *headers: str) -> tuple[str | None, str | None]:
    """A cell's currency and scale, each inherited from the first heading that states it."""
    currency = method_scripts.currency_of(cell)
    scale = method_scripts.scale_of(cell)
    for header in headers:
        currency = currency or method_scripts.currency_of(header)
        scale = scale or method_scripts.scale_of(header, heading=True)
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
        re.match(r"n/a(?:$|[\s:(,;])", cell, re.IGNORECASE)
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


def _halves(cell: str, count: int) -> list[str]:
    if count == 1:
        return [cell]
    parts = [part.strip() for part in _PAIR_SEPARATOR.split(cell)]
    if len(parts) == count:
        return parts
    if len(parts) == 1 and (_said_none(cell) or cell in ("", "-", "–", "—", "−")):
        return [cell] * count
    raise Unread(f"`{_excerpt(cell)}` does not hold {count} figures")


def _column(table: method_scripts.Table, name: str, ident: str) -> int:
    wanted = method_scripts._label(name)
    headers = [plain(cell) for cell in table[0]]
    exact = [i for i, cell in enumerate(headers) if method_scripts._label(cell) == wanted]
    if len(exact) == 1:
        return exact[0]
    try:
        return method_scripts.column((headers, table[1]), name, ident)[0]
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


def _has_downside_figures(table: method_scripts.Table, period: int, case: int) -> bool:
    return any(
        figure(part.strip().removesuffix("%")) is not None
        for row in table[1]
        if _case(row[case]) == "downside"
        for index, cell in enumerate(row)
        if index not in (period, case)
        for part in _PAIR_SEPARATOR.split(cell)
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
        at = _column(table, header, ident)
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


def _forward_interest(cases: Cases) -> Decimal:
    """The stress basis's unshocked interest of the first forecast year, in millions."""
    basis = "DOWNSIDE_DRIVERS" if "DOWNSIDE_DRIVERS" in cases else "REFERENCE"
    interest = _published_at(cases, basis, 0, "interest")
    if interest is None:
        raise Unread("the first forecast year's cash interest is not calculable")
    return interest


def rate_base_problem(
    base_text: str | None, scale: int, cases: Cases, *, shock_stated: bool
) -> str | None:
    """Why the stated base does not match the first-year interest, in the block's unit."""
    if not shock_stated:
        return None
    if base_text is None:
        return "`rate_increase_base` is not stated"
    forward = _forward_interest(cases) * scale
    stated = figure(base_text)
    if stated is None:
        raise Unread(f"`rate_increase_base` {_excerpt(base_text)} is not a figure")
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
    problems: list[str] = []
    try:
        base = rate_base_problem(
            block.base_text, block.unit.scale, cases, shock_stated=block.shock_stated
        )
        problems += [] if base is None else [base]
    except Unread as error:
        problems.append(str(error))
    differing, unread = row_findings(handoff, block.years, cases, block.unit)
    if differing:
        problems.append(
            f"rows differ from the forecast the inputs block defines: {', '.join(differing)}"
        )
    return problems + unread
