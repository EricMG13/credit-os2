"""S6b T0: `rate_increase` with its base and the published-row comparison (D659, D-A4, D-A11,
D-C5), the answer key as tests. Every expected value is a literal from the plan rows and
`.superpowers/sdd/qa-root-cause/s6/CONTRACT-S6b.md` (millions, scale 1); none is read back from
production code. The fixtures ak28_cp2g.md and ak29_cp2g.md are read and changed in memory only,
each edit listed in the docstring of the test that makes it."""

import json
import re
import tempfile
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from test_cpos_forecast_review import _cp1 as review_cp1
from test_cpos_forecast_withholding_on_acceptance import _forecast as withholding_forecast
from test_cpos_launch import good_task

from deploy_workflow.handoff_contract import HandoffTask
from deploy_workflow.method_specs import METHOD_MARK
from deploy_workflow.owners import cpos_forecast, cpos_launch
from deploy_workflow.owners import cpos_launch_prompts as prompts
from deploy_workflow.owners.cpos_launch import _forecast_issues
from tests.quality_loop.test_d_orc_008_pins import _prepared
from tests.test_qa_s6_facilities import _ak29_cp1

MARKER = "CP-2G forecast rows contract v1"
FIXTURES = Path(__file__).parent / "fixtures" / "qa_root_cause" / "s6"
HEADING = "### Forecast inputs (machine-readable)"
V2 = "cpos-forecast-inputs/2"
MARKED = f"intro\n\n{MARKER}. compare every row.\n\n{METHOD_MARK}m"
UNMARKED = f"intro\n\n{METHOD_MARK}m"
DOWNSIDE_ROWS = ("interest", "coverage", "FCF", "closing cash", "net leverage")
CP2A = (
    "## Findings\n\n<!-- table-id: T2DS.1 -->\n"
    "| Scenario ID | Name | Designation | EBITDA decline s | Cash-interest increase k | "
    "Scheduled Part g |\n"
    "|---|---|---|---|---|---|\n"
    "| s00 | Control | Control | 0 | 0 | 0 |\n"
    "| s02 | Severe | Downside | 0.2000 | 0.3420 | 0.3170 |\n"
)


def _cp2a(decline: str, k: str, g: str | None = None) -> str:
    """A CP-2A T2DS.1 holding a control row and a Downside row s02; `g` None writes the older
    table with no `Scheduled Part g` column."""
    column = "" if g is None else " Scheduled Part g |"
    divider = "" if g is None else "---|"
    zero = "" if g is None else " 0 |"
    cell = "" if g is None else f" {g} |"
    return (
        "## Findings\n\n<!-- table-id: T2DS.1 -->\n"
        "| Scenario ID | Name | Designation | EBITDA decline s | Cash-interest increase k |"
        f"{column}\n"
        f"|---|---|---|---|---|{divider}\n"
        f"| s00 | Control | Control | 0 | 0 |{zero}\n"
        f"| s02 | Severe | Downside | {decline} | {k} |{cell}\n"
    )


# The fixed first lines of `scope_limits` (D999, B2 of S6-D995-OPTION-B.md), written out here and
# never read back from production code.
L1 = (
    "The downside raises this forecast's own interest by the part of the stress case's "
    "increase that is not already scheduled."
)
L2 = (
    "The downside adds no interest stress, because the stress case's increase is already in "
    "this forecast."
)
L3 = (
    "The stress case does not say how much of its interest increase is already scheduled, so "
    "the downside's interest may be too high."
)
L4 = (
    "The stress case counts part of its interest increase as already scheduled, but this "
    "forecast's own interest rises by less than that, so the downside's interest may be too low."
)
BRACKETED = ("interest", "taxes", "wc", "capex")  # CP-1 prints these outflows in brackets


def _split(name: str) -> tuple[str, dict[str, Any]]:
    """The fixture's text before its inputs block, and that block parsed."""
    text = (FIXTURES / name).read_text(encoding="utf-8")
    head, _, tail = text.partition(HEADING)
    return head.split("\n", 1)[1], json.loads(tail.split("```json\n", 1)[1].split("\n```", 1)[0])


