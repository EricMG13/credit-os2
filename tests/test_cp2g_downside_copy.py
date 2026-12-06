"""CP-2G copies CP-2A's designated Downside row (source:
`docs/rulings/2026-12-06-cp2a-downside-designation.md`:
"tell CP-2G to copy the Downside row"). Expected values are written by hand."""

import logging
from pathlib import Path

import pytest

from deploy_workflow.method_specs import METHOD_MARK
from deploy_workflow.owners import cpos_forecast
from deploy_workflow.owners import cpos_launch_prompts as prompts
from deploy_workflow.owners.cpos import HandoffTask
from deploy_workflow.owners.cpos_launch import _shock_issues
from tests.quality_loop.test_d_orc_008_pins import _prepared

MARKER = "CP-2G downside copy contract v1"
FIXTURES = Path(__file__).parent / "fixtures" / "tdg_sol_high_2026_11_13"
CP1 = (FIXTURES / "CP-1-tables.md").read_text(encoding="utf-8")
BLOCK = (FIXTURES / "CP-2G-forecast-block.md").read_text(encoding="utf-8")
DESIGNATED = (
    "## Findings\n\n<!-- table-id: T2DS.1 -->\n"
    "| Scenario ID | Name | Designation | EBITDA decline s | Cash-interest increase k |\n"
    "|---|---|---|---|---|\n"
    "| s00 | Control | Control | 0 | 0 |\n"
    "| s01 | Mild | Sensitivity | 0.10 | 0.30 |\n"
    "| s02 | Severe | Downside | 0.20 | 0.05 |\n"
    "| s03 | Tail | Sensitivity | 0.40 | 0.30 |\n"
)
OLDER = (
    "## Findings\n\n<!-- table-id: T2DS.1 -->\n"
    "| Scenario ID | Name | EBITDA decline s | Cash-interest increase k |\n"
    "|---|---|---|---|\n"
    "| s00 | Control | 0 | 0 |\n"
    "| s01 | Mild | 0.10 | 0.30 |\n"
    "| s02 | Severe | 0.20 | 0.05 |\n"
)
WITH_MARKER = f"intro\n\n{MARKER}. copy the Downside row.\n\n{METHOD_MARK}method"
WITHOUT_MARKER = f"intro\n\n{METHOD_MARK}method"


def _inputs(rate: str, decline: str = "0.2") -> cpos_forecast.ForecastInputs:
    block = BLOCK.replace('"rate_increase": "0.0184"', f'"rate_increase": "{rate}"')
    block = block.replace('"ebitda_decline": "0.2"', f'"ebitda_decline": "{decline}"')
    return cpos_forecast.parse(block, CP1)


def _issues(
    inputs: cpos_forecast.ForecastInputs, cp2a: str, instructions: str = WITH_MARKER
) -> tuple[str, ...]:
    run = _prepared_run()
    task = HandoffTask(run, "CP-2G", instructions.encode(), {}, {"CP-2A": cp2a.encode()}, 1, ())
    return _shock_issues(task, inputs)


_RUN: list = []


def _prepared_run():  # the run record only; _shock_issues reads none of it
    if not _RUN:
        import tempfile

        _RUN.append(_prepared(Path(tempfile.mkdtemp()), None)[0].plan.run)
    return _RUN[0]


def test_the_forecast_block_states_the_downside_copy_contract() -> None:
    block = prompts.FORECAST_BLOCK
    assert prompts.CP2G_DOWNSIDE_COPY_CONTRACT == MARKER
    assert f"\n\n{MARKER}." in "\n\n" + block
    rule = block.partition(f"\n\n{MARKER}.")[2]
    for word in ("T2DS.1", "`Designation`", "`Downside`", "no `Designation` column", "null"):
        assert word in rule
    assert "copied unchanged from one CP-2A scenario row" in block  # the older wording stays


def test_a_shock_equal_to_the_downside_row_passes() -> None:
    assert _issues(_inputs("0.05"), DESIGNATED) == ()


def test_a_shock_equal_to_a_sensitivity_row_names_the_downside_pair() -> None:
    issues = _issues(_inputs("0.30", "0.10"), DESIGNATED)
    assert len(issues) == 1
    assert "0.20 / 0.05" in issues[0]
    assert "`Downside`" in issues[0]
    assert "null" in issues[0]


def test_the_control_pair_is_not_the_downside() -> None:
    assert len(_issues(_inputs("0", "0"), DESIGNATED)) == 1


def test_a_null_shock_passes() -> None:
    inputs = _inputs("0.05").model_copy(update={"downside_shock": None})
    assert _issues(inputs, DESIGNATED) == ()


