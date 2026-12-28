"""V4-Q-05: phrase screens see through whitespace runs, newlines, NBSP and format characters."""

import pytest

from deploy_vii.business_context import prohibited_issues
from deploy_vii.cp3_relative_value import _level_issues
from deploy_vii.cp4_legal import python_owned_issues
from deploy_vii.cp6_committee import cp6_prohibited_issues

ZWSP = chr(0x200B)
SHY = chr(0x00AD)
NBHY = chr(0x2011)
NBSP = chr(0x00A0)


@pytest.mark.parametrize(
    "text",
    [
        "top  quartile",
        "expected\nrecovery",
        "peer\tranking",
        f"we rec{ZWSP}ommend",
        f"over{SHY}weight",
        f"best{NBHY}in{NBHY}class",
        f"top{NBSP}quartile",
    ],
)
def test_prohibited_issues_see_through_evasion(text: str) -> None:
    assert len(prohibited_issues("p", text)) >= 1


@pytest.mark.parametrize("text", ["trades  at", "trades at", "trades\nat", f"trades{NBSP}at"])
def test_cp3_level_screen(text: str) -> None:
    assert len(_level_issues("w", text)) >= 1


@pytest.mark.parametrize(
    "text", ["position  size", "target price", "price\ntarget", "Switch  into"]
)
def test_cp6_screen(text: str) -> None:
    assert len(cp6_prohibited_issues("p", text)) >= 1


@pytest.mark.parametrize("text", ["is in  compliance", "is in compliance", "is in\ncompliance"])
def test_cp4_python_owned(text: str) -> None:
    assert len(python_owned_issues("p", text)) >= 1


@pytest.mark.parametrize(
    "text",
    [
        "The sponsor holds a 40% stake.",
        "a buy-and-build strategy",
        "Revenue grew 5% in FY2024.",
        "the issuer's top line",
        f"top{ZWSP} line of the {SHY}issuer",
    ],
)
def test_clean_text_stays_clean(text: str) -> None:
    assert prohibited_issues("p", text) == ()
    assert _level_issues("w", text) == []
    assert python_owned_issues("p", text) == ()


def test_issue_quotes_canonical_phrase() -> None:
    assert prohibited_issues("p", "top  quartile") == (
        'p: prohibited conclusion (peer ranking): "top quartile"',
    )
