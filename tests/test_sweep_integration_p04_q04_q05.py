"""P04 Q04/Q05: the CP-2H and CP-2G local phrase guards read text as the shared screen does.

The cases are the register rows' probes (``P04/probes/q1-hostile-cp2h-phrase-bypass.probe`` and
``q1-hostile-cp2g-guard-bypass.probe``), which are the answer key and are not edited.
"""

from __future__ import annotations

import pytest

from deploy_workflow.owners import cp2g, cp2h

CP2H_CASES = [
    "the issuer will  be downgraded",
    "the issuer will\nbe downgraded",
    "the issuer will be down\u200bgraded",
    "we\u00a0rate it",
    "expected\u00a0value",
    "shadow\u200brating",
]
CP2G_CASES = [
    "recom\u200bmend over\u200bweight",
    "probability\u200b-weighted",
    "probability  weighted",
    "expected\u00a0value",
]


@pytest.mark.parametrize("text", CP2H_CASES)
def test_cp2h_phrase_guard_refuses_spacing_and_invisible_variants(text: str) -> None:
    assert cp2h.phrase_issues("p", text)


@pytest.mark.parametrize("text", CP2G_CASES)
def test_cp2g_guard_refuses_spacing_and_invisible_variants(text: str) -> None:
    assert cp2g._guard_issues("p", text)


def test_plain_text_still_passes_both_guards() -> None:
    assert cp2h.phrase_issues("p", "revenue grew four percent") == ()
    assert cp2g._guard_issues("p", "revenue grew four percent") == []
