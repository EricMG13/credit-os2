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
    ("old", "new"),
    [
        ("47m EUR and 47m USD", "USD 47m"),
        ("47m EUR", "47m USD"),
        ("EUR 47m", "USD 47m"),
        ("USD 47m", "USD (47m)"),
        ("USD 47m", "USD 47bn"),
        ("3.5%", "3.5x"),
        ("5 March 2027", "5 March 2028"),
        ("| 47 | x |", "| 47m | x |"),
    ],
)
def test_changed_or_removed_value_is_reported(old: str, new: str) -> None:
    assert len(lost_values(old, new)) == 1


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
