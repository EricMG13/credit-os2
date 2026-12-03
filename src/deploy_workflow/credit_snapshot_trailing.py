"""Trailing four-quarter arithmetic for the Credit Snapshot Model sheet (CS-R5, CS-R7, CS-8).

Pure functions over `Decimal`, never `float`. A missing or unusable input is a reason string from
`REASONS`, never zero and never a partial sum. Signs are kept as written; `magnitude` is applied
only where CS-R7's definitions table says so. Nothing here is annualised or scaled.

`REASONS` holds the trailing and computed reasons only (RC14); a Model gap may also carry one of
the existing reader's bridge reasons, copied verbatim by its caller.
"""

from __future__ import annotations

import calendar
import itertools
from collections.abc import Sequence
from datetime import date
from decimal import ROUND_HALF_EVEN, Context, Decimal, Inexact, InvalidOperation, Overflow
from typing import NamedTuple

NOT_IN_HANDOFF = "not in handoff"
NO_ROW = "no row of this name"
QUARTER_MISSING = "a quarter of the four is missing"
NOT_CONSECUTIVE = "the four quarters are not consecutive"
UNITS = "the figures are in different units"
NOT_EXACT = "the figures cannot be added exactly"
DENOMINATOR = "the denominator is zero or negative"
NEEDS_SPLIT = "needs the add-back split for this period"
STATED_TWICE = "stated twice"
NO_YEAR_EARLIER = "the year-earlier column is not on the sheet"
NO_ADD_BACKS = "no add-back rows"
NO_MODEL = "the app's model holds no figure for this period"
LATEST_ONLY = "the instrument table gives the latest balance only"
LTM_ONLY = "shown in the LTM column only"
NO_DEFINITION = "no definition is ruled for this row"
PERIOD_UNREADABLE = "the period could not be read"

REASONS: tuple[str, ...] = (
    NOT_IN_HANDOFF,
    NO_ROW,
    QUARTER_MISSING,
    NOT_CONSECUTIVE,
    UNITS,
    NOT_EXACT,
    DENOMINATOR,
    NEEDS_SPLIT,
    STATED_TWICE,
    NO_YEAR_EARLIER,
    NO_ADD_BACKS,
    NO_MODEL,
    LATEST_ONLY,
    LTM_ONLY,
    NO_DEFINITION,
    PERIOD_UNREADABLE,
)

_STEP_TOLERANCE_DAYS = 7
_SIX = Decimal("0.000001")
_DAYS = Decimal(365)
_ONE = Decimal(1)
_EXACT = Context(prec=38, rounding=ROUND_HALF_EVEN, traps=[Inexact, InvalidOperation, Overflow])
_ROUNDED = Context(prec=38, rounding=ROUND_HALF_EVEN, traps=[InvalidOperation, Overflow])

Figure = Decimal | str | None


class Quarter(NamedTuple):
    end: date
    value: Decimal | None
    unit: str


def _months_later(d: date, months: int) -> date:
    """`d` plus whole calendar months, the day clamped to the month's end (30 Nov + 3 = 28 Feb)."""
    index = d.year * 12 + d.month - 1 + months
    year, month = divmod(index, 12)
    month += 1
    return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


def _consecutive(a: date, b: date) -> bool:
    return abs((b - _months_later(a, 3)).days) <= _STEP_TOLERANCE_DAYS


def window(quarters: Sequence[Quarter], end: date) -> tuple[Quarter, ...] | str:
    """The four latest quarters ending on or before `end`, ascending; the last must end on `end`.

    Consecutive means each end falls three calendar months after the previous, within seven days
    (RC20). Two quarters with one end date are `STATED_TWICE`, checked before the window is cut.
    """
    upto = sorted((q for q in quarters if q.end <= end), key=lambda q: q.end)
    if len({q.end for q in upto}) != len(upto):
        return STATED_TWICE
    four = tuple(upto[-4:])
    if len(four) < 4 or four[-1].end != end:
        return QUARTER_MISSING
    if not all(_consecutive(a.end, b.end) for a, b in itertools.pairwise(four)):
        return NOT_CONSECUTIVE
    return four


def trailing_sum(four: Sequence[Quarter]) -> Decimal | str:
    """The exact sum of four quarters; a reason when it cannot be written exactly."""
    if len(four) != 4:
        return QUARTER_MISSING
    if len({q.unit for q in four}) != 1:
        return UNITS
    total = Decimal(0)
    try:
        for q in four:
            if q.value is None:
                return QUARTER_MISSING
            if not q.value.is_finite():
                return NOT_EXACT
            total = _EXACT.add(total, q.value)
    except (Inexact, Overflow, InvalidOperation):
        return NOT_EXACT
    return total


def _operand(x: Figure, none_reason: str = NOT_IN_HANDOFF) -> Decimal | str:
    if x is None:
        return none_reason
    return x


def _usable(x: Decimal) -> bool:
    return x.is_finite()


def _six(value: Decimal) -> Decimal | str:
    try:
        # adding zero turns a negative zero into a positive one
        return _ROUNDED.add(_ROUNDED.quantize(value, _SIX), 0)
    except (InvalidOperation, Overflow):
        return NOT_EXACT


def _quotient(top: Decimal, bottom: Decimal) -> Decimal | str:
    try:
        return _six(_ROUNDED.divide(top, bottom))
    except Overflow:
        return NOT_EXACT


def ratio(numerator: Figure, denominator: Figure) -> Decimal | str:
    top, bottom = _operand(numerator), _operand(denominator)
    if isinstance(top, str):
        return top
    if isinstance(bottom, str):
        return bottom
    if not (_usable(top) and _usable(bottom)):
        return NOT_EXACT
    if bottom <= 0:
        return DENOMINATOR
    return _quotient(top, bottom)


def magnitude(value: Figure) -> Decimal | str:
    x = _operand(value)
    if isinstance(x, str):
        return x
    if not _usable(x):
        return NOT_EXACT
    return x.copy_abs()


def change(figure: Figure, year_earlier: Figure) -> Decimal | str:
    """`figure / year_earlier - 1`."""
    top, bottom = _operand(figure), _operand(year_earlier, NO_YEAR_EARLIER)
    if isinstance(top, str):
        return top
    if isinstance(bottom, str):
        return bottom
    if not (_usable(top) and _usable(bottom)):
        return NOT_EXACT
    if bottom <= 0:
        return DENOMINATOR
    try:
        return _six(_ROUNDED.subtract(_ROUNDED.divide(top, bottom), _ONE))
    except Overflow:
        return NOT_EXACT


def days(balance: Figure, flow: Figure) -> Decimal | str:
    """`balance * 365 / flow`: the period-end balance over the window flow."""
    top, bottom = _operand(balance), _operand(flow)
    if isinstance(top, str):
        return top
    if isinstance(bottom, str):
        return bottom
    if not (_usable(top) and _usable(bottom)):
        return NOT_EXACT
    if bottom <= 0:
        return DENOMINATOR
    try:
        scaled = _ROUNDED.multiply(top, _DAYS)
    except Overflow:
        return NOT_EXACT
    return _quotient(scaled, bottom)
