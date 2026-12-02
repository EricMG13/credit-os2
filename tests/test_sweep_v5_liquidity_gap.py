"""V5-Q19: a not-known liquidity fact is a gap point (no value), never zero (AGENTS.md)."""

from __future__ import annotations

from deploy_vii.contracts import Fact
from deploy_vii.liquidity_series import GAP_UNBOUND, cp2d_chart_series
from tests.test_chart_series_review import cp2d


def test_a_missing_cr2_step_is_a_gap_point_never_zero() -> None:
    view = cp2d()
    missing = {"status": "missing", "amount": None, "limitation": "Not disclosed in the source."}
    facts = tuple(
        Fact.model_validate(f.model_copy(update=missing).model_dump())
        if f.fact_id == "T2E.3.r06"
        else f
        for f in view.facts
    )
    (item,) = cp2d_chart_series(view.model_copy(update={"facts": facts}))
    points = {p.fact_id: p for p in item.points}
    assert points["T2E.3.r06"].value is None
    assert points["T2E.3.r06"].shown == GAP_UNBOUND == "∅ G#"
    assert points["T2E.3.r05"].value is not None
