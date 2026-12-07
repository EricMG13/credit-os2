"""CP-2A designates its downside scenario in T2DS.1 (`docs/rulings/2026-12-06-cp2a-
downside-designation.md`). Expected values here are written by hand."""

import logging
from pathlib import Path

import pytest

from deploy_workflow import method_scripts
from deploy_workflow.method_specs import METHOD_MARK
from deploy_workflow.owners import cpos_launch_prompts as prompts
from deploy_workflow.owners.cpos import HandoffTask
from deploy_workflow.owners.cpos_launch import Prepared, _designation_issues
from tests.quality_loop.test_d_orc_008_pins import PINS, _instructions, _prepared

MARKER = "CP-2A downside designation contract v1"
FIXTURES = Path(__file__).parent / "fixtures" / "tdg_sol_high_2026_11_13"
HEADER = "Scenario ID | Name | Designation | EBITDA decline s | Cash-interest increase k | Anchor"
ROWS = (
    "s00 | Control | Control | 0 | 0 | a",
    "s01 | Mild | Sensitivity | 0.10 | 0 | a",
    "s02 | Severe | Downside | 0.20 | 0.05 | a",
)


def _table(*rows: str, header: str = HEADER) -> str:
    divider = "|" + "---|" * header.count("|") + "---|"
    body = "".join(f"| {row} |\n" for row in rows)
    return f"## Findings\n\n<!-- table-id: T2DS.1 -->\n| {header} |\n{divider}\n{body}"


def _issues(prepared: Prepared, text: str, instructions: str | None = None) -> tuple[str, ...]:
    task = HandoffTask(
        prepared.plan.run,
        "CP-2A",
        (_instructions(prepared, "CP-2A") if instructions is None else instructions).encode(),
        {},
        {},
        1,
        (),
    )
    return _designation_issues(task, text)


@pytest.fixture
def prepared(tmp_path: Path) -> Prepared:
    return _prepared(tmp_path, None)[0]


def test_the_stress_block_states_the_designation_contract() -> None:
    block = prompts.STRESS_BLOCK
    assert prompts.CP2A_DESIGNATION_CONTRACT == MARKER
    assert f"\n\n{MARKER}." in "\n\n" + block
    for word in ("Designation", "Control", "Downside", "Sensitivity", "Name"):
        assert word in block.partition(MARKER)[2]


def test_the_stress_block_says_where_the_judgement_label_goes() -> None:
    after = prompts.STRESS_BLOCK.partition(MARKER)[2]
    assert "`Category` column" in after
    assert "control row's two shocks as `0`" in after


def test_every_cp_2a_prompt_carries_the_marker_before_the_method(prepared: Prepared) -> None:
    head = _instructions(prepared, "CP-2A").partition(METHOD_MARK)[0]
    assert f"\n\n{MARKER}." in head
    assert all(MARKER not in _instructions(prepared, m) for m in prepared.ordered if m != "CP-2A")


def test_the_pinned_block_lists_designation_after_name(tmp_path: Path) -> None:
    pinned, _ = _prepared(tmp_path, PINS)
    head = _instructions(pinned, "CP-2A").partition(METHOD_MARK)[0]
    assert (
        "`Scenario ID | Name | Designation | EBITDA decline s | Cash-interest increase k | "
        "Anchor | What the assumption leaves out | Category | Confidence`"
    ) in head
    assert "you designate exactly one pinned scenario `Downside`" in head


def test_a_valid_table_passes(prepared: Prepared) -> None:
    assert _issues(prepared, _table(*ROWS)) == ()


def test_the_column_may_sit_anywhere_and_be_cased_any_way(prepared: Prepared) -> None:
    rows = ("s00 | 0 | 0 | control", "s01 | 0.2 | 0.05 |  DOWNSIDE ")
    text = _table(
        *rows, header="Scenario ID | EBITDA decline s | Cash-interest increase k |  designation "
    )
    assert _issues(prepared, text) == ()


