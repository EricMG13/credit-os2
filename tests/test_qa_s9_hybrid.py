"""S9a T0 answer key (D653, D669, D-A11): the CP-5 hybrid behind a pathway flag. Offline, synthetic.

Rows AK-39, AK-40, AK-65, AK-66, AK-67 of the plan 2026-12-12-qa-root-cause.md.
The interface these tests pin (the controller's D-S9-1 to D-S9-6):

- ``deploy_vii.registry.CP5_HYBRID_PATHWAYS`` (frozenset of pathway ids, empty),
  ``audit_id(module)`` and ``hybrid_order(planned)``; ``HandoffPlan.cp5_hybrid``
  (manifest ``"cp5_hybrid": true`` only on);
- ``deploy_workflow.owners.cpos_cp5_audit.audit_issues(audited, audit) -> tuple[str, ...]``;
- audit instructions carry ``MARKER``; audits are run-loop tasks with a module's attempt budget.

The module answers are the synthetic proof's canned handoffs plus one hand-written limitation;
the fake ``execute`` is a double of the provider only. The flag-off digests in
``fixtures/qa_root_cause/s9/flag_off_digests.json`` were taken on the base 910bfbd5f + 8bc0c05e1.
No volatile field: the manifest holds relative paths and no times, so nothing is normalised.
"""

from __future__ import annotations

import hashlib
import json
import re
from decimal import Decimal
from pathlib import Path

import pytest
from test_cpos_launch import all_instructions
from test_cpos_parallel import CONFIG, workspace

from deploy_vii import registry
from deploy_vii.contracts import PATHWAY_CAP_USD
from deploy_workflow.owners import cpos_cp5_plan, cpos_launch
from deploy_workflow.owners.cpos import HandoffPlan, HandoffTask, run_handoffs
from deploy_workflow.owners.cpos_launch import LaunchRefused
from deploy_workflow.run_events import EVENTS, ResponseRefused, read_events
from proof.launcher import canned_handoff

MARKER = "CP-5 per-module audit contract v1"
DIGESTS = Path(__file__).with_name("fixtures") / "qa_root_cause/s9/flag_off_digests.json"
CHOSEN = ["CP-1A", "CP-5"]  # plans CP-0, CP-1, CP-1A, CP-5: three audited modules
MODULES = ("CP-0", "CP-1", "CP-1A")
ORDER = ("CP-0", "CP-5Q0", "CP-1", "CP-5Q1", "CP-1A", "CP-5Q1A", "CP-5")
HEAD = "| # | Severity | Finding | Quoted text |\n| --- | --- | --- | --- |"
LAYER_ANSWER = (
    b"### Audit findings\n"
    b"| # | Module | Severity | Finding | Quoted text |\n"
    b"| --- | --- | --- | --- | --- |\n"
)
LIMIT = "The margin view rests on group figures only, which changes the margin conclusion."
AUDITED = (
    "### Bottom line\n\n**We view it as stable.**\n\n"
    "### Key findings\n\n- **Cash is steady.** Cash was flat.\n\n"
    f"### Limitations\n\n- {LIMIT}\n"
    "- Segment debt is not split, which changes the leverage conclusion.\n"
)


def _row(severity: str, quote: str) -> str:
    return f"| 1 | {severity} | A finding. | {quote} |"


def _audit(*rows: str) -> str:
    return "\n".join(["### Audit findings", "", HEAD, *rows, ""])


# ---------------------------------------------------------------- AK-39


@pytest.mark.parametrize("pathway", json.loads(DIGESTS.read_text()))
def test_ak39_flag_off_byte_identical(tmp_path, pathway):
    """Passes on the base by design: it pins the base's bytes for T1 to keep (flag off)."""
    assert registry.__dict__.get("CP5_HYBRID_PATHWAYS", frozenset()) == frozenset()
    prepared, texts = all_instructions(tmp_path, pathway)
    got = {m: hashlib.sha256(t.encode()).hexdigest() for m, t in texts.items()}
    got["workflow.json"] = hashlib.sha256(prepared.manifest.read_bytes()).hexdigest()
    assert got == json.loads(DIGESTS.read_text())[pathway]
    assert "cp5_hybrid" not in prepared.manifest.read_text()


