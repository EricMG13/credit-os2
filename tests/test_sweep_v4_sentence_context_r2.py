"""V4-R-07 round 2 (F-V4-26, S08-cp3-A08): CP-3 ends a sentence at a stop before any space."""

import pytest

from tests.test_sweep_v4_sentence_context import _TALK, _observed_issues

_CASES = [
    ("Price talk is 7.25% area. 2030 notes traded at 98.50 bid.", "2030 notes traded at 98.50 bid"),
    (
        "Price talk is 7.25% area. $500m notes traded at 98.50 bid.",
        "$500m notes traded at 98.50 bid",
    ),
    (
        "Guidance was 7% area. 7.25% notes due 2030 traded at 98.50 bid.",
        "7.25% notes due 2030 traded at 98.50 bid",
    ),
    (
        "Talk on the add-on was 99.00 area.\n- Term Loan B traded at 98.50 bid.",
        "Term Loan B traded at 98.50 bid",
    ),
    (
        "Initial price talk 99.00 area. the notes traded at 98.50 bid.",
        "the notes traded at 98.50 bid",
    ),
]


@pytest.mark.parametrize(("span", "quote"), _CASES)
def test_neighbouring_talk_sentence_is_not_the_quotes_own(span: str, quote: str) -> None:
    assert not any(_TALK in i for i in _observed_issues(span, quote))
