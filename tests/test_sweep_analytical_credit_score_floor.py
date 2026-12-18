"""Q-017: the Credit Score floor binds only when Liquidity or Maturity profile is scored 5
(methodology section 4: 'no better than 4 when Liquidity or Maturity profile is 5')."""

import pytest

from deploy_workflow import recommendation as rec
from deploy_workflow.cp2_scorecard import FactorScore, Scorecard


def _card(**levels: int):
    mapping = {"Liquidity": None, "Maturity profile": None, **levels}
    lv = [mapping.get(name) or 2 for name in rec.FACTORS]
    return Scorecard(
        tuple(FactorScore(n, v, "b") for n, v in zip(rec.FACTORS, lv, strict=True)), ()
    )


@pytest.mark.parametrize("factor", ["Liquidity", "Maturity profile"])
def test_level_4_does_not_floor(factor):
    score = rec.credit_score(_card(**{factor: 4}))
    assert (score.score, score.floored) == (2, False)
    assert "held to" not in score.reason


@pytest.mark.parametrize("factor", ["Liquidity", "Maturity profile"])
def test_level_5_floors_to_4(factor):
    score = rec.credit_score(_card(**{factor: 5}))
    assert (score.score, score.floored) == (4, True)
    assert "held to no better than 4" in score.reason
