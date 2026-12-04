"""Model-input assembly is one function (sweep P09-R05)."""

from __future__ import annotations

from datetime import date

import pytest

from deploy_workflow.handoff_delivery import HandoffInput, ModelDelivery, model_inputs


def _spec(name: str) -> HandoffInput:
    return HandoffInput(path=f"{name}.md", sha256="0" * 64)


def _model(extra: dict[str, HandoffInput], exact: HandoffInput | None) -> ModelDelivery:
    return ModelDelivery.model_validate(
        {
            "periods": {
                "FY": {
                    "start_date": date(2024, 1, 1),
                    "end_date": date(2024, 12, 31),
                    "balance_column": None,
                }
            },
            "anchors": {},
            "rows": {},
            "extra_handoffs": {k: v.model_dump() for k, v in extra.items()},
            "forecast_exact": None if exact is None else exact.model_dump(),
        }
    )


def test_order_with_every_input() -> None:
    model = _model({"quarter": _spec("q"), "forecast": _spec("f")}, _spec("z"))
    got = model_inputs(model, {"CP-1": _spec("a"), "CP-2": _spec("b")})
    assert list(got) == ["annual", "current_synthesis", "quarter", "forecast", "forecast_exact"]
    assert got["annual"].path == "a.md"
    assert got["current_synthesis"].path == "b.md"
    assert got["forecast_exact"].path == "z.md"


def test_no_forecast_exact_no_key() -> None:
    got = model_inputs(_model({}, None), {"CP-1": _spec("a"), "CP-2": _spec("b")})
    assert list(got) == ["annual", "current_synthesis"]


def test_unknown_role_refused() -> None:
    with pytest.raises(ValueError, match="^model_inputs: unknown extra handoff role$"):
        model_inputs(_model({"other": _spec("o")}, None), {"CP-1": _spec("a"), "CP-2": _spec("b")})
