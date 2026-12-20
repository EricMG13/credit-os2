"""ENGINE-Q-009: a sector limit whose parameter names a sector that contains another listed
sector's name is still checked against its Sector_Exposure row. Synthetic workbooks only."""

from __future__ import annotations

from datetime import date

from deploy_vii.inputs.portfolio import validate_portfolio_bytes
from tools import synthetic_portfolio_workbooks as synth

RUN_DATE = date(2025, 3, 31)
COMPLIANCE = "Compliance_Monitor"
SECTOR_ROW = 5  # sheet row of the SECTOR compliance row (header is row 1)
NAMED = "Leisure Facilities & Services"
SHORT = ["Leisure", 1.0, 1, 10.0, 9.0, "Pass"]


def issues(spec: synth.Spec) -> list[tuple[str, str, str]]:
    report = validate_portfolio_bytes("w.xlsx", synth.workbook_bytes(spec), run_date=RUN_DATE)
    return [(i.sheet, i.cell, i.problem) for i in report.issues]


def mismatched(extra: list[list[object]]) -> synth.Spec:
    spec = synth.clean()
    spec.rows[COMPLIANCE][SECTOR_ROW - 1][8] = 4.0  # current_value; Sector_Exposure has 4.57
    spec.rows["Sector_Exposure"].extend(extra)  # type: ignore[arg-type]
    return spec


def sector_issue(found):
    return [i for i in found if (i[0], i[1]) == (COMPLIANCE, f"I{SECTOR_ROW}")]


def test_control_mismatch_without_extra_row_is_flagged():
    (issue,) = sector_issue(issues(mismatched([])))
    assert NAMED in issue[2]


def test_overlapping_shorter_sector_name_does_not_skip_the_cross_check():
    control = sector_issue(issues(mismatched([])))
    assert len(control) == 1
    assert sector_issue(issues(mismatched([SHORT]))) == control
    report = validate_portfolio_bytes(
        "w.xlsx", synth.workbook_bytes(mismatched([SHORT])), run_date=RUN_DATE
    )
    assert report.ok is False


def test_extra_overlapping_row_without_mismatch_adds_no_issue():
    spec = synth.clean()
    spec.rows["Sector_Exposure"].append(SHORT)  # type: ignore[arg-type]
    found = issues(spec)
    assert [i for i in found if i[0] == COMPLIANCE] == []
    assert validate_portfolio_bytes("w.xlsx", synth.workbook_bytes(spec), run_date=RUN_DATE).ok


def test_two_rows_with_the_same_sector_name_are_an_explicit_finding():
    spec = synth.clean()
    spec.rows["Sector_Exposure"].append([NAMED, 1.0, 1, 10.0, 9.0, "Pass"])
    found = [i for i in issues(spec) if (i[0], i[1]) == (COMPLIANCE, f"C{SECTOR_ROW}")]
    assert len(found) == 1
    assert "more than one Sector_Exposure row" in found[0][2]


def test_parameter_naming_no_listed_sector_gets_no_sector_cross_check():
    spec = synth.clean()
    spec.rows[COMPLIANCE][SECTOR_ROW - 1][2] = "Max single sector (candidate's sector: Nonexistent)"
    spec.rows[COMPLIANCE][SECTOR_ROW - 1][8] = 4.0
    assert sector_issue(issues(spec)) == []


def _with_energy_sectors(parameter: str) -> synth.Spec:
    spec = synth.clean()
    spec.rows["Sector_Exposure"].extend(
        [
            ["Clean Energy", 2.0, 2, 20.0, 18.0, "Pass"],
            ["Energy", 3.0, 3, 20.0, 17.0, "Pass"],
        ]
    )
    row = spec.rows[COMPLIANCE][SECTOR_ROW - 1]
    row[2], row[3], row[8], row[9] = parameter, 20.0, 2.0, 18.0
    return spec


def test_clean_energy_only_matches_clean_energy_not_energy():
    report = validate_portfolio_bytes(
        "w.xlsx",
        synth.workbook_bytes(_with_energy_sectors("Clean Energy limit 20%")),
        run_date=RUN_DATE,
    )
    assert report.ok, report.issues


def test_energy_and_clean_energy_both_match_as_ambiguous():
    found = [
        i
        for i in issues(_with_energy_sectors("Energy & Clean Energy limit 20%"))
        if (i[0], i[1]) == (COMPLIANCE, f"C{SECTOR_ROW}")
    ]
    assert len(found) == 1
    assert "more than one Sector_Exposure row" in found[0][2]
