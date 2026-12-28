from types import SimpleNamespace
from typing import Any

import pytest

from deploy_vii.model_interface import _Tables

N = 1000


class _Counting(list):  # type: ignore[type-arg]
    """A row list that counts every element the duplicate guard visits."""

    visits = 0

    def __iter__(self):  # type: ignore[no-untyped-def]
        for item in list.__iter__(self):
            _Counting.visits += 1
            yield item


def _tables() -> _Tables:
    book: Any = SimpleNamespace(accounting_basis="IFRS", entity_perimeter="Group")
    return _Tables(book, schemas={"t": ("T", None, ("a",))})


def test_duplicate_guard_work_is_linear_in_rows() -> None:
    tables = _tables()
    tables.rows["t"] = _Counting()
    _Counting.visits = 0
    for i in range(N):
        tables.row("t", (f"k{i}",), "p", {"a": "x"})
    # hand bound 2*N element visits; a scan of earlier rows would visit N*(N-1)/2 = 499,500
    assert _Counting.visits <= 2 * N


def test_duplicate_row_still_refused_before_any_fact_or_gap() -> None:
    tables = _tables()
    tables.row("t", ("k",), "p", {"a": "x"})
    with pytest.raises(ValueError, match=r"^Duplicate interface row identity$"):
        tables.row("t", ("k",), "p", {"a": None})
    assert len(tables.facts) == 1
    assert tables.gaps == []
    assert len(tables.rows["t"]) == 1
