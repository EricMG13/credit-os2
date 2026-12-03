"""First-year answers: a not-calculable year before the first hit makes the answer unknowable."""

from collections.abc import Callable, Sequence

import pytest

from deploy_workflow.owners import cp2g, cp2h
from deploy_workflow.owners.period_basis import DEFAULT_BASIS as BASIS

N = "Not calculable"
FIRST: list[Callable[[Sequence[bool | None]], str]] = [
    lambda h: cp2g.first_result(h, BASIS),
    lambda h: cp2h.first_year(hits=h, basis=BASIS),
]


@pytest.mark.parametrize("first", FIRST, ids=["cp2g.first_result", "cp2h.first_year"])
@pytest.mark.parametrize(
    ("hits", "expected"),
    [
        ([None, True, False], N),  # unknown before the hit
        ([False, None, True], N),
        ([None, False, False], N),  # never hit, one unknown
        ([True, None, None], "FY2026"),  # hit in year 1: later unknowns do not matter
        ([False, False, True], "FY2028"),  # hit in year 3
        ([False, False, False], "Not reached by FY2028"),
    ],
)
def test_first_year(
    first: Callable[[Sequence[bool | None]], str], hits: list[bool | None], expected: str
) -> None:
    assert first(hits) == expected
