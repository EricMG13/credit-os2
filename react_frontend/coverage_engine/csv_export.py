"""Build bounded, formula-safe Coverage CSV downloads."""

import csv
import io
import re
from collections.abc import Iterable, Sequence
from decimal import Decimal
from itertools import chain
from math import isfinite
from typing import Any

MAX_EXPORT_ROWS = 10_000
MAX_EXPORT_BYTES = 8 * 1024 * 1024

_FORMULA_PREFIXES = ("=", "+", "-", "@")
_PLAIN_DECIMAL = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)")


class ExportTooLarge(ValueError):
    """The complete download exceeds the Coverage export budget."""


def _finite_numeric(value: object) -> bool:
    if isinstance(value, Decimal):
        return value.is_finite()
    if isinstance(value, float):
        return isfinite(value)
    if isinstance(value, int):
        return not isinstance(value, bool)
    return isinstance(value, str) and _PLAIN_DECIMAL.fullmatch(value) is not None


def neutralize_csv_cell(value: Any, *, numeric: bool = False) -> str:
    if value is None:
        return ""
    text = str(value)
    if numeric and _finite_numeric(value):
        return text
    stripped = text.lstrip()
    leading = text[: len(text) - len(stripped)]
    if stripped.startswith(_FORMULA_PREFIXES) or "\t" in leading or "\r" in leading:
        return "'" + text
    return text


def build_csv_bytes(
    headers: Sequence[str],
    rows: Iterable[Sequence[Any]],
    *,
    numeric_columns: set[int] | frozenset[int] = frozenset(),
) -> bytes:
    out = bytearray()
    with io.StringIO(newline="") as buf:
        writer = csv.writer(buf, lineterminator="\n")
        # LF is the record terminator, so the default writer leaves bare CR unquoted.
        quoted = csv.writer(buf, lineterminator="\n", quoting=csv.QUOTE_ALL)
        for row_count, row in enumerate(chain((headers,), rows)):
            if row_count > MAX_EXPORT_ROWS:
                raise ExportTooLarge(f"CSV export exceeds {MAX_EXPORT_ROWS} rows.")
            cells = [
                neutralize_csv_cell(value, numeric=row_count > 0 and index in numeric_columns)
                for index, value in enumerate(row)
            ]
            (quoted if any("\r" in cell for cell in cells) else writer).writerow(cells)
            out.extend(buf.getvalue().encode("utf-8"))
            if len(out) > MAX_EXPORT_BYTES:
                raise ExportTooLarge(f"CSV export exceeds {MAX_EXPORT_BYTES} bytes.")
            buf.seek(0)
            buf.truncate(0)
    return bytes(out)