def _join(head: str, inputs: dict[str, Any]) -> str:
    return f"## Findings\n{head}{HEADING}\n\n```json\n{json.dumps(inputs)}\n```\n"


def _ak28(
    base: str | None = "1525.1",
    rate: str = "0.01895",
    schema: str = V2,
    limit: str | None = None,
) -> str:
    """ak28_cp2g.md with `schema_version` and, in `downside_shock`, `rate_increase` and
    `rate_increase_base` set as named; `base` None leaves the key out; a `limit` becomes the first
    line of `scope_limits`. Wrapped under `## Findings` with its first heading line dropped."""
    head, inputs = _split("ak28_cp2g.md")
    inputs["schema_version"] = schema
    inputs["downside_shock"]["rate_increase"] = rate
    if limit is not None:
        inputs["scope_limits"].insert(0, limit)
    if base is not None:
        inputs["downside_shock"]["rate_increase_base"] = base
    return _join(head, inputs)


def _ak28_cp1() -> str:
    """CP-1 printing the ak28 block's ten base cells under their own row labels, FY2024."""
    _, inputs = _split("ak28_cp2g.md")
    rows = []
    for key, cell in inputs["base"].items():
        printed = f"{int(cell['amount']):,}"
        rows.append(
            f"| {cell['row']} | {f'({printed})' if key in BRACKETED else printed} | USD millions |"
        )
    return "\n".join(["| Line item | FY2024 | Unit |", "| --- | --- | --- |", *rows, ""])


def _ak29(cell: str = "24306", schema: str = V2, base: str = "1545.1465") -> tuple[str, str]:
    """ak29_cp2g.md and its CP-1, changed as S6a's test changes it (`treatment` "refinanced"
    on every facility except "Receivables facility" "repaid" with `undrawn` "163", and
    "Revolving facility" `undrawn` "843"), plus `schema_version`, `rate_increase_base` and the
    T2H.5 FY2025 Base closing-debt cell (24306 as written) set to `cell`."""
    head, inputs = _split("ak29_cp2g.md")
    for facility in inputs["facilities"]:
        facility["treatment"] = "refinanced"
        if facility["name"] == "Receivables facility":
            facility.update(treatment="repaid", undrawn="163")
        if facility["name"] == "Revolving facility":
            facility["undrawn"] = "843"
    inputs["schema_version"] = schema
    if schema == V2:
        inputs["downside_shock"]["rate_increase_base"] = base
    old = "| FY2025 | Base | 24880 / 6261 | 0 | 574 | 1545.146500 | 24306 / 2693.303300 |"
    assert old in head
    head = head.replace(old, old.replace("24306 /", f"{cell} /"))
    return _join(head, inputs), _ak29_cp1(inputs["facilities"])


_RUN: list[Any] = []


def tmp_path_factory_dir() -> Path:
    return Path(tempfile.mkdtemp())


def _task(tmp_path: Path, instructions: str, cp1: str, cp2a: str | None = None) -> HandoffTask:
    if not _RUN:  # the run record only; the checks read none of it
        _RUN.append(_prepared(tmp_path_factory_dir(), None)[0].plan.run)
    run = _RUN[0]
    handoffs = {"CP-1": cp1.encode()} | ({} if cp2a is None else {"CP-2A": cp2a.encode()})
    return HandoffTask(run, "CP-2G", instructions.encode(), {}, handoffs, 1, ())


def _issues(tmp_path: Path, text: str, instructions: str = MARKED, cp2a: str | None = CP2A):
    return _forecast_issues(_task(tmp_path, instructions, _ak28_cp1(), cp2a), text)


def _replace_once(text: str, old: str, new: str) -> str:
    assert text.count(old) == 1, old
    return text.replace(old, new)


