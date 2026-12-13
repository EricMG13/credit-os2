"""S9c CP-5 hybrid readiness regressions. Offline, using synthetic issuer handoffs."""

import socket
from dataclasses import replace
from subprocess import CompletedProcess

import pytest
from test_cpos_launch_host import KEYS, host_argv, launch
from test_cpos_parallel import CONFIG, workspace
from test_custom_estimate import BALANCED, MEDIUM, context_file, issuer_folder
from test_qa_s9_hybrid import AUDITED, LIMIT, MARKER, Hybrid, _audit, _row

from deploy_vii import registry
from deploy_workflow.owners import cpos_launch
from deploy_workflow.owners.cpos import HandoffTask, _checked_task
from deploy_workflow.owners.cpos_cp5_audit import audit_issues, is_audit
from tools import host_codex_driver as driver

SELECTION = ("CP-1", "CP-1A", "CP-5")
OUTPUT_RULE = (
    "This contract replaces the six-heading handoff format and every output rule in the text "
    "below, in the reading rules, the transport rules and the method alike: write no `##` heading, "
    "no front matter and no other section. Where a rule below asks for a row of `## Calculations`, "
    "put the arithmetic in that finding's Finding cell. Where one asks for a gap in the "
    "Limitations passage or under `## Gaps`, write a Minor finding that quotes the passage you "
    "could not check and says why. "
)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def reject_network(*args, **kwargs):
        pytest.fail("S9c tests must run offline")

    for key in KEYS:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(socket, "getaddrinfo", reject_network)
    monkeypatch.setattr(socket.socket, "connect", reject_network)
    monkeypatch.setattr(socket.socket, "connect_ex", reject_network)


def test_swapped_audit_columns_cannot_hide_a_critical_on_a_limitation():
    audit = _audit(f"| 1 | Critical | {LIMIT} | Margin view is faulty. |")
    swapped = audit.replace("| Finding | Quoted text |", "| Quoted text | Finding |")
    assert audit_issues(AUDITED, swapped) == (
        "Write `### Audit findings` as `| # | Severity | Finding | Quoted text |`.",
    )


def test_lowercase_audit_columns_are_accepted():
    audit = _audit(_row("Minor", LIMIT))
    assert (
        audit_issues(
            AUDITED,
            audit.replace("Severity | Finding | Quoted text", "severity | finding | quoted text"),
        )
        == ()
    )


def test_marker_in_ordinary_instructions_does_not_select_audit(tmp_path, monkeypatch):
    hybrid = Hybrid(tmp_path, monkeypatch)
    assert hybrid.run("original").is_file()
    task = hybrid.tasks["CP-1"]
    marked = replace(task, instructions=task.instructions + f"\nReading note: {MARKER}\n".encode())
    assert not is_audit(marked)
    assert _checked_task(marked, hybrid.answer(task), hybrid.base) == ()


def test_audit_id_with_marker_uses_audit_check(tmp_path, monkeypatch):
    hybrid = Hybrid(tmp_path, monkeypatch)
    assert hybrid.run("original").is_file()
    task = hybrid.tasks["CP-5Q1"]
    assert is_audit(task)
    assert _checked_task(task, _audit().encode(), hybrid.base) == ()


class ReaderHandoffs(Hybrid):
    def answer(self, task: HandoffTask) -> bytes:
        raw = super().answer(task)
        if task.module_id == "CP-5":
            return b"".join(
                line for line in raw.splitlines(keepends=True) if not line.startswith(b"- CP-5Q")
            )
        return raw


def test_cp5_checker_requires_module_sources_only(tmp_path, monkeypatch):
    hybrid = Hybrid(tmp_path, monkeypatch)
    assert hybrid.run("original").is_file()
    task = hybrid.tasks["CP-5"]
    full = hybrid.answer(task)
    module_sources = b"".join(
        line for line in full.splitlines(keepends=True) if not line.startswith(b"- CP-5Q")
    )
    assert hybrid.base(task, module_sources) == ()
    missing = b"".join(
        line for line in module_sources.splitlines(keepends=True) if not line.startswith(b"- CP-1 ")
    )
    assert hybrid.base(task, missing) == ("List the current CP-1 handoff with its exact sha256.",)


