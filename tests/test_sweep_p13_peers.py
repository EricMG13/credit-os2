"""P13-Q02: whole_figure looks back a bounded window."""

import re

import pytest

from deploy_workflow.research import peers

# (quote, text, whole): expected from the S16 A01/C01 rule written beside _CUT_BEFORE.
WHOLE = [
    ("12", "12 of them", True),  # quote at the text start
    ("12", "see 12 now", True),
    ("12", "a 123 12 b", False),  # after " 123 " a grouped thousands digit group cuts it
    ("12", "x -12", False),  # after a sign
    ("12", "x (12) y", False),  # after a bracket
    ("12", "x - 12.3", False),  # after a sign and one space
    ("2", "12.3 m", False),  # inside 12.3
    ("200", "200 000", False),  # space-grouped thousands after it
    ("12", "12 months", False),  # a count of time
    ("5", "5%", False),  # percent sign after it
    ("1", "1" * 50, False),
]


@pytest.mark.parametrize(("quote", "text", "whole"), WHOLE)
def test_whole_figure_table(quote: str, text: str, whole: bool) -> None:
    assert peers.whole_figure(quote, text) is whole


def test_cut_before_looks_back_a_bounded_window(monkeypatch: pytest.MonkeyPatch) -> None:
    """The look-behind never scans the whole prefix: it starts at most 8 characters back."""
    real = peers._CUT_BEFORE
    seen: list[tuple[int, int]] = []

    class Spy:
        def search(self, text: str, pos: int, endpos: int) -> "re.Match[str] | None":
            seen.append((pos, endpos))
            return real.search(text, pos, endpos)

    monkeypatch.setattr(peers, "_CUT_BEFORE", Spy())
    assert peers.whole_figure("1", "1" * 200) is False
    assert seen
    assert all(end - pos <= 8 for pos, end in seen)
