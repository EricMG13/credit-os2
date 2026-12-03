"""Answer key for the Library's secured-leverage figure (T5, K5c; O-18 revised, Q7b).

Expected dicts are literals written from the spec and the Northbridge CP-1 handoff
(proof/handoffs/CP-1.md lines 186 and 203), not produced by the code under test.
Sections are hand-built in the shape `coverage_typed._tables` reads.
"""

from __future__ import annotations

from typing import Any

from deploy_workflow.owners.cpos_launch_tables import COVERAGE_COLUMNS, COVERAGE_HEADING
from react_frontend.library_cards import secured_leverage

NORTHBRIDGE_GAP = "Not supplied: debt stack gives cumulative leverage by instrument"
NORTHBRIDGE_REASON = "debt stack gives cumulative leverage by instrument"


def _row(field: str, period: str, value: str, line: int, unit: str = "x") -> dict[str, Any]:
    return {"cells": [field, period, value, unit, "Debt stack table"], "line": line}


def _sections(*rows: dict[str, Any]) -> list[dict[str, Any]]:
    table = {"type": "table", "headers": list(COVERAGE_COLUMNS), "rows": list(rows)}
    return [{"heading": COVERAGE_HEADING, "level": 3, "blocks": [table]}]


# K5c amendment 2 2026-12-02 (source line)
def test_northbridge_both_periods_stated_gap_returns_gap_with_reason() -> None:
    sections = _sections(
        _row("secured leverage", "FY2023", NORTHBRIDGE_GAP, 186),
        _row("secured leverage", "FY2024", NORTHBRIDGE_GAP, 203),
    )
    assert secured_leverage(sections) == {
        "key": "secured_leverage",
        "period": "FY2024",
        "line": 203,
        "unit": "x",
        "gap": NORTHBRIDGE_REASON,
    }


# K5c amendment 2 2026-12-02 (source line)
def test_two_supplied_periods_give_value_prior_and_exact_decimal_change() -> None:
    sections = _sections(
        _row("secured leverage", "FY2023", "4.10", 10),
        _row("secured leverage", "FY2024", "3.50", 20),
    )
    assert secured_leverage(sections) == {
        "key": "secured_leverage",
        "value": "3.50",
        "unit": "x",
        "period": "FY2024",
        "line": 20,
        "prior": {"value": "4.10", "period": "FY2023"},
        "change": "-0.60",
    }


# K5c amendment 2 2026-12-02 (source line)
def test_period_order_not_row_order_picks_current_and_prior() -> None:
    sections = _sections(
        _row("secured leverage", "FY2024", "3.50", 20),
        _row("secured leverage", "FY2023", "4.10", 10),
    )
    result = secured_leverage(sections)
    assert result is not None
    assert result["period"] == "FY2024"
    assert result["prior"] == {"value": "4.10", "period": "FY2023"}
    assert result["change"] == "-0.60"
    assert result["line"] == 20


# K5c amendment 2 2026-12-02 (source line)
def test_only_current_period_has_no_prior_and_no_change() -> None:
    sections = _sections(_row("secured leverage", "FY2024", "3.50", 20))
    assert secured_leverage(sections) == {
        "key": "secured_leverage",
        "value": "3.50",
        "unit": "x",
        "period": "FY2024",
        "line": 20,
    }


# K5c amendment 2 2026-12-02 (source line)
def test_current_gap_with_supplied_prior_returns_the_gap_not_a_zero() -> None:
    sections = _sections(
        _row("secured leverage", "FY2023", "4.10", 10),
        _row("secured leverage", "FY2024", NORTHBRIDGE_GAP, 20),
    )
    assert secured_leverage(sections) == {
        "key": "secured_leverage",
        "period": "FY2024",
        "line": 20,
        "unit": "x",
        "gap": NORTHBRIDGE_REASON,
    }


def test_no_coverage_data_section_is_none() -> None:
    other = [{"heading": "Findings", "level": 2, "blocks": []}]
    assert secured_leverage(other) is None
    assert secured_leverage([]) is None


# K5c amendment 2026-12-02 (T5a-1 review): an unreadable table is an explicit gap, not None.
def test_table_not_in_its_shape_is_an_explicit_gap() -> None:
    wrong_headers = [
        {
            "heading": COVERAGE_HEADING,
            "level": 3,
            "blocks": [
                {
                    "type": "table",
                    "headers": ["Field", "Period", "Value"],
                    "rows": [{"cells": ["secured leverage", "FY2024", "3.50"], "line": 5}],
                }
            ],
        }
    ]
    assert secured_leverage(wrong_headers) == {
        "key": "secured_leverage",
        "period": None,
        "unit": None,
        "gap": "the Coverage data table is not in its shape",
    }
    short_row = _sections({"cells": ["secured leverage", "FY2024", "3.50"], "line": 5})
    assert secured_leverage(short_row) == {
        "key": "secured_leverage",
        "period": None,
        "unit": None,
        "gap": "line 5 is not in its shape",
    }


def test_no_secured_leverage_row_is_none() -> None:
    sections = _sections(_row("gross leverage", "FY2024", "3.75", 7))
    assert secured_leverage(sections) is None


