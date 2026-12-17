"""Charge parsing for IQ's live and exact usage paths."""

from decimal import Decimal
from types import MappingProxyType
from typing import Any, cast

import pytest
from copilot.generated.session_events import AssistantUsageData, SessionEvent

from deploy_workflow.iq.holds import hold
from deploy_workflow.iq.spend import Usage, usage_of, usage_of_event

_USAGE_EVENT = {
    "id": "00000000-0000-4000-8000-000000000007",
    "timestamp": "2026-12-17T10:00:00.500Z",
    "parentId": None,
    "type": "assistant.usage",
    "data": {
        "model": "gpt-6-luna",
        "apiCallId": "r1",
        "inputTokens": 1200,
        "outputTokens": 300,
        "finishReason": "stop",
        "aiCreditsStatus": "complete",
        "copilotUsage": {"totalNanoAiu": 1_750_000_000_000},
    },
}


def _usage(
    nano: int | float | Decimal | None,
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
    }
    if request_id is not None:
        data["apiCallId"] = request_id
    return {**data, **extra}


def _event(data: dict[str, Any]) -> SessionEvent:
    return SessionEvent.from_dict({**_USAGE_EVENT, "data": {"model": "gpt-6-luna", **data}})


def test_a_charge_is_the_exact_reported_figure() -> None:
    actual = usage_of(_usage(1_750_000_000_000))
    assert actual == Usage("r1", Decimal("17.5"), 1_750_000_000_000, 10, 5, "stop")


def test_an_ordinary_charge_through_the_sdk_event() -> None:
    event = SessionEvent.from_dict(_USAGE_EVENT)
    assert isinstance(event.data, AssistantUsageData)
    assert event.data.copilot_usage is not None
    assert isinstance(event.data.copilot_usage.total_nano_aiu, float)
    assert event.data.copilot_usage.total_nano_aiu == 1_750_000_000_000.0
    actual = usage_of_event(event)
    assert actual == Usage("r1", Decimal("17.5"), 1_750_000_000_000, 1200, 300, "stop")


@pytest.mark.parametrize("nano", [9_007_199_254_740_993, 9_007_199_254_740_992, 10**20 + 1, 1.5])
def test_a_float_that_lost_its_integer_is_unreadable(nano: int | float) -> None:
    actual = usage_of_event(_event(_usage(nano)))
    assert actual.usd is None
    assert actual.nano_aiu is None


def test_a_float_below_precision_boundary_is_read_exactly() -> None:
    actual = usage_of_event(_event(_usage(9_007_199_254_740_991)))
    assert actual.usd == Decimal("90071.99254740991")
    assert actual.nano_aiu == 9_007_199_254_740_991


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
    assert actual.nano_aiu is None


@pytest.mark.parametrize(
    "record",
    [
        {
            "id": "00000000-0000-4000-8000-000000000008",
            "timestamp": "2026-12-17T10:00:00.510Z",
            "parentId": None,
            "type": "assistant.usage",
            "data": {
                "model": "gpt-6-luna",
                "apiCallId": "r2",
                "aiCreditsStatus": "partial",
                "copilotUsage": {"totalNanoAiu": 0},
            },
        },
        {
            "id": "00000000-0000-4000-8000-000000000009",
            "timestamp": "2026-12-17T10:00:00.520Z",
            "parentId": None,
            "type": "assistant.usage",
            "data": {"model": "gpt-6-luna", "apiCallId": "r3", "aiCreditsStatus": "unavailable"},
        },
    ],
)
def test_an_incomplete_sdk_charge_is_unreadable(record: dict[str, Any]) -> None:
    actual = usage_of_event(SessionEvent.from_dict(record))
    assert actual.usd is None
    assert actual.nano_aiu is None


def test_the_request_id_is_the_api_call_id_or_the_provider_call_id() -> None:
    with_api = _usage(1, apiCallId="api-1", providerCallId="provider-1")
    assert with_api["apiCallId"] == "api-1"
    assert usage_of(with_api).request_id == "api-1"
    assert usage_of({"apiCallId": "api-1"}).request_id == "api-1"
    missing_api = _usage(1, request_id=None, providerCallId="provider-1")
    empty_api = _usage(1, request_id="", providerCallId="provider-1")
    assert usage_of(missing_api).request_id == "provider-1"
    assert usage_of(empty_api).request_id == "provider-1"
    assert usage_of(_usage(1, request_id="")).request_id is None
    assert usage_of({"providerCallId": ""}).request_id is None


def test_usage_reads_mappings() -> None:
    data = _usage(1_750_000_000_000)
    expected = Usage("r1", Decimal("17.5"), 1_750_000_000_000, 10, 5, "stop")
    assert usage_of(MappingProxyType(data)) == expected
    data["copilotUsage"] = MappingProxyType(data["copilotUsage"])
    assert usage_of(MappingProxyType(data)) == expected


@pytest.mark.parametrize(
    "nano",
    [-5, Decimal("-5"), Decimal("1.5"), Decimal("NaN"), Decimal("1E+40"), 10**39],
)
def test_an_invalid_exact_figure_has_no_nano_count(nano: int | Decimal) -> None:
    actual = usage_of(_usage(nano))
    assert actual.usd is None
    assert actual.nano_aiu is None


@pytest.mark.parametrize("nano", [float("inf"), float("-inf"), float("nan"), -5])
def test_an_invalid_sdk_figure_has_no_nano_count(nano: int | float) -> None:
    actual = usage_of_event(_event(_usage(nano)))
    assert actual.usd is None
    assert actual.nano_aiu is None


@pytest.mark.parametrize("cost", [float("inf"), float("nan")])
def test_non_finite_cost_does_not_discard_the_reported_charge(cost: float) -> None:
    actual = usage_of_event(_event(_usage(1_750_000_000_000, cost=cost)))
    assert actual.usd == Decimal("17.5")
    assert actual.nano_aiu == 1_750_000_000_000


def test_usage_repr_omits_charge_figures() -> None:
    shown = repr(Usage(None, Decimal("17.5"), 1_750_000_000_000, None, None, None))
    assert not any(character.isdigit() for character in shown)


def test_a_float_handed_to_a_money_function_is_a_type_error() -> None:
    with pytest.raises(TypeError):
        hold("copilot-luna-xhigh", 8, 2, call=lambda _: cast(Any, 1.0))
