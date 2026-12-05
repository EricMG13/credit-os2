"""CP-8 analyst text: the prohibited-conclusion guard holds against whitespace and Cf variants."""

import pytest

from deploy_workflow.owners import cp8


def _found(text: str) -> list[str]:
    checker = object.__new__(cp8._Checker)  # `_text` reads only `found`; no seam replaced
    checker.found = []
    checker._text("x", text)
    return checker.found


@pytest.mark.parametrize(
    ("text", "phrase"),
    [
        ("We should have sold", "should have"),
        ("We should  have sold", "should have"),
        ("We should\nhave sold", "should have"),
        ("We should\u00a0have sold", "should have"),
        ("We should\u200bhave sold", "should have"),
        ("recom\u00admend it", "recommend"),
        ("recom\u200bmend it", "recommend"),
        ("over\u200bweight", "overweight"),
        ("We should\x07have sold", "should have"),  # a Cc control character
        ("X\u200brecommend", "recommend"),  # a Cf before the word: still refused
        *((f"We should{c}have sold", "should have") for c in "\u034f\u3164\u2800"),
    ],
)
def test_prohibited_variants_refused_with_one_issue(text: str, phrase: str) -> None:
    assert _found(text) == [f"x: prohibited conclusion: {phrase}"]


def test_clean_text_passes() -> None:
    assert _found("The covenant headroom narrowed") == []