def test_ak28a_verbatim_block_is_sent_back_naming_the_base_and_the_fy2025_downside_rows(
    tmp_path: Path,
) -> None:
    """ak28_cp2g.md as retained (schema /1, 0.3420, no base) except wrapped under `## Findings`."""
    issues = _issues(tmp_path, _ak28(None, "0.3420", "cpos-forecast-inputs/1"), cp2a=CP2A)
    assert any("rate_increase_base" in issue for issue in issues)
    (rows,) = [issue for issue in issues if "FY2025" in issue]
    for label in DOWNSIDE_ROWS:
        assert f"FY2025 Downside {label}" in rows


def test_r1_ak28b_rate_increase_over_its_base_gives_the_spec_downside_and_no_issue(
    tmp_path: Path,
) -> None:
    """R1. CP-2A's Downside row has k 0.3420 and g 0.3170 (CP2A), so the rate is
    1.3420 / 1.3170 - 1 = 0.018983, and the stated 0.01895 is within 0.0001 of it. Interest is
    1,525.144 x 1.01895 = 1,554.0, as the fixture prints it; the first line of `scope_limits` is
    L1. Use _ak28's schema /2, rate 0.01895 and base 1525.1. Correct these Downside cells:

    Row               Column         FY2026 old -> new     FY2027 old -> new
    T2H.4 Downside    CFO            1,046.4 -> 1,052.2     1,202.4 -> 1,214.0
    T2H.4 Downside    FCF              766.0 -> 771.8         905.2 -> 916.8
    T2H.5 Downside    Opening cash          (same)          3,108.4 -> 3,114.1
    T2H.5 Downside    Interest       1,554.0 -> 1,548.2     1,554.0 -> 1,542.5
    T2H.5 Downside    Closing cash   3,108.4 -> 3,114.1     3,921.6 -> 3,938.9
    T2H.5 Downside    Liquidity      3,635.4 -> 3,641.1     4,448.6 -> 4,465.9
    T2H.6 Downside    Coverage         2.31x -> 2.32x         2.45x -> 2.47x
    T2H.6 Downside    FCF / debt       3.10% -> 3.13%         3.68% -> 3.73%

    Independent Decimal calculation from the inputs block, without intermediate rounding:
    grow revenue 10%, 7%, 6% from 7,940. EBITDA is revenue * 0.4802 * 0.8.
    Interest is opening debt * 0.0613 * 1.01895. CFO is EBITDA less interest and
    revenue * 0.1059 (tax and working capital); FCF subtracts revenue * 0.03 (capex).
    Cash starts at 6,261 and adds FCF less repayments (93, 92, 92) and dividends
    (4,348, 0, 0). Downside liquidity adds the printed 527 spread over closing cash.
    Coverage is EBITDA / interest. Gross leverage is closing debt / EBITDA.
    Net leverage is (closing debt - closing cash) / EBITDA. Both round as printed.
    FCF / debt uses closing debt. Control FCF / closing cash from the same arithmetic:
    FY2025 Base 1481.9722 / 3301.9722, FY2026 Base 1698.1712 / 4908.1434,
    FY2027 Base 1896.8677 / 6713.0111, FY2025 Downside 614.2574 / 2434.2574.
    """
    text = _ak28(limit=L1)
    for prefix, old, new in (
        (
            "| FY2026 | Downside | 9,345.4 | 3,590.1 | 38.42% |",
            " 1,046.4 | 280.4 | 766.0 | Synthetic |",
            " 1,052.2 | 280.4 | 771.8 | Synthetic |",
        ),
        (
            "| FY2027 | Downside | 9,906.1 | 3,805.5 | 38.42% |",
            " 1,202.4 | 297.2 | 905.2 | Synthetic |",
            " 1,214.0 | 297.2 | 916.8 | Synthetic |",
        ),
        (
            "| FY2026 | Downside | 24,787 / 2,434.4 | 0 | 92 |",
            " 1,554.0 | 24,695 / 3,108.4 | 3,635.4 |",
            " 1,548.2 | 24,695 / 3,114.1 | 3,641.1 |",
        ),
        (
            "| FY2027 | Downside | 24,695 /",
            " 3,108.4 | 0 | 92 | 1,554.0 | 24,603 / 3,921.6 | 4,448.6 |",
            " 3,114.1 | 0 | 92 | 1,542.5 | 24,603 / 3,938.9 | 4,465.9 |",
        ),
        (
            "| FY2026 | Downside | 6.88x / 6.01x |",
            " 2.31x | 3.10% | Not calculable: synthetic case |",
            " 2.32x | 3.13% | Not calculable: synthetic case |",
        ),
        (
            "| FY2027 | Downside | 6.47x / 5.43x |",
            " 2.45x | 3.68% | Not calculable: synthetic case |",
            " 2.47x | 3.73% | Not calculable: synthetic case |",
        ),
    ):
        text = _replace_once(text, prefix + old, prefix + new)
    downside = cpos_forecast.calculated_cases(text)["DOWNSIDE"][0]
    for key, want, tolerance in (
        ("interest", "1554.0", "0.1"),
        ("coverage", "2.16", "0.01"),
        ("fcf", "614.4", "0.6"),
        ("closing_cash", "2434.4", "2.4"),
        ("net_leverage", "6.66", "0.01"),
    ):
        assert abs(Decimal(downside[key]["amount"]) - Decimal(want)) <= Decimal(tolerance), key
    issues = _issues(tmp_path, text, cp2a=CP2A)
    assert not [i for i in issues if any(table in i for table in ("T2H.4", "T2H.5", "T2H.6"))]
    assert not [i for i in issues if "rate_increase_base" in i or "FY2025" in i]
    assert not [i for i in issues if "`rate_increase`" in i or "scope_limits" in i]


