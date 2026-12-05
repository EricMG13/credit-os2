"""D-ORC-008 / T-ORC-040-E06: assumptions pinned in the context are held on a CP-OS launch."""

import hashlib
import json
from pathlib import Path

from deploy_workflow.owners.cpos import HandoffTask, _checked_handoff
from deploy_workflow.owners.cpos_launch import LaunchRefused, checker, prepare
from tests.test_cpos_launch import UPSTREAM, answer, context_file, issuer_folder

# SYNTHETIC: the user pins one scenario, EBITDA down 20% and cash interest up 10%.
PINS = {
    "scenarios": [{"ebitda_decline_pct": "20", "interest_increase_pct": "10"}],
    "rationale": "Committee stress case",
}
SCENARIOS = (
    "\n### T2DS.1 Scenarios\n\n| Case | EBITDA decline | Cash-interest rate increase |\n"
    "| --- | --- | --- |\n| s01 Repricing | 0.30 | 0.10 |\n"
    "\n### Coverage data\n\n| Field | Period | Value | Unit | Basis |\n"
    "| --- | --- | --- | --- | --- |\n"
    "| stressed net leverage (s01 Repricing) | FY2026 | Not supplied: synthetic | x | T2DS.1 |\n"
    "| interest cover (s01 Repricing) | FY2026 | Not supplied: synthetic | x | T2DS.1 |\n"
    "| FCF / debt (s01 Repricing) | FY2026 | Not supplied: synthetic | fraction | T2DS.1 |\n"
)


def test_defect_a_pinned_assumption_is_enforced_by_the_cp_os_checker(tmp_path: Path) -> None:
    settings = context_file(tmp_path, "lite_credit_assessment")
    data = json.loads(settings.read_text())
    data["assumptions"]["cp2a"] = PINS
    settings.write_text(json.dumps(data))
    try:
        prepared = prepare(
            settings, issuer_folder(tmp_path), tmp_path / "out", config="sol-medium", cap="20"
        )
    except LaunchRefused as refused:  # the other expected outcome: the pins are refused outright
        assert "pin" in str(refused).lower() or "assumptions.cp2a" in str(refused), str(refused)
        return
    context = {
        "module_id": "CP-2A",
        "sources": {"annual.txt": hashlib.sha256(b"Net sales").hexdigest()},
        "handoffs": {"CP-1": {"sha256": hashlib.sha256(UPSTREAM).hexdigest()}},
    }
    task = HandoffTask(
        prepared.plan.run,
        "CP-2A",
        (prepared.directory / prepared.plan.instructions["CP-2A"].path).read_bytes(),
        {"annual.txt": b"Net sales", "context": settings.read_bytes()},
        {"CP-1": UPSTREAM},
        1,
        (),
    )
    text = answer(context, list(prepared.plan.layout.routes))
    raw = text.replace("\n## Calculations", SCENARIOS + "\n## Calculations", 1).encode()
    assert SCENARIOS.encode() in raw
    issues = _checked_handoff(task, raw, checker(prepared.layout))
    named = [i for i in issues if "pin" in i.lower() and "20" in i and "30" in i]
    assert named, issues