# ---------------------------------------------------------------- AK-40


def _issues(audit: str, audited: str = AUDITED) -> tuple[str, ...]:
    from deploy_workflow.owners.cpos_cp5_audit import audit_issues

    return audit_issues(audited, audit)


@pytest.mark.parametrize("severity", ["Critical", "Major"])
def test_ak40_declared_limitation_graded_fault_is_rejected(severity):
    issues = _issues(_audit(_row(severity, "rests on group figures only")))
    assert issues and any("margin" in i and "limitation" in i.lower() for i in issues)


@pytest.mark.parametrize(
    ("severity", "quote"),
    [
        ("Minor", "rests on group figures only"),  # a Minor on a declared limitation is accepted
        ("Critical", "Cash was flat"),  # a fault on text that is no limitation is accepted
    ],
)
def test_ak40_other_findings_are_accepted(severity, quote):
    assert _issues(_audit(_row(severity, quote))) == ()


# ---------------------------------------------------------------- the offline hybrid run


def use_legacy_hybrid(monkeypatch):
    """Produce the historical instruction bytes for tests of existing run folders."""
    planned = cpos_cp5_plan.planned_mode

    def legacy_mode(*args):
        return "per_module" if planned(*args) else None

    monkeypatch.setattr(cpos_cp5_plan, "planned_mode", legacy_mode)


class Hybrid:
    """A custom run of CP-0, CP-1, CP-1A and CP-5 planned with the flag on, run offline."""

    def __init__(self, root: Path, monkeypatch, *, attempts: int = 1, layer: bool = False) -> None:
        monkeypatch.setattr(registry, "CP5_HYBRID_PATHWAYS", frozenset({"custom"}))
        context, drop = workspace(root)
        data = json.loads(context.read_text())
        data["run"]["pathway"] = "custom"
        context.write_text(json.dumps(data))
        with monkeypatch.context() as scoped:
            if not layer:
                use_legacy_hybrid(scoped)
            prepared = cpos_launch.prepare(
                context,
                drop,
                root / "prepared",
                config=CONFIG,
                cap=None,
                prior="none",
                modules=CHOSEN,
            )
        plan = json.loads(prepared.manifest.read_text())
        if not layer:
            plan.pop("cp5_hybrid_mode")
        plan["execution"], plan["provider_cap_usd"], plan["max_attempts"] = (
            "synthetic",
            "0",
            attempts,
        )
        self.manifest = prepared.directory / "synthetic.json"
        self.manifest.write_text(json.dumps(plan))
        self.plan, self.root, self.base = plan, root, cpos_launch.checker(prepared.layout)
        self.case = f"{prepared.plan.run.issuer_name} as of {prepared.plan.run.as_of}."
        self.calls: list[str] = []
        self.tasks: dict[str, HandoffTask] = {}
        self.fail_audit: str | None = None  # an audit id whose answer grades a limitation a fault

    def answer(self, task: HandoffTask) -> bytes:
        self.calls.append(task.module_id)
        self.tasks.setdefault(task.module_id, task)
        if task.module_id == "CP-5QL1":
            return LAYER_ANSWER
        if task.module_id.startswith("CP-5Q"):
            audited = task.handoffs[_module_of(task.module_id)].decode()
            if task.module_id == self.fail_audit:
                limit = re.search(r"### Limitations\s+- (.+)", audited)
                assert limit, "the audited handoff has no limitation to grade"
                return _audit(_row("Critical", limit.group(1)[:40])).encode()
            return _audit(_row("Minor", f"# {_module_of(task.module_id)}")).encode()
        context = {
            "module_id": task.module_id,
            "sources": {n: hashlib.sha256(r).hexdigest() for n, r in task.sources.items()},
            "handoffs": {
                m: {"sha256": hashlib.sha256(r).hexdigest()}
                for m, r in task.handoffs.items()
                if not registry.is_audit_id(m)
            },
        }
        text = canned_handoff(context, self.case, gated=True)
        limit = f"The {task.module_id} margin view rests on group figures only, so it changes."
        return f"{text}\n\n### Limitations\n\n- {limit}\n".encode()

    def check(self, task: HandoffTask, raw: bytes) -> tuple[str, ...]:
        if task.module_id.startswith("CP-5Q"):
            from deploy_workflow.owners.cpos_cp5_audit import audit_issues

            audited = task.handoffs[_module_of(task.module_id)].decode()
            return audit_issues(audited, raw.decode())
        return self.base(task, raw)

    def run(self, name: str, **more) -> Path:
        out = self.root / name
        return run_handoffs(
            self.manifest, out, execute=self.answer, check=self.check, events=out, **more
        )

    def accepted(self, name: str) -> list[str]:
        found = read_events(self.root / name / EVENTS)
        return [e["module"] for e in found if e["event"] == "module_accepted"]


