"""S9c CP-5 hybrid readiness regressions. Offline, using synthetic issuer handoffs."""

import json
import socket
from dataclasses import replace
from datetime import date
from decimal import Decimal
from subprocess import CompletedProcess
from types import SimpleNamespace

import pytest
from test_cpos_launch import context_file, issuer_folder
from test_cpos_launch_host import KEYS, host_argv, launch, printed
from test_cpos_parallel import CONFIG, RULING, workspace
from test_custom_estimate import BALANCED, MEDIUM
from test_handoff_loop import Adapter, turn
from test_qa_s9_hybrid import (
    AUDITED,
    LAYER_ANSWER,
    LIMIT,
    MARKER,
    Hybrid,
    _audit,
    _row,
    use_legacy_hybrid,
)
from test_run_start_submissions import answers_for, upload_issuer

from deploy_vii import registry
from deploy_vii.contracts import Run
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.model.copilot_adapter import CopilotAdapter
from deploy_workflow.model.handoff import HandoffExecutor, ModuleTools, _module_system
from deploy_workflow.model.turn import Compaction, ToolCall
from deploy_workflow.owners import cpos, cpos_cp5_audit, cpos_cp5_plan, cpos_launch
from deploy_workflow.owners.cpos import HandoffTask, _checked_task
from deploy_workflow.owners.cpos_cp5_audit import audit_issues, is_audit, limitations
from deploy_workflow.owners.cpos_launch_prompts import CP5_AUDIT_TEXT
from deploy_workflow.run_start import submissions
from proof.launcher import canned_handoff
from tools import host_codex_driver as driver