def test_ak28b_flat_downside_interest_is_sent_back_for_both_later_years(tmp_path: Path) -> None:
    """Set the rate and base as in AK-28b (with L1), leaving the retained tables unchanged."""
    issues = _issues(tmp_path, _ak28(limit=L1), cp2a=CP2A)
    assert any("FY2026 Downside interest 1,554.0" in issue for issue in issues)
    assert any("FY2027 Downside interest 1,554.0" in issue for issue in issues)


def test_r15_ak28c_i_a_base_unlike_pythons_forward_interest_names_both(tmp_path: Path) -> None:
    """R15. rate_increase_base "1158" (rate_increase "0.01895", schema /2, L1)."""
    issues = _issues(tmp_path, _ak28("1158", limit=L1))
    assert any(re.search(r"1,?158", i) and re.search(r"1,?525\.1", i) for i in issues)


def test_r2_ak28c_ii_a_rate_unlike_the_unscheduled_part_of_the_stress_names_the_right_one(
    tmp_path: Path,
) -> None:
    """R2's shape. k 0.3420 and g 0.3170 give 1.3420 / 1.3170 - 1 = 0.018983 (to six decimals).
    rate_increase "0.05" with rate_increase_base "1525.1" and L1 is refused; the message names
    the rate the rule gives. Message words the code writer must produce: `rate_increase` and
    `rate_increase` should be 0.018983."""
    issues = _issues(tmp_path, _ak28("1525.1", "0.05", limit=L1), cp2a=CP2A)
    (issue,) = [i for i in issues if "`rate_increase`" in i]
    assert "`rate_increase` should be 0.018983" in issue


def _row_issue_words(issue: str) -> None:
    for word in ("FY2025", "Base", "closing debt"):
        assert word in issue
    assert re.search(r"24,?793", issue)
    assert re.search(r"24,?306", issue)
    assert "python's computation" not in issue.casefold()


