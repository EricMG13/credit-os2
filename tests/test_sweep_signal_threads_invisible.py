"""Invisible-only text is not a comment (SIGNAL-Q-019)."""

from __future__ import annotations

import pytest

from deploy_workflow.signal import threads

INVISIBLE = ["\u200b", "\u2060\u200b", "\ufeff", "\xad", "\u202e", "\u00a0\u3000", " \u200b\n"]


@pytest.mark.parametrize("raw", INVISIBLE)
def test_invisible_only_text_is_refused(raw: str) -> None:
    with pytest.raises(threads.GroupError):
        threads.clean_text(raw, "a comment")


def test_format_characters_inside_real_text_are_kept() -> None:
    assert threads.clean_text("a\u200db", "a comment") == "a\u200db"
    assert threads.clean_text("\u200bhi", "a comment") == "\u200bhi"
