"""D-ORC-008: the CP-2A instructions state the pinned scenarios and acceptance holds them."""

import json
import re
from dataclasses import replace
from pathlib import Path

import pytest

from deploy_workflow.method_scripts import register_table
from deploy_workflow.method_specs import METHOD_MARK
from deploy_workflow.owners.cpos import HandoffTask
from deploy_workflow.owners.cpos_launch import Prepared, checker, prepare
from tests.test_cpos_launch import context_file, issuer_folder

ROOT = Path(__file__).resolve().parents[2]

# SYNTHETIC pins: two scenarios. The expected fractions are the percentages over 100, by hand.
PINS = {
    "scenarios": [
        {"ebitda_decline_pct": "20", "interest_increase_pct": "10"},
        {"ebitda_decline_pct": "35", "interest_increase_pct": "12.5"},
    ],
    "rationale": "Committee stress cases",
}
MARKER = "CP-2A pinned scenarios contract v1"
CONTROL = "s00 | 0 | 0"
FIRST = "s01 | 0.20 | 0.10"
SECOND = "s02 | 0.35 | 0.125"


def _prepared(tmp_path: Path, pins: object) -> tuple[Prepared, bytes]:
    settings = context_file(tmp_path, "lite_credit_assessment")
    data = json.loads(settings.read_text())
    data["assumptions"]["cp2a"] = pins
    settings.write_text(json.dumps(data))
    prepared = prepare(
        settings, issuer_folder(tmp_path), tmp_path / "out", config="sol-medium", cap="20"
    )
    return prepared, settings.read_bytes()


def _instructions(prepared: Prepared, module: str) -> str:
    return (prepared.directory / prepared.plan.instructions[module].path).read_text()


def _pin_issues(prepared: Prepared, context: bytes, text: str, instructions: str = "") -> list[str]:
    """The pin lines among the checker's issues for a CP-2A answer (the rest are other rules')."""
    task = HandoffTask(
        prepared.plan.run,
        "CP-2A",
        (instructions or _instructions(prepared, "CP-2A")).encode(),
        {"annual.txt": b"Net sales", "context": context},
        {},
        1,
        (),
    )
    issues = checker(prepared.layout)(task, text.encode())
    return [issue for issue in issues if issue.startswith("Pinned scenarios")]


def _answer(*rows: str, header: str = "Case | EBITDA decline | Cash-interest rate increase") -> str:
    table = f"<!-- table-id: T2DS.1 -->\n| {header} |\n|{'---|' * (header.count('|') + 1)}\n"
    return "## Findings\n\n" + table + "".join(f"| {row} |\n" for row in rows)


def test_the_cp_2a_instructions_state_each_pinned_scenario(tmp_path: Path) -> None:
    prepared, _ = _prepared(tmp_path, PINS)
    head = _instructions(prepared, "CP-2A").partition(METHOD_MARK)[0]
    assert f"\n\n{MARKER}." in head
    assert "scenario 1: EBITDA decline `0.2` (20%), cash-interest rate increase `0.1` (10%)" in head
    assert "scenario 2: EBITDA decline `0.35` (35%), cash-interest rate increase `0.125`" in head
    assert "<!-- table-id: T2DS.1 -->" in head
    assert head.index("Stress design:") < head.index(MARKER)  # the pins govern what precedes
    assert "Committee stress cases" not in head
    assert all(MARKER not in _instructions(prepared, m) for m in prepared.ordered if m != "CP-2A")


def test_a_run_without_pins_is_told_and_asked_nothing_new(tmp_path: Path) -> None:
    prepared, context = _prepared(tmp_path, None)
    assert MARKER not in _instructions(prepared, "CP-2A")
    assert _pin_issues(prepared, context, _answer("s01 | 0.30 | 0.10")) == []
    assert _pin_issues(prepared, context, "## Findings\n") == []


def test_a_run_prepared_before_the_pins_were_stated_keeps_its_verdict(tmp_path: Path) -> None:
    prepared, context = _prepared(tmp_path, PINS)
    old = f"# CP-2A\n\n{METHOD_MARK}method\n"
    assert _pin_issues(prepared, context, _answer("s01 | 0.30 | 0.10"), old) == []


