"""CP-8 `_counted` reads a bounded window before each figure, not the whole line prefix."""

import re

import pytest

from deploy_workflow import changes_check as cc

# Literal results captured from the tree before the change: (figure text, counted).
CASES = [
    ("see page 30", [("30", True)]),
    ("Page\n30", [("30", True)]),
    ("xpage 30", [("30", False)]),
    ("pagex 30", [("30", False)]),
    ("Section 4", [("4", True)]),
    ("ſection 4", [("4", True)]),
    ("appendix 12", [("12", True)]),
    ("xappendix 5", [("5", False)]),
    ("_page 5", [("5", False)]),
    ("page30", []),
    ("12 pages", [("12", True)]),
    ("7", [("7", False)]),
]


@pytest.mark.parametrize(("text", "expected"), CASES)
def test_counted_equivalence(text: str, expected: list[tuple[str, bool]]) -> None:
    got = [(text[f.start : f.end], cc._counted(text, f)) for f in cc._figures(text, header=False)]
    assert got == expected


class _Counting:
    def __init__(self, pattern: re.Pattern[str]) -> None:
        self.pattern = pattern
        self.scanned = 0

    def search(self, string: str, pos: int = 0, endpos: int | None = None) -> re.Match[str] | None:
        self.scanned += (len(string) if endpos is None else endpos) - pos
        return (
            self.pattern.search(string, pos)
            if endpos is None
            else self.pattern.search(string, pos, endpos)
        )


def test_reference_scan_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    pack = {
        "schema": "cpos-changes/3",
        "measures": [],
        "measure_series": [],
        "modules": [],
        "limitations": {"earlier": [], "current": []},
    }
    head = "| Measure or fact | Earlier | Current | Cause | Effect on the credit view |"
    text = "\n".join(
        [
            "### What changed: the issuer", "", head, "|---|---|---|---|---|", "",
            "### What changed: the analysis", "", "| Module | Status | Cause | Why |",
            "|---|---|---|---|", "", "### Limitations ledger", "",
            "| Earlier ref | Current ref | Limitation | Status | What closed it |",
            "|---|---|---|---|---|", "", "1 " * 1000, "", "## Calculations",
        ]
    )  # fmt: skip
    counter = _Counting(cc._REFERENCE_BEFORE)
    monkeypatch.setattr(cc, "_REFERENCE_BEFORE", counter)
    issues = cc.cp8_issues(text, pack)
    assert issues == (
        (
            "`### What changed: the issuer` needs a row: one row per pack measure, then, if "
            "nothing changed, one `No material change` row after them."
        ),
    )
    assert counter.scanned <= 9000
