"""A "high yield" / "HY" / "speculative" limit covers BB, B and CCC (ANALYTICAL-Q-045).

Oracle: the `GROUP_WORDS` comment in recommendation.py, "# BB, B and CCC".
"""

import pytest
from test_recommendation import limit_row, reference

from deploy_workflow.recommendation import read_limits


@pytest.mark.parametrize("parameter", ["Max high yield", "Max HY", "Max speculative"])
@pytest.mark.parametrize("bucket", ["BB", "B", "CCC"])
def test_group_limit_is_breached_for_every_high_yield_bucket(parameter: str, bucket: str) -> None:
    row = limit_row("Rating", parameter, "≤ 7.5% NAV", "-1.00%", "Breach")
    [reading] = read_limits(reference("clo", row), sector=None, rating_bucket=bucket, price=None)
    assert reading.outcome == "breached"


@pytest.mark.parametrize("parameter", ["Max high yield", "Max HY", "Max speculative"])
def test_group_limit_does_not_apply_to_investment_grade(parameter: str) -> None:
    row = limit_row("Rating", parameter, "≤ 7.5% NAV", "-1.00%", "Breach")
    [reading] = read_limits(reference("clo", row), sector=None, rating_bucket="IG", price=None)
    assert reading.outcome == "does_not_apply"