def _module_of(audit: str) -> str:
    return next(m for m in MODULES if registry.audit_id(m) == audit)


# ---------------------------------------------------------------- AK-65


def test_ak65_order_module_audit_next_and_cp5_last(tmp_path, monkeypatch):
    hybrid = Hybrid(tmp_path, monkeypatch)
    assert [registry.audit_id(m) for m in ("CP-2A", "CP-DR", "CP-L10")] == [
        "CP-5Q2A",
        "CP-5QDR",
        "CP-5QL10",
    ]
    assert registry.hybrid_order(("CP-0", "CP-1", "CP-1A", "CP-5")) == ORDER
    # CP-6 and CP-8 follow CP-5 as before; CP-MODEL, CP-6 and CP-8 are never audited.
    assert registry.hybrid_order(("CP-0", "CP-1", "CP-5", "CP-6", "CP-8"))[-3:] == (
        "CP-5",
        "CP-6",
        "CP-8",
    )
    assert hybrid.plan["cp5_hybrid"] is True
    texts = {
        m: (hybrid.manifest.parent / s["path"]).read_text()
        for m, s in hybrid.plan["instructions"].items()
    }
    assert [m for m in texts if m.startswith("CP-5Q")] == [
        m for m in ORDER if m.startswith("CP-5Q")
    ]
    assert {m for m, t in texts.items() if MARKER in t} == {
        m for m in ORDER if m.startswith("CP-5Q")
    }

    assert hybrid.run("order").is_file()
    assert tuple(hybrid.calls) == ORDER
    assert tuple(hybrid.accepted("order")) == ORDER
    for module in MODULES:
        assert set(hybrid.tasks[registry.audit_id(module)].handoffs) == {module}
    assert {registry.audit_id(m) for m in MODULES} <= set(hybrid.tasks["CP-5"].handoffs)


# ---------------------------------------------------------------- AK-66


def test_ak66_resume_repeats_no_accepted_module_or_audit(tmp_path, monkeypatch):
    hybrid = Hybrid(tmp_path, monkeypatch)

    def stop(task: HandoffTask, raw: bytes) -> None:
        if task.module_id == "CP-5Q1":
            raise RuntimeError("stopped after the second audit")

    with pytest.raises(RuntimeError, match="second audit"):
        hybrid.run("resume", on_handoff=stop)
    done = ORDER[:4]
    assert tuple(hybrid.calls) == done and tuple(hybrid.accepted("resume")) == done
    out = hybrid.root / "resume"
    pinned = {
        p: p.read_bytes()
        for p in [hybrid.manifest, *sorted((out / "requests").rglob("*"))]
        if p.is_file()
    }

    hybrid.calls.clear()
    monkeypatch.setattr(registry, "CP5_HYBRID_PATHWAYS", frozenset())  # the manifest decides
    assert hybrid.run("resume", width=4).is_file()
    started = read_events(out / EVENTS)
    assert [e["modules_at_once"] for e in started if e["event"] == "launch_started"] == [1, 1]
    assert tuple(hybrid.calls) == ORDER[4:]
    assert tuple(dict.fromkeys(hybrid.accepted("resume"))) == ORDER
    assert "one module at a time" in cpos_launch.parallel_line(4, False, per_module_audits=True)
    assert all(p.read_bytes() == raw for p, raw in pinned.items())


