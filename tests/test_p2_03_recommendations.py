"""P2-03 score boundaries, proposal ranges, mandate overlays and action-bias labels."""

from dataclasses import replace
from decimal import Decimal

import pytest

from deploy_workflow.cp2_scorecard import FACTORS, FactorScore, Scorecard
from deploy_workflow.iq.direction import normalize_action_bias
from deploy_workflow.recommendation import (
    LimitReading,
    Outcome,
    apply_mandate_cap,
    cohort_instrument_proposal,
    credit_score_summary,
)
from deploy_workflow.reference_portfolios import Limit
from deploy_workflow.valuation_engine import (
    CohortProposalDto,
    CreditScoreSummaryDto,
    ScoreStatus,
    ValuationBand,
    ValuationResultDto,
)


def _scorecard(
    levels: list[int], *, liquidity: int | None = None, maturity: int | None = None
) -> Scorecard:
    core = {"Liquidity": liquidity, "Maturity profile": maturity}
    other = iter(levels)
    return Scorecard(
        tuple(
            FactorScore(name, core[name] if name in core else next(other, None), "Fixture basis")
            for name in FACTORS
        ),
        (),
    )


@pytest.mark.parametrize(
    ("other_count", "liquidity", "maturity", "status", "missing"),
    [
        (6, 3, None, "Not Scored", ("Maturity profile",)),
        (8, None, None, "Provisional", ("Liquidity", "Maturity profile")),
        (9, 3, 3, "Provisional", ()),
        (10, 3, 3, "Full", ()),
        (11, None, 3, "Provisional", ("Liquidity",)),
        (11, 3, None, "Provisional", ("Maturity profile",)),
        (15, 3, 3, "Full", ()),
    ],
)
def test_score_eligibility_at_the_count_and_core_boundaries(
    other_count: int,
    liquidity: int | None,
    maturity: int | None,
    status: str,
    missing: tuple[str, ...],
) -> None:
    scorecard = _scorecard([3] * other_count, liquidity=liquidity, maturity=maturity)
    result = credit_score_summary(scorecard)
    assert result.status == status
    assert result.scored_count == other_count + (liquidity is not None) + (maturity is not None)
    assert result.total_factors == 17
    assert result.liquidity_scored is (liquidity is not None)
    assert result.maturity_scored is (maturity is not None)
    expected = None if status == "Not Scored" else Decimal("3.00")
    assert result.composite_score == expected
    assert result.missing_core_factors == missing
    assert result.risk_floor_applied is False


@pytest.mark.parametrize(
    ("liquidity", "maturity", "expected", "floored", "call"),
    [
        (4, None, "2.25", False, "Hold"),
        (None, 4, "2.25", False, "Hold"),
        (5, None, "4.00", True, "Sell"),
        (None, 5, "4.00", True, "Sell"),
    ],
)
def test_risk_floor_requires_a_level_five_core_factor(
    liquidity: int | None, maturity: int | None, expected: str, floored: bool, call: str
) -> None:
    summary = credit_score_summary(_scorecard([2] * 7, liquidity=liquidity, maturity=maturity))
    assert summary.status == "Provisional"
    assert str(summary.composite_score) == expected
    assert summary.risk_floor_applied is floored
    valued = ValuationResultDto("loan", "Fair")
    assert cohort_instrument_proposal(summary, valued).uncapped_call == call


@pytest.mark.parametrize(
    ("other_levels", "floored"),
    [
        ([3] * 2 + [4] * 5, True),  # 31 / 8 = 3.875, displayed as 3.88 without the floor.
        ([3] + [4] * 6, False),  # 32 / 8 = 4.00, already at the floor.
    ],
)
def test_risk_floor_compares_the_exact_mean(other_levels: list[int], floored: bool) -> None:
    summary = credit_score_summary(_scorecard(other_levels, liquidity=5))
    assert str(summary.composite_score) == "4.00"
    assert summary.risk_floor_applied is floored


@pytest.mark.parametrize(
    ("levels", "mean", "call"),
    [([2] * 14 + [3] * 2, "2.13", "Buy"), ([2] * 4 + [3] * 4, "2.50", "Hold")],
)
def test_exact_half_rounds_toward_the_weaker_level(levels: list[int], mean: str, call: str) -> None:
    # The first case has 16 scored factors totaling 34, including the one scored core factor.
    summary = credit_score_summary(_scorecard(levels[1:], liquidity=levels[0]))
    assert str(summary.composite_score) == mean
    proposal = cohort_instrument_proposal(summary, ValuationResultDto("loan", "Cheap"))
    assert proposal.uncapped_call == call


