"""CP-8 `THESIS_OPTIONAL`: an absence on any optional thesis field needs a recorded search."""

import json

import pytest

from deploy_vii.live.tools import UNBACKED_ABSENCE, Seen
from deploy_workflow.owners import cp8

NAMES = ("exit_trigger", "expected_spread_return", "expected_rating_path", "expected_hold")


def _rules(thesis: dict[str, object]) -> tuple[str, ...]:
    return cp8.RULES(json.dumps({"thesis": thesis}), Seen())


def test_optional_fields_are_the_four_literals() -> None:
    assert set(cp8.THESIS_OPTIONAL) == set(NAMES)
    assert len(cp8.THESIS_OPTIONAL) == 4


@pytest.mark.parametrize("name", NAMES)
def test_absence_without_search_is_unbacked(name: str) -> None:
    assert UNBACKED_ABSENCE in _rules({name: {"absence": {"reason": "not stated"}}})


def test_no_absence_is_not_flagged() -> None:
    assert UNBACKED_ABSENCE not in _rules({"exit_trigger": {"quote": None}})
