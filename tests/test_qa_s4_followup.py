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
    ("limitation", "expected"),
    [
        pytest.param(
            "Financial foundation is Blocked, so we rely on Fundamental credit.",
            ("Fundamental credit (CP-2)",),
            id="reliance-is-not-an-acknowledgement",
        ),
        pytest.param(
            "Financial foundation is Blocked. We rely on Fundamental credit.",
            ("Fundamental credit (CP-2)",),
            id="reliance-in-next-sentence",
        ),
        pytest.param(
            "Financial foundation is Blocked, since we rely on Fundamental credit.",
            ("Fundamental credit (CP-2)",),
            id="causal-since",
        ),
        pytest.param(
            "Financial foundation is Blocked pending the 10-K. We rely on Fundamental credit.",
            ("Fundamental credit (CP-2)",),
            id="sentence-after-10-k",
        ),
        pytest.param(
            "Financial foundation is Blocked (missing FY25 filings). "
            "We rely on Fundamental credit.",
            ("Fundamental credit (CP-2)",),
            id="sentence-after-parenthesis",
        ),
        pytest.param(
            "Financial foundation is Blocked and Fundamental credit supplies the leverage.",
            ("Fundamental credit (CP-2)",),
            id="and-starts-unrelated-predicate",
        ),
        pytest.param(
            "We rely on Fundamental credit because Financial foundation is Blocked.",
            ("Fundamental credit (CP-2)",),
            id="because-introduces-acknowledgement",
        ),
        pytest.param(
            "Financial foundation is Blocked. Fundamental credit is not Blocked.",
            ("Fundamental credit (CP-2)",),
            id="negated-status",
        ),
        pytest.param(
            "Financial foundation is Blocked. Fundamental credit is Blocked-adjacent.",
            ("Fundamental credit (CP-2)",),
            id="hyphenated-status",
        ),
        pytest.param(
            "Blocked inputs include Financial foundation and Fundamental credit is not Blocked.",
            ("Financial foundation (CP-1)", "Fundamental credit (CP-2)"),
            id="list-runs-into-negated-predicate",
        ),
        pytest.param(
            "Financial foundation and Fundamental credit have since been marked Blocked.",
            (),
            id="temporal-since",
        ),
        pytest.param(
            "Blocked upstream inputs (e.g., Financial foundation and Fundamental credit) "
            "are omitted.",
            (),
            id="abbreviation-with-comma",
        ),
        pytest.param(
            "Financial foundation and Fundamental credit for Acme Inc. are Blocked.",
            ("Financial foundation (CP-1)", "Fundamental credit (CP-2)"),
            id="company-abbreviation",
        ),
        pytest.param(
            "The U.S. filing review left Financial foundation Blocked. "
            "Fundamental credit is Blocked.",
            ("Financial foundation (CP-1)",),
            id="initialism-and-sentence-end",
        ),
        pytest.param(
            "Neither Financial foundation nor Fundamental credit is Blocked.",
            ("Financial foundation (CP-1)", "Fundamental credit (CP-2)"),
            id="neither-nor",
        ),
        ("**Financial foundation** is Blocked. **Fundamental credit** is Blocked.", ()),
        ("Financial foundation (CP-1) and Fundamental credit (CP-2) are Blocked.", ()),
        ("Both `CP-1` & the **FUNDAMENTAL   CREDIT** handoff (CP-2) are now Blocked.", ()),
        ("Blocked required upstream handoffs include: CP-1, CP-2.", ()),
        ("Blocked inputs CP-1 and CP-2", ()),
        ("Because CP-1 and CP-2 are Blocked, the leverage work is restricted.", ()),
        ("Financial foundation and Fundamental credit are Blocked.", ()),
        ("The Blocked upstream modules are Financial foundation, Fundamental credit.", ()),
        ("Financial foundation is Blocked.\n- Fundamental credit is Blocked.", ()),
        ("Financial foundation is Blocked; Fundamental credit is Blocked.", ()),
    ],
)
def test_two_blocked_producers(two_blocked_task, limitation, expected):
    issues = carry_issues(two_blocked_task, answer(limitation=limitation))
    assert tuple(issue.split(" is Blocked:")[0] for issue in issues) == expected
    for issue, label in zip(issues, expected, strict=True):
        assert f'"{label.split(" (")[0]} is Blocked"' in issue


@pytest.mark.parametrize(
    "limitation",
    [
        "As Financial foundation is Blocked, leverage is restricted.",
        "Since Financial foundation is Blocked, leverage is restricted.",
        "Leverage is restricted, as Financial foundation is Blocked.",
        "Upstream status: Financial foundation is Blocked.",
        "The sources are missing, so Financial foundation is Blocked.",
        "Leverage cannot be assessed while Financial foundation is Blocked.",
        "The U.S. filing review is incomplete and Financial foundation is Blocked.",
        "We omitted the Blocked upstream inputs (Financial foundation).",
    ],
    ids=["as", "since", "comma-as", "colon", "so", "while", "initialism", "blocked-list"],
)
def test_blocked_acknowledgement_within_item(two_blocked_task, limitation):
    text = answer(limitation=f"{limitation} Fundamental credit is Blocked.")
    assert carry_issues(two_blocked_task, text) == ()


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
        pytest.param("Fundamental credit; Liquidity (CP-2).", False, id="name-in-other-item"),
        ("Fundamental credit (CP-2).", True),
        ("**Fundamental credit** (CP-2); Liquidity (CP-2D).", True),
        ("Fundamental credit handoff (CP-2).", True),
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
