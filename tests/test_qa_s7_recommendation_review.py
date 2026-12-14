"""S7 answer key AK-32 and AK-33 (D666): the CP-2 Liquidity and Maturity profile scores against
CP-2D's runway and liquidity and CP-3C's maturities. Synthetic fixtures, fictional issuer."""

import logging
from datetime import date
from pathlib import Path

import pytest

from deploy_workflow import cp2_scorecard, method_scripts, recommendation

FIX = Path(__file__).parent / "fixtures" / "qa_root_cause" / "s7"
AS_OF = date(2026, 3, 31)
LOGGER = "deploy_workflow.recommendation_review"
LABEL = "proposed"
REVIEW = "proposed · to review"


_DEFAULTS = {
    "liquidity": 2,
    "maturity": 3,
    "runway": "18.0",
    "liq": "3,550.1",
    "near": "1,000.0",
    "late": "2,000.0",
    "late_date": "2028-03-31",
}


def _handoffs(**overrides: object) -> dict[str, str]:
    v = {**_DEFAULTS, **overrides}
    text = {p: (FIX / f"{p}.md").read_text() for p in ("CP-2", "CP-2D", "CP-3C")}
    return {
        "CP-2": text["CP-2"].format(liquidity=v["liquidity"], maturity=v["maturity"]),
        "CP-2D": text["CP-2D"].format(runway=v["runway"], liquidity=v["liq"]),
        "CP-3C": text["CP-3C"].format(near=v["near"], late=v["late"], late_date=v["late_date"]),
    }


def _review(handoffs: dict[str, str]):
    from deploy_workflow import recommendation_review

    return recommendation_review.review(handoffs, AS_OF)


def test_fixtures_are_read_by_the_real_parsers():
    h = _handoffs(liquidity=2, maturity=1)
    card = cp2_scorecard.parse_scorecard(h["CP-2"])
    assert card is not None
    levels = {f.factor: f.level for f in card.factors}
    assert (levels["Liquidity"], levels["Maturity profile"]) == (2, 1)
    bridge = method_scripts.register_table(h["CP-2D"], "T2E.5")
    runway = method_scripts.register_table(h["CP-2D"], "T2E.6")
    wall = method_scripts.register_table(h["CP-3C"], "T3D.2")
    assert not isinstance(bridge, str) and bridge[1][0][:3] == [
        "Beginning accessible liquidity",
        "3,550.1",
        "GBP m",
    ]
    assert not isinstance(runway, str) and runway[1][0][:2] == ["Months to Empty", "18.0"]
    assert not isinstance(wall, str) and [r[4] for r in wall[1]][:2] == ["2027-09-30", "2028-03-31"]


def test_ak32a_liquidity_good_runway_11_months():
    result = _review(_handoffs(liquidity=2, runway="11"))
    assert result.ran and result.label == REVIEW
    (c,) = result.contradictions
    assert (c.factor, c.level) == ("Liquidity", 2)
    assert "11" in c.figures[1] and "Liquidity" in c.figures[0]


def test_ak32b_maturity_strong_4000_against_3550_1():
    result = _review(_handoffs(maturity=1, near="1,500.0", late="2,500.0"))
    assert result.label == REVIEW
    (c,) = result.contradictions
    assert (c.factor, c.level) == ("Maturity profile", 1)
    assert "4,000.0" in c.figures[0] and "3,550.1" in c.figures[1]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"liquidity": 2, "runway": "12"},  # Good, 12 months: not under 12
        {"liquidity": 3, "runway": "6"},  # Fair with 6 months: not Strong or Good
        {"maturity": 1, "near": "1,000.0", "late": "2,000.0"},  # 3,000 against 3,550.1
        # 25 months out; including it alone would give 5,500 > 3,550.1, so exclusion is tested
        {"maturity": 1, "near": "1,000.0", "late": "4,500.0", "late_date": "2028-04-30"},
    ],
    ids=["good-12", "fair-6", "maturity-3000", "dated-25-months"],
)
def test_ak32c_no_label(kwargs):
    result = _review(_handoffs(**kwargs))
    assert result.ran and result.contradictions == () and result.label == LABEL


@pytest.mark.parametrize("missing", ["CP-2", "CP-2D", "CP-3C"])
def test_ak33_absent_handoff_logs_one_line_and_no_label(missing, caplog):
    h = _handoffs(liquidity=2, runway="11")
    del h[missing]
    with caplog.at_level(logging.DEBUG):
        result = _review(h)
    assert not result.ran and result.contradictions == () and result.label == LABEL
    records = [r for r in caplog.records if r.name == LOGGER]
    assert len(records) == 1 and records[0].levelno == logging.WARNING
    assert "did not run" in records[0].getMessage() and missing in records[0].getMessage()


def test_review_changes_no_score_and_no_recommendation():
    h = _handoffs(liquidity=2, runway="11")
    card = cp2_scorecard.parse_scorecard(h["CP-2"])
    before = recommendation.credit_score(card)
    assert _review(h).label == REVIEW
    assert recommendation.credit_score(cp2_scorecard.parse_scorecard(h["CP-2"])) == before
