from decimal import Decimal

import pytest

from deploy_workflow import handoff_delivery, markdown_delivery, model_handoff_delivery


def test_regexes_shared() -> None:
    assert markdown_delivery.CODE_OR_COMMENT is handoff_delivery.CODE_OR_COMMENT
    assert model_handoff_delivery.FENCE is handoff_delivery.FENCE
    assert handoff_delivery.CODE_OR_COMMENT.sub("", "a `b` <!--c--> d") == "a   d"


@pytest.mark.parametrize(
    ("unit", "typed"),
    [
        ("x", ("MULTIPLE", Decimal(1))),
        ("US$m", ("MILLIONS", Decimal(1000000))),
        ("%", ("PERCENT", Decimal(1))),
    ],
)
def test_chart_typed(unit: str, typed: tuple[str, Decimal]) -> None:
    assert markdown_delivery.CHART_TYPED[unit] == typed
