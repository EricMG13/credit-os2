"""V4-R-22 r3: CP-4 accepts contract mechanics with an action verb, refuses advice."""

import pytest

from deploy_vii.cp4_legal import prohibited_issues_cp4

ACCEPTED = [
    "Holders sell their notes to the Issuer in a tender offer.",
    "Holders must sell to the Issuer at 101% upon a change of control.",
    "Lenders could sell their commitments to an Eligible Assignee.",
    "Lenders might sell their loans to a Disqualified Lender only with consent.",
    "Holders selling notes into the tender receive par.",
    "Creditors buy protection.",
    "Lenders that switch into the incremental facility",
    "The issuer may switch into a fixed rate.",
    "Noteholders must sell their notes in a drag-along.",
    "Holders must sell their notes to the Issuer upon a change of control.",
    "The tender offer is a buy-back of the 2029 notes.",
]
REFUSED = [
    "Switch into the 2029 notes.",
    "The notes look cheap. Switch into the 2031 notes.",
    "Holders should switch out of the term loan.",
    "The notes are a sell.",
    "The bonds are a buy at this price.",
    "Lenders should consider selling the loan.",
    "Investors should buy the notes.",
    "The 2029 notes screen as a buy.",
    "Holders may want to sell",
    "Holders are advised to sell.",
    "We recommend the notes.",
    "We would sell the notes.",
    "Investors should hold the notes.",
]


@pytest.mark.parametrize("text", ACCEPTED)
def test_contract_mechanics_accepted(text: str) -> None:
    assert prohibited_issues_cp4("p", text) == ()


@pytest.mark.parametrize("text", REFUSED)
def test_advice_refused(text: str) -> None:
    issues = prohibited_issues_cp4("p", text)
    assert issues
    assert all("(instrument recommendation)" in i for i in issues)


def test_overweight_refused() -> None:
    assert prohibited_issues_cp4("p", "Bondholders could overweight")
