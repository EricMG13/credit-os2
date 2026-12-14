"""S10 wording: Coverage data fields are listed as `Name`: unit, so a unit is never read as part of
the Field."""

import re

import pytest

from deploy_workflow.owners.cpos_launch_tables import (
    COVERAGE_COLUMNS,
    COVERAGE_FIELDS,
    LEGAL_HEADROOM,
    LEGAL_LEVEL,
    R07_COVERAGE_FIELDS,
    _coverage_fields,
    coverage_instructions,
    coverage_issues,
)

LEGAL_EXTRA = {LEGAL_LEVEL, LEGAL_HEADROOM}  # CP-4 prints "test unit" for these.
MODULES = sorted(set(COVERAGE_FIELDS) | set(R07_COVERAGE_FIELDS))
MONEY_UNIT = "US$m"
SAMPLE = {
    "x": "1.5",
    "%": "10",
    "bps": "10",
    "bp": "10",
    "level": "3",
    "count": "3",
    "date": "2024-12-31",
    "text": "Senior",
    "months": "12",
    "notches": "1",
    "points": "99",
    "fraction or %": "10",
    MONEY_UNIT: "100",
}
ITEM = re.compile(r"`([^`]+)`: ([^;.]+?)(?=[;.] )")


def listed(module: str) -> list[tuple[str, str]]:
    text = coverage_instructions(module)
    start = text.index(": `")
    end = text.index(". Field holds only the name before the colon")
    return ITEM.findall(text[start + 2 : end + 2])


@pytest.mark.parametrize("module", MODULES)
def test_no_item_prints_as_field_in_brackets_with_its_unit(module: str) -> None:
    text = coverage_instructions(module)
    fields = _coverage_fields(module) or {}
    for field, unit in fields.items():
        assert f"`{field}`: " in text
        assert f"{field} ({unit})" not in text


@pytest.mark.parametrize("module", MODULES)
def test_each_field_and_unit_is_still_listed(module: str) -> None:
    items = dict(listed(module))
    fields = _coverage_fields(module) or {}
    assert fields
    for field, unit in fields.items():
        assert field in items
        assert items[field] == unit or field in LEGAL_EXTRA
    assert len(items) >= len(fields)


def test_the_name_rule_is_said_once_and_in_few_words() -> None:
    for module in MODULES:
        text = coverage_instructions(module)
        assert text.count("Field holds only the name before the colon") == 1


@pytest.mark.parametrize("module", MODULES)
def test_a_table_written_from_the_list_as_printed_names_no_unknown_field(module: str) -> None:
    rows = []
    for field, unit in listed(module):
        unit_cell = MONEY_UNIT if unit in ("money unit", "the money unit") else unit
        value = SAMPLE.get(unit_cell, SAMPLE.get(unit, "1"))
        rows.append(f"| {field} | FY2024 | {value} | {unit_cell} | Reported |")
    head = " | ".join(COVERAGE_COLUMNS)
    table = f"### Coverage data\n\n| {head} |\n| --- | --- | --- | --- | --- |\n"
    issues = coverage_issues(module, table + "\n".join(rows) + "\n", money=MONEY_UNIT)
    assert not [i for i in issues if "unknown field" in i], issues
