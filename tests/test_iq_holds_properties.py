"""Properties of IQ's exact hold arithmetic."""

from decimal import Decimal

from hypothesis import given, settings
from hypothesis import strategies as st

from deploy_workflow.iq.holds import hold


@settings(max_examples=200, derandomize=True)
@given(
    cap=st.integers(min_value=2, max_value=64),
    allowance=st.integers(min_value=1, max_value=8),
    price=st.decimals(
        min_value=Decimal("0.00000000001"),
        max_value=Decimal("1000000"),
        places=11,
        allow_nan=False,
        allow_infinity=False,
    ).filter(lambda value: value > 0),
)
def test_hold_is_exact_and_increases_with_each_multiplier(
    cap: int, allowance: int, price: Decimal
) -> None:
    def call(_model: str) -> Decimal:
        return price

    amount = hold("copilot-luna-xhigh", cap, allowance, call=call)
    assert amount == cap * allowance * price
    assert hold("copilot-luna-xhigh", cap + 1, allowance, call=call) > amount
    assert hold("copilot-luna-xhigh", cap, allowance + 1, call=call) > amount


def test_the_answer_key_price_is_sixteen() -> None:
    assert hold("copilot-luna-xhigh", 8, 2, call=lambda _model: Decimal("1.00")) == Decimal(
        "16.00"
    )
