"""P03-R-018: the CP-2D horizon refusal text is built once from HORIZON_BOUNDS."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from deploy_workflow.owners import cp2d

TEXT = "horizon_months must be between 1 and 60"
SOURCE = Path(cp2d.__file__)


def test_bounds_and_issue_text_unchanged() -> None:
    assert cp2d.HORIZON_BOUNDS == (1, 60)
    assert cp2d.HORIZON_ISSUE == TEXT


def test_text_is_not_typed_as_a_literal() -> None:
    assert "between 1 and 60" not in SOURCE.read_text()


def test_bridge_refuses_with_the_same_text() -> None:
    with pytest.raises(ValueError, match=TEXT) as caught:
        cp2d.compose_bridge(
            operands=cp2d.Operands(**dict.fromkeys(cp2d.Operands.__dataclass_fields__)),
            horizon_months=61,
            minimum_cash=Decimal(0),
            balance_date=date(2025, 12, 31),
        )
    assert str(caught.value) == TEXT
