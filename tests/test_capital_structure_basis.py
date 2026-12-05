"""Answer key for ruling C-R19: a worked-out `share of EV (<Facility>)` states its inputs.

A CP-1 Coverage row `share of EV (<Facility>)` whose Basis starts `Worked out from` must contain,
as substrings, the stated `enterprise value` Value cell exactly as written and that Facility's
`Chart data: debt stack` Amount cell exactly as written; otherwise
`coverage_issues("CP-1", text, money="US$m", capital_structure=True)` returns an issue naming the
row's field. A worked-out share while `enterprise value` is `Not supplied: ...` is an issue. Any
other Basis is source-stated and not checked this way. Every expected value is hand-written.
"""

from cash_bridge_helper import E, F, handoff

from deploy_workflow.owners.cpos_launch_tables import coverage_issues

GAP = "Not supplied: not stated in the sources"
TERM = "share of EV (Senior secured term loan)"
WORKED = "Worked out from enterprise value 2750 and the facility amount 1,200"
STACK = (
    "### Chart data: debt stack\n\n"
    "| Facility | Ranking | Secured | Amount | Cumulative leverage | Reporting unit |\n"
    "| --- | --- | --- | --- | --- | --- |\n"
    "| Senior secured term loan | 1 | Yes | 1,200 | 2.4 | US$m |\n"
    "| Senior notes | 2 | No | 800 | 4.0 | US$m |\n"
    "| Subordinated notes | 3 | No | Not supplied: balance not stated | "
    "Not supplied: no balance | US$m |\n"
)


def build(
    term_share: str = "43.6",
    term_basis: str = WORKED,
    *,
    ev: str = "2750",
    notes: tuple[str, str] = ("Not supplied: balance not stated", "Capital structure table"),
    ev_basis: str = "Capital structure table",
) -> str:
    """CP-1 handoff with the capital-structure rows under FY2024 and the debt stack."""
    ev_gap = ev.startswith("Not supplied")
    rows = [
        ("enterprise value", ev, "US$m", ev_basis),
        ("enterprise value basis", GAP if ev_gap else "market value", "text", ev_basis),
        ("enterprise value date", GAP if ev_gap else "2025-03-31", "date", ev_basis),
        ("equity value", "1625", "US$m", "Capital structure table"),
        ("equity value basis", "market value", "text", "Capital structure table"),
        (TERM, term_share, "%", term_basis),
        ("share of EV (Senior notes)", notes[0], "%", notes[1]),
        ("share of EV (Subordinated notes)", "Not supplied: balance not stated", "%", "Table"),
    ]
    tail = "\n".join(f"| {f} | FY2024 | {v} | {u} | {b} |" for f, v, u, b in rows)
    text = handoff({"FY2023": F, "FY2024": E})
    return text.replace("\n\n## Calculations", f"\n{tail}\n\n{STACK}\n## Calculations", 1)


def issues(text: str) -> tuple[str, ...]:
    return coverage_issues("CP-1", text, money="US$m", capital_structure=True)


def test_worked_out_share_with_ev_and_amount_is_accepted():
    assert issues(build()) == ()


def test_worked_out_share_missing_the_amount_is_an_issue_naming_the_row():
    found = issues(build(term_basis="Worked out from enterprise value 2750"))
    assert any(TERM in i and "Worked out from" in i for i in found)


def test_worked_out_share_with_neither_input_is_an_issue_naming_the_row():
    found = issues(build(term_basis="Worked out from the debt stack"))
    assert any(TERM in i and "Worked out from" in i for i in found)


def test_source_stated_share_is_not_checked_this_way():
    assert issues(build(term_basis="Lender presentation, page 12")) == ()


def test_worked_out_share_while_enterprise_value_is_not_supplied_is_an_issue():
    found = issues(build(ev="Not supplied: not stated", ev_basis=GAP))
    assert any(TERM in i and "Worked out from" in i for i in found)


def test_second_facility_is_checked_against_its_own_amount():
    ok = build(notes=("29.1", "Worked out from enterprise value 2750 and the facility amount 800"))
    assert issues(ok) == ()


def test_default_does_not_check_the_basis():
    """Controller correction: the old contract still refuses unknown fields.

    The basis rule is not applied.
    """
    worked = build(term_basis="Worked out from enterprise value 2750")
    stated = build(term_basis="Lender presentation, page 12")
    assert coverage_issues("CP-1", worked, money="US$m", capital_structure=False) == (
        coverage_issues("CP-1", stated, money="US$m", capital_structure=False)
    )
