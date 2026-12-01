"""R15-33 on the screens' reader: one leading `+` is the same positive number, as
`coverage_typed.number` reads it. Expected members are written by hand."""

from __future__ import annotations

from typing import Any

import pytest

from react_frontend import coverage_typed, screens

LEV = "cp-1/coverage-data/net-leverage"
BASE = {
    "rating": None, "sector": [], "tenor": [], "ranges": {}, "trend": None,
    "pathway": [], "state": [], "news7d": False,
}  # fmt: skip


def _fact(issuer: str, text: str) -> dict[str, Any]:
    return {
        "field": LEV, "issuer": issuer, "period": "FY2024", "row": None, "text": text,
        "gap": False, "group": "FY/2024-Q3",
    }  # fmt: skip


def _reply(*pairs: tuple[str, str]) -> dict[str, Any]:
    return {
        "issuers": [
            {"key": k, "name": k, "sector": "Tech", "runs": [{"pathway": "full"}]}
            for k, _ in pairs
        ],
        "fields": [{"id": LEV, "label": "net leverage", "typed": True}],
        "facts": [_fact(k, t) for k, t in pairs],
        "periodGroups": {"groups": [], "opens": "FY/2024-Q3"},
    }


def _members(low: str | None, high: str | None, *pairs: tuple[str, str]) -> set[str]:
    screen = {
        "periodGroup": "FY/2024-Q3",
        "filters": {**BASE, "ranges": {LEV: {"min": low, "max": high}}},
    }
    return set(screens.members(screen, _reply(*pairs), None))


def test_one_leading_plus_is_the_same_positive_number() -> None:
    # 3.5 is within 3 to 4 whether or not it is written "+3.5"; "+-3.5" and "++3.5" are no figure.
    got = _members(
        "3", "4", ("a", "3.5"), ("b", "+3.5"), ("c", "+-3.5"), ("d", "++3.5"), ("e", "+5.0")
    )
    assert got == {"a", "b"}


@pytest.mark.parametrize("text", ["+3.5", "3.5", "+1,200", "+0"])
def test_agrees_with_coverage_typed_number(text: str) -> None:
    assert (screens._number(text) is not None) == (coverage_typed.number(text) is not None)


@pytest.mark.parametrize("text", ["+-3.5", "++3.5", "+", "-+3"])
def test_other_sign_forms_are_no_number_in_both(text: str) -> None:
    assert screens._number(text) is None
    assert coverage_typed.number(text) is None
