"""P03-R-017: the MILLIONS scale is read from financial_contracts, not spelled again."""

import re
from decimal import Decimal
from pathlib import Path

from deploy_workflow.owners import cp2e, cpl10

OWNERS = Path(__file__).resolve().parents[1] / "src" / "deploy_workflow" / "owners"
SPELLING = re.compile(r"Decimal\((?:1000000|1_000_000)\)|scale == 1000000")


def test_no_owned_module_spells_the_scale() -> None:
    names = ("cp2a", "cp2d", "cp2e", "cpl10")
    spelled = [n for n in names if SPELLING.search((OWNERS / f"{n}.py").read_text())]
    assert spelled == []


def test_scale_values_are_unchanged() -> None:
    for scale in (cp2e.MILLIONS_SCALE, cpl10._MILLION):
        assert isinstance(scale, Decimal)
        assert scale == Decimal(1000000)
        assert str(scale) == "1000000"
    # Decimal equality is value equality: the int comparison cp2a made keeps its truth values.
    assert Decimal(1000000) == 1000000
    assert Decimal("1E+6") == 1000000
    assert Decimal(1) != 1000000
