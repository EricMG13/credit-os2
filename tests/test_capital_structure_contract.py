"""Answer key for CP-1's capital structure contract (S7-T6a, O-9).

The API this file specifies (T6 builds it in `src/deploy_workflow/owners/cpos_launch_tables.py`;
until then this file fails at import or on the new keyword):

- `CAPITAL_STRUCTURE_PIN == "Capital structure contract O9 v1"`, opening its own paragraph in
  `coverage_instructions("CP-1")` only.
- `coverage_issues(module, text, *, money, cash_bridge=False, capital_structure=False)`. With
  `capital_structure=True` (a new launch) CP-1 owes, for exactly one Period (rows may sit under any
  one Period whose End date is the Period table's latest), these Coverage rows: `enterprise value`
  (money), `enterprise value basis` (text: `book value` | `market value`), `enterprise value date`
  (date, YYYY-MM-DD), `equity value` (money), `equity value basis` (text), and `share of EV
  (<Facility>)` (`%`), ONE PER DISTINCT Facility named in the `### Chart data: debt stack` table (a
  repeated Facility name owes one share row; no debt stack, or one with no rows, owes none). Each
  may be `Not supplied: <reason>`; a stated value states its basis. The rows are not owed in the
  other periods. Values are plain decimals, the money unit rule applies, and nothing is computed.
  A second set under another period (even one with the same End date) is an issue; an unreadable
  Period table is an issue that names it.

Every expected value is hand-written here from the S7-T6a brief; none comes from production code.
The handoff is the S7-T0 builder's CP-1 (FY2023 and FY2024, every existing field valid) with a debt
stack and capital-structure rows appended.
"""

import pytest
from cash_bridge_helper import E, F, handoff

from deploy_workflow.owners.cpos_launch_tables import (
    CAPITAL_STRUCTURE_PIN,
    coverage_instructions,
    coverage_issues,
)

GAP = "Not supplied: not stated in the sources"
STACK = ("Senior secured term loan", "Senior notes", "Subordinated notes")
SHARES = {"Senior secured term loan": "43.6", "Senior notes": "29.1"}
NO_BALANCE = "Not supplied: balance not stated"
PERIODS = {"FY2023": F, "FY2024": E}


def stack_table(facilities: tuple[str, ...] = STACK) -> str:
    lines = ["### Chart data: debt stack", ""]
    lines += ["| Facility | Ranking | Secured | Amount | Cumulative leverage | Reporting unit |"]
    lines += ["| --- | --- | --- | --- | --- | --- |"]
    for rank, name in enumerate(facilities, 1):
        lines.append(f"| {name} | {rank} | Yes | 100 | 1.0 | US$m |")
    return "\n".join(lines) + "\n"


def values(
    *,
    ev_basis: str = "market value",
    ev_date: str = "2025-03-31",
    shares: dict[str, str] | None = None,
    ev_unit: str = "US$m",
) -> list[tuple[str, str, str]]:
    """(field, value, unit) for one full set of capital-structure rows (case 4's values)."""
    shares = {**SHARES, "Subordinated notes": NO_BALANCE} if shares is None else shares
    rows = [
        ("enterprise value", "2750", ev_unit),
        ("enterprise value basis", ev_basis, "text"),
        ("enterprise value date", ev_date, "date"),
        ("equity value", "1625", "US$m"),
        ("equity value basis", "market value", "text"),
    ]
    return rows + [(f"share of EV ({name})", v, "%") for name, v in shares.items()]


def gaps(facilities: tuple[str, ...] = STACK) -> list[tuple[str, str, str]]:
    """Case 3's rows: every capital-structure row `Not supplied`."""
    return [(f, GAP, u) for f, _, u in values(shares={n: GAP for n in facilities})]


