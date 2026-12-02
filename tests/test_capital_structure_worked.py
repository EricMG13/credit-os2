"""Own tests for the worked-out share rule of the CP-1 capital structure contract (C-R19).

Expected values are hand-written: the debt stack's Amount is `100` for every facility
(`test_capital_structure_contract.stack_table`) and its EV is `2750`.
"""

from test_capital_structure_contract import GAP, LATEST, build, issues, values

from deploy_workflow.owners.cpos_launch_tables import coverage_instructions


def _rows(basis: str, ev: str = "2750"):
    rows = [(f, ev if f == "enterprise value" else v, u) for f, v, u in values()]
    text = build({LATEST: rows})
    old = "| share of EV (Senior notes) | FY2024 | 29.1 | % | Capital structure table |"
    assert old in text
    return text.replace(old, f"| share of EV (Senior notes) | FY2024 | 29.1 | % | {basis} |")


def test_the_instruction_names_the_worked_out_basis():
    assert "starting `Worked out from`" in coverage_instructions("CP-1")


def test_a_worked_share_naming_both_cells_as_written_is_accepted():
    assert issues(_rows("Worked out from enterprise value 2750 and Senior notes amount 100")) == ()


def test_a_worked_share_missing_the_enterprise_value_is_an_issue():
    found = " ".join(issues(_rows("Worked out from Senior notes amount 100")))
    assert "share of EV (Senior notes)" in found


def test_a_worked_share_missing_the_facility_amount_is_an_issue():
    found = " ".join(issues(_rows("Worked out from enterprise value 2750")))
    assert "share of EV (Senior notes)" in found


def test_a_worked_share_with_an_unstated_enterprise_value_is_an_issue():
    text = build({LATEST: [(f, GAP if f == "enterprise value" else v, u) for f, v, u in values()]})
    text = text.replace("Capital structure table |", "Worked out from 100 |")
    assert "needs a stated `enterprise value`" in " ".join(issues(text))


def test_the_prefix_is_case_sensitive_and_other_bases_are_not_checked():
    assert issues(_rows("worked out from nothing")) == ()
    assert issues(_rows("The notes' filing states 29.1%")) == ()
