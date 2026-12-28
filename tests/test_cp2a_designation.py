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
G = "Scheduled Part g"
HEADER = "Scenario ID | Name | Designation | EBITDA decline s | Cash-interest increase k | Anchor"
ROWS = (
    "s00 | Control | Control | 0 | 0 | a",
    "s01 | Mild | Sensitivity | 0.10 | 0 | a",
    "s02 | Severe | Downside | 0.20 | 0.05 | a",
)


def _table(*rows: str, header: str = HEADER, g: str | None = "0") -> str:
    """T2DS.1 with `Scheduled Part g` as the last column, `g` in every row (None: no such column,
    and the header and rows are written as given)."""
    if g is not None:
        header = f"{header} | {G}"
        rows = tuple(f"{row} | {g}" for row in rows)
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
        "Anchor | What the assumption leaves out | Category | Confidence | Scheduled Part g`"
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
    text = _table("Not supplied: no source states a stress", header="Item", g=None)
    assert _issues(prepared, text) == ()


def test_a_gap_after_a_prose_basis_line_does_not_silence_a_readable_table(
    prepared: Prepared,
) -> None:
    """(1) A `Basis: T2DS.1.` line and a `Not supplied:` bullet precede the tagged table."""
    text = (
        "## Findings\n\nBasis: T2DS.1.\n- Not supplied: a covenant\n\n"
        "<!-- table-id: T2DS.1 -->\n"
        "| Scenario ID | Name | EBITDA decline s | Cash-interest increase k | Scheduled Part g |\n"
        "|---|---|---|---|---|\n"
        "| s00 | Control | 0 | 0 | 0 |\n| s01 | Mild | 0.10 | 0 | 0 |\n"
    )
    issues = _issues(prepared, text)
    assert len(issues) == 1
    assert "no `Designation` column" in issues[0]


def test_a_later_gaps_bullet_does_not_silence_an_untagged_register(prepared: Prepared) -> None:
    """(2) T2DS.1 is a heading register; a `## Gaps` bullet follows it."""
    text = (
        "## Findings\n\n### T2DS.1 Downside scenarios\n\n"
        "| Scenario ID | Name | EBITDA decline s | Cash-interest increase k | Scheduled Part g |\n"
        "|---|---|---|---|---|\n"
        "| s00 | Control | 0 | 0 | 0 |\n| s01 | Mild | 0.10 | 0 | 0 |\n\n"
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
    assert _issues(prepared, _table(gap, header="Item", g=None)) == ()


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
        g=None,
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
        g=None,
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
        g=None,
    )
    with caplog.at_level(logging.WARNING):
        assert _issues(prepared, text) == ()
    assert len(_unchecked(caplog)) == 1


def test_a_ragged_row_is_no_issue_and_one_warning(
    prepared: Prepared, caplog: pytest.LogCaptureFixture
) -> None:
    text = _table(
        ROWS[1], ROWS[2], header="Scenario ID | Name | Designation | Anchor | Note", g=None
    )
    assert isinstance(method_scripts.register_table(text, "T2DS.1"), str)
    with caplog.at_level(logging.WARNING):
        assert _issues(prepared, text) == ()
    assert len(_unchecked(caplog)) == 1