@pytest.mark.parametrize(
    "rows", [(FIRST, SECOND), (CONTROL, FIRST, SECOND)], ids=["pins only", "with the control"]
)
def test_the_pinned_scenarios_are_accepted(tmp_path: Path, rows: tuple[str, ...]) -> None:
    prepared, context = _prepared(tmp_path, PINS)
    assert _pin_issues(prepared, context, _answer(*rows)) == []


@pytest.mark.parametrize(
    ("rows", "named"),
    [
        ((FIRST, "s02 | 0.35 | 0.13"), "scenarios[1].interest_increase_pct: pinned 0.125 (12.5%)"),
        (("s01 | 20% | 0.10", SECOND), "pinned 0.2 (20%); submitted 20%"),
        ((SECOND, FIRST), "scenarios[0].ebitda_decline_pct: pinned 0.2 (20%); submitted 0.35"),
        ((CONTROL, FIRST), "scenarios[0].ebitda_decline_pct: pinned 0.2 (20%); submitted 0"),
        ((FIRST,), "assumptions.cp2a.scenarios: pinned 2 scenarios; submitted 1"),
        ((FIRST, SECOND, "s03 | 0.50 | 0.10"), "pinned 2 scenarios; submitted 3"),
    ],
    ids=["one shock", "percent cell", "reordered", "control for a pin", "missing", "extra"],
)
def test_other_scenarios_are_sent_back(tmp_path: Path, rows: tuple[str, ...], named: str) -> None:
    prepared, context = _prepared(tmp_path, PINS)
    issues = _pin_issues(prepared, context, _answer(*rows))
    assert any(named in issue for issue in issues), issues


@pytest.mark.parametrize(
    ("text", "why"),
    [
        ("## Findings\n", "the handoff has no T2DS.1 register"),
        (_answer("s01 | x", header="Case | Name"), "EBITDA decline"),
        (_answer(FIRST) + "\n### T2DS.1 Again\n\n| A |\n|---|\n| b |\n", "2 T2DS.1 registers"),
    ],
    ids=["no table", "no shock columns", "two tables"],
)
def test_a_table_python_cannot_read_is_sent_back(tmp_path: Path, text: str, why: str) -> None:
    prepared, context = _prepared(tmp_path, PINS)
    (issue,) = _pin_issues(prepared, context, text)
    assert why in issue
    assert "0.2 / 0.1; 0.35 / 0.125" in issue


def test_a_module_blocked_at_its_gate_without_scenarios_is_not_sent_back(tmp_path: Path) -> None:
    prepared, context = _prepared(tmp_path, PINS)
    blocked = "---\nmodule_status: Blocked\n---\n## Findings\n"
    assert _pin_issues(prepared, context, blocked) == []
    differing = "---\nmodule_status: Blocked\n---\n" + _answer("s01 | 0.30 | 0.10", SECOND)
    assert _pin_issues(prepared, context, differing)


def test_only_cp_2a_is_compared(tmp_path: Path) -> None:
    prepared, context = _prepared(tmp_path, PINS)
    instructions = _instructions(prepared, "CP-2A").encode()
    task = HandoffTask(prepared.plan.run, "CP-2A", instructions, {"context": context}, {}, 1, ())
    other = replace(task, module_id="CP-2")
    issues = checker(prepared.layout)(other, b"## Findings\n")
    assert not [issue for issue in issues if issue.startswith("Pinned scenarios")]


@pytest.mark.parametrize(
    "opening",
    [
        "<!-- table-id: T2DS.1 -->\n\n#### T2DS.1 Scenarios\n\n",
        "#### T2DS.1 Scenarios\n\n<!-- table-id: T2DS.1 -->\n\n",
    ],
    ids=["tag then heading", "heading then tag"],
)
def test_the_tag_and_the_heading_in_either_order_open_one_table(opening: str) -> None:
    table = register_table(f"## Findings\n\n{opening}| A |\n|---|\n| b |\n", "T2DS.1")
    assert table == (["A"], [["b"]])


