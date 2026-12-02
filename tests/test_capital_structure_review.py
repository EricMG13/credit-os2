"""Answer key for the T6 review fixes to ruling C-R19.

Number boundaries: the enterprise value cell and the facility Amount cell must each appear in a
`Worked out from` Basis without being preceded by a digit or by a digit followed by `.`/`,`, and
without being followed by a digit or by `.`/`,` followed by a digit. A worked-out share needs a
stated facility amount. A basis row (`enterprise value basis`, `equity value basis`) whose
value row is `Not supplied: <reason>` is not a contradiction. Every expected value is hand-written.
"""

from typing import TypedDict, Unpack

from cash_bridge_helper import E, F, handoff

from deploy_workflow.owners.cpos_launch_tables import coverage_issues

GAP = "Not supplied: not stated"
TERM = "share of EV (Senior secured term loan)"
SUB = "share of EV (Subordinated notes)"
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


class Case(TypedDict, total=False):
    ev: str
    ev_basis: str
    ev_date: str
    equity: str
    equity_basis: str
    term: tuple[str, str]
    sub: tuple[str, str]
    notes: tuple[str, str]


def build(**overrides: Unpack[Case]) -> str:
    """CP-1 handoff with the capital-structure rows under FY2024 and the debt stack."""
    unstated = ("Not supplied: balance not stated", "Table")
    case: Case = {
        "ev": "2750",
        "ev_basis": "market value",
        "ev_date": "2025-03-31",
        "equity": "1625",
        "equity_basis": "market value",
        "term": ("43.6", WORKED),
        "sub": unstated,
        "notes": unstated,
    }
    case.update(overrides)
    ev, ev_basis, ev_date = case["ev"], case["ev_basis"], case["ev_date"]
    equity, equity_basis = case["equity"], case["equity_basis"]
    term, sub, notes = case["term"], case["sub"], case["notes"]
    src = "Capital structure table"
    rows_ = [
        ("enterprise value", ev, "US$m", src),
        ("enterprise value basis", ev_basis, "text", src),
        ("enterprise value date", ev_date, "date", src),
        ("equity value", equity, "US$m", src),
        ("equity value basis", equity_basis, "text", src),
        (TERM, term[0], "%", term[1]),
        ("share of EV (Senior notes)", notes[0], "%", notes[1]),
        (SUB, sub[0], "%", sub[1]),
    ]
    tail = "\n".join(f"| {f} | FY2024 | {v} | {u} | {b} |" for f, v, u, b in rows_)
    text = handoff({"FY2023": F, "FY2024": E})
    return text.replace("\n\n## Calculations", f"\n{tail}\n\n{STACK}\n## Calculations", 1)


def issues(text: str) -> tuple[str, ...]:
    return coverage_issues("CP-1", text, money="US$m", capital_structure=True)


def names_worked(found: tuple[str, ...], field: str) -> bool:
    return any(field in i and "Worked out from" in i for i in found)


def test_ev_inside_a_longer_number_is_an_issue():
    found = issues(build(ev="275"))
    assert names_worked(found, TERM)


def test_ev_with_an_extra_leading_digit_is_an_issue():
    basis = "Worked out from enterprise value 12750 and the facility amount 1,200"
    assert names_worked(issues(build(term=("43.6", basis))), TERM)


def test_trailing_full_stop_after_the_amount_is_accepted():
    basis = "Worked out from enterprise value 2750 and the facility amount 1,200."
    assert issues(build(term=("43.6", basis))) == ()


def test_exact_ev_and_amount_are_accepted():
    assert issues(build()) == ()


def test_worked_out_share_of_an_unstated_amount_is_an_issue():
    basis = (
        "Worked out from enterprise value 2750 and the facility amount "
        "Not supplied: balance not stated"
    )
    found = issues(build(sub=("10.0", basis)))
    assert names_worked(found, SUB)


def test_ev_basis_of_an_unstated_ev_is_an_issue():
    found = issues(build(ev=GAP, ev_date=GAP, term=(GAP, "Table")))
    assert any("enterprise value basis" in i for i in found)


def test_equity_basis_of_an_unstated_equity_value_is_an_issue():
    found = issues(build(equity=GAP, equity_basis="book value"))
    assert any("equity value basis" in i for i in found)


def test_unstated_ev_with_unstated_basis_and_date_is_not_an_issue_about_the_basis():
    found = issues(build(ev=GAP, ev_basis=GAP, ev_date=GAP, term=(GAP, "Table")))
    assert not any("enterprise value basis" in i for i in found)
