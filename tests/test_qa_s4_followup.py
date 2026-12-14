"""PR 668 review findings at the carry and launcher acceptance boundaries."""

from dataclasses import replace
from time import perf_counter

import pytest
from test_cpos_launch import all_instructions
from test_qa_s4_carry import BLOCKED_FRONT, CITED, answer, basis, task

from deploy_workflow.owners.cpos_launch import checker
from deploy_workflow.owners.cpos_launch_carry import CARRY_RULE, carry_issues


@pytest.fixture(scope="module")
def committee_task(tmp_path_factory):
    return task(tmp_path_factory.mktemp("committee"), blocked=True)


@pytest.fixture
def two_blocked_task(committee_task):
    return replace(
        committee_task,
        handoffs={
            **committee_task.handoffs,
            "CP-2": BLOCKED_FRONT.replace("CP-1", "CP-2").encode(),
        },
    )


@pytest.mark.parametrize(
    ("limitation", "refused"),
    [
        ("{F} is Blocked, so we rely on {G}.", "G"),
        ("{F} is Blocked, since we rely on {G}.", "G"),
        ("We rely on {G}, and {F} is Blocked.", "G"),
        ("Although we rely on {G}, {F} is Blocked.", "G"),
        ("We rely on {G} because {F} is Blocked.", "G"),
        ("{F} is Blocked pending the 10-K. We rely on {G}.", "G"),
        ("{F} is Blocked (missing FY25 filings). We rely on {G}.", "G"),
        ("{F} is Blocked and {G} supplies the leverage.", "G"),
        ("{F} is Blocked. {G} is not Blocked.", "G"),
        ("{F} is Blocked. {G} is Blocked-adjacent.", "G"),
        ("Unlike {F}, {G} is Blocked.", "F"),
        ("The U.S. filing review left {F} Blocked. {G} is Blocked.", "F"),
        ("{F} is Blocked. Re{G} is Blocked.", "G"),
        ("{F} is Blocked. CP-2 is Blocked.", "G"),
        ("{F} and {G} for Acme Inc. are Blocked.", "FG"),
        ("Blocked upstream inputs ({F} and {G}) are omitted.", "FG"),
        ("{F} is Blocked; {G} is Blocked.", ""),
        ("**{F} (CP-1)** is Blocked. {G} (CP-2) is Blocked.", ""),
        ("As {F} is Blocked, leverage is restricted. {G} is Blocked.", ""),
        ("Since {F} is Blocked, leverage is restricted. {G} is Blocked.", ""),
        ("The sources are missing, so {F} is Blocked. {G} is Blocked.", ""),
        ("{F} is Blocked.\n- {G} is Blocked.", ""),
        # A joint "are Blocked" statement contains neither exact phrase.
        ("{F} and {G} are Blocked.", "FG"),
        # The exact phrase for G appears even inside a neither/nor statement.
        ("Neither the {F} nor the {G} is Blocked.", "F"),
    ],
)
def test_two_blocked_producers(two_blocked_task, limitation, refused):
    names = {"F": "Financial foundation", "G": "Fundamental credit"}
    labels = {"F": "Financial foundation (CP-1)", "G": "Fundamental credit (CP-2)"}
    issues = carry_issues(two_blocked_task, answer(limitation=limitation.format(**names)))
    assert tuple(issue.split(" is Blocked:")[0] for issue in issues) == tuple(
        labels[producer] for producer in refused
    )
    for issue, producer in zip(issues, refused, strict=True):
        assert f'"{names[producer]} is Blocked"' in issue


def test_long_limitation_finishes_in_under_one_second(two_blocked_task):
    limitation = (
        "Financial foundation is Blocked. " + " and ".join(["CP-2"] * 2500) + " supplies leverage."
    )
    text = answer(limitation=limitation)
    start = perf_counter()
    issues = carry_issues(two_blocked_task, text)
    assert perf_counter() - start < 1
    assert tuple(issue.split(" is Blocked:")[0] for issue in issues) == (
        "Fundamental credit (CP-2)",
    )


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
        pytest.param("Fundamental credit, Liquidity (CP-2).", False, id="intervening-text"),
        pytest.param("Fundamental credit (CP-2), previous run.", False, id="previous-run"),
        pytest.param("Prior run: Fundamental credit (CP-2).", False, id="prior-run"),
        pytest.param("Fundamental credit; Liquidity (CP-2).", False, id="name-in-other-item"),
        ("Fundamental credit (CP-2).", True),
        ("**Fundamental credit** (CP-2); Liquidity (CP-2D).", True),
        ("Fundamental credit handoff (CP-2).", True),
        ("Fundamental credit module (CP-2).", True),
        ("Fundamental credit (CP-2), previous run; Fundamental credit (CP-2).", True),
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


@pytest.mark.parametrize(
    ("citation", "expected"),
    [
        pytest.param(
            "Financial foundation (CP-1), Fundamental credit (CP-2).", (), id="matching-codes"
        ),
        pytest.param(
            "Financial foundation (CP-2), Fundamental credit (CP-1).",
            ("Cite Financial foundation (CP-1)", "Cite Fundamental credit (CP-2)"),
            id="swapped-codes",
        ),
    ],
)
def test_comma_separated_basis_pairs(committee_task, citation, expected):
    built = replace(committee_task, handoffs={**committee_task.handoffs, "CP-1": b"CP-1 handoff."})
    other_basis = basis("CP-3", "CP-5")
    text = answer().replace(basis(*CITED), other_basis)
    text = text.replace(other_basis, f"Basis: {citation}", 1)
    issues = carry_issues(built, text)
    assert tuple(issue.split(" in at least one")[0] for issue in issues) == expected


@pytest.mark.parametrize("conjunction", ["and", "&", "&amp;"])
def test_business_and_governance_reader_name(committee_task, conjunction):
    built = replace(committee_task, module_id="CP-2", handoffs={"CP-1A": b"CP-1A handoff."})
    assert carry_issues(built, f"Basis: Business {conjunction} governance (CP-1A).\n") == ()


@pytest.mark.parametrize("conjunction", ["&", "&amp;"])
def test_blocked_business_and_governance_reader_name(committee_task, conjunction):
    built = replace(
        committee_task,
        module_id="CP-2",
        handoffs={
            "CP-1": BLOCKED_FRONT.encode(),
            "CP-1A": BLOCKED_FRONT.replace("CP-1", "CP-1A").encode(),
        },
    )
    limitation = (
        f"Financial foundation is Blocked. `__BUSINESS  {conjunction}  GOVERNANCE__` is Blocked."
    )
    assert carry_issues(built, answer(limitation=limitation)) == ()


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
