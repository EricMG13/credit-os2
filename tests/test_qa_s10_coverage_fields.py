"""S10 wording: Coverage data fields are listed as `name: unit`, so a unit is never read as part of
the Field."""

from pathlib import Path

import pytest

from deploy_workflow.owners.cpos_launch_tables import (
    CAPITAL_STRUCTURE_RULE,
    COVERAGE_FIELDS,
    LEGAL_HEADROOM,
    LEGAL_LEVEL,
    NO_ASSESSED_BLOCKER,
    R07_COVERAGE_FIELDS,
    _coverage_fields,
    coverage_instructions,
    coverage_issues,
)

LEGAL_EXTRA = {LEGAL_LEVEL, LEGAL_HEADROOM}  # CP-4 prints "test unit" for these.
MODULES = sorted(set(COVERAGE_FIELDS) | set(R07_COVERAGE_FIELDS))
MONEY_UNIT = "US$m"
MARKS = ("once: ", "Required fields: ", "Other fields: ")
SENTENCE = ". Field holds only the name before the colon"


def listed(module: str) -> list[tuple[str, str]]:
    """The (name, unit) items as printed: the name is whatever stands before the colon."""
    text = coverage_instructions(module)
    end = text.index(SENTENCE)
    start = max(text.rfind(mark, 0, end) + len(mark) for mark in MARKS)
    return [tuple(item.split(": ", 1)) for item in text[start:end].split("; ")]  # type: ignore[misc]


@pytest.mark.parametrize("module", MODULES)
def test_no_item_prints_as_field_in_brackets_with_its_unit(module: str) -> None:
    text = coverage_instructions(module)
    fields = _coverage_fields(module) or {}
    for field, unit in fields.items():
        assert f"{field}: " in text
        assert f"{field} ({unit})" not in text


@pytest.mark.parametrize("module", MODULES)
def test_the_printed_names_carry_no_backticks(module: str) -> None:
    assert not [name for name, _ in listed(module) if "`" in name]


@pytest.mark.parametrize("module", MODULES)
def test_each_field_and_unit_is_still_listed(module: str) -> None:
    items = dict(listed(module))
    fields = _coverage_fields(module) or {}
    assert fields
    for field, unit in fields.items():
        assert field in items
        assert items[field] == unit or field in LEGAL_EXTRA
    assert len(items) >= len(fields)


def test_the_name_rule_is_said_once() -> None:
    for module in MODULES:
        text = coverage_instructions(module)
        assert (
            text.count(
                "Field holds only the name before the colon, plus a suffix in parentheses only "
                "where these instructions ask for one."
            )
            == 1
        )


PROOF = Path(__file__).resolve().parents[1] / "proof" / "handoffs"


def _proof(module: str) -> tuple[str, list[int], list[list[str]]]:
    """The module's proof handoff, the line numbers of its Coverage data rows and their cells."""
    lines = (PROOF / f"{module}.md").read_text().splitlines()
    start = lines.index("### Coverage data") + 4
    end = start
    while end < len(lines) and lines[end].startswith("|"):
        end += 1
    return (
        "\n".join(lines),
        list(range(start, end)),
        [[c.strip() for c in lines[n].strip("|").split("|")] for n in range(start, end)],
    )


def _rewrite(module: str, field_of) -> str:
    text, numbers, rows = _proof(module)
    lines = text.split("\n")
    for n, cells in zip(numbers, rows, strict=True):
        cells[0] = field_of(cells[0])
        lines[n] = "| " + " | ".join(cells) + " |"
    return "\n".join(lines) + "\n"


def _issues(module: str, text: str) -> tuple[str, ...]:
    return coverage_issues(
        module,
        text,
        money=MONEY_UNIT,
        cash_bridge=module == "CP-1",
        capital_structure=module == "CP-1",
    )


def _base(field: str, names: set[str]) -> str | None:
    """The printed name a table's Field begins with, exactly as printed, with or without the
    suffix the paragraph asks for."""
    for name in sorted(names, key=len, reverse=True):
        if field == name or field.startswith(f"{name} ("):
            return name
    return None