@pytest.mark.parametrize(
    "opening",
    [
        "### T2DS.1 First\n\nProse without a table.\n\n### T2DS.1 Second\n\n",
        "<!-- table-id: T2DS.1 -->\n\n<!-- table-id: T2DS.1 -->\n\n",
        "<!-- table-id: T2DS.1 -->\n\n### T2DS.1 First\n\n<!-- table-id: T2DS.1 -->\n\n",
        "### T2DS.1 First\n\n<!-- table-id: T2DS.1 -->\n\n### T2DS.1 Second\n\n",
    ],
    ids=["two headings", "two tags", "tag heading tag", "heading tag heading"],
)
def test_repeated_starts_of_the_same_register_without_a_table_between_are_two_registers(
    tmp_path: Path, opening: str
) -> None:
    body = (
        f"## Findings\n\n{opening}"
        "| Case | EBITDA decline | Cash-interest rate increase |\n"
        f"|---|---|---|\n| {FIRST} |\n| {SECOND} |\n"
    )
    assert register_table(body, "T2DS.1") == "the handoff has 2 T2DS.1 registers"
    prepared, context = _prepared(tmp_path, PINS)
    (issue,) = _pin_issues(prepared, context, body)
    assert "2 T2DS.1 registers" in issue


def test_a_blocked_handoff_quoting_t2ds_1_inside_a_code_fence_is_not_sent_back(
    tmp_path: Path,
) -> None:
    prepared, context = _prepared(tmp_path, PINS)
    blocked = "---\nmodule_status: Blocked\n---\n## Findings\n\n```markdown\n### T2DS.1\n```\n"
    assert _pin_issues(prepared, context, blocked) == []


def test_the_proof_handoff_with_its_own_scenarios_pinned_is_accepted(tmp_path: Path) -> None:
    # Answer key: proof/handoffs/CP-2A.md writes s01 10% / 0 and s02 20% / 5% beside the control.
    pins = {
        "scenarios": [
            {"ebitda_decline_pct": "10", "interest_increase_pct": "0"},
            {"ebitda_decline_pct": "20", "interest_increase_pct": "5"},
        ],
        "rationale": "Committee stress cases",
    }
    prepared, context = _prepared(tmp_path, pins)
    proof = (ROOT / "proof/handoffs/CP-2A.md").read_text(encoding="utf-8")
    assert _pin_issues(prepared, context, proof) == []


def _page_list(path: str, name: str) -> list[str]:
    """The strings of the page's `const <name> = [...]`."""
    page = (ROOT / path).read_text(encoding="utf-8")
    found = re.search(rf"^const {name} = \[(.*?)\]", page, re.MULTILINE | re.DOTALL)
    assert found is not None, name
    return re.findall(r'"([^"]+)"', found[1])


def test_the_pinned_table_is_headed_as_the_library_pages_read_it(tmp_path: Path) -> None:
    """The Overview reads `SHOCKS` (overview/stressData.ts) and the Downside page the whole of
    `SCENARIOS` (Downside.tsx) by header; the block and the pages are held together here."""
    prepared, context = _prepared(tmp_path, PINS)
    block = _instructions(prepared, "CP-2A").partition(METHOD_MARK)[0].partition(MARKER)[2]
    shocks = _page_list("web/src/pages/connected/report/overview/stressData.ts", "SHOCKS")
    columns = _page_list("web/src/pages/connected/report/Downside.tsx", "SCENARIOS")
    assert len(shocks) == 2 and set(shocks) <= set(columns)
    columns.insert(columns.index("Name") + 1, "Designation")  # the page reads it as optional
    # The pages read columns by header and ignore extra ones, so the g column (D999) is last.
    columns.append("Scheduled Part g")
    assert f"`{' | '.join(columns)}`" in block
    assert "heading `T2DS.1 Scenarios`" in block
    rows = (
        "s01 | n | Sensitivity | 0.20 | 0.10 | a | b | c | d | 0",
        "s02 | n | Downside | 0.35 | 0.125 | a | b | c | d | 0",
    )
    assert _pin_issues(prepared, context, _answer(*rows, header=" | ".join(columns))) == []
