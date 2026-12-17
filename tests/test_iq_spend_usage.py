"""Charge parsing for IQ's live and exact usage paths."""

from decimal import Decimal
from typing import Any

import pytest

from deploy_workflow.iq.spend import Usage, usage_of, usage_of_event


def _usage(
    nano: int | float | None,
    *,
    request_id: str | None = "r1",
    status: str = "complete",
    **extra: Any,
) -> dict[str, Any]:
    data: dict[str, Any] = {
        "copilotUsage": {"totalNanoAiu": nano},
        "aiCreditsStatus": status,
        "inputTokens": 10,
        "outputTokens": 5,
        "finishReason": "stop",
        **extra,
    }
    if request_id is not None:
        data["apiCallId"] = request_id
    return data


def _event(data: dict[str, Any]) -> Any:
    from copilot.generated.session_events import SessionEvent

    return SessionEvent.from_dict(
        {
            "id": "event-1",
            "timestamp": "2026-12-17T10:00:00.000Z",
            "type": "assistant.usage",
            "data": data,
        }
    )


def test_a_charge_is_the_exact_reported_figure() -> None:
    actual = usage_of(_usage(1_750_000_000_000))
    assert actual == Usage("r1", Decimal("17.5"), 1_750_000_000_000, 10, 5, "stop")


def test_an_ordinary_charge_through_the_sdk_event() -> None:
    actual = usage_of_event(_event(_usage(1_750_000_000_000)))
    assert actual.usd == Decimal("17.5")
    assert actual.request_id == "r1"


@pytest.mark.parametrize("nano", [9_007_199_254_740_993, 9_007_199_254_740_992, 1.5])
def test_a_float_that_lost_its_integer_is_unreadable(nano: int | float) -> None:
    actual = usage_of_event(_event(_usage(float(nano))))
    assert actual.usd is None


def test_a_float_below_precision_boundary_is_read_exactly() -> None:
    actual = usage_of_event(_event(_usage(float(9_007_199_254_740_991))))
    assert actual.usd == Decimal("90071.99254740991")


def test_the_cost_field_is_never_used() -> None:
    actual = usage_of({"cost": 99, "apiCallId": "r1"})
    assert actual.usd is None
    assert actual.request_id == "r1"


def test_a_count_above_64_bits_is_exact() -> None:
    actual = usage_of(_usage(10**30))
    assert actual.nano_aiu == 10**30
    assert actual.usd == Decimal("10000000000000000000")


@pytest.mark.parametrize("status", ["partial", "unavailable"])
def test_an_incomplete_charge_is_unreadable(status: str) -> None:
    actual = usage_of(_usage(1_750_000_000_000, status=status))
    assert actual.usd is None


def test_the_request_id_is_the_api_call_id_or_the_provider_call_id() -> None:
    assert usage_of(_usage(1, apiCallId="api-1")).request_id == "api-1"
    assert usage_of(_usage(1, request_id=None, providerCallId="provider-1")).request_id == "provider-1"
    assert usage_of(_usage(1, request_id="", providerCallId="provider-1")).request_id == "provider-1"
    assert usage_of(_usage(1, request_id="")).request_id is None


def test_a_float_handed_to_a_money_function_is_a_type_error() -> None:
    from deploy_workflow.iq.holds import hold

    with pytest.raises(TypeError):
        hold("copilot-luna-xhigh", 8, 2, call=lambda _: 1.0)  # type: ignore[arg-type]
