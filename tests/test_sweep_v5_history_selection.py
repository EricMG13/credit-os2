"""statement_history same-date selection and dimension checks (V5-Q18, test strength).

Scope: `_select` and `_dimensions` on real cells of the synthetic Northbridge case.
Expected values are written by hand.
"""

from decimal import Decimal

import pytest
from test_statement_history_undated import _review

from deploy_vii.statement_history import _dimensions, _select, statement_history


def _cash_cells():
    pack, review = _review()
    report = statement_history(pack, review, "consolidated")
    cell = next(
        c
        for c in report.source.cells
        if c.item_id == "cash_and_equivalents" and c.normalized_amount is not None
    )
    return cell


def test_two_disagreeing_same_date_amounts_block_selection():
    a = _cash_cells().model_copy(update={"normalized_amount": Decimal(60), "status": "known"})
    b = a.model_copy(update={"normalized_amount": Decimal(50)})
    out = _select([a, b])
    assert out.value is None
    assert out.reason == "COMPONENT_MISSING"


def test_a_conflicting_cell_blocks_even_beside_a_known_figure():
    known = _cash_cells().model_copy(update={"normalized_amount": Decimal(100), "status": "known"})
    conflict = known.model_copy(
        update={"normalized_amount": None, "source_amount": None, "status": "conflicting"}
    )
    out = _select([known, conflict])
    assert out.value is None
    assert out.reason == "COMPONENT_MISSING"
    assert _select([known]).value == Decimal(100)


def test_an_item_in_two_currencies_across_periods_is_refused():
    usd = _cash_cells().model_copy(update={"currency": "USD", "period_id": "p1"})
    eur = usd.model_copy(update={"currency": "EUR", "period_id": "p2"})
    with pytest.raises(ValueError, match="Statement dimensions vary"):
        _dimensions(("T4.6", "cash_and_equivalents"), {"p1": usd, "p2": eur})
    assert _dimensions(("T4.6", "x"), {"p1": usd})[2] == "USD"