# K5c amendment 2 2026-12-02 (source line)
def test_qualified_row_is_ignored() -> None:
    # coverage_typed.split_name admits any "<field> (<qualifier>)" whose base is a CP-1 field, so
    # "secured leverage (Term Loan B)" reads as base "secured leverage" with a qualifier.
    sections = _sections(
        _row("secured leverage (Term Loan B)", "FY2024", "9.99", 30),
        _row("secured leverage", "FY2023", "4.10", 10),
        _row("secured leverage", "FY2024", "3.50", 20),
    )
    assert secured_leverage(sections) == {
        "key": "secured_leverage",
        "value": "3.50",
        "unit": "x",
        "period": "FY2024",
        "line": 20,
        "prior": {"value": "4.10", "period": "FY2023"},
        "change": "-0.60",
    }
    only_qualified = _sections(_row("secured leverage (Term Loan B)", "FY2024", "9.99", 30))
    assert secured_leverage(only_qualified) is None


# K5c amendment 2 2026-12-02 (source line)
def test_prior_gap_with_supplied_current_has_no_prior_and_no_change() -> None:
    # Missing is never zero: a stated-gap prior is not a prior value, so no change is drawn.
    sections = _sections(
        _row("secured leverage", "FY2023", NORTHBRIDGE_GAP, 10),
        _row("secured leverage", "FY2024", "3.50", 20),
    )
    assert secured_leverage(sections) == {
        "key": "secured_leverage",
        "value": "3.50",
        "unit": "x",
        "period": "FY2024",
        "line": 20,
    }


# K5c amendment 2026-12-02 (T5a-1 review): current is the latest reported period, never a forecast.
# K5c amendment 2 2026-12-02 (source line)
def test_forecast_period_is_not_current() -> None:
    sections = _sections(
        _row("secured leverage", "FY2023", "4.10", 10),
        _row("secured leverage", "FY2024", "3.50", 20),
        _row("secured leverage", "FY2025E", "3.00", 30),
    )
    assert secured_leverage(sections) == {
        "key": "secured_leverage",
        "value": "3.50",
        "unit": "x",
        "period": "FY2024",
        "line": 20,
        "prior": {"value": "4.10", "period": "FY2023"},
        "change": "-0.60",
    }


# K5c amendment 2026-12-02 (T5a-1 review): no arithmetic across units; no prior drawn.
# K5c amendment 2 2026-12-02 (source line)
def test_prior_in_a_different_unit_is_not_drawn() -> None:
    sections = _sections(
        _row("secured leverage", "FY2023", "4.10", 10, unit="%"),
        _row("secured leverage", "FY2024", "3.50", 20, unit="x"),
    )
    assert secured_leverage(sections) == {
        "key": "secured_leverage",
        "value": "3.50",
        "unit": "x",
        "period": "FY2024",
        "line": 20,
    }


# K5c amendment 2026-12-02 (T5a-1 review): a figure that cannot be placed is an explicit gap.
def test_unplaceable_period_is_an_explicit_gap() -> None:
    sections = _sections(
        _row("secured leverage", "FY2024", "3.50", 20),
        _row("secured leverage", "soon", "3.00", 30),
    )
    assert secured_leverage(sections) == {
        "key": "secured_leverage",
        "period": None,
        "unit": "x",
        "gap": "periods cannot be ordered: soon",
    }


# K5c amendment 2026-12-02 (T5a-1 review): two rows for one period is an explicit gap.
def test_duplicate_period_is_an_explicit_gap() -> None:
    sections = _sections(
        _row("secured leverage", "FY2024", "3.50", 20),
        _row("secured leverage", "FY2024", "3.40", 30),
    )
    assert secured_leverage(sections) == {
        "key": "secured_leverage",
        "period": None,
        "unit": "x",
        "gap": "two rows for FY2024",
    }


# K5c amendment 2026-12-02 (T5a-1 review): only forecast rows leave no reported period.
def test_no_reported_period_is_an_explicit_gap() -> None:
    sections = _sections(_row("secured leverage", "FY2025E", "3.00", 30))
    assert secured_leverage(sections) == {
        "key": "secured_leverage",
        "period": None,
        "unit": "x",
        "gap": "no reported period",
    }


# K5c amendment 2026-12-02 (T5a-1 re-review N1): mixed period forms are never ordered by guess.
def test_fiscal_and_dated_reported_periods_are_an_explicit_gap() -> None:
    sections = _sections(
        _row("secured leverage", "FY2024", "3.50", 20),
        _row("secured leverage", "2025-06-30", "3.20", 30),
    )
    assert secured_leverage(sections) == {
        "key": "secured_leverage",
        "period": None,
        "unit": "x",
        "gap": "reported periods mix dated and fiscal-labelled forms",
    }


# K5c amendment 2026-12-02 (T5a-1 re-review N1): the same gap whichever form comes first.
def test_dated_and_fiscal_reported_periods_are_an_explicit_gap() -> None:
    sections = _sections(
        _row("secured leverage", "2024-12-31", "3.50", 20),
        _row("secured leverage", "FY2024", "3.20", 30),
    )
    assert secured_leverage(sections) == {
        "key": "secured_leverage",
        "period": None,
        "unit": "x",
        "gap": "reported periods mix dated and fiscal-labelled forms",
    }