def fy2024_rows_as_gaps(text: str, label: str, kind: str) -> list[str]:
    """FY2024's per-period Coverage rows re-labelled `label`: every figure a gap, the three period
    identity rows stated (their end date must equal the Period table's `2025-03-31`)."""
    stated = {"fiscal year end": "2024-09-30", "period kind": kind, "period end date": "2025-03-31"}
    out = []
    for row in text.splitlines():
        cells = [c.strip() for c in row.strip("|").split("|")]
        if (
            len(cells) == 5
            and cells[1] == "FY2024"
            and cells[3] in {"US$m", "%", "x", "date", "text"}
        ):
            value = stated.get(cells[0], GAP)
            out.append(f"| {cells[0]} | {label} | {value} | {cells[3]} | {cells[4]} |")
    return out


def build(
    rows_by_period: dict[str, list[tuple[str, str, str]]] | None = None,
    *,
    facilities: tuple[str, ...] | None = STACK,
    extra_periods: bool = False,
    period_header: str = "| Period | Start | End |",
) -> str:
    """The CP-1 handoff with the capital-structure rows under the named Periods and a debt stack."""
    text = handoff(PERIODS)
    rows: list[str] = []
    if extra_periods:
        text = text.replace(
            "| FY2024 | 2023-10-01 | 2024-09-30 |",
            "| FY2024 | 2023-10-01 | 2024-09-30 |\n| LTM Q1 2025 | 2024-04-01 | 2025-03-31 |"
            "\n| Q1 2025 | 2025-01-01 | 2025-03-31 |",
        )
        for label, kind in (("LTM Q1 2025", "LTM"), ("Q1 2025", "Q")):
            rows += fy2024_rows_as_gaps(text, label, kind)
    for label, found in (rows_by_period or {}).items():
        rows += [f"| {f} | {label} | {v} | {u} | Capital structure table |" for f, v, u in found]
    text = text.replace("| Period | Start | End |", period_header, 1)
    tail = "\n".join(rows) + "\n\n" if rows else "\n"
    stack = stack_table(facilities) + "\n" if facilities is not None else ""
    if facilities == ():
        stack = stack_table(()) + "\n"
    return text.replace("\n\n## Calculations", f"\n{tail}{stack}## Calculations", 1)


def issues(text: str, **keywords: bool) -> tuple[str, ...]:
    return coverage_issues("CP-1", text, money="US$m", capital_structure=True, **keywords)


def said(found: tuple[str, ...]) -> str:
    return " ".join(found)


LATEST = "FY2024"  # End 2024-09-30, the Period table's latest


# ------------------------------------------------------------------------------ 1. the instruction


def test_the_pin_opens_its_own_paragraph_in_cp1_only():
    assert CAPITAL_STRUCTURE_PIN == "Capital structure contract O9 v1"
    text = coverage_instructions("CP-1")
    assert "\n\nCapital structure contract O9 v1." in text
    for family in ("enterprise value: ", "equity value: ", "share of EV (<Facility>): "):
        assert family in text
    assert CAPITAL_STRUCTURE_PIN not in coverage_instructions("CP-1B")
    assert CAPITAL_STRUCTURE_PIN not in coverage_instructions("CP-2G")


# --------------------------------------------------------------------- 2-4, 10. owed and accepted


def test_a_new_launch_without_the_rows_is_sent_back_for_each_family():
    found = said(issues(build()))
    for name in (
        "enterprise value",
        "equity value",
        "enterprise value date",
        "share of EV (Senior notes)",
    ):
        assert name in found


def test_every_row_a_gap_is_accepted():
    assert issues(build({LATEST: gaps()})) == ()


def test_plain_decimals_with_stated_bases_and_a_gap_share_are_accepted():
    assert issues(build({LATEST: values()})) == ()


def test_the_rows_are_not_owed_in_the_other_periods():  # A2
    # FY2023 has no capital-structure rows; FY2024 has them all.
    assert issues(build({"FY2024": values()})) == ()


# ---------------------------------------------------------------------- 5-7, 15. a row's own form


def test_a_basis_other_than_book_or_market_value_is_an_issue():
    found = issues(build({LATEST: values(ev_basis="fair value")}))
    assert found and "enterprise value basis" in said(found)


def test_a_stated_value_states_its_basis():
    found = issues(build({LATEST: values(ev_basis="Not supplied: not stated")}))
    assert found


