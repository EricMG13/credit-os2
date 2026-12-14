"""Frozen S4 answer key, AK-19 to AK-22: the upstream carry check (D-A6) and the Blocked
acceptance (D661), on instructions that carry the contract marker only (D-A11). The wiring through
the launcher's `checker(layout)` is not exercised here; `carry_issues` is tested directly."""

import re
from pathlib import Path

import pytest
from test_cpos_launch import all_instructions

from deploy_workflow.credit_os_chips import MODULE_NAMES
from deploy_workflow.handoff_contract import HandoffTask
from deploy_workflow.method_specs import METHOD_MARK
from deploy_workflow.owners.cpos_launch_notice import request_notices
from deploy_workflow.prose_checks import prose_issues

PRODUCERS = ("CP-0", "CP-1", "CP-2", "CP-3", "CP-5")  # CP-6's required producers
CITED = ("CP-1", "CP-3", "CP-5", "CP-2D")  # CP-2D must not stand in for CP-2
BLOCKED_FRONT = "---\nmodule_id: CP-1\nmodule_status: Blocked\n---\n\n"
LIMITATION = "Financial foundation (CP-1) is Blocked, so the leverage work is restricted."
OPEN = "---\nmodule_id: CP-6\n---\n\n## Findings\n\n"


def names_cp1(issue: str) -> bool:
    return re.search(r"CP-1(?![\w-])", issue) is not None


def basis(*codes: str) -> str:
    return "Basis: " + "; ".join(f"{MODULE_NAMES[c]} ({c})" for c in codes) + "."


def answer(extra: tuple[str, ...] = (), front: str = "", limitation: str | None = None) -> str:
    paragraphs = [f"Finding {n} is stated here.\n{basis(*CITED, *extra)}" for n in range(26)]
    body = "### Bottom line\n\n" + "\n\n".join(paragraphs) + "\n"
    tail = f"\n### Limitations\n\n- {limitation}\n" if limitation else ""
    return front + OPEN + body + tail


def task(tmp_path: Path, blocked: bool = False, marked: bool = True) -> HandoffTask:
    prepared, texts = all_instructions(tmp_path, modules=("CP-6",))
    instructions = texts["CP-6"]
    if not marked:
        from deploy_workflow.owners.cpos_launch_carry import CARRY_RULE

        instructions = instructions.replace(CARRY_RULE, "")
    handoffs = {
        code: (
            (BLOCKED_FRONT if blocked and code == "CP-1" else "") + f"{code} handoff.\n"
        ).encode()
        for code in PRODUCERS
    }
    return HandoffTask(prepared.plan.run, "CP-6", instructions.encode(), {}, handoffs, 1, ())


def test_ak19_a_required_producer_never_cited_in_a_basis_line_is_an_issue(tmp_path):
    from deploy_workflow.owners.cpos_launch_carry import CARRY_PIN, carry_issues

    built = task(tmp_path)
    head = built.instructions.decode().partition(METHOD_MARK)[0]
    assert "\n\n" + CARRY_PIN + "." in "\n\n" + head  # the marker reaches built instructions
    issues = carry_issues(built, answer())
    assert any("Fundamental credit" in issue for issue in issues), issues


def test_ak20_one_basis_line_naming_the_producer_by_name_and_code_is_no_issue(tmp_path):
    from deploy_workflow.owners.cpos_launch_carry import carry_issues

    text = answer().replace(basis(*CITED), basis(*CITED, "CP-2"), 1)
    assert carry_issues(task(tmp_path), text) == ()


def test_ak21_a_consumer_told_of_a_blocked_producer_must_declare_or_name_it(tmp_path):
    from deploy_workflow.owners.cpos_launch_carry import carry_issues

    built = task(tmp_path, blocked=True)
    assert request_notices(built)  # AK-14's notice reaches this consumer
    cited = ("CP-2",)  # every other producer is cited too, so only the Blocked rule can fire
    silent = carry_issues(built, answer(cited))
    assert any(names_cp1(issue) for issue in silent), silent
    declared = carry_issues(built, answer(cited, front=BLOCKED_FRONT.replace("CP-1", "CP-6")))
    assert not any(names_cp1(issue) for issue in declared), declared
    named = carry_issues(built, answer(cited, limitation=LIMITATION))
    assert not any(names_cp1(issue) for issue in named), named
    # The Limitations line naming the Blocked producer is not a repeated limitation (prose check 7)
    # when the producer's handoff and an earlier consumer's carry the same line.
    earlier = OPEN + f"### Limitations\n\n- {LIMITATION}\n"
    accepted = {"CP-1": BLOCKED_FRONT + earlier, "CP-3": earlier}
    repeats = [
        i for i in prose_issues(answer(cited, limitation=LIMITATION), accepted) if "check 7" in i
    ]
    assert repeats == []


@pytest.mark.parametrize("blocked", (False, True), ids=("ak19-answer", "ak21-answer"))
def test_ak22_instructions_without_the_marker_get_no_carry_or_blocked_issue(tmp_path, blocked):
    from deploy_workflow.owners.cpos_launch_carry import CARRY_PIN, carry_issues

    built = task(tmp_path, blocked=blocked, marked=False)
    assert CARRY_PIN not in built.instructions.decode()
    assert carry_issues(built, answer(("CP-2",) if blocked else ())) == ()
