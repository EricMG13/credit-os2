"""Owner-approved D-W3-05 comparisons for native latest-period alerts."""

import json

import pytest
from test_screens_v2_evaluator_answer_key import _v2_screen

from react_frontend.coverage_engine.screens_v2_eval import _notes, _state

ISSUER = "id:northbridge"
FIELD = "cp1.ratio.net_lev"
SCREEN = _v2_screen(
    {"kind": "all"},
    notify={
        "membership": False,
        "levels": [{"field": FIELD, "op": "above", "level": "5.0"}],
        "news": False,
    },
)


def _publication(
    period: str,
    value: str,
    cohort: tuple[str | None, str] = ("consolidated", "USD"),
    *,
    screen: dict = SCREEN,
    tranche: str = "figi:NB-01",
) -> dict:
    kind, _, quarter = period.partition(":")
    basis, currency = cohort
    ratio = {
        "value": value,
        "unit": "x",
        "cohort_key": [kind, quarter, basis, "multiple", currency] if basis else None,
    }
    row = {
        "key": ISSUER,
        "name": "Northbridge Holdings",
        "runState": "Delivered",
        "ratios": {period: {"net_debt_to_ebitda": ratio}},
        "tranches": [{"key": tranche}],
    }
    # Exercise the same JSON boundary as a persisted evaluation baseline.
    return json.loads(json.dumps(_state(screen, (row,), {}, None)))


@pytest.mark.parametrize(
    ("earlier", "later"),
    (("FY:2024-Q4", "FY:2025-Q4"), ("FQ:2024-Q4", "FQ:2025-Q1")),
)
@pytest.mark.parametrize("sub_view", ("issuers", "instruments"))
def test_comparable_latest_period_crossing_notifies_once(
    earlier: str, later: str, sub_view: str
) -> None:
    screen = {**SCREEN, "subView": sub_view}
    first = _publication(earlier, "4.8", screen=screen)
    next_run = _publication(later, "5.4", screen=screen)

    assert list(_notes(screen, next_run, first, {})) == [
        {
            "kind": "level",
            "issuer": ISSUER,
            "issuerName": "Northbridge Holdings",
            "message": f"{FIELD} 5.4x, crossed above 5.0x",
        }
    ]
    assert list(_notes(screen, next_run, next_run, {})) == []


def test_issuer_ratio_crossing_survives_instrument_replacement() -> None:
    screen = {**SCREEN, "subView": "instruments"}
    first = _publication("FY:2024-Q4", "4.8", screen=screen)
    next_run = _publication("FY:2025-Q4", "5.4", screen=screen, tranche="figi:NB-02")

    assert list(_notes(screen, next_run, first, {})) == [
        {
            "kind": "level",
            "issuer": ISSUER,
            "issuerName": "Northbridge Holdings",
            "message": f"{FIELD} 5.4x, crossed above 5.0x",
        }
    ]
    assert list(_notes(screen, next_run, next_run, {})) == []


@pytest.mark.parametrize(
    ("later", "basis", "currency"),
    (
        ("LTM:2025-Q4", "consolidated", "USD"),
        ("FY:2023-Q4", "consolidated", "USD"),
        ("FY:2025-Q4", "parent-only", "USD"),
        ("FY:2025-Q4", "consolidated", "EUR"),
        ("FY:2025-Q4", None, "USD"),
    ),
)
def test_crossings_across_incomparable_periods_are_suppressed(
    later: str, basis: str | None, currency: str
) -> None:
    first = _publication("FY:2024-Q4", "4.8")
    next_run = _publication(later, "5.4", (basis, currency))

    assert list(_notes(SCREEN, next_run, first, {})) == []


def test_earlier_baseline_without_basis_still_alerts_within_its_period() -> None:
    first = _publication("FY:2024-Q4", "4.8", (None, "USD"))
    later_same = _publication("FY:2024-Q4", "5.4")
    later_new = _publication("FY:2025-Q4", "5.4")

    assert len(list(_notes(SCREEN, later_same, first, {}))) == 1
    assert list(_notes(SCREEN, later_new, first, {})) == []