def test_a_date_that_is_not_iso_is_an_issue():
    found = issues(build({LATEST: values(ev_date="31/03/2025")}))
    assert found and "enterprise value date" in said(found)


def test_the_money_unit_rule_still_applies():  # A2
    assert issues(build({LATEST: values(ev_unit="x")}))


# --------------------------------------------------------------- 8, 16. which period carries them


def test_rows_under_a_period_that_is_not_the_latest_are_an_issue():
    assert issues(build({"FY2023": gaps()}))


def test_rows_under_two_periods_are_an_issue():
    assert issues(build({"FY2023": gaps(), "FY2024": gaps()}))


@pytest.mark.parametrize("label", ["LTM Q1 2025", "Q1 2025"])
def test_two_periods_ending_on_the_latest_date_either_may_carry_the_rows(label):
    # Hand-worked: both end 2025-03-31, later than FY2024's 2024-09-30; their other fields are gaps.
    assert issues(build({label: gaps()}, extra_periods=True)) == ()


def test_rows_under_both_periods_of_the_latest_date_are_an_issue():
    both = {"LTM Q1 2025": gaps(), "Q1 2025": gaps()}
    assert issues(build(both, extra_periods=True))


def test_rows_under_a_period_before_the_latest_date_are_an_issue_when_a_later_one_exists():
    assert issues(build({"FY2024": gaps()}, extra_periods=True))


# --------------------------------------------------------------------------- 9, 12, 13. facilities


def test_a_share_for_a_facility_not_in_the_debt_stack_is_an_issue():
    extra = gaps() + [("share of EV (Revolver)", GAP, "%")]
    assert issues(build({LATEST: extra}))


def test_a_debt_stack_facility_with_no_share_row_is_an_issue_naming_it():
    short = [row for row in gaps() if row[0] != "share of EV (Senior notes)"]
    found = issues(build({LATEST: short}))
    assert found and "share of EV (Senior notes)" in said(found)


def test_a_facility_name_with_brackets_is_accepted_as_written():
    stack = ("Notes (2029)",)
    rows = values(shares={"Notes (2029)": "12.5"})
    assert issues(build({LATEST: rows}, facilities=stack)) == ()
    assert issues(build({LATEST: gaps(stack)}, facilities=stack)) == ()


def test_a_repeated_facility_name_owes_one_share_row_per_distinct_name():
    # One per distinct Facility: `Senior notes` twice in the stack is one row, not two.
    stack = ("Senior notes", "Senior notes", "Subordinated notes")
    assert (
        issues(build({LATEST: gaps(("Senior notes", "Subordinated notes"))}, facilities=stack))
        == ()
    )
    found = issues(build({LATEST: gaps(("Subordinated notes",))}, facilities=stack))
    assert found and "share of EV (Senior notes)" in said(found)


@pytest.mark.parametrize(
    "stack", [None, ()], ids=["no debt stack table", "debt stack without rows"]
)
def test_without_a_debt_stack_facility_no_share_rows_are_owed(stack):
    no_shares = [row for row in gaps() if not row[0].startswith("share of EV")]
    assert issues(build({LATEST: no_shares}, facilities=stack)) == ()
    # the other four families are still owed
    found = said(issues(build(facilities=stack)))
    for name in (
        "enterprise value",
        "enterprise value basis",
        "equity value",
        "equity value basis",
    ):
        assert name in found


# ------------------------------------------------------------------------ 11, 14. gates and flags


def test_an_unreadable_period_table_is_an_issue_that_names_it():  # A3
    found = issues(build({LATEST: gaps()}, period_header="| Label | Start | End |"))
    assert found and "Period table" in said(found)


def test_the_default_does_not_owe_the_rows():
    text = build()
    assert coverage_issues("CP-1", text, money="US$m") == ()
    assert coverage_issues("CP-1", text, money="US$m", capital_structure=False) == ()


def test_the_cash_bridge_flag_alone_owes_only_working_capital():
    found = coverage_issues("CP-1", build(), money="US$m", cash_bridge=True)
    assert found and "working capital" in said(found)
    for name in ("enterprise value", "equity value", "share of EV"):
        assert name not in said(found)