@pytest.mark.parametrize(
    ("tight", "wide", "call"),
    [
        ("Fair", None, "Hold"),
        ("Fair", "Cheap", "Hold to Buy"),
        ("Cheap", "Fair", "Buy to Hold"),
        ("Cheap", "Very Cheap", "Buy"),
        ("Very Rich", "Fair", "Sell to Hold"),
        ("Withheld", None, "Withheld"),
        ("Fair", "Withheld", "Withheld"),
    ],
)
def test_proposal_preserves_endpoint_order_and_metadata(
    tight: ValuationBand, wide: ValuationBand | None, call: str
) -> None:
    summary = credit_score_summary(_scorecard([2] * 8))
    valued = ValuationResultDto("loan", tight, wide_band=wide, indicative_badge="Indicative (Talk)")
    assert cohort_instrument_proposal(summary, valued) == CohortProposalDto(
        instrument_id="loan",
        uncapped_call=call,
        credit_score=summary,
        valuation=valued,
        provisional=True,
        indicative_badge="Indicative (Talk)",
    )


@pytest.mark.parametrize(
    ("status", "composite"), [("Not Scored", Decimal(2)), ("Provisional", None)]
)
def test_unavailable_score_withholds_the_proposal(
    status: ScoreStatus, composite: Decimal | None
) -> None:
    summary = CreditScoreSummaryDto(
        status=status,
        scored_count=7,
        composite_score=composite,
        liquidity_scored=False,
        maturity_scored=False,
    )
    result = cohort_instrument_proposal(summary, ValuationResultDto("loan", "Cheap"))
    assert result.uncapped_call == "Withheld"


def _limit_reading(outcome: Outcome, reason: str) -> LimitReading:
    limit = Limit("limits.csv", 2, "Sector", "Technology", "", "", "", "", "", "")
    return LimitReading(limit, outcome, reason)


@pytest.mark.parametrize("call", ["Buy", "Hold to Buy", "Buy to Hold"])
def test_mandate_cap_keeps_the_original_call_and_only_uses_breaches(call: str) -> None:
    proposal = CohortProposalDto(
        instrument_id="loan",
        uncapped_call=call,
        credit_score=credit_score_summary(_scorecard([2] * 8)),
        valuation=ValuationResultDto("loan", "Cheap"),
        provisional=True,
        indicative_badge="Indicative (n=4)",
    )
    within = _limit_reading("within", "Sector limits are within range.")
    rating = _limit_reading("breached", "Rating concentration limit breached.")
    price = _limit_reading("breached", "Price floor breached.")
    blank = _limit_reading("breached", "")
    whitespace = _limit_reading("breached", "  ")
    assert apply_mandate_cap(proposal, [within]) == proposal
    assert apply_mandate_cap(proposal, [rating, blank, within, whitespace, price]) == replace(
        proposal,
        mandate_adjusted_call="Hold",
        mandate_cap_reason="Rating concentration limit breached. Price floor breached.",
    )
    assert apply_mandate_cap(proposal, [blank, whitespace]).mandate_adjusted_call == "Hold"
    hold = replace(proposal, uncapped_call="Hold to Sell")
    assert apply_mandate_cap(hold, [rating]) == hold


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("add / INCREASE", "Overweight"),
        ("Add Exposure", "Overweight"),
        ("Modest  OW", "Modest OW"),
        ("Starter Position", "Marketweight"),
        ("Core Hold", "Marketweight"),
        ("MW", "Marketweight"),
        ("reduce/ trim", "Underweight"),
        ("Exit", "Underweight"),
        ("SELL", "Sell"),
        ("Watchlist", "Unclassified"),
        ("Requires More Work", "Unclassified"),
        ("Unspecified", "Unclassified"),
        ("constructor", "Unclassified"),
        (None, "Unclassified"),
    ],
)
def test_normalize_action_bias(raw: str | None, expected: str) -> None:
    assert normalize_action_bias(raw) == expected