@pytest.mark.parametrize(
    ("rows", "header", "named"),
    [
        (
            ("s00 | Control | 0 | 0 | a", "s01 | Mild | 0.1 | 0 | a"),
            "Scenario ID | Name | EBITDA decline s | Cash-interest increase k | Anchor",
            "no `Designation` column",
        ),
        (
            (ROWS[0], ROWS[1], ROWS[2].replace("Downside", "Sensitivity")),
            HEADER,
            "exactly one scenario must be `Downside`; found 0",
        ),
        (
            (*ROWS, "s03 | Tail | Downside | 0.4 | 0.1 | a"),
            HEADER,
            "exactly one scenario must be `Downside`; found 2",
        ),
        (
            (
                "s00 | Control | Downside | 0 | 0 | a",
                ROWS[1],
                ROWS[2].replace("Downside", "Sensitivity"),
            ),
            HEADER,
            "`Downside` is on the unstressed control row",
        ),
        (
            (ROWS[0], ROWS[1], ROWS[2].replace("Downside", "Worst")),
            HEADER,
            "`Worst` is not Control, Downside or Sensitivity",
        ),
        (
            (ROWS[0], "s01 | Mild | Control | 0.10 | 0 | a", ROWS[2]),
            HEADER,
            "`Control` is on a row with a shock",
        ),
        (
            (ROWS[0], "s0b | Again | Control | 0 | 0 | a", ROWS[1], ROWS[2]),
            HEADER,
            "more than one `Control` row",
        ),
    ],
    ids=[
        "no column",
        "zero downside",
        "two downside",
        "downside on control",
        "unknown value",
        "control with a shock",
        "two controls",
    ],
)
def test_one_issue_names_the_broken_rule(
    prepared: Prepared, rows: tuple[str, ...], header: str, named: str
) -> None:
    issues = _issues(prepared, _table(*rows, header=header))
    assert len(issues) == 1
    assert issues[0].startswith("Downside designation (CP-2A table T2DS.1): ")
    assert named in issues[0]


@pytest.mark.parametrize("zero", ["0%", "—", "n/a", "None", "0.00000"])
def test_a_control_row_with_a_written_zero_passes(prepared: Prepared, zero: str) -> None:
    rows = (f"s00 | Control | Control | {zero} | {zero} | a", ROWS[1], ROWS[2])
    assert _issues(prepared, _table(*rows)) == ()


_ZEROS = ["0%", "—", "n/a", "None", "0.00000"]


@pytest.mark.parametrize("zero", _ZEROS)
def test_a_lone_control_row_with_a_written_zero_is_no_stressed_row(
    prepared: Prepared, zero: str
) -> None:
    assert _issues(prepared, _table(f"s00 | Control | Control | {zero} | {zero} | a")) == ()


@pytest.mark.parametrize("zero", _ZEROS)
def test_a_lone_control_row_with_one_zero_and_one_written_zero_is_silent(
    prepared: Prepared, zero: str
) -> None:
    assert _issues(prepared, _table(f"s00 | Control | Control | 0 | {zero} | a")) == ()


def test_a_lone_zero_row_without_a_designation_column_is_silent(prepared: Prepared) -> None:
    header = "Scenario ID | Name | EBITDA decline s | Cash-interest increase k | Anchor"
    assert _issues(prepared, _table("s00 | Control | 0% | 0% | a", header=header)) == ()


def test_shocks_the_parser_cannot_read_are_no_proof_of_stress(
    prepared: Prepared, caplog: pytest.LogCaptureFixture
) -> None:
    rows = (
        "s00 | C | Control | 0% | 0% | a",
        "s01 | M | Sensitivity | 20% | 5% | a",
        "s02 | S | Sensitivity | 40% | 5% | a",
    )
    with caplog.at_level(logging.WARNING):
        assert _issues(prepared, _table(*rows)) == ()
    assert _unchecked(caplog) == [
        (
            "CP-2A designation not checked: T2DS.1 stress cannot be determined because one or more "
            "shock cells are unreadable"
        )
    ]


def test_a_lone_control_row_with_a_shock_is_one_issue(prepared: Prepared) -> None:
    issues = _issues(prepared, _table("s00 | Control | Control | 0.1 | 0 | a"))
    assert len(issues) == 1
    assert "`Control` is on a row with a shock" in issues[0]


def test_a_control_row_with_a_readable_shock_still_fails(prepared: Prepared) -> None:
    rows = ("s00 | Control | Control | 0.1 | 0 | a", ROWS[1], ROWS[2])
    issues = _issues(prepared, _table(*rows))
    assert len(issues) == 1
    assert "`Control` is on a row with a shock" in issues[0]


def test_a_downside_row_with_an_unreadable_shock_is_not_proof_of_zero(prepared: Prepared) -> None:
    rows = (ROWS[0], ROWS[1], "s02 | Severe | Downside | 0 | n/a | a")
    assert _issues(prepared, _table(*rows)) == ()


def test_a_table_without_a_stressed_row_is_left_to_the_reader(
    prepared: Prepared, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING):
        assert _issues(prepared, _table(ROWS[0])) == ()
    assert _unchecked(caplog) == []


def test_a_not_supplied_gap_is_left_to_the_reader(prepared: Prepared) -> None:
    text = _table("Not supplied: no source states a stress", header="Item")
    assert _issues(prepared, text) == ()


