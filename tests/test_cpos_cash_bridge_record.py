"""Answer key for the cash bridge record at the launcher's acceptance site (S7-T0, File 4).

The API this file specifies (built by S7-T1 in `src/deploy_workflow/owners/cpos.py`):
`CASH_BRIDGE_NOTE = ".cash-bridge.json"`, written beside `<attempt>.response.md` only on a fresh
execution (no `retained` bytes, no response file yet) of a CP-1 task whose instructions, before
`METHOD_MARK`, contain `"\\n\\nCash conversion contract G29 v1."`. Its body is
`{"flags": [{"period", "total", "computed", "written", "text"}]}` with the numbers as strings.
Each flag is also a `log.warning`. The `module_accepted` event in `events.jsonl` carries
`cash_bridge: [<flag texts>]` when the note exists and no such key otherwise. A flag is a record,
never a rejection: the module is accepted with no feedback.

Harness: `run_handoffs` over a provider-free plan of CP-0 and CP-1 (as `tests/test_cpos_parallel.py`
builds its synthetic case), with the check a stub returning `()` so that the record is the only
thing under test. The expected figures (275 and 300; 240 and 250) are the brief's hand-worked cases.
"""

import hashlib
import itertools
import json
import logging
import re
import shutil
from pathlib import Path

import pytest
from cash_bridge_helper import NO_WC, A, B, C, E, G, handoff, plain
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from deploy_workflow.handoff_delivery import HandoffInput
from deploy_workflow.method_specs import METHOD_MARK
from deploy_workflow.owners import cpos_launch
from deploy_workflow.owners.cpos import (
    HandoffPlan,
    HandoffTask,
    RetainedHandoff,
    run_handoffs,
)
from deploy_workflow.run_events import EVENTS, read_events
from proof.launcher import FILING, canned_handoff

PROJECT = Path(__file__).resolve().parents[1]
CONFIG = "copilot-sol-medium"
PIN_PARAGRAPH = "Cash conversion contract G29 v1."
NOTE = ".cash-bridge.json"


def workspace(root: Path) -> tuple[Path, Path]:
    data = json.loads((PROJECT / "cases/context/research-minimal.json").read_text())
    data["run"].update(
        pathway="credit_snapshot", as_of="2025-04-30", cutoff="", case_kind="synthetic"
    )
    data["identity"].update(issuer_name="Example Synthetic Group", issuer_id="example")
    data["attachments"]["legal_documents"] = "none"
    drop = root / "drop"
    drop.mkdir(parents=True)
    shutil.copy(FILING, drop / FILING.name)
    context = root / "context.json"
    context.write_text(json.dumps(data))
    return context, drop


SECTIONS = (
    re.compile(r"### T4\.5 Cash flow statement\n.*?(?=\n### )", re.DOTALL),
    re.compile(r"### Coverage data\n.*?(?=\n## )", re.DOTALL),
)


def splice(canned: str, mine: str) -> str:
    """``canned`` with its T4.5 and Coverage data sections taken from ``mine``."""
    for section in SECTIONS:
        (replacement,) = section.findall(mine)
        canned, count = section.subn(lambda _m, r=replacement: r, canned)
        assert count == 1
    return canned


COUNT = itertools.count()


def fresh() -> str:
    """A run folder name no other run in this module's shared workspace has used."""
    return f"run-{next(COUNT)}"