def test_the_decimal_comparison_ignores_trailing_zeros() -> None:
    assert _issues(_inputs("0.0500", "0.2000"), DESIGNATED) == ()


def test_without_the_marker_any_scenario_row_passes() -> None:
    assert _issues(_inputs("0.30", "0.10"), DESIGNATED, WITHOUT_MARKER) == ()
    issues = _issues(_inputs("0.07"), DESIGNATED, WITHOUT_MARKER)
    assert len(issues) == 1
    assert "copy one CP-2A scenario" in issues[0]


def test_a_cp_2a_without_a_designation_column_keeps_the_older_verdicts() -> None:
    assert "Designation" not in OLDER
    assert _issues(_inputs("0.30", "0.10"), OLDER) == ()
    assert len(_issues(_inputs("0.07"), OLDER)) == 1


@pytest.mark.parametrize(
    "designations",
    [("Sensitivity", "Sensitivity", "Sensitivity"), ("Downside", "Downside", "Sensitivity")],
    ids=["none", "two"],
)
def test_a_designation_that_is_not_exactly_one_downside_keeps_the_older_verdicts(
    designations: tuple[str, ...],
) -> None:
    cp2a = DESIGNATED
    for old, new in zip(
        ("Sensitivity | 0.10", "Downside | 0.20", "Sensitivity | 0.40"), designations, strict=True
    ):
        cp2a = cp2a.replace(old, f"{new} | {old.partition('| ')[2]}")
    assert cp2a.count("Downside") == designations.count("Downside")
    assert _issues(_inputs("0.30", "0.10"), cp2a) == ()
    assert len(_issues(_inputs("0.07"), cp2a)) == 1


def test_an_unreadable_downside_row_keeps_the_older_verdicts(
    caplog: pytest.LogCaptureFixture,
) -> None:
    cp2a = DESIGNATED.replace("0.20 | 0.05", "20% | 5 points")
    with caplog.at_level(logging.WARNING):
        assert _issues(_inputs("0.30", "0.10"), cp2a) == ()


@pytest.mark.parametrize(("rate", "decline"), [("0.05", "0.20"), ("0", "0")])
def test_a_downside_row_that_is_not_stressed_is_not_copied(rate: str, decline: str) -> None:
    cp2a = (
        "## Findings\n\n<!-- table-id: T2DS.1 -->\n"
        "| Scenario ID | Name | Designation | EBITDA decline s | Cash-interest increase k |\n"
        "|---|---|---|---|---|\n"
        "| s00 | Control | Control | 0 | 0 |\n"
        "| s02 | Severe | Downside | 0 | 0 |\n"
    )
    assert _issues(_inputs(rate, decline), cp2a) == ()


def test_retained_real_block_keeps_its_verdict_without_a_designation() -> None:
    """Retained real output, TransDigm as of 2024-09-30, outdated alternative-issuer evidence;
    block-scope only. The module sent 0.2 / 0.0184, which is no row of its CP-2A table (0 / 0,
    0.2 / 0.3, 0.4 / 0.3), so it is sent back, with or without the marker."""
    cp2a = "## Findings\n\n" + (FIXTURES / "CP-2A-T2DS.1.md").read_text(encoding="utf-8")
    assert "Designation" not in cp2a
    for instructions in (WITH_MARKER, WITHOUT_MARKER):
        issues = _issues(_inputs("0.0184"), cp2a, instructions)
        assert len(issues) == 1
        assert "(0.2 / 0.0184) is not a CP-2A scenario" in issues[0]
        assert "0.2000 / 0.3000" in issues[0]
    assert _issues(_inputs("0.3000", "0.2000"), cp2a) == ()


def test_a_readable_downside_row_with_another_unreadable_row_logs_no_fail_open(
    caplog: pytest.LogCaptureFixture,
) -> None:
    cp2a = DESIGNATED.replace("0.10 | 0.30", "n/a | n/a")
    with caplog.at_level(logging.WARNING):
        issues = _issues(_inputs("0.30", "0.40"), cp2a)
    assert len(issues) == 1
    assert "is not CP-2A's Downside row" in issues[0]
    assert not [r for r in caplog.records if "not checked against downside_shock" in r.getMessage()]


def test_the_rule_states_each_ruling_d3_fallback_case() -> None:
    rule = " ".join(prompts.DOWNSIDE_COPY_RULE.split())
    assert "has no `Designation` column" in rule
    assert "has not exactly one `Downside`" in rule
    assert "shocks that do not read or are not stressed, copy any scenario row" in rule
    assert "stays null when no shock was supplied or no row can be copied" in rule
