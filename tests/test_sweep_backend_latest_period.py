"""BACKEND-Q-003: the default (no-period) CP-1 ratio is the latest period on the Coverage axis,
whatever order the module listed its Period table rows in."""

from types import SimpleNamespace

import pytest

from react_frontend.coverage_engine import live_builder, statements

FY = ("FY2024", "2024-01-01", "2024-12-31")
Q4 = ("Q4 2024", "2024-10-01", "2024-12-31")
EARLIER = ("FY2023", "2023-01-01", "2023-12-31")


def _latest(
    rows: list[tuple[str, str, str]], monkeypatch: pytest.MonkeyPatch
) -> tuple[str, list[str]]:
    head = next(iter(statements._PERIOD_TABLES))
    table = (
        head,
        {"headers": ["Period", "Start", "End"], "rows": [{"cells": list(r)} for r in rows]},
    )
    periods, _gaps = statements._periods([table])
    monkeypatch.setattr(
        live_builder,
        "_financial_point",
        lambda _d, _m, period: (
            {"value": period.label, "unit": "x", "origin": "stated", "cohort_key": None},
            {},
        ),
    )
    result = live_builder._financials(SimpleNamespace(periods=periods))
    return result["ratio"]["ebitda"]["value"], list(result["ratios"])


@pytest.mark.parametrize(
    "rows",
    [[EARLIER, FY, Q4], [EARLIER, Q4, FY], [Q4, FY, EARLIER], [FY, EARLIER, Q4]],
)
def test_latest_is_the_quarter_whatever_the_row_order(
    rows: list[tuple[str, str, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    latest, keys = _latest(rows, monkeypatch)
    assert latest == "Q4 2024"
    assert keys[-1].startswith("FQ:") or keys[-1].startswith("Q:")
    assert keys[-2].startswith("FY:2024")
    assert keys[0].startswith("FY:2023")


def test_different_end_quarters_keep_ordinary_order(monkeypatch: pytest.MonkeyPatch) -> None:
    q3 = ("Q3 2024", "2024-07-01", "2024-09-30")
    for rows in ([FY, q3], [q3, FY]):
        latest, _ = _latest(rows, monkeypatch)
        assert latest == "FY2024"