class Launch:
    """CP-0 and CP-1 as a provider-free manifest whose CP-1 instructions carry the pin or not."""

    def __init__(self, root: Path, *, pinned: bool) -> None:
        context, drop = workspace(root)
        prepared = cpos_launch.prepare(
            context,
            drop,
            root / "prepared",
            config=CONFIG,
            cap="25",
            prior="none",
            modules=("CP-1",),
        )
        plan = json.loads(prepared.manifest.read_text())
        plan["execution"], plan["provider_cap_usd"] = "synthetic", "0"
        base = prepared.directory
        pin = f"\n\n{PIN_PARAGRAPH} Reconcile the cash flow statement.\n\n" if pinned else "\n\n"
        text = f"# CP-1\n\nWrite the coverage data.{pin}{METHOD_MARK}Method body.\n"
        target = base / plan["instructions"]["CP-1"]["path"]
        target.write_text(text, encoding="utf-8")
        plan["instructions"]["CP-1"]["sha256"] = hashlib.sha256(target.read_bytes()).hexdigest()
        self.manifest = base / "synthetic.json"
        self.manifest.write_text(json.dumps(plan))
        self.case = f"{prepared.plan.run.issuer_name} as of {prepared.plan.run.as_of}."
        self.root = root

    def execute(self, answer: str):
        """CP-1 answers the proof's own handoff with its cash flow and coverage sections replaced
        by those of ``answer`` (a `handoff(...)` text); the other modules answer the proof's."""

        def execute(task: HandoffTask) -> bytes:
            context = {
                "module_id": task.module_id,
                "sources": {n: hashlib.sha256(r).hexdigest() for n, r in task.sources.items()},
                "handoffs": {
                    m: {"sha256": hashlib.sha256(r).hexdigest()} for m, r in task.handoffs.items()
                },
            }
            text = canned_handoff(context, self.case, gated=True)
            return (splice(text, answer) if task.module_id == "CP-1" else text).encode()

        return execute

    def run(self, name: str, answer: str, manifest: Path | None = None, execute=None) -> Path:
        out = self.root / name
        run_handoffs(
            manifest or self.manifest,
            out,
            execute=execute or self.execute(answer),
            check=lambda _task, _raw: (),
            events=out,
        )
        return out

    def retained_manifest(self, answer: str) -> Path:
        """This plan with CP-1 retained as the given answer, as a relaunch with a kept file."""
        done = self.run(fresh(), answer)
        (record,) = (done / "requests/CP-1").glob("*/1.request.json")
        req_bytes = record.read_bytes()
        asked = json.loads(req_bytes)
        kept = self.manifest.parent / "retained" / "CP-1.md"
        kept.parent.mkdir(exist_ok=True)
        response = (record.parent / "1.response.md").read_bytes()
        kept.write_bytes(response)
        req_path = "retained/CP-1.request.json"
        (self.manifest.parent / req_path).write_bytes(req_bytes)
        pin = RetainedHandoff(
            path="retained/CP-1.md",
            sha256=hashlib.sha256(response).hexdigest(),
            source_hashes=asked["sources"],
            upstream=asked["handoffs"],
            origin_request=HandoffInput(
                path=req_path, sha256=hashlib.sha256(req_bytes).hexdigest()
            ),
        )
        plan = HandoffPlan.model_validate_json(self.manifest.read_bytes())
        manifest = self.manifest.with_name("retained.json")
        manifest.write_text(
            plan.model_copy(update={"retained_handoffs": {"CP-1": pin}}).model_dump_json()
        )
        return manifest


@pytest.fixture(scope="module")
def pinned(tmp_path_factory) -> "Launch":
    """One prepared plan (the slow part) whose CP-1 instructions carry the pin."""
    return Launch(tmp_path_factory.mktemp("pinned"), pinned=True)


@pytest.fixture(scope="module")
def unpinned(tmp_path_factory) -> "Launch":
    return Launch(tmp_path_factory.mktemp("unpinned"), pinned=False)


def accepted(out: Path, module: str = "CP-1") -> dict:
    (event,) = [
        e
        for e in read_events(out / EVENTS)
        if e["event"] == "module_accepted" and e["module"] == module
    ]
    return event


def notes(out: Path) -> list[Path]:
    return sorted((out / "requests/CP-1").glob(f"*/*{NOTE}"))


def answer_of(case: dict[str, str]) -> str:
    """The proof's two periods: FY2023 reconciles (case B); FY2024 is ``case``."""
    return handoff({"FY2023": B, "FY2024": case}, working_capital=NO_WC)


# ------------------------------------------------------------------ the record


