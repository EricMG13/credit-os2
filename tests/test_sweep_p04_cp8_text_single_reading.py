"""CP-8 analyst text: one reading when no invisible character is present."""

import pytest

from deploy_workflow.owners import cp8


def _check(text: str) -> list[str]:
    c = object.__new__(cp8._Checker)
    c.found = []
    c._text("p", text)
    return c.found


@pytest.mark.parametrize(
    ("text", "normalise_calls", "blank_calls"),
    [
        ("the cat sat on a mat. " * 14, 1, 11),
        ("clean\u200b text", 2, 9),
        ("BUY", 0, 1),
    ],
)
def test_work_counts(monkeypatch, text, normalise_calls, blank_calls):
    counts = {"n": 0, "b": 0}
    real_n, real_b = cp8.normalise, cp8.is_blank

    def n(s):
        counts["n"] += 1
        return real_n(s)

    def b(s):
        counts["b"] += 1
        return real_b(s)

    monkeypatch.setattr(cp8, "normalise", n)
    monkeypatch.setattr(cp8, "is_blank", b)
    _check(text)
    assert (counts["n"], counts["b"]) == (normalise_calls, blank_calls)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("bu\u200by", ["p: prohibited conclusion: buy"]),
        ("should\u200bhave", ["p: prohibited conclusion: should have"]),
        ("re\u2060commend", ["p: prohibited conclusion: recommend"]),
        ("sel\u00adl", ["p: prohibited conclusion: sell"]),
        ("a\u200bbuy", ["p: prohibited conclusion: buy"]),
        ("BUY", ["p: prohibited conclusion: buy"]),
        ("bu y", []),
        ("clean\u200b text", []),
        ("buy 7", ["p: digits are not allowed"]),
        ("buy [x]", ["p: reference syntax is not allowed"]),
    ],
)
def test_found(text, expected):
    assert _check(text) == expected
