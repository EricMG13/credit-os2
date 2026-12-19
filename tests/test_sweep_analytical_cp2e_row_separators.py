"""ANALYTICAL-Q-011: a statement row value is accepted as printed, thousands separators too."""

from __future__ import annotations

from decimal import Decimal

import pytest

from deploy_workflow.owners import cp2e

PAGE = (
    "NORTHBRIDGE\nIFRS; consolidated group; USD; amounts in millions; unaudited.\n"
    "CONSOLIDATED INCOME STATEMENT\nPeriod  Q1 2025  Q2 2025  Q3 2025  Q4 2025  FY 2025\n"
    "Reported EBITDA  310.5  320.0  330.2  340.1  1,300.8\n"
    "Reported EBITDA  310.5  320.0  330.2  340.1  1,30.8\n"
    "Reported EBITDA  310.5  320.0  330.2  340.1  13,00.8\n"
    "Cash interest paid  (50.0)  (50.0)  (50.0)  (50.0)  (1,200.5)\n"
)


def _row(quote: str, value: str, key: str = "ebitda"):
    chk = cp2e._Check({"page:1": PAGE}, cp2e.DEFAULT_PERIODS.header, "USD")
    ref = {"source_id": "financial", "locator": "page:1", "quote": quote, "value_text": value}
    return chk.row(ref, key, "earnings.ebitda"), chk.issues


def test_value_with_thousands_separator_is_read_exactly():
    quote = "Reported EBITDA  310.5  320.0  330.2  340.1  1,300.8"
    value, issues = _row(quote, "1,300.8")
    assert issues == []
    assert value == Decimal("1300.8")


def test_parenthesised_value_with_separator_is_negative():
    quote = "Cash interest paid  (50.0)  (50.0)  (50.0)  (50.0)  (1,200.5)"
    value, issues = _row(quote, "(1,200.5)", "interest")
    assert issues == []
    assert value == Decimal("-1200.5")


@pytest.mark.parametrize("bad", ["1,30.8", "13,00.8"])
def test_malformed_separators_are_refused(bad):
    quote = f"Reported EBITDA  310.5  320.0  330.2  340.1  {bad}"
    value, issues = _row(quote, bad)
    assert value is None
    assert issues
