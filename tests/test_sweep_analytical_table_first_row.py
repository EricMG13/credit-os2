"""A table without a delimiter row has its second row checked as data (ANALYTICAL-Q-025)."""

from deploy_workflow.prose_checks import gap_severity_issues, key_figures_issues

CP1 = "| Measure | Value |\n|---|---|\n| Revenue | USD 1,250 million |\n"
HEAD = "### Key figures\n\n| Measure | Value | Period | Source |\n"


def test_key_figures_checks_first_row_without_delimiter() -> None:
    text = HEAD + "| Revenue | USD 9,999 million | FY24 | s |\n"
    assert any("9,999" in i for i in key_figures_issues(text, CP1))


def test_key_figures_with_delimiter_unchanged() -> None:
    text = HEAD + "|---|---|---|---|\n| Revenue | USD 9,999 million | FY24 | s |\n"
    assert len(key_figures_issues(text, CP1)) == 1
    ok = HEAD + "|---|---|---|---|\n| Revenue | USD 1,250 million | FY24 | s |\n"
    assert key_figures_issues(ok, CP1) == ()


def test_gap_severity_checks_first_row_without_delimiter() -> None:
    text = "## Gaps\n\n| Gap | Severity |\n| a | Bogus |\n"
    assert any("row 1: Severity must be" in i for i in gap_severity_issues("CP-X", text))


def test_gap_severity_with_delimiter_ok() -> None:
    text = "## Gaps\n\n| Gap | Severity |\n|---|---|\n| a | Material |\n"
    assert gap_severity_issues("CP-X", text) == ()