def test_an_unreadable_table_under_the_pins_is_left_to_the_pinned_check_which_is_unchanged(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    text = _table(
        ROWS[1], ROWS[2], header="Scenario ID | Name | Designation | Anchor | Note", g=None
    )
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
                g=None,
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


def _with_g(text: str) -> str:
    """The table with a `Scheduled Part g` cell of 0 added after its last column (written by
    hand here, not by the code under test)."""
    out = []
    started = False
    divider_done = False
    for line in text.splitlines():
        if line.startswith("|"):
            if not started:
                line, started = f"{line} {G} |", True
            elif not divider_done:
                line, divider_done = f"{line}---|", True
            else:
                line = f"{line} 0 |"
        out.append(line)
    return "\n".join(out) + "\n"


@pytest.mark.parametrize("name", ["CP-2A-T2DS.1.md", "CP-2A-T2DS.1-sol-001.md"])
def test_retained_real_tables_lack_the_column_and_pass_with_it(
    prepared: Prepared, name: str
) -> None:
    """Retained real output, TransDigm as of 2024-09-30, outdated alternative-issuer evidence;
    table-scope only. A `Scheduled Part g` cell of 0 is added to each row by hand."""
    text = _with_g(_retained(name))
    issues = _issues(prepared, text)
    assert len(issues) == 1
    assert "no `Designation` column" in issues[0]
    assert _issues(prepared, _with_designation(text)) == ()


# --- D999: CP-2A states how much of the Downside row's interest increase is already scheduled ---
# (`WO-S6-D995-T.md` rows P1 to P11). k is the row's cash-interest increase, g its
# `Scheduled Part g`.

SCHEDULED = "CP-2A scheduled part contract v1"
G_HEADER = f"{HEADER} | {G}"
CONTROL = "s00 | Control | Control | 0 | 0 | a | 0"
PREFIX = "Downside designation (CP-2A table T2DS.1): "


def _asks_for_g() -> str:
    """Instructions that carry both markers, so `Scheduled Part g` is asked for."""
    return (
        f"# CP-2A\n\n{MARKER}. designation.\n\n{SCHEDULED}. "
        f"scheduled part.\n\n{METHOD_MARK}method\n"
    )


def _downside(k: str, g: str, decline: str = "0.20") -> str:
    return f"s02 | Severe | Downside | {decline} | {k} | a | {g}"


def _g_issues(prepared: Prepared, *rows: str, header: str = G_HEADER) -> tuple[str, ...]:
    return _issues(prepared, _table(*rows, header=header, g=None), _asks_for_g())


@pytest.mark.parametrize(
    ("k", "g"),
    [("0.05", "0"), ("0.05", "0.05"), ("0.32", "0.10")],
    ids=["p1-none", "p1-all", "p1-part"],
)
def test_p1_a_g_from_0_to_k_passes(prepared: Prepared, k: str, g: str) -> None:
    """k 0.05 / g 0, k 0.05 / g 0.05 and k 0.32 / g 0.10: 0 <= g <= k each time."""
    assert _g_issues(prepared, CONTROL, _downside(k, g)) == ()


def test_p2_a_g_above_k_is_one_issue(prepared: Prepared) -> None:
    """k 0.05, g 0.06: g is above the increase. Words: `Scheduled Part g` and `above`."""
    (issue,) = _g_issues(prepared, CONTROL, _downside("0.05", "0.06"))
    assert issue.startswith(PREFIX)
    assert G in issue and "above" in issue


@pytest.mark.parametrize(
    "g", ["", "n/a", "5%", "-0.01"], ids=["blank", "na", "percent", "negative"]
)
def test_p3_a_g_that_is_not_a_fraction_from_0_to_k_is_one_issue(prepared: Prepared, g: str) -> None:
    """k 0.05; g blank, `n/a`, `5%` (a percentage, not a fraction) or -0.01. Words:
    `Scheduled Part g` and `fraction`."""
    (issue,) = _g_issues(prepared, CONTROL, _downside("0.05", g))
    assert issue.startswith(PREFIX)
    assert G in issue and "fraction" in issue
    assert (
        "Write it as a decimal fraction with at most four decimal places, 0 when none, "
        "not a percentage." in issue
    )


def test_p3b_g_has_at_most_four_decimal_places(prepared: Prepared) -> None:
    """k 0.3420: g 0.31705 has five decimal places and is refused with the words above (it is
    below k, so only its places are wrong); g 0.3171 has four and is accepted."""
    (issue,) = _g_issues(prepared, CONTROL, _downside("0.3420", "0.31705"))
    assert issue.startswith(PREFIX) and G in issue
    assert issue.endswith(
        "Write it as a decimal fraction with at most four decimal places, 0 when none, "
        "not a percentage."
    )
    assert _g_issues(prepared, CONTROL, _downside("0.3420", "0.3171")) == ()


def test_p4_a_missing_column_is_one_issue_naming_it(prepared: Prepared) -> None:
    """The header has no `Scheduled Part g` column, under the new marker."""
    rows = ("s00 | Control | Control | 0 | 0 | a", "s02 | Severe | Downside | 0.20 | 0.05 | a")
    (issue,) = _issues(prepared, _table(*rows, g=None), _asks_for_g())
    assert issue.startswith(PREFIX)
    assert f"`{G}`" in issue


def test_p5_k_of_0_with_g_of_0_passes(prepared: Prepared) -> None:
    """EBITDA decline 0.20, k 0, g 0: the row is stressed by its decline and asks no interest."""
    assert _g_issues(prepared, CONTROL, _downside("0", "0")) == ()


def test_p6_k_of_0_with_g_above_it_is_one_issue(prepared: Prepared) -> None:
    """k 0, g 0.01: g is above the increase."""
    (issue,) = _g_issues(prepared, CONTROL, _downside("0", "0.01"))
    assert issue.startswith(PREFIX) and G in issue and "above" in issue


def test_p7_a_bad_g_off_the_downside_row_is_no_issue(prepared: Prepared) -> None:
    """A Control row g of `n/a` and a Sensitivity row g of `5%` are not the Downside row's."""
    rows = (
        "s00 | Control | Control | 0 | 0 | a | n/a",
        "s01 | Mild | Sensitivity | 0.10 | 0 | a | 5%",
        _downside("0.05", "0"),
    )
    assert _g_issues(prepared, *rows) == ()


def test_p8_the_older_marker_alone_asks_nothing_of_g(prepared: Prepared) -> None:
    """Instructions with the designation marker only, and a table with no column."""
    old = f"# CP-2A\n\n{MARKER}. designation.\n\n{METHOD_MARK}method\n"
    rows = ("s00 | Control | Control | 0 | 0 | a", "s02 | Severe | Downside | 0.20 | 0.05 | a")
    assert _issues(prepared, _table(*rows, g=None), old) == ()
    bad = _table(CONTROL, _downside("0.05", "0.06"), header=G_HEADER, g=None)
    assert _issues(prepared, bad, old) == ()


def test_p9_both_instruction_blocks_state_the_column(tmp_path: Path, prepared: Prepared) -> None:
    """The free block and the pinned block both carry the marker before the method and name
    `Scheduled Part g`; the free block says `Anchor` gives the reason for g and
    the source of the scheduled change. The pinned list ends `Confidence | Scheduled Part g`."""
    assert prompts.CP2A_SCHEDULED_PART_CONTRACT == SCHEDULED
    free = prompts.STRESS_BLOCK
    assert f"\n\n{SCHEDULED}." in "\n\n" + free
    after = free.partition(SCHEDULED)[2]
    assert G in after
    assert "`Anchor`" in after
    assert "Anchor and Rationale" not in free
    assert "reason for g" in after and "source of the scheduled change" in after
    assert (
        ", as a fraction of the same base interest with at most four decimal places: "
        "0 when none, never above k." in after
    )
    free_head = _instructions(prepared, "CP-2A").partition(METHOD_MARK)[0]
    assert f"\n\n{SCHEDULED}." in free_head
    assert all(
        SCHEDULED not in _instructions(prepared, m) for m in prepared.ordered if m != "CP-2A"
    )
    fresh = tmp_path / "pinned"
    fresh.mkdir()
    pinned, _ = _prepared(fresh, PINS)
    pinned_head = _instructions(pinned, "CP-2A").partition(METHOD_MARK)[0]
    assert f"\n\n{SCHEDULED}." in pinned_head
    assert f"Confidence | {G}`" in pinned_head
    assert "Anchor and Rationale" not in pinned_head


def test_p10_the_new_header_still_finds_the_shock_columns(prepared: Prepared) -> None:
    """With `Scheduled Part g` last, a Control row that carries a shock is still read as one,
    so the shock columns were found."""
    rows = ("s00 | Control | Control | 0.1 | 0 | a | 0", _downside("0.05", "0"))
    (issue,) = _g_issues(prepared, *rows)
    assert "`Control` is on a row with a shock" in issue


def test_p11_a_fall_in_interest_does_not_read_as_a_stress(prepared: Prepared) -> None:
    """k -0.05 does not read as a share, as today: the row's decline 0.20 still stresses it, no
    issue is raised, and g is not examined against a k that cannot be stated."""
    assert _g_issues(prepared, CONTROL, _downside("-0.05", "0")) == ()
