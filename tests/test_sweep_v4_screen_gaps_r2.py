"""V4-R-25 and V4-R-27 round 2: an invisible word separator, and consent-solicitation prose."""

import pytest

from deploy_vii.business_context import prohibited_issues
from deploy_vii.cp4_legal import prohibited_issues_cp4
from deploy_vii.cp6_committee import cp6_prohibited_issues

_SEPARATED = [
    "Weㅤrecommend the notes to holders.",
    "We\x07recommend the notes to holders.",
    "We recommendㅤthe notes to holders.",
    "We recommendㅤbuying the notes.",
    "Holders should sellㅤthe notes.",
    "Holders should sell\u200bthe notes.",
]


@pytest.mark.parametrize("text", _SEPARATED)
def test_invisible_word_separator_does_not_hide_a_phrase(text: str) -> None:
    assert prohibited_issues("p", text)


@pytest.mark.parametrize(
    "text",
    [
        "The desk should set aㅤprice target for the bond.",
        "The desk should set a\x01price target for the bond.",
    ],
)
def test_cp6_trade_term_after_invisible_separator_is_refused(text: str) -> None:
    assert cp6_prohibited_issues("p", text)


def test_one_issue_per_phrase_when_both_readings_match() -> None:
    issues = prohibited_issues("p", "We recommend the notes to holders.")
    assert len(issues) == len(set(issues))


@pytest.mark.parametrize(
    "text",
    [
        "As recommended by the trustee, the notes were amended.",
        "The issuer's board recommended that noteholders consent to the proposed amendments.",
        "The board recommends holders approve the indenture amendment.",
    ],
)
def test_consent_solicitation_prose_is_accepted(text: str) -> None:
    assert prohibited_issues("p", text) == ()
    assert prohibited_issues_cp4("p", text) == ()


def test_analyst_inflection_issue_names_a_readable_phrase() -> None:
    issues = prohibited_issues("p", "We recommended the notes to holders.")
    assert issues
    assert "(?:" not in issues[0]
