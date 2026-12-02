"""cp8._without_cf: exact output table and a work-count guard (no wall clock)."""

import pytest

from deploy_workflow.owners import cp8

# Expected strings are literals. Whitespace rule (quotes.normalise docstring): every whitespace
# run (str.isspace) becomes one space, so NBSP, U+2028 and U+0085 each become " ".
# The lone-surrogate row was learned by running the current code once: it is unchanged.
_ROWS = [
    ("", "", ""),
    ("\ud800", "", "\ud800"),
    ("é", "", "é"),
    ("a b", "", "a b"),
    ("a b", "", "a b"),
    ("a\u0085b", "", "a b"),
    ("bl\u200bame", "", "blame"),
    ("bl\u200bame", " ", "bl ame"),
    ("bl᠎ame", "", "blame"),
    ("bl\U000e0100ame", "", "blame"),
    ("bl⠀ame", "", "blame"),
    ("bl⠀ame", " ", "bl ame"),
]


@pytest.mark.parametrize(("text", "join", "expected"), _ROWS)
def test_without_cf_exact(text: str, join: str, expected: str) -> None:
    assert cp8._without_cf(text, join) == expected


def test_predicate_runs_once_per_distinct_character(monkeypatch: pytest.MonkeyPatch) -> None:
    text = "the cat sat on a mat. " * 14  # 308 characters; distinct non-space: t h e c a s o n m .
    calls: list[str] = []
    original = cp8.is_blank

    def counting(value: str) -> bool:
        calls.append(value)
        return original(value)

    monkeypatch.setattr(cp8, "is_blank", counting)
    cp8._without_cf(text, "")
    assert len(calls) == 10
