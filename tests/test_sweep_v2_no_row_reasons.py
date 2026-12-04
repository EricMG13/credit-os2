"""The "no row" reason pair has one spelling (V2-R27)."""

import re
from decimal import Decimal
from pathlib import Path

from deploy_vii.model import statements
from deploy_vii.model._cells import NO_ROW
from deploy_vii.model.frame import Cell

_PAIR = re.compile(
    r"\{\s*[\"']NOT_(SOURCED|APPLICABLE)[\"'],\s*[\"']NOT_(SOURCED|APPLICABLE)[\"']\s*\}"
)


def test_no_row_is_the_pair() -> None:
    assert NO_ROW == frozenset({"NOT_SOURCED", "NOT_APPLICABLE"})
    assert isinstance(NO_ROW, frozenset)


def test_pair_spelled_once() -> None:
    root = Path(statements.__file__).parent
    hits = sum(len(_PAIR.findall(p.read_text())) for p in root.glob("*.py"))
    assert hits == 1


def test_zero_if_absent_pins() -> None:
    assert statements._zero_if_absent(Cell(None, "NOT_SOURCED")).value == Decimal(0)
    assert statements._zero_if_absent(Cell(None, "NOT_APPLICABLE")).value == Decimal(0)
    stated = Cell(None, "NOT_STATED")
    out = statements._zero_if_absent(stated)
    assert out is stated and out.value is None and out.reason == "NOT_STATED"
    kept = Cell(Decimal("12.5"))
    assert statements._zero_if_absent(kept) is kept
