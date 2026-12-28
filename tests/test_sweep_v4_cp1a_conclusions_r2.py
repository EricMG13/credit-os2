"""V4-Q-01 round 2: ordinary prose that round 1's sentence patterns wrongly flagged stays clean."""

import pytest

from deploy_vii.business_context import prohibited_issues

CLEAN = [
    "Sell-side analysts expect the notes to tighten.",
    "Sell-down of the term loan completed in May.",
    "Buy-back of the notes was funded from cash.",
    "Hold Co issued notes in 2021.",
    "Hold periods for the loans are five years.",
    "Switch into a revolving facility was approved by lenders.",
    "Lenders would hold a first lien on all assets.",
    "Holders will hold the notes to maturity under the lock-up.",
    "Creditors would hold claims against the guarantors.",
    "Investors to hold the notes in book-entry form only.",
    "We will hold the call with lenders next week.",
    "Bondholders would sell the notes back under the put at 101.",
    "Recovery will be driven by asset sales and the bonds' security package.",
    "Recovery would be determined by the court.",
    "The recovery would be uncertain given the notes' subordination.",
]


@pytest.mark.parametrize("text", CLEAN)
def test_ordinary_prose_is_clean(text: str) -> None:
    assert prohibited_issues("x", text) == ()
