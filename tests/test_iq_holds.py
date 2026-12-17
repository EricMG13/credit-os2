"""Answer-key tests for IQ's exact hold arithmetic."""

from decimal import Decimal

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
    expected = {
        "copilot-luna-xhigh": Decimal("5.736"),
        "copilot-sol-medium": Decimal("114.72"),
        "copilot-sol-high": Decimal("114.72"),
        "copilot-opus-medium": Decimal("175.36"),
        "copilot-opus-high": Decimal("175.36"),
    }
    assert {model: holds.hold(model, 8, 2) for model in MODELS} == expected


def test_context_and_output_held() -> None:
    assert (holds.CONTEXT_HELD, holds.OUTPUT_HELD) == (1_050_000, 128_000)
    assert all(holds.hold(model, 8, 2) == holds.worst_case_call(model) * 16 for model in MODELS)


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


@pytest.mark.parametrize("cap,allowance", ((1, 2), (0, 2), (8, 0), (-1, 2)))
def test_cap_and_allowance_bounds(cap: int, allowance: int) -> None:
    with pytest.raises(ValueError):
        holds.hold("copilot-luna-xhigh", cap, allowance)
    assert holds.hold("copilot-luna-xhigh", 2, 1) == holds.worst_case_call("copilot-luna-xhigh") * 2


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
