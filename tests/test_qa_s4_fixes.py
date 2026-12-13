"""S4 review regressions for repair alerts and Blocked producer handling."""

import pytest
from test_qa_s4_carry import answer, task

from deploy_workflow.owners.cpos_launch_carry import carry_issues
from deploy_workflow.prose_checks import lost_values, prose_issues


@pytest.mark.parametrize(("status", "expected"), [("Blocked", 0), ("Complete", 1)])
def test_only_a_blocked_producer_excuses_a_repeated_limitation(status: str, expected: int) -> None:
    text = answer(limitation="Legal & covenants is Blocked, so the covenant work is restricted.")
    accepted = {"CP-4": f"---\nmodule_id: CP-4\nmodule_status: {status}\n---\n\n" + text}
    if status == "Blocked":
        accepted["CP-5"] = text
    assert sum("check 7" in issue for issue in prose_issues(text, accepted)) == expected


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        ("47m EUR and 47m USD", "USD 47m", ["EUR 47m"]),
        ("47m EUR", "47m USD", ["EUR 47m"]),
        ("EUR 47m", "USD 47m", ["EUR 47m"]),
        ("USD 47m", "USD (47m)", ["USD 47m"]),
        ("USD 47m", "USD 47bn", ["USD 47m"]),
        ("3.5%", "3.5x", ["3.5%"]),
        ("5 March 2027", "5 March 2028", ["5 March 2027"]),
        ("| 47 | x |", "| 47m | x |", ["47"]),
        ("12.5 months and USD 47m", "USD 12.5m and USD 47m", ["12.5"]),
        ("| USD 500m, EUR 1,000 |", "| USD 500m, EUR 1,000m |", ["EUR 1,000"]),
        ("| USD 500m, USD 1,000 |", "| USD 500m, USD 1,000m |", ["USD 1,000"]),
        ("| 60% EUR debt |", "| 60% of debt is in EUR |", []),
        ("24.5% IRR", "24.5% on an internal rate of return basis", []),
        ("| `196 - 150` |", "| 46 |", ["150"]),
        ("| 3813, 4173, FY2024 USD million |", "| USD 3813m |", ["4173"]),
        ("| USD 4m and 5m |", "| USD 4m and EUR 5m |", ["5m"]),
    ],
)
def test_repair_reports_exact_removed_values(old: str, new: str, expected: list[str]) -> None:
    assert [entry["value"] for entry in lost_values(old, new)] == expected


@pytest.mark.parametrize(
    "text",
    [
        answer(limitation="Legal & covenants is Blocked, limiting Fundamental credit."),
        answer() + "\nBasis points were used. Fundamental credit (CP-2).\n",
    ],
)
def test_required_basis_cite_cannot_be_replaced_by_other_text(tmp_path, text: str) -> None:
    assert any("Fundamental credit" in issue for issue in carry_issues(task(tmp_path), text))


def test_wrapped_blocked_item_names_producer(tmp_path) -> None:
    built = task(tmp_path, blocked=True)
    text = answer(("CP-2",), limitation="Financial foundation is\n  Blocked.")
    assert carry_issues(built, text) == ()
    (issue,) = carry_issues(built, answer(("CP-2",)))
    assert "CP-1" in issue and "without its code" in issue
