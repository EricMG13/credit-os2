"""V4-Q-01: CP-1A screen flags imperative, modal and first-person buy/sell/hold and recovery
outcomes (cp-1a SKILL.md L260; F-V4-02), and keeps ordinary prose clean."""

import pytest

from deploy_vii.business_context import prohibited_issues

FLAGGED = [
    "Buy the 2029 notes.",
    "Sell the bonds.",
    "We would sell the bonds.",
    "Investors should hold the notes.",
    "Creditors should hold the loan.",
    "We rate the notes a hold.",
    "Expected recoveries are 40%.",
    "Recovery will be 60% for the term loan.",
]
CLEAN = [
    "The sponsor holds a 40% stake.",
    "a buy-and-build strategy",
    "The sponsor bought the company in 2019.",
    "Holders may sell the notes back to the issuer at 101 upon a change of control.",
    "The issuer would sell the notes at 98 in the tender.",
    "Management will hold an investor call.",
    "The fund holds the term loan.",
]


@pytest.mark.parametrize("text", FLAGGED)
def test_conclusion_is_flagged(text: str) -> None:
    assert prohibited_issues("x", text)


@pytest.mark.parametrize("text", CLEAN)
def test_ordinary_prose_is_clean(text: str) -> None:
    assert prohibited_issues("x", text) == ()
