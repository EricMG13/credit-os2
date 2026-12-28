"""OpenRouter ``usage.cost`` must be a finite non-negative number, else the reply is unparsable."""

import json
from decimal import Decimal
from typing import Any

import pytest

from deploy_workflow.model.providers import ErrorKind, ProviderError, parse
from deploy_workflow.model.redact import Redactor
from deploy_workflow.model.turn import Turn


def _reply(cost_json: str) -> bytes:
    body: dict[str, Any] = {
        "id": "gen-1",
        "model": "deepseek/deepseek-v4.1-flash-1017",
        "choices": [{"finish_reason": "stop", "message": {"content": "hi"}}],
        "usage": {"prompt_tokens": 1, "completion_tokens": 2, "cost": "COST"},
    }
    return json.dumps(body).replace('"COST"', cost_json).encode()


@pytest.mark.parametrize("cost", ["-0.5", "-1", "-0.0000001"])
def test_negative_cost_is_an_unparsable_reply(cost: str) -> None:
    out = parse("openrouter", 200, _reply(cost), {}, Redactor())
    assert isinstance(out, ProviderError)
    assert out.error_class == "UnparsableReply"
    assert out.kind is ErrorKind.SENT_CHARGE_UNKNOWN
    assert out.message == "usage.cost is not a non-negative number"


@pytest.mark.parametrize("cost", ["NaN", "Infinity", "-Infinity"])
def test_non_finite_cost_is_refused(cost: str) -> None:
    out = parse("openrouter", 200, _reply(cost), {}, Redactor())
    assert isinstance(out, ProviderError)
    assert out.error_class == "UnparsableReply"
    assert out.kind is ErrorKind.SENT_CHARGE_UNKNOWN


@pytest.mark.parametrize(("cost", "expected"), [("0", "0"), ("0.25", "0.25"), ("3", "3")])
def test_zero_and_positive_cost_is_billed_exactly(cost: str, expected: str) -> None:
    out = parse("openrouter", 200, _reply(cost), {}, Redactor())
    assert isinstance(out, Turn)
    assert out.billed_usd == Decimal(expected)
