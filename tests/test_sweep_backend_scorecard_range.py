"""BACKEND-Q-021: only scorecard scores 1 to 5 enter a factor mean (react_frontend coverage engine)."""

from __future__ import annotations

from decimal import Decimal

from react_frontend.coverage_engine import analytics as an


def test_scores_outside_one_to_five_are_excluded_from_the_factor_mean() -> None:
    scores = [(name, {"a": value}) for name, value in zip("wxyzuv", (1, 5, 6, 3, 0, -1))]
    mean = an.scorecard_factor_means(scores, factor_keys=("a",))["a"]
    assert (mean.scored, mean.total) == (3, 6)  # 6, 0 and -1 are not scores
    assert mean.value == Decimal("3.00") and mean.exact_fraction == {
        "exactNumerator": "3",
        "exactDenominator": "1",
    }


def test_a_six_cannot_lift_a_cohort_over_the_three_issuer_floor() -> None:
    scores = [("i", {"a": 1}), ("j", {"a": 5}), ("k", {"a": 6})]
    mean = an.scorecard_factor_means(scores, factor_keys=("a",))["a"]
    assert mean.scored == 2 and mean.value is None and mean.exact_fraction is None
