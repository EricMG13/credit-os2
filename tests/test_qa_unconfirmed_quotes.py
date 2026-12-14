"""D997: CP-2H, CP-3D and CP-6 are told that an unconfirmed quote supports nothing, and obeying
that is never refused by the launcher's own checks. Synthetic names and figures only."""

import hashlib
import re
from pathlib import Path

import pytest

from deploy_workflow.context import CONTEXT_SOURCE_ID
from deploy_workflow.handoff_contract import HandoffTask
from deploy_workflow.owners import cpos_launch
from deploy_workflow.owners.cpos_launch_tables import (
    UNCONFIRMED_QUOTE_MODULES,
    UNCONFIRMED_QUOTE_RULE,
)
from proof.launcher import canned_handoff
from tests.test_cpos_launch import all_instructions

GAP = "Not supplied: quote identity unconfirmed"
PIN = "Unconfirmed quote contract R08 v1."
HANDOFFS = Path(__file__).resolve().parents[1] / "proof/handoffs"


@pytest.fixture(scope="module")
def widest(tmp_path_factory):
    folder = tmp_path_factory.mktemp("quotes")
    return (*all_instructions(folder, "deep_credit_assessment"), folder / "context.json")


def test_only_cp_2h_cp_3d_and_cp_6_are_told_once(widest):
    _, texts, _ = widest
    assert set(texts) >= UNCONFIRMED_QUOTE_MODULES
    told = {m for m, t in texts.items() if PIN in t}
    assert told == {"CP-2H", "CP-3D", "CP-6"}
    for module in told:
        assert texts[module].count(UNCONFIRMED_QUOTE_RULE) == 1


def test_the_rule_names_what_went_wrong():
    flat = " ".join(UNCONFIRMED_QUOTE_RULE.split())
    assert "difference against a peer or index" in flat
    assert " rating," in flat
    assert "Calling them indicative does not make them usable." in flat
    assert "Confirmed quotes, and the peers' and benchmarks' own, stay." in flat
    assert "—" not in flat
    assert not re.search(r"\bCP-\w+", flat)
    assert UNCONFIRMED_QUOTE_RULE.endswith("\n\n")


def _replace(
    handoff: str, register: str, instrument: str, columns: tuple[str, ...]
) -> tuple[str, int]:
    """Put the gap in the named columns of the instrument's rows in one register."""
    lines = handoff.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(f"#### {register} "))
    header = lines[start + 2].strip("| ").split(" | ")
    wanted = [header.index(c) for c in columns]
    count = 0
    for i in range(start + 4, len(lines)):
        if lines[i].startswith("#"):
            break
        cells = lines[i].strip("| ").split(" | ")
        if cells[0] == instrument:
            for w in wanted:
                cells[w] = GAP
                count += 1
            lines[i] = "| " + " | ".join(cells) + " |"
    return "\n".join(lines) + "\n", count


# register, the instrument whose row it holds, the cells the rule empties
CASES = [
    ("T3E.3", "Synthetic secured notes", ("spread/yield", "curve residual")),
    ("T3E.4", "Synthetic unsecured notes", ("spread/yield/price", "difference")),
    ("T3E.5", "Synthetic secured notes", ("implied default/loss/break-even",)),
]


def _task(prepared, module: str, instructions: str, context: Path) -> HandoffTask:
    return HandoffTask(
        run=prepared.plan.run,
        module_id=module,
        instructions=instructions.encode(),
        sources={CONTEXT_SOURCE_ID: context.read_bytes()},
        handoffs={},
        attempt=1,
        feedback=(),
    )


@pytest.mark.parametrize(("register", "instrument", "columns"), CASES)
def test_obeying_the_rule_in_cp_3d_adds_no_refusal(widest, register, instrument, columns):
    prepared, texts, context = widest
    sources = {CONTEXT_SOURCE_ID: hashlib.sha256(context.read_bytes()).hexdigest()}
    case = f"{prepared.plan.run.issuer_name} as of {prepared.plan.run.as_of}."
    original = canned_handoff({"module_id": "CP-3D", "sources": sources, "handoffs": {}}, case)
    changed, replaced = _replace(original, register, instrument, columns)
    assert replaced > 0, f"{register}: no cell of {instrument} reached"
    assert changed != original
    check = cpos_launch.checker(prepared.layout)
    task = _task(prepared, "CP-3D", texts["CP-3D"], context)
    before = set(check(task, original.encode()))
    after = set(check(task, changed.encode()))
    # the unchanged answer is whole enough to reach the report adapter, so the check ran
    assert not any("report adapter refused" in issue for issue in before)
    assert after - before == set()


@pytest.mark.parametrize("module", ["CP-2H", "CP-6"])
def test_cp_2h_and_cp_6_proof_handoffs_hold_no_quote_figure_to_empty(module):
    # D: the control. Neither proof handoff carries a quote spread, curve or default cell, so
    # there is nothing for the rule to empty and no refusal case to build; a CP-3D-only case
    # above is the whole of C. If this fails, a quote appeared and C must be extended to it.
    text = (HANDOFFS / f"{module}.md").read_text().lower()
    assert not re.search(r"\b(spread|yield|curve residual|implied default)\b", text)
