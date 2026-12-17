"""Answer-key tests for IQ's exact hold arithmetic."""

from decimal import Decimal, localcontext

import pytest

from deploy_workflow.iq import holds
from deploy_workflow.model import pricing


MODELS = (
    "copilot-luna-xhigh",
    "copilot-sol-medium",
    "copilot-sol-high",
    "copilot-opus-medium",
    "copilot-opus-high",
)
LAUNCH_HOLDS = {
    "copilot-luna-xhigh": Decimal("5.736"),
    "copilot-sol-medium": Decimal("114.72"),
    "copilot-sol-high": Decimal("114.72"),
    "copilot-opus-medium": Decimal("175.36"),
    "copilot-opus-high": Decimal("175.36"),
}


def test_rates_are_the_tables() -> None:
    expected = {
        "copilot-luna-xhigh": (Decimal("0.25"), Decimal("0.75")),
        "copilot-sol-medium": (Decimal("5"), Decimal("15")),
        "copilot-sol-high": (Decimal("5"), Decimal("15")),
        "copilot-opus-medium": (Decimal("8"), Decimal("20")),
        "copilot-opus-high": (Decimal("8"), Decimal("20")),
    }
    assert {model: pricing.reservation_rates(model) for model in MODELS} == expected


def test_one_worst_case_call() -> None:
    expected = {
        "copilot-luna-xhigh": Decimal("0.3585"),
        "copilot-sol-medium": Decimal("7.17"),
        "copilot-sol-high": Decimal("7.17"),
        "copilot-opus-medium": Decimal("10.96"),
        "copilot-opus-high": Decimal("10.96"),
    }
    assert {model: holds.worst_case_call(model) for model in MODELS} == expected


def test_hold_at_launch_values() -> None:
    assert {model: holds.hold(model, 8, 2) for model in MODELS} == LAUNCH_HOLDS


def test_context_and_output_held() -> None:
    assert (holds.CONTEXT_HELD, holds.OUTPUT_HELD) == (1_050_000, 128_000)
    assert {model: holds.hold(model, 8, 2) for model in MODELS} == LAUNCH_HOLDS


def test_held_token_oracle_detects_a_wrong_hold(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pricing, "reservation_rates", lambda _: (Decimal("1"), Decimal("1")))
    with pytest.raises(AssertionError):
        test_context_and_output_held()


def test_opus_high_uses_both_held_token_bounds() -> None:
    assert holds.worst_case_call("copilot-opus-high") == Decimal("10.96")


@pytest.mark.parametrize(
    "model",
    ("copilot-terra-high", "sol-medium", "opus-high", "deepseek-max", ""),
)
def test_a_model_with_no_row_is_unavailable(model: str) -> None:
    with pytest.raises(holds.ModelUnavailable):
        holds.worst_case_call(model)


def test_the_price_table_is_not_edited_for_opus() -> None:
    assert pricing.price_of("copilot-opus-high").reservation_context_tokens is None


def test_a_hold_is_an_exact_decimal() -> None:
    assert holds.hold("copilot-luna-xhigh", 8, 2, call=lambda _model: Decimal("1.00")) == Decimal(
        "16.00"
    )
    for cap, allowance in ((8.0, 2), (8, True)):
        with pytest.raises(TypeError):
            holds.hold("copilot-luna-xhigh", cap, allowance)
    with pytest.raises(TypeError):
        holds.hold("copilot-luna-xhigh", 8, 2, call=lambda _model: 1.0)


def test_a_boolean_cap_is_refused() -> None:
    with pytest.raises(TypeError):
        holds.hold("copilot-luna-xhigh", True, 1)


def test_hold_keeps_the_exponent_of_a_small_exact_price() -> None:
    reservation = holds.hold("copilot-luna-xhigh", 8, 2, call=lambda _: Decimal("0.00000000001"))
    assert reservation == Decimal("0.00000000016")
    assert reservation.as_tuple().exponent == -11


def test_launch_hold_is_exact_under_a_lower_decimal_precision() -> None:
    model = "copilot-luna-xhigh"
    with localcontext() as context:
        context.prec = 3
        per_call = holds.worst_case_call(model)
        reservation = holds.hold(model, 8, 2)

    assert (per_call, reservation) == (Decimal("0.3585"), Decimal("5.736"))


def test_hold_is_exact_beyond_default_decimal_precision() -> None:
    reservation = holds.hold("copilot-luna-xhigh", 10**28 + 1, 10, call=lambda _: Decimal("1.00"))
    assert reservation == Decimal("100000000000000000000000000010.00")


@pytest.mark.parametrize("cap,allowance", ((1, 2), (0, 2), (8, 0), (-1, 2)))
def test_cap_and_allowance_bounds(cap: int, allowance: int) -> None:
    with pytest.raises(ValueError):
        holds.hold("copilot-luna-xhigh", cap, allowance)
    assert holds.hold("copilot-luna-xhigh", 2, 1) == Decimal("0.717")


def test_fits_at_the_ceiling() -> None:
    assert holds.fits("copilot-opus-high", 1_045_904)
    assert not holds.fits("copilot-opus-high", 1_045_905)
    for model in ("copilot-luna-xhigh", "copilot-sol-medium"):
        assert holds.fits(model, 3_137_712)
        assert not holds.fits(model, 3_137_713)


def test_ceiling_is_the_lower_limit() -> None:
    assert holds.ceiling(400_000) == 400_000
    assert holds.ceiling(2_000_000) == 1_050_000
    assert holds.ceiling(None) == 1_050_000


def test_zero_ceiling_is_used_in_the_comparison() -> None:
    assert holds.ceiling(0) == 0
    assert holds.fits("copilot-opus-high", 0, ceiling_tokens=0) is False