def test_a_gap_after_a_prose_basis_line_does_not_silence_a_readable_table(
    prepared: Prepared,
) -> None:
    """(1) A `Basis: T2DS.1.` line and a `Not supplied:` bullet precede the tagged table."""
    text = (
        "## Findings\n\nBasis: T2DS.1.\n- Not supplied: a covenant\n\n"
        "<!-- table-id: T2DS.1 -->\n"
        "| Scenario ID | Name | EBITDA decline s | Cash-interest increase k |\n|---|---|---|---|\n"
        "| s00 | Control | 0 | 0 |\n| s01 | Mild | 0.10 | 0 |\n"
    )
    issues = _issues(prepared, text)
    assert len(issues) == 1
    assert "no `Designation` column" in issues[0]


def test_a_later_gaps_bullet_does_not_silence_an_untagged_register(prepared: Prepared) -> None:
    """(2) T2DS.1 is a heading register; a `## Gaps` bullet follows it."""
    text = (
        "## Findings\n\n### T2DS.1 Downside scenarios\n\n"
        "| Scenario ID | Name | EBITDA decline s | Cash-interest increase k |\n|---|---|---|---|\n"
        "| s00 | Control | 0 | 0 |\n| s01 | Mild | 0.10 | 0 |\n\n"
        "## Gaps\n\n- Not supplied: a covenant\n"
    )
    issues = _issues(prepared, text)
    assert len(issues) == 1
    assert "no `Designation` column" in issues[0]


@pytest.mark.parametrize(
    "gap", ["[Insufficient Information]", "Not provided: no source", "Not available"]
)
def test_other_gap_words_in_the_register_are_left_to_the_reader(
    prepared: Prepared, gap: str
) -> None:
    """(a) `GAP_WORDS` other than `Not supplied`, in a table that reads."""
    assert _issues(prepared, _table(gap, header="Item")) == ()


def test_a_gap_row_under_the_shock_header_is_not_a_stressed_scenario(prepared: Prepared) -> None:
    """(b) The gap row never counts as stressed, so the table has no stressed row."""
    header = "Scenario ID | Name | EBITDA decline s | Cash-interest increase k"
    gap = "Not supplied: no source | | |"
    assert _issues(prepared, _table(gap, header=header)) == ()
    control = "s00 | Control | 0 | 0"
    assert _issues(prepared, _table(control, gap, header=header)) == ()
    stressed = "s02 | Severe | 0.20 | 0.05"
    issues = _issues(prepared, _table(gap, stressed, header=header))
    assert len(issues) == 1
    assert "no `Designation` column" in issues[0]


def test_an_unreadable_table_holding_only_gap_wording_is_a_gap(prepared: Prepared) -> None:
    """The third row has three cells under two columns, so `register_table` refuses the table
    and the fallback reads its cells: all of them are gap wording."""
    text = _table(
        "Not supplied: no source | Not supplied: y",
        "[Insufficient Information] | Not supplied: y | Not available",
        header="Item | Note",
    )
    assert isinstance(method_scripts.register_table(text, "T2DS.1"), str)
    assert _issues(prepared, text) == ()


def test_an_unreadable_table_with_a_filled_cell_is_not_a_gap(
    prepared: Prepared, caplog: pytest.LogCaptureFixture
) -> None:
    """Not a gap, so it reaches the designation check, which cannot read it: no issue, one
    WARNING (brief 5, superseding A1's one-issue rule)."""
    text = _table(
        "Not supplied: no source | 0.20 | 0.05 | x",
        header="Item | EBITDA decline s | Cash-interest increase k",
    )
    assert isinstance(method_scripts.register_table(text, "T2DS.1"), str)
    with caplog.at_level(logging.WARNING):
        assert _issues(prepared, text) == ()
    assert _unchecked(caplog)


def test_an_unreadable_table_with_no_separator_keeps_its_first_line(
    prepared: Prepared, caplog: pytest.LogCaptureFixture
) -> None:
    """(L1) With no separator the second line is a data line, not a divider to skip."""
    text = "## Findings\n\n<!-- table-id: T2DS.1 -->\n| Not supplied: a |\n| Not supplied: b |\n"
    assert isinstance(method_scripts.register_table(text, "T2DS.1"), str)
    assert _issues(prepared, text) == ()
    filled = text.replace("Not supplied: b", "s01 | 0.1 | 0")
    with caplog.at_level(logging.WARNING):
        assert _issues(prepared, filled) == ()
    assert _unchecked(caplog)


