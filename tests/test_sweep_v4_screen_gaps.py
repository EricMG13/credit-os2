"""V4-R-25 and V4-R-27: CP-1A screens survive invisible characters and recommend inflections."""

import pytest

from deploy_vii.business_context import prohibited_issues
from deploy_vii.cp6_committee import cp6_prohibited_issues

_INVISIBLE = ["͏", "️", "ㅤ", "᠋"]


@pytest.mark.parametrize("ch", _INVISIBLE)
def test_cp6_trade_term_split_by_invisible_character_is_refused(ch: str) -> None:
    text = f"The desk should set a pri{ch}ce target for the bond."
    assert cp6_prohibited_issues("p", text)


@pytest.mark.parametrize("ch", _INVISIBLE)
def test_cp1a_phrase_split_by_invisible_character_is_refused(ch: str) -> None:
    assert prohibited_issues("p", f"We recomm{ch}end buying the notes.")


@pytest.mark.parametrize(
    "text",
    [
        "We recommended the notes to holders.",
        "The analyst recommends the bonds.",
        "Recommending the notes is our view.",
    ],
)
def test_inflected_recommend_is_an_instrument_recommendation(text: str) -> None:
    issues = prohibited_issues("p", text)
    assert issues
    assert "instrument recommendation" in issues[0]


def test_plain_text_with_a_normal_space_is_clean() -> None:
    assert prohibited_issues("p", "Revenue grew while leverage fell.") == ()
    assert cp6_prohibited_issues("p", "Revenue grew while leverage fell.") == ()
