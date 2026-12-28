"""T-SVC-052-E04 (D-SVC-001): a figure restated in another unit is not a level crossing.

Reply and screen shapes: tests/test_r17d_design_round.py, with the `unit` a `### Coverage data`
row writes (react_frontend/coverage_typed.facts). Synthetic figures. The first pair is the case's
own. The other two are pairs the producer's check accepts today: a money field's unit is the
statements' currency (`US$m`, `GBPm`; cpos_cp1_statements.money_unit), and CP-2A's `FCF / debt`
may be written `%` or `fraction` (cpos_launch_tables.R07_COVERAGE_FIELDS). Read as written, none
of the pairs shows a figure moving across the level in one unit.
"""

from typing import Any

import pytest

from react_frontend import screens

REVENUE = "cp-1/coverage-data/revenue"
FCF_DEBT = "cp-2a/coverage-data/fcf-debt"


def _reply(field: str, text: str, unit: str) -> dict[str, Any]:
    fact = {
        "field": field, "issuer": "a", "period": "FY2024", "row": None, "text": text,
        "gap": False, "group": "FY/2024-Q4", "unit": unit,
    }  # fmt: skip
    return {
        "issuers": [{"key": "a", "name": "Alpha", "sector": "Tech", "runs": [{"pathway": "full"}]}],
        "fields": [{"id": field, "label": field.rsplit("/", 1)[1], "typed": True}],
        "facts": [fact],
        "periodGroups": {"groups": [], "opens": "FY/2024-Q4"},
    }


def _screen(field: str, level: str) -> dict[str, Any]:
    filters = {
        "rating": None, "sector": [], "tenor": [], "ranges": {}, "trend": None,
        "pathway": [], "state": [], "news7d": False,
    }  # fmt: skip
    notify = {
        "membership": False,
        "levels": [{"field": field, "op": "below", "level": level}],
        "news": False,
    }
    return {"name": "S", "periodGroup": "FY/2024-Q4", "filters": filters, "notify": notify}


@pytest.mark.parametrize(
    ("field", "level", "before", "after"),
    [
        pytest.param(
            REVENUE, "500", ("900", "USD millions"), ("1.1", "USD billions"), id="millions-billions"
        ),
        pytest.param(REVENUE, "500", ("900", "US$m"), ("450", "GBPm"), id="currency"),
        pytest.param(FCF_DEBT, "5", ("7.5", "%"), ("0.08", "fraction"), id="percent-fraction"),
    ],
)
def test_unit_change_is_no_crossing(
    field: str, level: str, before: tuple[str, str], after: tuple[str, str]
) -> None:
    screen = _screen(field, level)
    first = screens.evaluate(screen, _reply(field, *before), {}, None)
    assert first is not None and first[0]["values"][field] == {"a": before[0]}
    second = screens.evaluate(screen, _reply(field, *after), {}, first[0])
    assert second is not None
    assert [note["message"] for note in second[1] if note["kind"] == "level"] == []
