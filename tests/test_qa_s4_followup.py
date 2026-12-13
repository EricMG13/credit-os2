"""PR 668 review findings at the carry and launcher acceptance boundaries."""

from dataclasses import replace

import pytest
from test_cpos_launch import all_instructions
from test_qa_s4_carry import BLOCKED_FRONT, CITED, answer, basis, task

from deploy_workflow.owners.cpos_launch import checker
from deploy_workflow.owners.cpos_launch_carry import CARRY_RULE, carry_issues


@pytest.fixture(scope="module")
def committee_task(tmp_path_factory):
    return task(tmp_path_factory.mktemp("committee"), blocked=True)


@pytest.mark.parametrize(
    ("limitation", "expected"),
    [
        pytest.param(
            "Financial foundation is Blocked, so we rely on Fundamental credit.",
            ("Fundamental credit (CP-2)",),
            id="reliance-is-not-an-acknowledgement",
        ),
        ("Financial foundation and Fundamental credit are Blocked.", ()),
        ("The Blocked upstream modules are Financial foundation, Fundamental credit.", ()),
        ("Financial foundation is Blocked.\n- Fundamental credit is Blocked.", ()),
        ("Financial foundation is Blocked; Fundamental credit is Blocked.", ()),
    ],
)
def test_two_blocked_producers(committee_task, limitation, expected):
    built = replace(
        committee_task,
        handoffs={
            **committee_task.handoffs,
            "CP-2": BLOCKED_FRONT.replace("CP-1", "CP-2").encode(),
        },
    )
    issues = carry_issues(built, answer(limitation=limitation))
    assert tuple(issue.split(" is Blocked:")[0] for issue in issues) == expected


@pytest.mark.parametrize(
    "limitation",
    [
        "Financial foundation is unavailable because it is Blocked.",
        "Financial foundation is Blocked, so we rely on Fundamental credit.",
    ],
)
def test_single_blocked_producer_keeps_item_matching(committee_task, limitation):
    assert carry_issues(committee_task, answer(("CP-2",), limitation=limitation)) == ()


@pytest.mark.parametrize(
    ("citation", "cited"),
    [
        pytest.param("Fundamental credit (CP-2), earlier run.", False, id="earlier-run"),
        pytest.param("Liquidity (CP-2).", False, id="wrong-name"),
        pytest.param("Fundamental credit; Liquidity (CP-2).", False, id="name-in-other-item"),
        ("Fundamental credit (CP-2).", True),
        ("**Fundamental credit** (CP-2); Liquidity (CP-2D).", True),
        ("Fundamental credit handoff (CP-2).", True),
        ("Financial foundation (CP-1), Fundamental credit (CP-2).", True),
        ("Fundamental credit (CP-2), earlier run; Fundamental credit (CP-2).", True),
        ("__FUNDAMENTAL   CREDIT__ ( CP-2 ).", True),
    ],
)
def test_current_basis_item_names_the_producer(committee_task, citation, cited):
    built = replace(committee_task, handoffs={**committee_task.handoffs, "CP-1": b"CP-1 handoff."})
    text = answer().replace(basis(*CITED), f"{basis('CP-3', 'CP-5')}\nBasis: {citation}", 1)
    issues = carry_issues(built, text)
    expected = () if cited else ("Cite Fundamental credit (CP-2)",)
    assert tuple(issue.split(" in at least one")[0] for issue in issues) == expected


@pytest.mark.parametrize("conjunction", ["and", "&", "&amp;"])
def test_business_and_governance_reader_name(committee_task, conjunction):
    built = replace(committee_task, module_id="CP-2", handoffs={"CP-1A": b"CP-1A handoff."})
    assert carry_issues(built, f"Basis: Business {conjunction} governance (CP-1A).\n") == ()


@pytest.mark.parametrize("marked", [True, False], ids=["current-instructions", "old-instructions"])
def test_checker_only_exempts_blocked_repeat_on_marked_instructions(
    tmp_path, committee_task, marked
):
    prepared, _ = all_instructions(tmp_path, modules=("CP-6",))
    limitation = "Financial foundation is Blocked, so its leverage work is restricted."
    text = answer(("CP-2",), limitation=limitation)
    built = replace(
        committee_task,
        instructions=committee_task.instructions
        if marked
        else committee_task.instructions.replace(CARRY_RULE.encode(), b""),
        accepted={"CP-1": BLOCKED_FRONT.encode(), "CP-3": text.encode()},
    )
    repeats = [
        issue for issue in checker(prepared.layout)(built, text.encode()) if "check 7" in issue
    ]
    assert len(repeats) == int(not marked), repeats
