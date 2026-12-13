"""The CP-2G forecast rows contract's reading and comparison (D659, D-A4, D-C5): the T2H tables, a
row against the figure the inputs block publishes, and the `rate_increase_base` check. Shared by
CP-OS acceptance (`cpos_launch_forecast_check`) and the delivery hook (`cpos_forecast.model_files`);
it takes plain values so that it imports neither."""

import re
from decimal import ROUND_HALF_EVEN, Decimal
from typing import NamedTuple

from deploy_workflow import method_scripts

Cases = dict[str, list[dict[str, dict[str, str | None]]]]  # case -> year cells, as published
ONE = Decimal(1)
# table, column header, the figures a cell holds: (label, published key, is an amount)
_Spec = tuple[tuple[str, str, bool], ...]
_COLUMNS: tuple[tuple[str, str, _Spec], ...] = (
    ("T2H.4", "fcf", (("FCF", "fcf", True),)),
    ("T2H.5", "interest", (("interest", "interest", True),)),
    (
        "T2H.5",
        "closing debt/cash",
        (("closing debt", "closing_debt", True), ("closing cash", "closing_cash", True)),
    ),
    (
        "T2H.6",
        "gross/net leverage",
        (("gross leverage", "total_leverage", False), ("net leverage", "net_leverage", False)),
    ),
    ("T2H.6", "coverage", (("coverage", "coverage", False),)),
)
_FIGURE = re.compile(r"\d[\d,]*(?:\.(\d+))?")


class Unread(Exception):
    """A table, column or cell the comparison cannot read, and why."""


def figure(cell: str) -> tuple[Decimal, int] | None:
    """A cell's figure and its displayed decimal places, exactly; None when it is not a number.
    A whole cell in brackets is negative; a trailing `x` is dropped."""
    text = re.sub(r"[xX]$", "", method_scripts.bare(cell).strip()).strip()
    negative = text.startswith("(") and text.endswith(")")
    text = text[1:-1].strip() if negative else text
    if text[:1] in ("-", "\u2212"):
        negative, text = True, text[1:]
    match = _FIGURE.fullmatch(text)
    if match is None:
        return None
    number = Decimal(text.replace(",", ""))
    return (-number if negative else number), len(match[1] or "")


def shown(value: Decimal, places: int, multiple: bool = False) -> str:
    """`value` rounded half-even to `places` for display, with thousands separators."""
    text = f"{value.quantize(ONE.scaleb(-places), rounding=ROUND_HALF_EVEN):,}"
    return f"{text}x" if multiple else text


def _agrees(cell: str, python: Decimal | None, multiple: bool) -> str | None:
    """None when the cell agrees with the figure to one unit in its last place; else the figure as
    shown beside it. `Not calculable: ...` agrees only with a missing figure, and a number never
    agrees with a missing one."""
    if method_scripts.said_none(cell):
        return None if python is None else shown(python, 1, multiple)
    stated = figure(cell)
    if stated is None:
        raise Unread(f"`{cell}` is not a figure")
    if python is None:
        return "Not calculable"
    if abs(stated[0] - python) <= ONE.scaleb(-stated[1]):
        return None
    return shown(python, stated[1], multiple)


def _published_at(cases: Cases, case: str, index: int, key: str) -> Decimal | None:
    amount = cases[case][index][key]["amount"]
    return None if amount is None else Decimal(amount)


def _halves(cell: str, count: int) -> list[str]:
    parts = [p.strip() for p in cell.split("/")]
    if len(parts) == count:
        return parts
    if method_scripts.said_none(cell):
        return [cell] * count
    raise Unread(f"`{cell}` does not hold {count} figures")


def _table_columns(
    text: str, ident: str, header: str
) -> tuple[method_scripts.Table, int, int, int]:
    """The register's table and the indexes of its period, case and `header` columns."""
    table = method_scripts.register_table(text, ident)
    if isinstance(table, str):
        raise Unread(table)
    try:
        at = [method_scripts.column(table, name, ident)[0] for name in ("period", "case", header)]
    except method_scripts._NotChecked as error:
        raise Unread(str(error)) from error
    return table, at[0], at[1], at[2]


