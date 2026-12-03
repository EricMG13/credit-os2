"""V4-Q-01: a recovery figure is prohibited only when about a creditor, claim or instrument."""

import pytest

from deploy_vii.business_context import prohibited_issues

BUSINESS = (
    "Management expects passenger volume recovery will be 95% of 2019 levels by 2026.",
    "Occupancy recovery would be about 80% by year-end, per management.",
    "The company guides that demand recovery will be 3-4% in FY2026.",
)
CREDITOR = (
    "Noteholder recovery would be about 40%.",
    "Creditor recovery will be 60%.",
    "The senior notes recovery will be 60 percent.",
)


@pytest.mark.parametrize("text", BUSINESS)
def test_business_recovery_prose_is_accepted(text: str) -> None:
    assert prohibited_issues("row", text) == ()


@pytest.mark.parametrize("text", CREDITOR)
def test_creditor_recovery_figure_is_still_refused(text: str) -> None:
    assert any("recovery conclusion" in issue for issue in prohibited_issues("row", text))
