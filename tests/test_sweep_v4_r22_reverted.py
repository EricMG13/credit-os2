"""V4-R-22 reverted (owner D78): CP-4's screen is main's and refuses every instrument action."""

import pytest

from deploy_vii.cp4_legal import prohibited_issues_cp4

REFUSED = [
    "We'd sell the notes.",
    "I'd buy the 2029 notes.",
    "Investors may wish to sell the notes.",
    "We would rather buy the secured notes than the unsecured notes.",
    "The 2029 notes look like a buy.",
    "Buying the 2029 notes at this price is attractive.",
    "We've recommended the notes.",
    "We are currently recommending the notes.",
    "Switch into the 2029 notes.",
    "We must sell the notes.",
]


@pytest.mark.parametrize("text", REFUSED)
def test_cp4_refuses_instrument_advice(text: str) -> None:
    assert prohibited_issues_cp4("p", text)
