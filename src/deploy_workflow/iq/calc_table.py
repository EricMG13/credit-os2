"""Bounded Decimal calculations for the registered IQ table operations."""

from __future__ import annotations

from collections.abc import Sequence
from decimal import (
    ROUND_HALF_EVEN,
    Clamped,
    Context,
    Decimal,
    DecimalException,
    DivisionByZero,
    InvalidOperation,
    Overflow,
    Underflow,
    localcontext,
)
from statistics import mean

MAX_ROWS = 500
MAX_COLS = 50
MAX_DIGITS = 38
MAX_OPS = 10_000
MAX_CAGR_EXPONENT = Decimal(100)

# Limit serialized inputs and stored exponents before doing arithmetic on them.
_MAX_LITERAL_LENGTH = 128
_MAX_VALUE_EXPONENT = 999
_INT_LIMIT = 10**MAX_DIGITS
_CONTEXT = Context(
    prec=MAX_DIGITS,
    rounding=ROUND_HALF_EVEN,
    Emin=-999_999,
    Emax=999_999,
    traps=[Clamped, DivisionByZero, InvalidOperation, Overflow, Underflow],
)
_ZERO = Decimal(0)

type _Value = Decimal | int | str
type _Table = list[tuple[Decimal, ...]]

# Required row count and column count. None allows any size within the bounds.
_SHAPES: dict[str, tuple[int | None, int | None]] = {
    "sum": (None, None),
    "diff": (1, 2),
    "ratio": (1, 2),
    "cagr": (1, 2),
    "pct_change": (1, 2),
    "median": (None, 1),
    "weighted_avg": (None, 2),
    "spread_per_turn": (1, 2),
    "ltm": (4, 1),
    "ebitda_bridge": (None, 1),
}


def _decimal(value: _Value) -> Decimal:
    match value:
        case Decimal():
            number = value
        case str() if len(value) <= _MAX_LITERAL_LENGTH:
            number = Decimal(value)
        case int() if not isinstance(value, bool) and -_INT_LIMIT < value < _INT_LIMIT:
            number = Decimal(value)
        case _:
            raise ValueError("Expected a bounded decimal value")
    if not number.is_finite():
        raise ValueError("Decimal values must be finite")
    _, digits, exponent = number.as_tuple()
    if len(digits) > MAX_DIGITS or not isinstance(exponent, int):
        raise ValueError("Decimal value exceeds the digit limit")
    if abs(exponent) > _MAX_VALUE_EXPONENT:
        raise ValueError("Decimal value exceeds the exponent limit")
    return number


def _is_table_sequence(value: object) -> bool:
    return isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray))


def _read_table(operation: str, rows: Sequence[Sequence[_Value]]) -> _Table:
    if operation not in _SHAPES:
        raise ValueError("Unknown calculation operation")
    if not _is_table_sequence(rows) or not 1 <= len(rows) <= MAX_ROWS:
        raise ValueError("Expected a nonempty table within the row limit")
    if any(not _is_table_sequence(row) for row in rows):
        raise ValueError("Expected a sequence of values in each row")
    width = len(rows[0])
    if not 1 <= width <= MAX_COLS or any(len(row) != width for row in rows):
        raise ValueError("Table must be rectangular and within the column limit")
    if len(rows) * width > MAX_OPS:
        raise ValueError("Table exceeds the operation limit")
    height, columns = _SHAPES[operation]
    if (height is not None and len(rows) != height) or (columns is not None and width != columns):
        raise ValueError("Table dimensions do not match the operation")
    return [tuple(_decimal(value) for value in row) for row in rows]


def _pair_value(operation: str, row: tuple[Decimal, ...], exponent: _Value | None) -> Decimal:
    left, right = row
    if operation == "diff":
        return left - right
    if operation == "pct_change":
        return (right - left) / left * 100
    if operation != "cagr":
        return left / right
    if exponent is None:
        raise ValueError("CAGR requires an exponent")
    power = _decimal(exponent)
    if power.copy_abs() > MAX_CAGR_EXPONENT:
        raise ValueError("CAGR exponent exceeds the limit")
    if left <= 0 or right < 0:
        raise ValueError("CAGR needs a positive starting value and a non-negative ending value")
    if right == 0 and power <= 0:
        raise ValueError("CAGR needs a positive exponent when the ending value is zero")
    return (right / left) ** power - 1


def _median(table: _Table) -> Decimal:
    values = sorted(row[0] for row in table)
    middle = len(values) // 2
    if len(values) % 2:
        return values[middle]
    # Mean forms the exact midpoint before the 38-digit rounding step.
    return mean(values[middle - 1 : middle + 1])


def _calculate(operation: str, table: _Table, exponent: _Value | None) -> Decimal:
    if operation in {"diff", "ratio", "cagr", "pct_change", "spread_per_turn"}:
        return _pair_value(operation, table[0], exponent)
    if operation == "weighted_avg":
        return sum((value * weight for value, weight in table), _ZERO) / sum(
            (weight for _, weight in table), _ZERO
        )
    if operation == "median":
        return _median(table)
    return sum((value for row in table for value in row), _ZERO)


def calculate_table(
    operation: str,
    rows: Sequence[Sequence[_Value]],
    *,
    cagr_exponent: _Value | None = None,
) -> Decimal:
    """Calculate one Decimal from a rectangular table.

    Diff and division take one row in operand order. Percent change takes [prior, current]
    and returns a percentage (25 for a 25% rise). CAGR takes [first, last] and returns a
    fraction for an exponent of 1 / years. Weighted average uses [value, weight] rows.
    Median takes one value per row, LTM takes four quarters, and an EBITDA bridge takes a
    starting value followed by signed changes. Sum adds every cell.
    """
    if cagr_exponent is not None and operation != "cagr":
        raise ValueError("An exponent is supported only for CAGR")
    with localcontext(_CONTEXT):
        try:
            table = _read_table(operation, rows)
            result = _calculate(operation, table, cagr_exponent)
        except DecimalException as error:
            raise ValueError("Calculation is undefined or exceeds the decimal range") from error
    if not result.is_finite():
        raise ValueError("Calculation must return a finite decimal")
    return result