@pytest.mark.parametrize("module", MODULES)
def test_the_proof_table_passes_so_the_check_reads_its_rows(module: str) -> None:
    text, _, _ = _proof(module)
    assert _issues(module, text) == ()


@pytest.mark.parametrize("module", MODULES)
def test_a_name_with_its_unit_is_an_unknown_field(module: str) -> None:
    names = dict(listed(module))
    known = set(names)
    text = _rewrite(
        module,
        lambda field: f"{field} ({names[_base(field, known)]})" if _base(field, known) else field,
    )
    issues = _issues(module, text)
    assert any("unknown field" in issue for issue in issues), issues


@pytest.mark.parametrize("module", MODULES)
def test_every_printed_name_is_a_field_the_check_accepts_as_it_stands(module: str) -> None:
    known = {name for name, _ in listed(module)}
    _, _, rows = _proof(module)
    used = {_base(cells[0], known) for cells in rows}
    # Each name, taken as it stands before the colon with nothing stripped, heads a row.
    assert known <= used, sorted(known - used)
    text = _rewrite(
        module,
        lambda field: (
            f"{_base(field, known)}{field[len(_base(field, known)) :]}"
            if _base(field, known)
            else field
        ),
    )
    assert _issues(module, text) == ()


def test_cp4_names_its_blocker_fields_without_backticks() -> None:
    text = coverage_instructions("CP-4")
    assert "`blocker" not in text
    assert "write one blocker (Name) row" in text
    assert f"write one {NO_ASSESSED_BLOCKER} row" in text


def _capital_names() -> list[tuple[str, str]]:
    """CP-1's O9 items as printed: the name is whatever stands before the colon."""
    text = " ".join(CAPITAL_STRUCTURE_RULE.split())
    start = text.index("not in the other periods: ") + len("not in the other periods: ")
    items = text[start : text.index(". State enterprise value")].split("; ")
    items[-1] = items[-1].split(" as written there, ")[-1]
    return [tuple(item.split(": ", 1)) for item in items]  # type: ignore[misc]


def _capital_base(field: str) -> str | None:
    for name, _ in _capital_names():
        stem = name.removesuffix("(<Facility>)").rstrip()
        if field == name or (stem != name and field.startswith(f"{stem} (")):
            return name
    return None


def test_the_capital_structure_list_prints_each_name_and_unit_after_a_colon() -> None:
    names = dict(_capital_names())
    assert set(names) == {
        "enterprise value",
        "enterprise value basis",
        "enterprise value date",
        "equity value",
        "equity value basis",
        "share of EV (<Facility>)",
    }
    assert not [name for name in names if "`" in name]


def test_capital_structure_names_as_printed_pass_and_with_a_unit_are_unknown() -> None:
    _, _, rows = _proof("CP-1")
    assert {_capital_base(cells[0]) for cells in rows} >= {n for n, _ in _capital_names()}
    as_printed = _rewrite("CP-1", lambda field: field)
    assert _issues("CP-1", as_printed) == ()
    units = dict(_capital_names())

    def with_unit(field: str) -> str:
        name = _capital_base(field)
        return f"{field} ({units[name]})" if name else field

    issues = _issues("CP-1", _rewrite("CP-1", with_unit))
    assert any("unknown field" in issue for issue in issues), issues


def test_the_name_rule_says_these_instructions_ask_for_a_suffix() -> None:
    # The Facility suffix is asked for by the O9 paragraph, so the rule speaks of the instructions.
    text = " ".join(coverage_instructions("CP-1").split())
    assert "plus a suffix in parentheses only where these instructions ask for one." in text
    assert "this paragraph asks" not in text
    assert "whose name carries" not in text


def test_cp4_prints_the_blocker_unit_without_backticks() -> None:
    text = coverage_instructions("CP-4")
    assert "`yes/no`" not in text
    assert "blocker (Name) row, Unit yes/no, with Yes when present" in text
    # The check refuses the backticked form, so the unit is printed as the cell is written.
    proof, _, rows = _proof("CP-4")
    assert any(cells[3] == "yes/no" for cells in rows)
    assert _issues("CP-4", proof) == ()
