"""V5-Q20: CP-4C chart series refuse mixed currencies and a known equity recovery."""

from __future__ import annotations

from decimal import Decimal

import pytest

from deploy_vii.contracts import Fact
from deploy_vii.restructuring_series import cp4c_chart_series
from tests.test_chart_series_review import cp4c_repeats, text_fact

BASE = cp4c_repeats(("Base", "Down"), ("Notes", "Loan"))


def test_amounts_in_usd_and_eur_are_refused() -> None:
    facts = tuple(
        f.model_copy(update={"currency": "EUR"}) if f.fact_id == "T4E.3.s2.ev" else f
        for f in BASE.facts
    )
    with pytest.raises(ValueError, match="^CP-4C amounts state more than one currency$"):
        cp4c_chart_series(BASE.model_copy(update={"facts": facts}))


def test_a_known_equity_recovery_is_refused() -> None:
    recovery = Fact(
        fact_id="T4E.5.s1eq.recovery", label="Recovery", table_id="T4E.5", row_id="s1eq",
        field="recovery", amount=Decimal(10), unit="PERCENT", period="2025-06-30",
    )  # fmt: skip
    extra = (text_fact("T4E.2.eq.name", "Equity"), text_fact("T4E.2.eq.kind", "equity"), recovery)
    view = BASE.model_copy(update={"facts": (*BASE.facts, *extra)})
    with pytest.raises(
        ValueError, match="^CP-4C equity recovery is not n.m.: T4E.5.s1eq.recovery$"
    ):
        cp4c_chart_series(view)