def test_cp5_working_notes_are_absent_from_delivery(tmp_path, monkeypatch):
    hybrid = ReaderHandoffs(tmp_path, monkeypatch)
    receipt = hybrid.run("delivery")
    cp5 = hybrid.tasks["CP-5"]
    assert "This overrides the rule to list each supplied handoff." in cp5.instructions.decode()
    assert (
        "do not name an audit or its task id anywhere in the handoff" in cp5.instructions.decode()
    )
    for name in ("CP-5.md", "view.json", "report-view.json"):
        (delivered,) = receipt.parent.rglob(name)
        assert b"CP-5Q" not in delivered.read_bytes()


@pytest.mark.parametrize("config", [CONFIG, "host"])
def test_audit_output_rule_precedes_reading_transport_and_method(tmp_path, monkeypatch, config):
    monkeypatch.setattr(registry, "CP5_HYBRID_PATHWAYS", frozenset({"credit_snapshot"}))
    context, sources = workspace(tmp_path)
    prepared = cpos_launch.prepare(
        context,
        sources,
        tmp_path / "out",
        config=config,
        cap=None if config == "host" else "25",
        prior="none",
        modules=SELECTION,
    )
    for module in ("CP-5Q0", "CP-5Q1", "CP-5Q1A"):
        text = (prepared.directory / prepared.plan.instructions[module].path).read_text()
        assert text.count(OUTPUT_RULE) == 1
        before, _, after = text.partition(OUTPUT_RULE)
        for heading in ("`## Calculations`", "`## Gaps`"):
            assert heading not in before
            assert heading in after


@pytest.mark.parametrize(
    ("hybrid", "budget"), [(True, (None, 21)), (False, (None, 12)), (True, (1, 1))]
)
def test_driver_call_budget_includes_manifest_audits(tmp_path, monkeypatch, capsys, hybrid, budget):
    explicit, expected = budget
    monkeypatch.setattr(
        registry, "CP5_HYBRID_PATHWAYS", frozenset({"credit_snapshot"} if hybrid else ())
    )
    argv = host_argv(tmp_path, "--no-library", "--modules", *SELECTION)
    first = launch(argv, capsys)
    assert first.code == 3, first.err
    pins = tmp_path / "pins"
    pins.write_text(str(tmp_path / "context.json") + "\n")
    limits = []

    def record_answer(self, request, limit):
        assert request.module == "CP-0"
        limits.append(limit)

    replies = iter((CompletedProcess([], 3, first.out, first.err), CompletedProcess([], 0, "", "")))
    monkeypatch.setattr(driver.subprocess, "run", lambda *args, **kwargs: next(replies))
    monkeypatch.setattr(driver.Driver, "answer", record_answer)
    override = [] if explicit is None else ["--max-calls", str(explicit)]
    assert (
        driver.main(
            [
                "--pinned",
                str(pins),
                "--log-dir",
                str(tmp_path / "logs"),
                *override,
                "--",
                "launcher",
                *argv,
            ]
        )
        == 0
    )
    assert limits == [expected]


@pytest.mark.parametrize("balanced", [False, True])
def test_resume_advice_uses_hybrid_cost(tmp_path, monkeypatch, balanced):
    monkeypatch.setattr(registry, "CP5_HYBRID_PATHWAYS", frozenset({"custom"}))
    args = (context_file(tmp_path, "custom"), issuer_folder(tmp_path), tmp_path / "out")
    options = {"config": MEDIUM, "modules": ["CP-6"], "cap": None}
    high = tuple(BALANCED)
    original = cpos_launch.prepare(*args, **options, high_modules=high if balanced else ())
    with pytest.raises(cpos_launch.LaunchRefused) as refused:
        cpos_launch.prepare(*args, **options, high_modules=() if balanced else high)
    message = str(refused.value)
    expected = "with --balanced" if balanced else "without --balanced or --high-modules"
    assert f"started at a cap of USD {original.plan.provider_cap_usd}" in message
    assert f"resume it {expected})" in message