def test_ak30_one_edited_cell_gives_one_row_issue_without_the_copy_instruction(
    tmp_path: Path,
) -> None:
    """The S6a AK-29 answer (see `_ak29`) with the T2H.5 FY2025 Base closing-debt cell 24306
    edited to 24793, rate_increase_base "1545.1465", schema /2, marked instructions."""
    text, cp1 = _ak29(cell="24793")
    (issue,) = _forecast_issues(_task(tmp_path, MARKED, cp1), text)
    _row_issue_words(issue)


def test_ak30_control_the_unedited_answer_has_no_row_issue(tmp_path: Path) -> None:
    """Same as the row above with the cell left at 24306."""
    text, cp1 = _ak29()
    assert _forecast_issues(_task(tmp_path, MARKED, cp1), text) == ()


def test_d917_closing_debt_outside_one_unit_is_sent_back(tmp_path: Path) -> None:
    """Change AK-29's FY2025 Base T2H.5 closing debt from 24306 to 24330 (within 0.1%)."""
    text, cp1 = _ak29(cell="24330")
    (issue,) = _forecast_issues(_task(tmp_path, MARKED, cp1), text)
    assert "FY2025 Base closing debt 24330 against 24,306" in issue


@pytest.mark.parametrize(
    ("closing_cash", "expected_issue"),
    [("2695", None), ("2697", "FY2025 Base closing cash 2697 against 2,693")],
    ids=["within-point-one-percent", "outside-point-one-percent"],
)
def test_d917_closing_cash_uses_the_larger_tolerance(
    tmp_path: Path, closing_cash: str, expected_issue: str | None
) -> None:
    """Change AK-29's FY2025 Base T2H.5 closing cash from 2693.303300 to 2695 or 2697."""
    text, cp1 = _ak29()
    old = "| FY2025 | Base | 24880 / 6261 | 0 | 574 | 1545.146500 | 24306 / 2693.303300 |"
    text = _replace_once(text, old, old.replace("2693.303300", closing_cash))
    issues = _forecast_issues(_task(tmp_path, MARKED, cp1), text)
    if expected_issue is None:
        assert issues == ()
    else:
        (issue,) = issues
        assert expected_issue in issue


def test_e5_a_v2_block_whose_row_differs_is_withheld_and_a_v1_block_is_not() -> None:
    """The edited answer of row ak30 and, for v1, the same text with schema /1 and no base."""
    text, cp1 = _ak29(cell="24793")
    with pytest.raises(ValueError, match=r"FY2025 Base closing debt"):
        cpos_forecast.model_files(cp1.encode(), text.encode())
    v1, cp1 = _ak29(cell="24793", schema="cpos-forecast-inputs/1")
    assert "forecast_exact.json" in cpos_forecast.model_files(cp1.encode(), v1.encode())


def test_e6_the_old_net_leverage_send_back_no_longer_copies_pythons_computation(
    tmp_path: Path,
) -> None:
    """The existing withholding test's unmarked 1.70x downside net leverage over its CP-1."""
    _, task, _ = good_task(tmp_path, "CP-2G")
    task = HandoffTask(
        **{**task.__dict__, "handoffs": {"CP-1": review_cp1("FY2025", "none").encode()}}
    )
    (issue,) = cpos_launch._forecast_issues(
        task, withholding_forecast(("100", "200", "300"), "1.70x")
    )
    assert "FY2026 1.70x against 1.8040x" in issue
    assert "from python's computation" not in issue.casefold()


def test_d_a11_unmarked_instructions_run_no_base_check(tmp_path: Path) -> None:
    """The verbatim block (schema /1, no base) and the same block as /2 with base "1158"."""
    verbatim = _ak28(None, "0.3420", "cpos-forecast-inputs/1")
    for text in (verbatim, _ak28("1158")):
        issues = _issues(tmp_path, text, UNMARKED, CP2A)
        assert not [i for i in issues if "rate_increase_base" in i]


def test_e7_the_forecast_block_states_the_rows_contract() -> None:
    block = prompts.FORECAST_BLOCK
    assert f"\n\n{MARKER}." in "\n\n" + block
    assert "rate_increase_base" in block
    assert "must be the one Python computes" not in block
