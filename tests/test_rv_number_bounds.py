"""One number bound for the RV reader and the store (C-S4-T5b-M1).

The reader keeps a numeric lexeme as a number only when the store's decoder would accept the
value; any other lexeme stays text exactly as written. Expected values are written by hand.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from rv_book_workbook import Num, build_rv_book

from deploy_vii.inputs import portfolio_export
from deploy_workflow import rv_book
from deploy_workflow.rv_book import RvValue
from react_frontend import market



class Raw(Num):
    """A number cell written with exactly this lexeme, exponent included (`Num` takes none)."""

    @property
    def value(self) -> int | float:
        return 0


PROBES = (
    "10e999",
    "0.1e-999",
    "0.0000e-999",
    "1111111111111111111111111111111111e-39",
    "9" * 34 + ".e999",
)


def _read(lexeme: str) -> RvValue:
    return rv_book._value("Bid", portfolio_export.Cell(lexeme, numeric=True))


def _round_trip(value: RvValue) -> RvValue:
    return market._decode_value(market._encode_value(value))


@pytest.mark.parametrize("lexeme", PROBES)
def test_a_lexeme_the_store_would_refuse_is_kept_as_text_as_written(lexeme: str) -> None:
    value = _read(lexeme)
    assert value == RvValue(lexeme)
    assert _round_trip(value) == value


@pytest.mark.parametrize(
    ("lexeme", "expected"),
    [
        ("1e999", Decimal("1E+999")),
        ("1.7976931348623157e308", Decimal("1.7976931348623157E+308")),
        ("1e-6", Decimal("0.000001")),
    ],
)
def test_a_lexeme_inside_the_bound_stays_a_number(lexeme: str, expected: Decimal) -> None:
    value = _read(lexeme)
    assert value == RvValue(expected)
    assert _round_trip(value) == value


_LEXEME = st.builds(
    lambda sign, whole, frac, exp: f"{sign}{whole}{frac}{exp}",
    st.sampled_from(["", "-", "+"]),
    st.text("0123456789", min_size=1, max_size=36),
    st.one_of(st.just(""), st.text("0123456789", max_size=12).map(lambda d: "." + d)),
    st.one_of(st.just(""), st.integers(-999, 999).map(lambda e: f"e{e}")),
)


@settings(
    max_examples=1000,
    derandomize=True,
    deadline=None,
    suppress_health_check=list(HealthCheck),
)
@given(_LEXEME)
def test_every_accepted_lexeme_round_trips_exactly(lexeme: str) -> None:
    value = _read(lexeme)
    assert _round_trip(value) == value


def test_a_book_holding_such_a_cell_reads_commits_and_stays_readable(tmp_path: Path) -> None:
    from react_frontend.market import Options, RvDesk

    book = build_rv_book(
        tmp_path / "book.xlsx",
        edits={"software": {(0, "Bid"): Raw("10e999"), (1, "Ask"): Raw("0.1e-999")}},
    )
    desk = RvDesk(tmp_path / "root", lambda: datetime(2026, 12, 1, 10, tzinfo=UTC))
    desk.configure(Options(str(book), 60, True))
    desk.refresh_due()
    snapshot = desk.snapshot()
    assert snapshot.book is not None
    status: Any = desk.admin_status()
    assert status["history"]
    with sqlite3.connect(tmp_path / "root" / "_engine" / "market.sqlite") as db:
        assert db.execute("SELECT COUNT(*) FROM tabs").fetchone()[0] > 0
