"""A compaction charge is None or a finite, non-negative Decimal."""

from decimal import Decimal

import pytest

from deploy_workflow.model.turn import Compaction, TurnError


@pytest.mark.parametrize("usd", ["-1", "-0.0000001", "NaN", "Infinity", "-Infinity"])
def test_a_negative_or_non_finite_charge_is_refused(usd: str) -> None:
    with pytest.raises(TurnError, match="compaction charge"):
        Compaction(kind="complete", usd=Decimal(usd))


@pytest.mark.parametrize("usd", [None, Decimal(0), Decimal("0.0042")])
def test_none_zero_and_positive_charges_are_kept(usd: Decimal | None) -> None:
    assert Compaction(kind="complete", usd=usd).usd == usd