SELECTION = ("CP-1", "CP-1A", "CP-5")
OUTPUT_RULE = (
    "This contract replaces the six-heading handoff format and every output rule in the text "
    "below, in the reading rules, the transport rules and the method alike: write no `##` heading, "
    "no front matter and no other section. Where a rule below asks for a row of `## Calculations`, "
    "put the arithmetic in that finding's Finding cell. A rule below that asks for a gap in the "
    "Limitations passage or under `## Gaps` does not apply: what this task was not given is no "
    "finding. Write no row for a check that needs a second handoff, a tool, a web lookup or a file "
    "you do not have, or for a heading the method expects and this handoff does not use. A claim "
    "the supplied sources do not support is still a finding, at the severity the method gives it; "
    "the method's Material is `Major` here. "
)
QUOTE_RULE = (
    "Quoted text is the exact passage of the handoff the finding is about, copied character for "
    "character in whole words and figures, with their signs, units and brackets, and never empty: "
    "write a `|` inside it as `\\|`, and mark a gap inside it with `...`."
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
        (
            "Write `### Audit findings` as a table: the header "
            "`| # | Severity | Finding | Quoted text |`, then the divider line "
            "`| --- | --- | --- | --- |`, both with their outer pipes."
        ),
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
    use_legacy_hybrid(monkeypatch)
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


@pytest.mark.parametrize("config", [CONFIG, "host"])
def test_audit_quote_rule_is_sent_in_live_and_host_instructions(tmp_path, monkeypatch, config):
    use_legacy_hybrid(monkeypatch)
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
        assert text.count(QUOTE_RULE) == 1


@pytest.mark.parametrize(
    "case",
    [("layer", None, 15), (None, None, 12), ("per_module", None, 21), ("layer", 1, 1)],
)
def test_driver_call_budget_includes_manifest_audits(tmp_path, monkeypatch, capsys, case):
    mode, explicit, expected = case
    if mode == "per_module":
        use_legacy_hybrid(monkeypatch)
    monkeypatch.setattr(
        registry, "CP5_HYBRID_PATHWAYS", frozenset({"credit_snapshot"} if mode else ())
    )
    argv = host_argv(tmp_path, "--no-library", "--modules", *SELECTION)
    first = launch(argv, capsys)
    assert first.code == 3, first.err
    pins = tmp_path / "pins"
    pins.write_text(str(tmp_path / "context.json") + "\n")
    limits = []

    def record_answer(self, request, limit, started, *, batch):
        started.set()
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


@pytest.mark.parametrize("after_answer", [False, True])
@pytest.mark.parametrize(
    "failure",
    [
        ([], "launcher manifest has no instructions object"),
        ({}, "launcher manifest instructions differ from the Modules: line"),
    ],
)
def test_driver_refuses_invalid_manifest_instructions(
    tmp_path, monkeypatch, capsys, failure, after_answer
):
    instructions, error = failure
    argv = host_argv(tmp_path, "--no-library", "--modules", *SELECTION)
    first = launch(argv, capsys)
    assert first.code == 3, first.err
    run = tmp_path / "out"
    (manifest_name,) = printed(first.out, "Manifest:")
    manifest = run / manifest_name
    record = json.loads(manifest.read_text())
    record.pop("cp5_hybrid", None)
    pins = tmp_path / "pins"
    pins.write_text(str(tmp_path / "context.json") + "\n")
    answers = []

    def launch_step(*_args, **_kwargs):
        if not after_answer or answers:
            record["instructions"] = instructions
            manifest.write_text(json.dumps(record))
        return CompletedProcess([], 3, first.out, first.err)

    def answer_once(_self, request, limit, started, *, batch):
        started.set()
        assert after_answer and not answers and limit == 12
        answers.append(request.module)

    monkeypatch.setattr(driver.subprocess, "run", launch_step)
    monkeypatch.setattr(driver.Driver, "answer", answer_once)
    driver_argv = [
        "--pinned",
        str(pins),
        "--log-dir",
        str(tmp_path / "logs"),
        *([] if after_answer else ["--max-calls", "1"]),
        "--",
        "launcher",
        *argv,
    ]
    assert driver.main(driver_argv) == 2
    assert capsys.readouterr().err.strip().endswith(error)
    assert answers == (["CP-0"] if after_answer else [])


@pytest.mark.parametrize("balanced", [False, True])
def test_resume_advice_uses_hybrid_cost(tmp_path, monkeypatch, balanced):
    use_legacy_hybrid(monkeypatch)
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


def test_resume_advice_skips_an_over_cap_balanced_choice(tmp_path, monkeypatch):
    use_legacy_hybrid(monkeypatch)
    monkeypatch.setattr(registry, "CP5_HYBRID_PATHWAYS", frozenset({"custom"}))
    context, sources = context_file(tmp_path, "custom"), issuer_folder(tmp_path)
    modules = ("CP-1B", "CP-DR", "CP-NEWS", "CP-1C", "CP-1D", "CP-2A", "CP-2D", "CP-2E", "CP-6")
    options = {"config": MEDIUM, "modules": modules, "cap": None, "prior": "none"}
    run = tmp_path / "out"
    original = cpos_launch.prepare(context, sources, run, **options, high_modules=("CP-1",))
    assert original.plan.provider_cap_usd == Decimal(48)
    with pytest.raises(cpos_launch.LaunchRefused, match=r"CP-5 hybrid: .*over the USD 50 cap"):
        cpos_launch.prepare(
            context, sources, tmp_path / "balanced", **options, high_modules=tuple(BALANCED)
        )
    with pytest.raises(cpos_launch.LaunchRefused, match="holds a different request") as refused:
        cpos_launch.prepare(context, sources, run, **options)
    message = str(refused.value)
    assert "started at a cap of USD 48" in message
    assert "not USD 47; resume it with the --high-modules it was started with)" in message


def _major(stated: str, quote: str, limits: str = "- No lease data was given.") -> tuple[str, ...]:
    handoff = f"### Key findings\n\n{stated}\n\n### Limitations\n\n{limits}\n"
    head = "| # | Severity | Finding | Quoted text |\n| --- | --- | --- | --- |"
    row = f"| 1 | Major | A fault. | {quote} |"
    return audit_issues(handoff, f"### Audit findings\n\n{head}\n{row}")


@pytest.mark.parametrize(
    "table",
    [
        "Area | Gap\n--- | ---\nLeases | Not disclosed.\nTax | No split.",
        "| Area | Gap |\n| --- | --- |\n| Leases | Not disclosed. |\n| Tax | No split. |",
    ],
)
def test_a_limitations_table_row_is_a_limitation_with_or_without_outer_pipes(table):
    (issue,) = _major("| Leases | Not disclosed. |", r"Leases \| Not disclosed.", table)
    assert "quotes a limitation the audited module declared" in issue
    assert _major("Cash was flat.", "Cash was flat", table) == ()


def test_a_bullet_right_after_a_limitations_table_ends_the_table():
    bullet = "The debt figures are unverified:\n  Net debt | $2,000m | $2,100m"
    table = f"| Area | Gap |\n| --- | --- |\n| Leases | Not disclosed. |\n- {bullet}"
    row = r"Net debt \| $2,000m \| $2,100m"
    assert _major("| Net debt | $2,000m | $2,100m |", row, table) == ()
    whole = f"The debt figures are unverified: {row}"
    (issue,) = _major(bullet, whole, table)
    assert "quotes a limitation the audited module declared" in issue


def test_rows_that_share_a_number_and_a_wrong_quote_are_each_named():
    row = "| 1 | Major | A fault. | Cash fell |"
    head = "| # | Severity | Finding | Quoted text |\n| --- | --- | --- | --- |"
    (issue,) = audit_issues(
        "### Key findings\n\nCash was flat.\n", f"### Audit findings\n\n{head}\n{row}\n{row}"
    )
    assert issue.startswith("Findings 1, 1: ")
    assert issue.endswith("Not found: 1 (`cash fell`); 1 (`cash fell`).")


# ---------------------------------------------------------------- Fix 1: CP-5Q* live path


def test_module_system_and_module_tools_handle_audit_without_six_heading_catch22(tmp_path):
    audit_sys = _module_system(
        CP5_AUDIT_TEXT.encode(),
        searching=False,
        looking=False,
        compact=False,
        module_id="CP-5Q1",
    )
    assert "The exact H2 headings are ## Request" not in audit_sys
    assert "Answer with `### Audit findings` only" in audit_sys

    run = Run(
        run_id="audit-loop-test",
        issuer_id="EX",
        issuer_name="Example",
        as_of=date(2026, 11, 16),
        case_kind="public",
        pathway="custom",
        requested_modules=("CP-1", "CP-5"),
    )
    task = HandoffTask(
        run,
        "CP-5Q1",
        CP5_AUDIT_TEXT.encode(),
        {"S1.txt": b"Cash was flat."},
        {"CP-1": AUDITED.encode()},
        1,
        (),
    )
    bad_audit = _audit(_row("Critical", "rests on group figures only"))
    good_audit = _audit(_row("Minor", "rests on group figures only"))

    def wrong_handoff_check(_t: HandoffTask, _raw: bytes) -> tuple[str, ...]:
        raise AssertionError("audit tasks must not fall back to six-heading handoff checks")

    tools = ModuleTools(
        task,
        tmp_path / "tools",
        wrong_handoff_check,
        audit_check=cpos_cp5_audit.judged,
    )
    rejected = tools.write_handoff(bad_audit)
    assert "REJECTED" in rejected and "limitation" in rejected.lower()
    assert "Use exactly these six H2 headings" not in rejected
    assert tools.edit_handoff([{"old": "| Critical |", "new": "| Minor |"}]) == "ACCEPTED"

    adapter = Adapter(
        turn(ToolCall("w", "write_handoff", {"markdown": bad_audit})),
        turn(
            ToolCall(
                "e",
                "edit_handoff",
                {"edits": [{"old": "| Critical |", "new": "| Minor |"}]},
            )
        ),
    )
    executor = HandoffExecutor(
        tmp_path / "exec",
        adapter=adapter,
        cap_usd=Decimal(10),
        check=wrong_handoff_check,
        audit_check=cpos_cp5_audit.judged,
    )
    accepted = executor(task)
    assert accepted == good_audit.encode()
    assert "The exact H2 headings are ## Request" not in adapter.requests[0].messages[0].text


class _OfflineCopilot(CopilotAdapter):
    def __init__(self) -> None:
        pass

    @property
    def auth(self) -> str:
        return "token"

    def close(self) -> None:
        pass

    def release(self, invocation_digest: str) -> None:
        del invocation_digest

    def drain_compactions(self, invocation_digest: str) -> tuple[Compaction, ...]:
        del invocation_digest
        return ()

    def long_tier_in_force(self, invocation_digest: str) -> bool:
        del invocation_digest
        return False

    def long_tier_budget(self, invocation_digest: str) -> int | None:
        del invocation_digest
        return None

    def prompt_admits(self, invocation_digest: str) -> int | None:
        del invocation_digest
        return None


def test_run_live_handoffs_passes_audit_check_for_cp5_hybrid(tmp_path, monkeypatch):
    hybrid = Hybrid(tmp_path, monkeypatch)
    live_plan = json.loads(hybrid.manifest.read_text())
    live_plan["execution"] = "live-provider"
    live_plan["provider_cap_usd"] = "25"
    live_plan["max_attempts"] = 1
    manifest = hybrid.manifest.with_name("live.json")
    manifest.write_text(json.dumps(live_plan))
    audit_calls: list[str] = []

    class HybridAdapter(_OfflineCopilot):
        config_id = CONFIG
        ruling = RULING

        def complete(self, request, **_identity):
            ctx = json.loads(request.messages[1].text)
            mod = ctx["module_id"]
            if mod.startswith("CP-5Q"):
                audit_calls.append(mod)
                if mod == "CP-5Q0" and not any(m.role == "tool" for m in request.messages):
                    md = _audit(_row("Critical", "rests on group figures only")).encode()
                else:
                    md = _audit(_row("Minor", f"# CP-{mod[5:]}")).encode()
            else:
                handoffs = {k: v for k, v in ctx["handoffs"].items() if not registry.is_audit_id(k)}
                text = canned_handoff({**ctx, "handoffs": handoffs}, hybrid.case, gated=True)
                limit = f"The {mod} margin view rests on group figures only, so it changes."
                md = f"{text}\n\n### Limitations\n\n- {limit}\n".encode()
            reply = turn(ToolCall("w", "write_handoff", {"markdown": md.decode()}))
            return replace(reply, billed_usd=Decimal("0.10"))

    monkeypatch.setattr(cpos, "live_adapter_for", lambda *a, **k: HybridAdapter())
    receipt = cpos.run_live_handoffs(
        manifest,
        tmp_path / "live-run",
        ruling=RULING,
        check=hybrid.base,
        config=CONFIG,
        effort_by_module={"CP-1A": "high", "CP-5Q1A": "high"},
        approved_cap_usd=Decimal(25),
    )
    assert receipt.is_file()
    assert audit_calls.count("CP-5Q0") == 2


def test_live_binding_requires_exact_audit_check_for_cp5_hybrid(tmp_path, monkeypatch):
    class _FakeCopilot(_OfflineCopilot):
        config_id = "copilot-sol-medium"
        ruling = None

    hybrid = Hybrid(tmp_path, monkeypatch)
    live_plan = json.loads(hybrid.manifest.read_text())
    live_plan["execution"] = "live-provider"
    live_plan["provider_cap_usd"] = "25"
    live_plan["max_attempts"] = 1
    manifest = hybrid.manifest.with_name("live-binding.json")
    manifest.write_text(json.dumps(live_plan))

    def _stub_audit(_t: HandoffTask, _r: bytes) -> tuple[str, ...]:
        return ()

    for idx, bad_audit_check in enumerate((None, _stub_audit)):
        run_dir = tmp_path / f"live-run-{idx}"
        executor = HandoffExecutor(
            run_dir / "live",
            adapter=_FakeCopilot(),
            cap_usd=Decimal(25),
            check=hybrid.base,
            audit_check=bad_audit_check,
        )
        with pytest.raises(ValueError, match="cpos_live_binding"):
            cpos.run_handoffs(manifest, run_dir, execute=executor, check=hybrid.base)


@pytest.mark.parametrize(("module", "expected"), [("CP-1A", "CP-5QL1"), ("CP-5", "CP-5QL1")])
def test_validate_efforts_and_launcher_propagate_high_effort_to_audits(
    tmp_path, monkeypatch, capsys, module, expected
):
    executor = HandoffExecutor(
        tmp_path / "ok",
        adapter=Adapter(),
        cap_usd=Decimal(10),
        check=lambda *_: (),
        effort_by_module={"CP-1A": "high", "CP-5Q1A": "high"},
    )
    assert executor.effort_by_module == {"CP-1A": "high", "CP-5Q1A": "high"}
    with pytest.raises(ValueError, match="effort_by_module"):
        HandoffExecutor(
            tmp_path / "bad",
            adapter=Adapter(),
            cap_usd=Decimal(10),
            check=lambda *_: (),
            effort_by_module={"CP-5QNOPE": "high"},
        )

    monkeypatch.setattr(registry, "CP5_HYBRID_PATHWAYS", frozenset({"credit_snapshot"}))
    monkeypatch.setenv("COPILOT_GITHUB_TOKEN", "ghp_" + "Z" * 36)
    runtime = tmp_path / "copilot-runtime"
    runtime.write_text("#!/bin/sh\n")
    monkeypatch.setenv("COPILOT_CLI_PATH", str(runtime))
    seen: dict[str, object] = {}

    def fake_run(_manifest, directory, **kwargs):
        seen.update(kwargs)
        return directory / "delivery.json"

    monkeypatch.setattr(cpos_launch, "run_live_handoffs", fake_run)
    context, sources = workspace(tmp_path)
    argv = [
        "--context",
        str(context),
        "--sources",
        str(sources),
        "--config",
        CONFIG,
        "--cap",
        "25",
        "--out",
        str(tmp_path / "out"),
        "--prior",
        "none",
        "--no-library",
        "--live",
        "--ruling",
        str(RULING),
        "--modules",
        "CP-1A",
        "CP-5",
        "--high-modules",
        module,
        "--parallel-modules",
        "4",
    ]
    assert cpos_launch.main(argv) == 0
    assert seen["effort_by_module"] == {module: "high", expected: "high"}
    assert "Parallel: up to 4 at once, as asked" in capsys.readouterr().out


# ---------------------------------------------------------------- Fix 2: manifest key check


@pytest.mark.parametrize(
    "mutator",
    [
        lambda inst: {},
        lambda inst: {**inst, "CP-99": {"path": "instructions/CP-99.md", "sha256": "0" * 64}},
        lambda inst: {**inst, "CP-5Q99": {"path": "instructions/CP-5Q99.md", "sha256": "0" * 64}},
        lambda inst: {k: v for k, v in inst.items() if k != "CP-5QL1"},
    ],
)
def test_driver_refuses_corrupted_manifest_keys_even_when_cp5_hybrid_is_true(
    tmp_path, monkeypatch, capsys, mutator
):
    monkeypatch.setattr(registry, "CP5_HYBRID_PATHWAYS", frozenset({"credit_snapshot"}))
    argv = host_argv(tmp_path, "--no-library", "--modules", *SELECTION)
    first = launch(argv, capsys)
    assert first.code == 3, first.err
    run = tmp_path / "out"
    (manifest_name,) = printed(first.out, "Manifest:")
    manifest = run / manifest_name
    record = json.loads(manifest.read_text())
    assert record.get("cp5_hybrid") is True
    record["instructions"] = mutator(record["instructions"])
    manifest.write_text(json.dumps(record))
    pins = tmp_path / "pins"
    pins.write_text(str(tmp_path / "context.json") + "\n")
    launcher_reply = iter([CompletedProcess([], 3, first.out, first.err)])
    monkeypatch.setattr(driver.subprocess, "run", lambda *args, **kwargs: next(launcher_reply))
    monkeypatch.setattr(driver.Driver, "answer", lambda *a, **k: pytest.fail("should refuse"))
    driver_argv = [
        "--pinned",
        str(pins),
        "--log-dir",
        str(tmp_path / "logs"),
        "--",
        "launcher",
        *argv,
    ]
    assert driver.main(driver_argv) == 2
    err = capsys.readouterr().err.strip()
    assert err.endswith("launcher manifest instructions differ from the Modules: line")


@pytest.mark.parametrize(
    ("mode", "audits"),
    [
        (None, ("CP-5Q0", "CP-5QL10")),
        ("per_module", ("CP-5Q0", "CP-5QL10")),
        ("layer", ("CP-5QL1",)),
    ],
)
def test_driver_validates_mode_and_exact_audit_keys(mode, audits):
    modules = ("CP-0", "CP-L10", "CP-5")
    record = {"cp5_hybrid": True, "instructions": dict.fromkeys((*modules, *audits))}
    if mode is not None:
        record["cp5_hybrid_mode"] = mode
    assert driver._validate_manifest_tasks(modules, record) == record["instructions"]
    record["instructions"].pop(audits[0])
    with pytest.raises(ValueError, match="instructions differ"):
        driver._validate_manifest_tasks(modules, record)


# ---------------------------------------------------------------- Fix 3: cp5_hybrid staged resume


def _stopped_hybrid(tmp_path, monkeypatch, layer):
    monkeypatch.setattr(registry, "CP5_HYBRID_PATHWAYS", frozenset({"custom"}))
    lay = Layout(tmp_path / "ws")
    for folder in (lay.issuers, lay.runs, lay.drops, lay.state, lay.logs, lay.uploads):
        folder.mkdir(parents=True, exist_ok=True)
    old_id = "20261215-000001-01"
    drop = lay.drops / old_id
    drop.mkdir()
    ctx_src, src_dir = workspace(tmp_path / "src")
    ctx_data = json.loads(ctx_src.read_text())
    ctx_data["run"]["pathway"] = "custom"
    (drop / "context.json").write_text(json.dumps(ctx_data))
    for item in src_dir.iterdir():
        if item.name != "context.json":
            (drop / item.name).write_bytes(item.read_bytes())

    modules = ("CP-1A", "CP-5", "CP-6")
    if not layer:
        use_legacy_hybrid(monkeypatch)
    prepared = cpos_launch.prepare(
        drop / "context.json",
        drop,
        lay.runs / old_id,
        config=MEDIUM,
        cap=None,
        prior="none",
        modules=modules,
        high_modules=tuple(BALANCED),
    )
    hybrid = Hybrid(tmp_path / "helpers", monkeypatch)

    def stop_at_cp6(task: HandoffTask, _raw: bytes) -> None:
        if task.module_id == "CP-5":
            raise RuntimeError("stopped before CP-6")

    def answer_task(task: HandoffTask) -> bytes:
        if registry.is_layer_audit_id(task.module_id):
            return LAYER_ANSWER
        if task.module_id.startswith("CP-5Q"):
            return _audit(_row("Minor", f"# CP-{task.module_id[5:]}")).encode()
        return hybrid.answer(task)

    syn_plan = json.loads(prepared.manifest.read_text())
    if not layer:
        syn_plan.pop("cp5_hybrid_mode")
        prepared.manifest.write_text(json.dumps(syn_plan))
    syn_plan["execution"], syn_plan["provider_cap_usd"], syn_plan["max_attempts"] = (
        "synthetic",
        "0",
        1,
    )
    syn_manifest = prepared.manifest.with_name("synthetic.json")
    syn_manifest.write_text(json.dumps(syn_plan))

    with pytest.raises(RuntimeError, match="stopped before CP-6"):
        cpos.run_handoffs(
            syn_manifest,
            lay.runs / old_id,
            execute=answer_task,
            check=cpos_launch.checker(prepared.layout),
            on_handoff=stop_at_cp6,
        )

    old_record = runs.Record(
        id=old_id,
        pathway="custom",
        folder=old_id,
        issuer_name=prepared.plan.run.issuer_name,
        status="failed",
        claimed_at="2026-12-15T00:00:00Z",
        issuer_id=prepared.plan.run.issuer_id,
        as_of=prepared.plan.run.as_of.isoformat(),
        files=tuple(sorted(p.name for p in drop.iterdir() if p.name != "context.json")),
        prepared=True,
        submission="sub-1",
        modules=modules,
        max_turns=32,
        level="advanced",
        model="gpt",
        effort="balanced",
        submitted_by="Alex M",
        digest="a" * 64,
        prior="none",
        cap=str(prepared.plan.provider_cap_usd),
        config=MEDIUM,
        signal_authority_required=True,
    )
    runs.save(lay, old_record)
    monkeypatch.setattr(registry, "CP5_HYBRID_PATHWAYS", frozenset())
    return lay, old_record, prepared


@pytest.mark.parametrize("layer", [False, True])
def test_staged_resume_uses_approved_audit_contract(tmp_path, monkeypatch, layer):
    lay, old, prepared = _stopped_hybrid(tmp_path, monkeypatch, layer)
    plan = submissions.inspect_resume(lay, old.id)
    accepted = (
        "CP-0 CP-1 CP-1A CP-5QL1 CP-2 CP-5QL2 CP-3 CP-5QL3 CP-5"
        if layer
        else "CP-0 CP-5Q0 CP-1 CP-5Q1 CP-1A CP-5Q1A CP-2 CP-5Q2 CP-3 CP-5Q3 CP-5"
    ).split()
    assert [h.module_id for h in plan.accepted] == accepted
    assert plan.remaining == ("CP-6",)
    new_id = "20261215-000001-02"
    submissions.stage_resume_files(lay, plan, new_id)
    resumed = replace(
        old,
        id=new_id,
        folder=new_id,
        status="queued",
        submission="",
        config=plan.config,
        digest=plan.digest,
        prior=plan.prior_choice,
        cap=str(plan.cap),
        approved_summary_limits=plan.approved_summary_limits,
        resumed_from=old.id,
        retained_modules=tuple(accepted),
    )
    runs._check_options(resumed)
    staged = submissions.staged_resume_approval(lay, resumed, lay.drops / new_id)
    assert staged.digest == plan.digest
    audit = "CP-5QL1" if layer else "CP-5Q1A"
    (seal,) = (lay.runs / new_id).glob(f"requests/{audit}/*/1.signal_authority.json")
    original = seal.read_bytes()
    seal.write_bytes(original + b" ")
    with pytest.raises(submissions.Refused, match="staged signal authority"):
        submissions.staged_resume_approval(lay, resumed, lay.drops / new_id)
    seal.write_bytes(original)
    out = lay.runs / new_id
    monkeypatch.setattr(runs.subprocess, "Popen", lambda *a, env, **k: SimpleNamespace(env=env))
    child = runs.start(lay, resumed, ("fixture",), resume_hybrid=staged.resume_hybrid)
    variable = cpos_launch.RESUME_HYBRID_VARIABLE
    monkeypatch.setenv(variable, child.env[variable])
    new_drop = lay.drops / new_id
    replay = cpos_launch.prepare(
        new_drop / "context.json",
        new_drop,
        out,
        config=MEDIUM,
        cap=plan.cap,
        prior="none",
        modules=old.modules,
        high_modules=tuple(BALANCED),
        resume_hybrid=cpos_launch._launch_resume_hybrid(out),
    )
    assert replay.plan.cp5_hybrid and replay.plan.cp5_hybrid_mode == ("layer" if layer else None)
    assert replay.plan.instructions == prepared.plan.instructions


def test_predecessor_staged_hybrid_resume_keeps_the_approved_legacy_contract(tmp_path, monkeypatch):
    lay, old, prepared = _stopped_hybrid(tmp_path, monkeypatch, layer=False)
    digest = submissions._resume_digest
    with monkeypatch.context() as predecessor:
        # The predecessor bound the same fields without adding the CP-5 pin.
        predecessor.setattr(
            submissions, "_resume_digest", lambda data: digest(replace(data, resume_hybrid=None))
        )
        plan = submissions.inspect_resume(lay, old.id)
    accepted = [
        "CP-0",
        "CP-5Q0",
        "CP-1",
        "CP-5Q1",
        "CP-1A",
        "CP-5Q1A",
        "CP-2",
        "CP-5Q2",
        "CP-3",
        "CP-5Q3",
        "CP-5",
    ]
    assert [handoff.module_id for handoff in plan.accepted] == accepted
    assert plan.remaining == ("CP-6",)
    new_id = "20261215-000001-02"
    submissions.stage_resume_files(lay, plan, new_id)
    out = lay.runs / new_id
    (out / cpos_launch.RESUME_HYBRID_PIN).unlink()
    resumed = replace(
        old,
        id=new_id,
        folder=new_id,
        status="queued",
        submission="",
        config=plan.config,
        digest=plan.digest,
        prior=plan.prior_choice,
        cap=str(plan.cap),
        approved_summary_limits=plan.approved_summary_limits,
        resumed_from=old.id,
        retained_modules=tuple(accepted),
    )
    new_drop = lay.drops / new_id
    staged = submissions.staged_resume_approval(lay, resumed, new_drop)
    assert staged.digest == plan.digest
    assert staged.resume_hybrid == (True, None)
    original_parent = prepared.manifest.read_bytes()
    changed_parent = json.loads(original_parent)
    changed_parent["cp5_hybrid"] = False
    prepared.manifest.write_text(json.dumps(changed_parent), encoding="utf-8")
    with pytest.raises(submissions.Refused):
        submissions.staged_resume_approval(lay, resumed, new_drop)
    prepared.manifest.write_bytes(original_parent)
    monkeypatch.setattr(runs.subprocess, "Popen", lambda *a, env, **k: SimpleNamespace(env=env))
    child = runs.start(lay, resumed, ("fixture",), resume_hybrid=staged.resume_hybrid)
    variable = cpos_launch.RESUME_HYBRID_VARIABLE
    monkeypatch.setenv(variable, child.env[variable])
    replay = cpos_launch.prepare(
        new_drop / "context.json",
        new_drop,
        out,
        config=MEDIUM,
        cap=plan.cap,
        prior="none",
        modules=old.modules,
        high_modules=tuple(BALANCED),
        resume_hybrid=cpos_launch._launch_resume_hybrid(out),
    )
    assert replay.plan.cp5_hybrid and replay.plan.cp5_hybrid_mode is None
    assert replay.plan.instructions == prepared.plan.instructions


@pytest.mark.parametrize("layer", [False, True])
def test_partial_resume_skips_audit_and_its_intact_cp5_consumer(tmp_path, monkeypatch, layer):
    lay, old, _ = _stopped_hybrid(tmp_path, monkeypatch, layer)
    before = submissions.resume_preview(lay, old.id)
    audit = "CP-5QL1" if layer else "CP-5Q1A"
    (seal,) = (lay.runs / old.id).glob(f"requests/{audit}/*/1.signal_authority.json")
    seal.write_bytes(seal.read_bytes() + b" ")
    partial = submissions.resume_preview(lay, old.id)
    assert partial["accepted_modules"] == [
        m for m in before["accepted_modules"] if m not in (audit, "CP-5")
    ]
    assert partial["remaining_modules"] == ["CP-5", "CP-6"]
    assert audit not in partial["remaining_modules"]
    assert audit not in partial["accepted_modules"]
    assert partial["estimated_remaining"] == "4.92"


def test_fresh_launch_uses_the_pathway_ruling(tmp_path, monkeypatch):
    def unexpected_read(_directory):
        pytest.fail("fresh preparation must not read a staged resume pin")

    monkeypatch.setattr(cpos_launch, "read_resume_hybrid", unexpected_read)
    context, sources = workspace(tmp_path)
    out = tmp_path / "fresh"
    prepared = cpos_launch.prepare(context, sources, out, config=MEDIUM, cap="30", prior="none")
    assert not prepared.plan.cp5_hybrid and prepared.plan.cp5_hybrid_mode is None


# The Full key is $12.12 before audits. Deep Balanced adds $1.69 for specialist modules
# and $0.67 for CP-5 fan-in to the $13.58 Balanced Full key. Earnings Balanced is $6.09
# before audits. Each initial estimate includes one $7.17 hold.
@pytest.mark.parametrize(
    "case",
    [
        ("credit_snapshot", False, "CP-5QL1 CP-5QL2 CP-5QL3 CP-5QL4", "28.33", "12.66"),
        ("deep_credit_assessment", True, "CP-5QL1 CP-5QL2 CP-5QL3 CP-5QL4", "34.31", "15.49"),
        ("earnings_update", True, "CP-5QL1 CP-5QL2", "18.32", "6.87"),
    ],
)
def test_layer_preset_initial_and_remaining_estimates(tmp_path, monkeypatch, case):
    pathway, balanced, audits, total, remaining = case
    context, sources = context_file(tmp_path, pathway), issuer_folder(tmp_path)
    out = tmp_path / "run"
    monkeypatch.setattr(registry, "CP5_HYBRID_PATHWAYS", frozenset({pathway}))
    monkeypatch.setattr(cpos_launch, "_first_call_hold", lambda *a, **k: Decimal("7.17"))
    options = {"config": MEDIUM, "cap": total, "prior": "none"}
    high = tuple(BALANCED) if balanced else ()
    below = Decimal(total) - Decimal("0.01")
    monkeypatch.setattr(cpos_cp5_plan, "PATHWAY_CAP_USD", {pathway: below})
    with pytest.raises(cpos_launch.LaunchRefused, match=rf"USD {total} in all"):
        cpos_launch.prepare(context, sources, out, high_modules=high, **options)
    monkeypatch.setattr(cpos_cp5_plan, "PATHWAY_CAP_USD", {pathway: Decimal(total)})
    prepared = cpos_launch.prepare(context, sources, out, high_modules=high, **options)
    record = runs.Record("r1", pathway, "r1", "failed", "t", model="gpt")
    tasks = (*audits.split(), "CP-5")
    assert submissions._estimate_remaining(record, prepared, tasks, balanced) == Decimal(remaining)


def test_full_balanced_preview_counts_the_same_audit_costs_as_launch(tmp_path, monkeypatch):
    lay = Layout(tmp_path / "ws")
    sid, _ = upload_issuer(lay, tmp_path)
    answers = answers_for(tmp_path, level="advanced", effort="balanced")
    answers["context"]["run"]["pathway"] = "credit_snapshot"
    monkeypatch.setattr(registry, "CP5_HYBRID_PATHWAYS", frozenset({"credit_snapshot"}))
    monkeypatch.setattr(cpos_launch, "_first_call_hold", lambda *a, **k: Decimal("7.17"))
    review = submissions.summary(lay, sid, answers)
    assert "USD 31.95 in all, over the USD 30 cap" in review["error"]


# ---------------------------------------------------------------- Fix 4: audit_issues tightening


def test_audit_issues_rejects_preamble_front_matter_and_empty_cells():
    valid_row = "| 1 | Critical | Margin overstated. | Cash was flat |"
    for prefix in (
        "---\nqa_status: Ready\n---\n",
        "## Findings\n",
        "### Bottom line\nOK.\n",
        "Introductory sentence.\n",
    ):
        issues = audit_issues(AUDITED, prefix + _audit(valid_row))
        assert any("preamble" in issue or "before it" in issue for issue in issues), prefix

    assert any(
        "Finding cell must not be empty" in i
        for i in audit_issues(AUDITED, _audit("| 1 | Minor |   | Cash was flat |"))
    )
    for empty_quote in ("", "   ", "...", "---"):
        issues = audit_issues(AUDITED, _audit(f"| 1 | Minor | A minor note. | {empty_quote} |"))
        assert any("Quoted text must not be empty" in i for i in issues), empty_quote


def test_audit_issues_collects_all_limitations_under_findings_only():
    handoff = (
        "## Request\nScope.\n"
        "### Limitations\n- Rogue request limitation.\n"
        "## Findings\n"
        "### Bottom line\nCash was flat.\n"
        "### Limitations\n- First limitation on leases.\n"
        "### Key points\nDebt fell.\n"
        "### Limitations\n- Second limitation on segment split.\n"
        "## Sources\n"
        "### Limitations\n- Sources section note.\n"
    )
    assert limitations(handoff) == [
        "First limitation on leases.",
        "Second limitation on segment split.",
    ]
    # Faulting the second ### Limitations under ## Findings must be rejected.
    issues = audit_issues(
        handoff, _audit("| 1 | Critical | Missing split. | Second limitation on segment split |")
    )
    assert any("quotes a limitation the audited module declared" in i for i in issues)
    # Text outside limitations under ## Findings can still be faulted.
    assert audit_issues(handoff, _audit("| 1 | Critical | Wrong cash. | Cash was flat |")) == ()
