import ast

import pytest

from deploy_workflow.iq.direction import (
    ACTION_BIAS_DIRECTIONS,
    GRADE_DIRECTIONS,
    Agrees,
    Differs,
    ModelCall,
    NoModelCall,
    compare,
)
from deploy_workflow.recommendation import RECOMMENDATION_NAMES


def test_grade_directions_are_the_five_names():
    assert set(GRADE_DIRECTIONS) == set(RECOMMENDATION_NAMES)
    assert [GRADE_DIRECTIONS[name] for name in RECOMMENDATION_NAMES] == [
        "OW",
        "OW",
        "MW",
        "UW",
        "UW",
    ]


@pytest.mark.parametrize("grade", ["Overweight", "mw", "", "Hold", "Buy"])
def test_grade_outside_the_names_is_a_value_error(grade):
    from deploy_workflow.iq.direction import grade_direction

    with pytest.raises(ValueError):
        grade_direction(grade)


def test_action_bias_table_is_the_spec_table():
    assert ACTION_BIAS_DIRECTIONS == {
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


@pytest.mark.parametrize(
    "value",
    [
        "Watchlist",
        "Requires More Work",
        "Add Exposure",
        "core hold",
        "Core Hold.",
        " Core Hold",
        "",
    ],
)
def test_values_with_no_direction(value):
    from deploy_workflow.iq.direction import model_direction

    assert model_direction(ModelCall("Action bias", value)) is None


@pytest.mark.parametrize(
    "call",
    [
        ModelCall("Portfolio posture", "Core Hold"),
        ModelCall("Portfolio posture", "Avoid"),
        ModelCall("action bias", "Core Hold"),
        None,
    ],
)
def test_only_the_action_bias_label_maps(call):
    from deploy_workflow.iq.direction import model_direction

    assert model_direction(call) is None


def test_6_2_example_modest_uw_against_core_hold():
    assert compare("Modest UW", ModelCall("Action bias", "Core Hold")) == Differs("UW", "Core Hold")


def test_6_2_example_watchlist():
    assert compare("Modest UW", ModelCall("Action bias", "Watchlist")) == NoModelCall()


def test_6_2_example_starter_position():
    call = ModelCall("Action bias", "Starter Position")
    assert compare("Modest OW", call) == Differs("OW", "Starter Position")
    assert compare("MW", call) == Agrees("MW")


def test_compare_every_grade_with_every_mapped_value():
    from deploy_workflow.iq.direction import model_direction

    expected = {
        "Strong OW": ("OW", 2),
        "Modest OW": ("OW", 2),
        "MW": ("MW", 3),
        "Modest UW": ("UW", 4),
        "Strong UW": ("UW", 4),
    }
    grade_directions = {
        "Strong OW": "OW",
        "Modest OW": "OW",
        "MW": "MW",
        "Modest UW": "UW",
        "Strong UW": "UW",
    }
    action_bias_directions = {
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
    assert GRADE_DIRECTIONS == grade_directions
    assert ACTION_BIAS_DIRECTIONS == action_bias_directions
    pairs = 0
    agree_total = 0
    differ_total = 0
    for grade, (direction, agrees_count) in expected.items():
        agrees = 0
        for value, model_side in action_bias_directions.items():
            pairs += 1
            assert model_direction(ModelCall("Action bias", value)) == model_side
            result = compare(grade, ModelCall("Action bias", value))
            if direction == model_side:
                assert result == Agrees(direction)
                agrees += 1
                agree_total += 1
            else:
                assert result == Differs(direction, value)
                differ_total += 1
        assert agrees == agrees_count
    assert pairs == 45
    assert agree_total == 15
    assert differ_total == 30


def test_no_model_call_for_a_sizing_line_none_and_unmapped():
    assert compare("Strong OW", ModelCall("Portfolio posture", "Avoid")) == NoModelCall()
    assert compare("Strong OW", None) == NoModelCall()
    assert compare("Strong OW", ModelCall("Action bias", "Requires More Work")) == NoModelCall()


@pytest.mark.parametrize(
    "call",
    [None, ModelCall("Action bias", "Core Hold")],
)
def test_compare_with_an_unknown_grade_is_a_value_error(call):
    with pytest.raises(ValueError):
        compare("Hold", call)


def test_direction_reads_no_computed_proposal():
    from pathlib import Path

    path = Path(__file__).parents[1] / "src/deploy_workflow/iq/direction.py"
    tree = ast.parse(path.read_text())
    imports = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert all(not alias.name.startswith("deploy_workflow") for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0
            if node.module and node.module.startswith("deploy_workflow"):
                imports.append((node.module, tuple(alias.name for alias in node.names)))
    assert imports == [("deploy_workflow.recommendation", ("RECOMMENDATION_NAMES",))]