def _row_of(table: method_scripts.Table, at: tuple[int, int], year: int, case: str) -> list[str]:
    found = [
        row
        for row in table[1]
        if re.fullmatch(rf"FY\s*{year}", row[at[0]].strip(), re.IGNORECASE)
        and row[at[1]].strip().casefold() == case.casefold()
    ]
    if len(found) != 1:
        raise Unread(f"the table has {len(found)} FY{year} {case} rows")
    return found[0]


def _wanted_cases(cases: Cases) -> dict[str, str]:
    """The published case each module case row is compared with."""
    downside = next((c for c in ("DOWNSIDE", "DOWNSIDE_DRIVERS") if c in cases), None)
    return {"Base": "REFERENCE"} | ({} if downside is None else {"Downside": downside})


def _differences(
    row: list[str], column: int, spec: _Spec, values: list[Decimal | None], scale: int
) -> list[tuple[str, str, str]]:
    """(label, cell as printed, published figure shown) of each figure the cell holds that differs;
    amounts are compared in the block's unit."""
    out = []
    for part, (label, _, amount), value in zip(
        _halves(row[column], len(spec)), spec, values, strict=True
    ):
        python = value * scale if amount and value is not None else value
        wrong = _agrees(part, python, not amount)
        if wrong is not None:
            out.append((label, part, wrong))
    return out


def _table_findings(
    text: str, years: tuple[int, ...], cases: Cases, scale: int, column: tuple[str, str, _Spec]
) -> tuple[list[str], list[str]]:
    ident, header, spec = column
    try:
        table, period, case, at = _table_columns(text, ident, header)
    except Unread as error:
        return [], [str(error)]
    differing: list[str] = []
    unread: list[str] = []
    for name, published in _wanted_cases(cases).items():
        for index, year in enumerate(years):
            try:
                row = _row_of(table, (period, case), year, name)
                values = [_published_at(cases, published, index, key) for _, key, _ in spec]
                for label, cell, python in _differences(row, at, spec, values, scale):
                    differing.append(f"FY{year} {name} {label} {cell} against {python}")
            except Unread as error:
                unread.append(f"{ident} FY{year} {name}: {error}")
    return differing, unread


def row_findings(
    text: str, years: tuple[int, ...], cases: Cases, scale: int
) -> tuple[list[str], list[str]]:
    """(figures that differ, reasons something could not be read) for the Base and Downside rows
    of T2H.4, T2H.5 and T2H.6 against the published forecast; each difference reads
    `FY2025 Downside interest 1,554.0 against 2,046.7`."""
    differing: list[str] = []
    unread: list[str] = []
    for column in _COLUMNS:
        found = _table_findings(text, years, cases, scale, column)
        differing += found[0]
        unread += found[1]
    return differing, unread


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
    """Why the block's `rate_increase_base` is absent or not the forecast's first-year interest
    (to one unit in the last place the base states), in the block's unit (`scale` millions per
    unit); None when it is, or when the block states no shock."""
    if not shock_stated:
        return None
    if base_text is None:
        return "`rate_increase_base` is not stated"
    forward = _forward_interest(cases) * scale
    stated = figure(base_text)
    if stated is None:
        raise Unread(f"`rate_increase_base` {base_text} is not a figure")
    if abs(stated[0] - forward) <= ONE.scaleb(-stated[1]):
        return None
    return (
        f"`rate_increase_base` {shown(*stated)} differs from your forecast's first-year cash "
        f"interest before the shock, {shown(forward, 1)}"
    )


class Block(NamedTuple):
    """What the delivery hook reads from an inputs block: its forecast years, its scale, whether it
    states a `downside_shock` and the `rate_increase_base` as written (None: absent)."""

    years: tuple[int, ...]
    scale: int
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
            block.base_text, block.scale, cases, shock_stated=block.shock_stated
        )
        problems += [] if base is None else [base]
    except Unread as error:
        problems.append(str(error))
    differing, unread = row_findings(handoff, block.years, cases, block.scale)
    if differing:
        problems.append(
            f"rows differ from the forecast the inputs block defines: {', '.join(differing)}"
        )
    return problems + unread