# ---------------------------------------------------------------- AK-67


def test_ak67_audit_fails_three_times_stops_run(tmp_path, monkeypatch):
    hybrid = Hybrid(tmp_path, monkeypatch, attempts=3)  # a host run's budget (HOST_ATTEMPTS)
    hybrid.fail_audit = "CP-5Q1"
    with pytest.raises(ResponseRefused, match="CP-5Q1") as stopped:
        hybrid.run("fails")
    assert "limitation" in str(stopped.value).lower()
    assert hybrid.calls == ["CP-0", "CP-5Q0", "CP-1", "CP-5Q1", "CP-5Q1", "CP-5Q1"]
    assert hybrid.accepted("fails") == ["CP-0", "CP-5Q0", "CP-1"]


def test_ak67_over_cap_plan_refused_at_planning(tmp_path, monkeypatch):
    use_legacy_hybrid(monkeypatch)
    assert PATHWAY_CAP_USD["deep_credit_assessment"] == Decimal(50)  # no cap value is raised
    monkeypatch.setattr(registry, "CP5_HYBRID_PATHWAYS", frozenset({"deep_credit_assessment"}))
    with pytest.raises(LaunchRefused) as refused:
        all_instructions(tmp_path, "deep_credit_assessment")
    figures = [Decimal(n) for n in re.findall(r"\d+(?:\.\d+)?", str(refused.value))]
    assert Decimal(50) in figures and any(f > 50 for f in figures)  # the cap and the sum over it
    assert not (tmp_path / "out" / "workflow.json").exists()  # a refusal writes nothing


@pytest.mark.parametrize("extra", [None, "CP-5Q0", "CP-5QL2"])
def test_new_layer_mode_refuses_mixed_or_incomplete_instructions(tmp_path, monkeypatch, extra):
    hybrid = Hybrid(tmp_path, monkeypatch, layer=True)
    assert hybrid.plan["cp5_hybrid_mode"] == "layer"
    with pytest.raises(ValueError, match="cp5_hybrid_mode"):
        HandoffPlan.model_validate_json(json.dumps({**hybrid.plan, "cp5_hybrid": False}))
    pin = hybrid.plan["instructions"]["CP-5QL1"]
    if extra is None:
        del hybrid.plan["instructions"]["CP-5QL1"]
    else:
        hybrid.plan["instructions"][extra] = pin
    hybrid.manifest.write_text(json.dumps(hybrid.plan))
    with pytest.raises(ValueError, match="cpos_instructions"):
        hybrid.run("invalid", width=4)
    assert hybrid.calls == []


@pytest.mark.parametrize(("layer", "audit"), [(False, "CP-5Q0"), (True, "CP-5QL1")])
def test_hybrid_audit_requires_its_versioned_instructions(tmp_path, monkeypatch, layer, audit):
    hybrid = Hybrid(tmp_path, monkeypatch, layer=layer)
    hybrid.plan["instructions"][audit] = hybrid.plan["instructions"]["CP-0"]
    hybrid.manifest.write_text(json.dumps(hybrid.plan))
    with pytest.raises(ValueError, match=rf"cpos_instructions: {audit} needs its versioned"):
        hybrid.run("invalid")
    assert hybrid.calls == []