def test_a_row_with_shocks_is_not_a_gap_row_whatever_its_first_cell_says(
    prepared: Prepared,
) -> None:
    """(L2) The row's first filled cell opens with a gap word but its shock cells hold shocks."""
    header = "Scenario ID | EBITDA decline s | Cash-interest increase k"
    control = "s00 | 0 | 0"
    row = "Not supplied: label | 0.20 | 0.05"
    issues = _issues(prepared, _table(control, row, header=header))
    assert len(issues) == 1
    assert "no `Designation` column" in issues[0]
    blank = "Not supplied: label | | "
    assert _issues(prepared, _table(control, blank, header=header)) == ()


def test_no_t2ds_1_and_a_gate_block_without_one_ask_nothing(prepared: Prepared) -> None:
    assert _issues(prepared, "## Findings\n\nnothing\n") == ()
    blocked = "---\nmodule_status: Blocked\n---\n## Gate\n\nsources missing\n"
    assert _issues(prepared, blocked) == ()


def _unchecked(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        r.getMessage()
        for r in caplog.records
        if r.levelno == logging.WARNING
        and r.getMessage().startswith("CP-2A designation not checked: ")
    ]


def test_an_unread_not_supplied_prose_gap_is_no_issue_and_one_warning(
    prepared: Prepared, caplog: pytest.LogCaptureFixture
) -> None:
    text = "## Findings\n\n### T2DS.1 Scenarios\n\nNot supplied: no source states a stress.\n"
    with caplog.at_level(logging.WARNING):
        assert _issues(prepared, text) == ()
    assert len(_unchecked(caplog)) == 1


def test_an_unread_header_is_no_issue_and_one_warning(
    prepared: Prepared, caplog: pytest.LogCaptureFixture
) -> None:
    text = _table(
        "s00 | Control | 0.1 | 0 | a",
        "s01 | Severe | 0.2 | 0.05 | b",
        header="Scenario | EBITDA haircut | Rate shock | Designation",
    )
    with caplog.at_level(logging.WARNING):
        assert _issues(prepared, text) == ()
    assert len(_unchecked(caplog)) == 1


def test_a_ragged_row_is_no_issue_and_one_warning(
    prepared: Prepared, caplog: pytest.LogCaptureFixture
) -> None:
    text = _table(ROWS[1], ROWS[2], header="Scenario ID | Name | Designation | Anchor | Note")
    assert isinstance(method_scripts.register_table(text, "T2DS.1"), str)
    with caplog.at_level(logging.WARNING):
        assert _issues(prepared, text) == ()
    assert len(_unchecked(caplog)) == 1


def test_an_unreadable_table_under_the_pins_is_left_to_the_pinned_check_which_is_unchanged(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    text = _table(ROWS[1], ROWS[2], header="Scenario ID | Name | Designation | Anchor | Note")
    pinned, _ = _prepared(tmp_path, PINS)
    with caplog.at_level(logging.WARNING):
        assert _issues(pinned, text) == ()


def test_instructions_without_the_marker_keep_their_verdicts(prepared: Prepared) -> None:
    old = f"# CP-2A\n\n{METHOD_MARK}method\n"
    assert (
        _issues(
            prepared,
            _table(
                ROWS[1],
                ROWS[2],
                header="Scenario | EBITDA decline s | Cash-interest increase k | x",
            ),
            old,
        )
        == ()
    )
    assert _issues(prepared, "## Findings\n", old) == ()


def _retained(name: str) -> str:
    return "## Findings\n\n" + (FIXTURES / name).read_text(encoding="utf-8")


def _with_designation(text: str) -> str:
    """The table with a Designation cell after its first column: first row Control, last row
    Downside, those between Sensitivity (written by hand here, not by the code under test)."""
    lines = text.splitlines()
    first = next(i for i, line in enumerate(lines) if line.startswith("| "))
    data = [i for i in range(first + 2, len(lines)) if lines[i].startswith("|")]
    out = list(lines)
    for at in (first, first + 1, *data):
        cells = lines[at].strip().strip("|").split("|")
        if at == first:
            value = " Designation "
        elif at == first + 1:
            value = "---"
        else:
            value = (
                " Control "
                if at == data[0]
                else " Downside "
                if at == data[-1]
                else " Sensitivity "
            )
        cells.insert(1, value)
        out[at] = "|" + "|".join(cells) + "|"
    return "\n".join(out) + "\n"


@pytest.mark.parametrize("name", ["CP-2A-T2DS.1.md", "CP-2A-T2DS.1-sol-001.md"])
def test_retained_real_tables_lack_the_column_and_pass_with_it(
    prepared: Prepared, name: str
) -> None:
    """Retained real output, TransDigm as of 2024-09-30, outdated alternative-issuer evidence;
    table-scope only."""
    text = _retained(name)
    issues = _issues(prepared, text)
    assert len(issues) == 1
    assert "no `Designation` column" in issues[0]
    assert _issues(prepared, _with_designation(text)) == ()
