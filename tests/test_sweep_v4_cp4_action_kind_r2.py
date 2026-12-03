"""V4-R-22 r2: CP-4 refuses an instrument action used as advice, accepts contract mechanics."""

import pytest

from deploy_vii.cp4_legal import prohibited_issues_cp4

REFUSED = [
    "Switch into the 2029 notes.",
    "Holders should switch out of the term loan.",
    "The notes are a sell.",
    "The bonds are a buy at this price.",
    "Lenders should consider selling the loan.",
]
ACCEPTED = [
    "Restricted payments permit a share buy-back up to the basket.",
    "Holders may not sell or transfer the notes without consent.",
    "Net proceeds of assets sold must be applied to prepay the term loan.",
    "The indenture was amended as recommended by the trustee.",
]


@pytest.mark.parametrize("text", REFUSED)
def test_advice_refused(text: str) -> None:
    issues = prohibited_issues_cp4("p", text)
    assert issues
    assert all("instrument recommendation" in i for i in issues)


@pytest.mark.parametrize("text", ACCEPTED)
def test_mechanics_accepted(text: str) -> None:
    assert prohibited_issues_cp4("p", text) == ()