@pytest.mark.parametrize(
    ("case", "computed", "written"),
    [pytest.param(C, "275", "300", id="C"), pytest.param(G, "240", "250", id="G")],
)
def test_a_flagged_bridge_is_accepted_and_recorded(pinned, caplog, case, computed, written):
    launch = pinned
    with caplog.at_level(logging.WARNING):
        out = launch.run(fresh(), answer_of(case))
    (note,) = notes(out)
    body = json.loads(note.read_text())
    (flag,) = body["flags"]
    assert flag["period"] == "FY2024" and flag["total"] == "Net Cash from Operating Activities"
    assert (flag["computed"], flag["written"]) == (computed, written)
    assert computed in flag["text"] and written in flag["text"]
    event = accepted(out)
    assert event["cash_bridge"] == [flag["text"]]
    warned = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert any(computed in r.getMessage() and written in r.getMessage() for r in warned)
    # a flag is never a rejection: the one attempt was accepted with no feedback
    assert not list((out / "requests/CP-1").glob("*/2.request.json"))
    (request,) = (out / "requests/CP-1").glob("*/1.request.json")
    assert json.loads(request.read_text())["feedback"] == []


def test_without_the_pin_in_the_instructions_nothing_is_recorded(unpinned):
    out = unpinned.run(fresh(), answer_of(C))
    assert notes(out) == []
    assert "cash_bridge" not in accepted(out)


def test_a_retained_answer_is_accepted_and_nothing_is_recorded(pinned):
    launch = pinned
    manifest = launch.retained_manifest(answer_of(C))

    def execute(task: HandoffTask) -> bytes:
        if task.module_id == "CP-1":
            pytest.fail("a retained answer was asked for again")
        return launch.execute("")(task)

    out = launch.run(fresh(), "", manifest, execute)
    assert notes(out) == []
    assert "cash_bridge" not in accepted(out)


def test_a_resume_does_not_rewrite_the_note_and_keeps_the_flag(pinned):
    launch, name = pinned, fresh()
    out = launch.run(name, answer_of(C))
    (note,) = notes(out)
    before = (note.read_bytes(), note.stat().st_mtime_ns)
    first = accepted(out)["cash_bridge"]
    (out / EVENTS).unlink()
    (completed,) = out.glob("completed-*.json")
    completed.unlink()

    def execute(task: HandoffTask) -> bytes:
        pytest.fail("a retained response was sent again")

    launch.run(name, "", execute=execute)
    (after,) = notes(out)
    assert (after.read_bytes(), after.stat().st_mtime_ns) == before
    assert accepted(out)["cash_bridge"] == first


@pytest.mark.parametrize("periods", [pytest.param({"FY2024": E, "FY2023": B}, id="E+F")])
def test_the_proof_figures_leave_no_note(pinned, periods):
    out = pinned.run(fresh(), handoff(periods, working_capital=NO_WC))
    assert notes(out) == []
    assert "cash_bridge" not in accepted(out)


def test_a_reconciling_single_period_leaves_no_note(pinned):
    out = pinned.run(fresh(), answer_of(A))
    assert notes(out) == []
    assert "cash_bridge" not in accepted(out)


@settings(
    max_examples=50,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@given(
    st.tuples(
        st.integers(-10_000, 10_000),
        st.integers(0, 5_000),
        st.integers(0, 5_000),
        st.integers(-10_000, 10_000),
        st.integers(-10_000, 10_000),
        st.integers(-10_000, 10_000),
    ),
    st.sampled_from([-7, -1, 1, 7, 250]),
)
def test_any_bridge_moved_beyond_half_is_still_accepted_with_a_note(pinned, drawn, delta):
    adjusted, interest, taxes, wc, other, capex = drawn
    ocf = adjusted - interest - taxes + wc + other  # the brief's hand rule, not production code
    case = {
        "reported": "500",
        "adjusted": plain(adjusted),
        "interest": plain(interest),
        "taxes": plain(taxes),
        "wc": plain(wc),
        "other": plain(other),
        "ocf": plain(ocf + delta),  # moved by more than 0.5 from the sum
        "capex": plain(capex),
        "fcf": plain(ocf + delta + capex),
    }
    out = pinned.run(fresh(), answer_of(case))
    assert len(notes(out)) == 1
    assert accepted(out)["cash_bridge"]
    assert not list((out / "requests/CP-1").glob("*/2.request.json"))
