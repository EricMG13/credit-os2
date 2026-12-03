"""P03-R-003: the CP-2A/2D/2E/L10 module builders share one construction of the settled tail."""

import re
from datetime import date
from pathlib import Path

import pytest

from deploy_vii.contracts import Input, Run
from deploy_workflow.owners import cp2a, cp2d, cp2e, cpl10

OWNERS = Path(__file__).resolve().parents[1] / "src" / "deploy_workflow" / "owners"
SUBMISSION_SHA = "ab" * 32
INPUT_SHA = "cd" * 32
LIMITATIONS = ("A stated limitation",)


def _run() -> Run:
    return Run(
        run_id="run-1",
        issuer_id="issuer-1",
        issuer_name="Issuer One",
        as_of=date(2026, 3, 31),
        case_kind="synthetic",
    )


def _report(kind: type, **extra: object) -> object:
    return kind(
        run=_run(),
        pack_sha256="ef" * 32,
        submission_sha256=SUBMISSION_SHA,
        facts=(),
        tables=(),
        claims=(),
        limitations=LIMITATIONS,
        **extra,
    )


CASES = (
    (cp2a.cp2a_module, cp2a.DownsideReport, cp2a.MODULE_ID, "downside-pathway-submission", False),
    (
        cp2d.cp2d_module,
        cp2d.LiquidityBridgeReport,
        cp2d.MODULE_ID,
        "liquidity-bridge-submission",
        True,
    ),
    (cp2e.cp2e_module, cp2e.MacroFxReport, cp2e.MODULE_ID, "macro-fx-submission", True),
    (cpl10.cpl10_module, cpl10.ScreenReport, cpl10.MODULE_ID, "change-screen-submission", False),
)


@pytest.mark.parametrize(("build", "kind", "module_id", "tail_id", "keyword"), CASES)
def test_module_keeps_field_order_and_values(build, kind, module_id, tail_id, keyword) -> None:
    report = _report(kind)
    upstream = (Input(input_id="upstream-1", sha256=INPUT_SHA),)
    module = (
        build(report, inputs=upstream, attempt=1)
        if not keyword
        else build(report=report, inputs=upstream, attempt=1)
    )
    assert module.run_id == "run-1"
    assert module.issuer_id == "issuer-1"
    assert module.as_of == date(2026, 3, 31)
    assert module.module_id == module_id
    assert module.status == "candidate"
    assert module.inputs == (*upstream, Input(input_id=tail_id, sha256=SUBMISSION_SHA))
    assert module.facts == () and module.tables == () and module.claims == ()
    assert module.limitations == LIMITATIONS
    assert module.inherited_limitations == ()
    assert module.attempt == 1


def test_submission_tail_input_is_built_once() -> None:
    pattern = re.compile(r"Input\(input_id=\w+, sha256=report\.submission_sha256\)")
    counts = {
        name: len(pattern.findall((OWNERS / f"{name}.py").read_text()))
        for name in ("cp2a", "cp2d", "cp2e", "cpl10")
    }
    assert sum(counts.values()) == 1, counts
