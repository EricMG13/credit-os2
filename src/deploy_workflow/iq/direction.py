"""Compare an analyst's recommendation with a published CP-6 action bias."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from deploy_workflow.recommendation import RECOMMENDATION_NAMES

Direction = Literal["OW", "MW", "UW"]
ACTION_BIAS_LABEL = "Action bias"
SIZING_LABEL = "Portfolio posture"

GRADE_DIRECTIONS: Mapping[str, Direction] = {
    "Strong OW": "OW",
    "Modest OW": "OW",
    "MW": "MW",
    "Modest UW": "UW",
    "Strong UW": "UW",
}

ACTION_BIAS_DIRECTIONS: Mapping[str, Direction] = {
    "Add / Increase": "OW",
    "Overweight": "OW",
    "Starter Position": "MW",
    "Core Hold": "MW",
    "Neutral": "MW",
    "Reduce / Trim": "UW",
    "Exit": "UW",
    "Avoid": "UW",
    "Underweight": "UW",
}

# Canonical cohort labels and historical report aliases, mirrored in reportView.ts.
UNIFIED_ACTION_BIASES: Mapping[str, str] = {
    "overweight": "Overweight",
    "add/increase": "Overweight",
    "add exposure": "Overweight",
    "strong ow": "Overweight",
    "modest ow": "Modest OW",
    "marketweight": "Marketweight",
    "mw": "Marketweight",
    "starter position": "Marketweight",
    "core hold": "Marketweight",
    "neutral": "Marketweight",
    "modest uw": "Modest UW",
    "underweight": "Underweight",
    "reduce/trim": "Underweight",
    "exit": "Underweight",
    "strong uw": "Underweight",
    "avoid": "Avoid",
    "buy": "Buy",
    "hold": "Hold",
    "sell": "Sell",
}


def normalize_action_bias(raw: str | None) -> str:
    """Return the canonical label for an action bias or its historical alias."""
    label = " ".join((raw or "").lower().split()).replace(" /", "/").replace("/ ", "/")
    return UNIFIED_ACTION_BIASES.get(label, "Unclassified")


@dataclass(frozen=True)
class ModelCall:
    """A published call with the label used by the handoff."""

    label: str
    value: str


@dataclass(frozen=True)
class NoModelCall:
    """There is no comparable published action bias."""


@dataclass(frozen=True)
class Agrees:
    direction: Direction


@dataclass(frozen=True)
class Differs:
    analyst: Direction
    model_value: str


def grade_direction(grade: str) -> Direction:
    """Return a grade's direction, rejecting anything outside the approved names."""
    if grade not in RECOMMENDATION_NAMES:
        raise ValueError("Unknown recommendation grade")
    return GRADE_DIRECTIONS[grade]


def model_direction(call: ModelCall | None) -> Direction | None:
    """Map only an exact published Action bias value."""
    if call is None or call.label != ACTION_BIAS_LABEL:
        return None
    return ACTION_BIAS_DIRECTIONS.get(call.value)


def compare(leader_grade: str, call: ModelCall | None) -> NoModelCall | Agrees | Differs:
    """Compare directions, preserving the model's written value in a disagreement."""
    analyst = grade_direction(leader_grade)
    model = model_direction(call)
    if call is None or model is None:
        return NoModelCall()
    if analyst == model:
        return Agrees(analyst)
    return Differs(analyst, call.value)
