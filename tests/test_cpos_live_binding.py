"""CP-OS refuses a run whose executor is not the bounded live executor bound to that run.

Both entry points, ``run_handoffs`` and ``run_comparison``, raise before any dispatch. No provider
is called and no credential is read: the only adapters are the two fakes below, subclasses of the
real adapter classes created without running their constructors, so that ``isinstance`` holds
and ``HandoffExecutor`` can be built (it reads ``config_id`` and ``ruling`` only).
"""

import json
from decimal import Decimal
from pathlib import Path

import pytest
from test_cpos_parallel import Case

from deploy_workflow.model.adapter import LiveAdapter
from deploy_workflow.model.copilot_adapter import CopilotAdapter
from deploy_workflow.model.handoff import HandoffExecutor
from deploy_workflow.owners.cpos import run_comparison, run_handoffs

MODE = "cpos_execution_mode: live mode requires the bounded live executor"
BINDING = "cpos_live_binding: executor must share this run's cap, state and checker"
ROUTE = "live CP-OS runs require a Copilot configuration"
CAP = Decimal(25)


class _FakeCopilot(CopilotAdapter):
    config_id = "copilot-sol-medium"
    ruling = None

    def __init__(self) -> None:  # the real constructor runs the live gate
        pass


class _FakeOpenAI(LiveAdapter):
    config_id = "sol-medium"
    ruling = None

    def __init__(self) -> None:  # the real constructor runs the live gate
        pass


@pytest.fixture(scope="module")
def case(tmp_path_factory) -> Case:
    return Case(tmp_path_factory.mktemp("live-binding"))


def _manifest(case: Case, entry: str, execution: str) -> Path:
    plan = json.loads(case.manifest.read_text())
    live = execution == "live-provider"
    if entry == "comparison":
        ref = {"path": "x", "sha256": "0" * 64}
        plan = {
            "run": plan["run"],
            "prior": ref,
            "current": ref,
            "instructions": ref,
            "max_attempts": 1 if live else 2,
        }
    plan["execution"] = execution
    plan["provider_cap_usd"] = str(CAP) if live else "0"
    manifest = case.root / f"{entry}-{execution}.json"
    manifest.write_text(json.dumps(plan))
    return manifest


def _plain(task):
    raise AssertionError("no module may be dispatched")


@pytest.mark.parametrize("entry", ["handoffs", "comparison"])
@pytest.mark.parametrize(
    ("executor", "message"),
    [
        ("plain", MODE),
        ("live", MODE),
        ("cap", BINDING),
        ("directory", BINDING),
        ("check", BINDING),
        ("route", ROUTE),
    ],
)
def test_a_run_not_bound_to_its_live_executor_is_refused(case, tmp_path, entry, executor, message):
    directory = tmp_path / "run"
    check = case.check
    if executor == "plain":
        execute = _plain
    else:
        execute = HandoffExecutor(
            tmp_path / "elsewhere" if executor == "directory" else directory / "live",
            adapter=_FakeOpenAI() if executor == "route" else _FakeCopilot(),
            cap_usd=CAP + 1 if executor == "cap" else CAP,
            check=(lambda task, raw: ()) if executor == "check" else check,
        )
    run = run_handoffs if entry == "handoffs" else run_comparison
    manifest = _manifest(case, entry, "synthetic" if executor == "live" else "live-provider")
    with pytest.raises(ValueError) as refused:
        run(manifest, directory, execute=execute, check=check)
    assert str(refused.value) == message


# The run_handoffs case proves acceptance by reaching the next failure (_pinned_inputs opening
# northbridge-filing.txt); reordering the post-binding steps changes this, not the binding.
@pytest.mark.parametrize(
    ("entry", "later"),
    [
        ("handoffs", (FileNotFoundError, "northbridge-filing.txt")),
        ("comparison", (ValueError, "cp8_scope: select CP-8 deliverable comparison")),
    ],
)
def test_a_correctly_bound_live_executor_passes_the_binding_checks(case, tmp_path, entry, later):
    """The bound executor is accepted: the run reaches its next named failure, past the binding."""
    kind, text = later
    directory = tmp_path / "run"
    execute = HandoffExecutor(
        directory / "live", adapter=_FakeCopilot(), cap_usd=CAP, check=case.check
    )
    run = run_handoffs if entry == "handoffs" else run_comparison
    manifest = _manifest(case, entry, "live-provider")
    with pytest.raises(kind) as refused:
        run(manifest, directory, execute=execute, check=case.check)
    assert text in str(refused.value)
    assert not any(m in str(refused.value) for m in (MODE, BINDING, ROUTE))
