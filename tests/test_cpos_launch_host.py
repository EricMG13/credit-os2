"""Answer key for `--config host` (host-mode-port, T0): one test per row AK-01 to AK-24 of
`docs/superpowers/plans/2026-12-03-host-mode-port.md`, section 3 (AK-24 runs the existing
`test_a_replay_into_a_delivered_folder_is_refused_not_passed_unchecked` of `test_cpos_launch.py`).

The expected values are the key's own, typed here by hand; the proof case is the one
`tests/test_cpos_cash_bridge_record.py` builds, and the answers are the proof's canned handoffs.
Names that do not exist on the base are imported inside each test, so a missing feature fails
that test alone. No provider is called: keys are unset and every socket attempt raises.
"""

import hashlib
import json
import re
import socket
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from threading import Event

import pytest
from cash_bridge_helper import B, C
from test_cpos_cash_bridge_record import answer_of, splice, workspace

from deploy_workflow.method_specs import METHOD_MARK
from deploy_workflow.owners import cpos, cpos_launch, cpos_launch_host
from deploy_workflow.owners.cpos_launch import LaunchRefused, main, prepare
from deploy_workflow.owners.cpos_launch_tables import cash_bridge_flags
from proof.launcher import canned_handoff, reject_network

SEVEN = ("CP-0", "CP-1", "CP-1A", "CP-1B", "CP-1C", "CP-1D", "CP-2")
NO = "--config host calls no provider and does not take "
CASE = "Example Synthetic Group as of 2025-04-30."
RUN_ID = "example-2025-04-30-credit_snapshot-host"
CLOSING = "Automated checks only: review the handoffs against the sources before relying on this."
KEYS = (
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "OPENROUTER_API_KEY",
    "CREDIT_OS_SEARCH_API_KEY",
    "TAVILY_API_KEY",
    "OPENFIGI_API_KEY",
    "COPILOT_GITHUB_TOKEN",
    "GITHUB_TOKEN",
    "GH_TOKEN",
)

# Typed out from the spec, "Instructions for a host session" (the key's own text).
LIVE_TEXT = (
    "Use search_source, then read only relevant pages. Whole filings can exhaust context. "
    "Use calculate for all new arithmetic. Preserve exact amounts, units, currencies, periods, "
    "source locators and limitations. State explicit evidence gaps.\n\n"
)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """Disable provider access and default the existing host answer key to serial width."""
    for key in (*KEYS, "DEPLOY_WORKFLOW_PID_FILE"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("CREDIT_OS_PARALLEL_MODULES", "1")
    for name in ("connect", "connect_ex"):
        monkeypatch.setattr(socket.socket, name, reject_network)
    monkeypatch.setattr(socket, "getaddrinfo", reject_network)


# ---------------------------------------------------------------- helpers


def host_argv(tmp_path: Path, *extra: str) -> list[str]:
    context, drop = workspace(tmp_path)
    return [
        "--context",
        str(context),
        "--sources",
        str(drop),
        "--config",
        "host",
        "--prior",
        "none",
        "--out",
        str(tmp_path / "out"),
        *extra,
    ]


def printed(out: str, label: str) -> list[str]:
    """The text after ``label`` on each stdout line that starts with it."""
    return [line[len(label) :].strip() for line in out.splitlines() if line.startswith(label)]


@dataclass
class Step:
    code: int
    out: str
    err: str


def launch(argv: list[str], capsys) -> Step:
    code = main(argv)
    seen = capsys.readouterr()
    return Step(code, seen.out, seen.err)


@dataclass
class Ask:
    module: str
    attempt: int
    request_path: Path
    request: dict
    answer: Path
    feedback: list[str]
    handoffs: list[tuple[str, str, Path]]
    sources: list[tuple[str, str, Path]]
    out: str


ASKED = re.compile(r"^Answer needed: (\S+), attempt (\d+)/3$", re.MULTILINE)
DIGEST_LINE = re.compile(r"^(\S+) sha256 ([0-9a-f]{64}) at (.+)$")


def asked_of(step: Step, run: Path) -> Ask:
    """The request block printed on stdout, with its request JSON read."""
    found = ASKED.search(step.out)
    assert found, step.out
    (request_path,) = printed(step.out, "Request:")
    (answer,) = printed(step.out, "Answer:")

    def rows(label: str) -> list[tuple[str, str, Path]]:
        parsed = [DIGEST_LINE.match(text) for text in printed(step.out, label)]
        assert all(parsed), step.out
        return [(m[1], m[2], run / m[3]) for m in parsed if m]

    return Ask(
        module=found[1],
        attempt=int(found[2]),
        request_path=run / request_path,
        request=json.loads((run / request_path).read_text()),
        answer=run / answer,
        feedback=printed(step.out, "Feedback:"),
        handoffs=rows("Handoff:"),
        sources=rows("Source:"),
        out=step.out,
    )


def snapshot(folder: Path) -> dict[str, str]:
    return {
        str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


def canned(ask: Ask) -> str:
    context = {
        "module_id": ask.module,
        "run": ask.request["run"],
        "sources": ask.request["sources"],
        "handoffs": {m: {"sha256": d} for m, d in ask.request["handoffs"].items()},
    }
    return canned_handoff(context, CASE)


@dataclass
class Ran:
    asks: list[Ask] = field(default_factory=list)
    last: Step = field(default_factory=lambda: Step(-1, "", ""))


def deliver(
    tmp_path: Path,
    capsys,
    *extra: str,
    answer: Callable[[Ask], str] = canned,
    out: Path | None = None,
) -> tuple[Ran, list[str]]:
    """Launch and answer with canned handoffs until the exit is not 3."""
    argv = host_argv(tmp_path, *extra)
    run = out or tmp_path / "out"
    ran = Ran()
    for _ in range(12):
        ran.last = launch(argv, capsys)
        if ran.last.code != 3:
            return ran, argv
        ask = asked_of(ran.last, run)
        ran.asks.append(ask)
        ask.answer.write_text(answer(ask), encoding="utf-8")
    pytest.fail("the launcher kept asking for answers")


def host_prepare(tmp_path: Path, **settings):
    context, drop = workspace(tmp_path)
    settings.setdefault("modules", ("layer1-cp2",))
    settings.setdefault("prior", "none")
    return prepare(context, drop, tmp_path / "out", config="host", cap=None, **settings)


def instruction_texts(prepared) -> dict[str, bytes]:
    return {
        m: (prepared.directory / prepared.plan.instructions[m].path).read_bytes()
        for m in prepared.ordered
    }


# ---------------------------------------------------------------- AK-01 to AK-06


def test_ak01_the_config_choices_hold_host_and_the_model_configs():
    (config,) = [a for a in cpos_launch._parser()._actions if "--config" in a.option_strings]
    assert "host" in config.choices
    assert "copilot-sol-medium" in config.choices


def test_ak02_the_set_names_expand_to_the_seven_in_order():
    from deploy_workflow.owners.cpos_launch import MODULE_SETS, expand_modules

    assert MODULE_SETS == {"layer1-cp2": SEVEN}
    assert expand_modules(None) is None
    assert expand_modules(("CP-1",)) == ("CP-1",)
    assert expand_modules(("CP-2", "layer1-cp2", "CP-1")) == (
        "CP-2",
        "CP-0",
        "CP-1",
        "CP-1A",
        "CP-1B",
        "CP-1C",
        "CP-1D",
    )


def test_ak03_a_host_prepare_plans_the_seven_with_no_provider(tmp_path):
    prepared = host_prepare(tmp_path)
    plan = prepared.plan
    assert prepared.ordered == SEVEN
    assert tuple(plan.run.requested_modules) == SEVEN
    assert plan.run.run_id == RUN_ID
    assert (plan.execution, plan.max_attempts) == ("host-session", 3)
    assert plan.provider_cap_usd == 0
    assert set(plan.sources) == {"northbridge-filing.txt", "context"}
    assert "using a host session, with no provider call, on the selected issuer folder" in (
        plan.layout.scope
    )


@pytest.mark.parametrize("module", SEVEN)
def test_ak04_each_covered_module_is_planned_alone_inside_the_seven(tmp_path, module):
    """Key amendment D-06: CP-0 alone fills no section of the Full credit assessment report, so
    the existing refusal stands for it; the other six are planned."""
    if module == "CP-0":
        with pytest.raises(LaunchRefused) as refused:
            host_prepare(tmp_path, modules=(module,))
        assert "fills no Full credit assessment report section" in str(refused.value)
        assert not (tmp_path / "out").exists()
        return
    prepared = host_prepare(tmp_path, modules=(module,))
    assert module in prepared.ordered
    assert set(prepared.ordered) <= set(SEVEN)


# Legacy AK-05 is superseded by docs/rulings/2026-12-12-qa-root-cause.md (D-A12/D-C7).


@pytest.mark.parametrize(
    ("setting", "name"),
    [
        pytest.param({"cap": "5"}, "cap", id="cap"),
        pytest.param({"web_search": True}, "web_search", id="web_search"),
        pytest.param({"approved_history": "abc"}, "approved_history", id="approved_history"),
        pytest.param({"test_adaptations": ("x",)}, "test_adaptations", id="test_adaptations"),
        pytest.param({"reading_notes": "TMP"}, "reading_notes", id="reading_notes"),
        pytest.param({"high_modules": ("CP-2",)}, "high_modules", id="high_modules"),
        pytest.param({"refresh_rv": True}, "refresh_rv", id="refresh_rv"),
        pytest.param({"web_lookup": "on"}, "web_lookup", id="web_lookup"),
    ],
)
def test_ak06_a_host_prepare_refuses_every_provider_setting(tmp_path, setting, name):
    settings = {
        k: (tmp_path if v == "TMP" else v) for k, v in setting.items()
    }  # reading_notes names a folder
    context, drop = workspace(tmp_path)
    kwargs = {"config": "host", "cap": None, "modules": ("layer1-cp2",), "prior": "none"}
    kwargs.update(settings)
    with pytest.raises(LaunchRefused) as refused:
        prepare(context, drop, tmp_path / "out", **kwargs)
    assert str(refused.value) == NO + name
    assert not (tmp_path / "out").exists()


# ---------------------------------------------------------------- AK-07 to AK-11


@pytest.mark.parametrize(
    "flag",
    [
        pytest.param(("--live",), id="live"),
        pytest.param(("--ruling", "docs/rulings/x.md"), id="ruling"),
        pytest.param(("--cap", "5"), id="cap"),
        pytest.param(("--balanced",), id="balanced"),
        pytest.param(("--high-modules", "CP-2"), id="high-modules"),
        pytest.param(("--web-lookup", "on"), id="web-lookup-on"),
        pytest.param(("--web-lookup", "off"), id="web-lookup-off"),
        pytest.param(("--web-host", "ir.example.com"), id="web-host"),
        pytest.param(("--signal-root", "TMP"), id="signal-root"),
        pytest.param(("--reading-notes", "TMP"), id="reading-notes"),
        pytest.param(("--approved-history", "abc"), id="approved-history"),
        pytest.param(("--test-assume-distress",), id="test-assume-distress"),
    ],
)
def test_ak07_each_provider_flag_is_refused_before_anything_is_written(tmp_path, capsys, flag):
    flag = tuple(str(tmp_path) if part == "TMP" else part for part in flag)
    step = launch(host_argv(tmp_path, "--modules", "layer1-cp2", *flag), capsys)
    assert step.code == 2
    assert NO + flag[0] in step.err
    assert not (tmp_path / "out").exists()


def test_ak07_two_refused_flags_are_named_together_in_order(tmp_path, capsys):
    argv = host_argv(tmp_path, "--modules", "layer1-cp2", "--live", "--cap", "5")
    step = launch(argv, capsys)
    assert step.code == 2
    (line,) = [x for x in step.err.splitlines() if NO in x]
    assert line.endswith("--live, --cap")
    assert not (tmp_path / "out").exists()


def test_ak08_the_embedded_windows_launcher_refuses_host_mode(tmp_path, capsys):
    argv = host_argv(tmp_path, "--modules", "layer1-cp2")
    code = main(argv, allow_live=False)
    err = capsys.readouterr().err
    assert code == 2
    assert "the embedded Windows launcher supports offline preparation only" in err
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize(
    ("pathway", "message"),
    [
        pytest.param(
            "custom", "A custom selection is estimated from GPT runs only; choose GPT.", id="custom"
        ),
        pytest.param(
            "short_snapshot",
            "The short credit snapshot is deactivated. Use the lite credit assessment.",
            id="short_snapshot",
        ),
    ],
)
def test_ak09_a_custom_or_deactivated_pathway_is_refused(tmp_path, capsys, pathway, message):
    argv = host_argv(tmp_path, "--modules", "layer1-cp2")
    context = Path(argv[argv.index("--context") + 1])
    data = json.loads(context.read_text())
    data["run"]["pathway"] = pathway
    context.write_text(json.dumps(data))
    step = launch(argv, capsys)
    assert step.code == 2
    assert message in step.err
    assert not (tmp_path / "out").exists()


def test_ak10_the_first_launch_asks_for_cp0_and_records_a_host_manifest(tmp_path, capsys):
    out = tmp_path / "out"
    step = launch(host_argv(tmp_path, "--modules", "layer1-cp2"), capsys)
    assert step.code == 3, step.err
    lines = step.out.splitlines()
    for line in (
        f"Run:      {RUN_ID}",
        "Model:    host = this session writes each module's answer; no provider call",
        "Cap:      none; nothing is charged",
        "Modules:  CP-0, CP-1, CP-1A, CP-1B, CP-1C, CP-1D, CP-2",
        "Answer needed: CP-0, attempt 1/3",
    ):
        assert line in lines
    for label in ("Method:", "Request:", "Answer:"):
        assert len(printed(step.out, label)) == 1
    assert not [x for x in lines if x.startswith("Web:")]
    ask = asked_of(step, out)
    workflow = json.loads((out / "workflow.json").read_text())
    assert {name for name, _, _ in ask.sources} == set(ask.request["sources"])
    assert len(ask.sources) == len(ask.request["sources"])
    for name, digest, path in ask.sources:
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest
        assert ask.request["sources"][name] == digest
        assert workflow["sources"][name]["sha256"] == digest
    assert workflow["execution"] == "host-session"
    assert workflow["provider_cap_usd"] == "0"
    assert workflow["max_attempts"] == 3
    assert not (out / "live").exists()
    assert not (out / "events.jsonl").exists()


def test_ak11_a_launch_with_nothing_answered_asks_again_and_writes_nothing(tmp_path, capsys):
    argv = host_argv(tmp_path, "--modules", "layer1-cp2")
    first = launch(argv, capsys)
    assert first.code == 3, first.err
    before = snapshot(tmp_path / "out")
    again = launch(argv, capsys)
    assert again.code == 3
    assert printed(again.out, "Request:") == printed(first.out, "Request:")
    assert snapshot(tmp_path / "out") == before


# ---------------------------------------------------------------- AK-12 to AK-15


def test_ak12_answering_all_seven_delivers_with_no_provider(tmp_path, capsys):
    from deploy_workflow.handoff_delivery import verify_delivery

    out = tmp_path / "out"
    ran, _ = deliver(tmp_path, capsys, "--modules", "layer1-cp2", "--no-library")
    assert ran.last.code == 0, ran.last.err
    assert [a.module for a in ran.asks] == list(SEVEN)
    assert all(a.attempt == 1 for a in ran.asks)
    for index, ask in enumerate(ran.asks):
        answered = {a.module for a in ran.asks[:index]}
        assert set(ask.request["handoffs"]) <= answered
        assert {m for m, _, _ in ask.handoffs} == set(ask.request["handoffs"])
        for module, digest, path in ask.handoffs:
            assert hashlib.sha256(path.read_bytes()).hexdigest() == digest
            assert ask.request["handoffs"][module] == digest
    report = next(out.glob("deliveries/*/delivery.json"))
    assert verify_delivery(next(out.glob("delivery-*.json")), report.parent) == report
    stdout = ran.last.out
    assert f"Delivery: {report}" in stdout.splitlines()
    assert "Charged:  none; no provider was called" in stdout.splitlines()
    assert stdout.rstrip("\n").splitlines()[-1] == CLOSING
    assert "Review:" not in stdout and "Library:" not in stdout
    (completed,) = out.glob("completed-*.json")
    record = json.loads(completed.read_text())
    assert record["execution"] == "host-session"
    assert set(record["module_execution"].values()) == {"host-session"}
    assert Decimal(str(record["provider_cap_usd"])) == 0
    assert not (out / "live").exists()
    assert not (out / "events.jsonl").exists()


def test_ak13_a_relaunch_of_a_delivered_run_returns_its_delivery(tmp_path, capsys):
    out = tmp_path / "out"
    ran, argv = deliver(tmp_path, capsys, "--modules", "layer1-cp2", "--no-library")
    assert ran.last.code == 0, ran.last.err
    report = next(out.glob("deliveries/*/delivery.json"))
    before = snapshot(out)
    again = launch(argv, capsys)
    assert again.code == 0, again.err
    assert f"Delivery: {report}" in again.out.splitlines()
    assert snapshot(out) == before


def test_ak14_an_answer_edited_after_delivery_stops_the_relaunch(tmp_path, capsys):
    out = tmp_path / "out"
    ran, argv = deliver(tmp_path, capsys, "--modules", "layer1-cp2", "--no-library")
    assert ran.last.code == 0, ran.last.err
    (cp2,) = [a for a in ran.asks if a.module == "CP-2"]
    with cp2.answer.open("a", encoding="utf-8") as handle:
        handle.write("\nAn edited line.\n")
    before = snapshot(out)
    again = launch(argv, capsys)
    assert again.code == 1
    assert "cpos_delivered" in again.err
    assert snapshot(out) == before


def test_ak15_a_replay_with_a_changed_scope_is_refused_and_the_real_manifest_returns(
    tmp_path, capsys
):
    from deploy_workflow.owners.cpos import run_handoffs

    out = tmp_path / "out"
    ran, _ = deliver(tmp_path, capsys, "--modules", "layer1-cp2", "--no-library")
    assert ran.last.code == 0, ran.last.err
    report = next(out.glob("deliveries/*/delivery.json"))
    plan = json.loads((out / "workflow.json").read_text())
    plan["layout"]["scope"] += " (altered)"
    altered = out / "altered.json"
    altered.write_text(json.dumps(plan))

    def refuse_to_run(*_args: object, **_kwargs: object):
        raise AssertionError("a finished folder must not execute or check anything")

    with pytest.raises(ValueError, match="cpos_delivered"):
        run_handoffs(altered, out, execute=refuse_to_run, check=refuse_to_run)
    assert run_handoffs(out / "workflow.json", out, execute=refuse_to_run, check=refuse_to_run) == (
        report
    )


# ---------------------------------------------------------------- AK-16 and AK-17


def test_ak16_three_rejected_answers_stop_the_run_with_feedback_on_the_retries(tmp_path, capsys):
    out = tmp_path / "out"
    argv = host_argv(tmp_path, "--modules", "CP-1", "--no-library")
    for attempt in (1, 2, 3):
        step = launch(argv, capsys)
        assert step.code == 3, step.err
        assert f"Answer needed: CP-0, attempt {attempt}/3" in step.out.splitlines()
        feedback = printed(step.out, "Feedback:")
        assert (len(feedback) >= 1) == (attempt > 1)
        asked_of(step, out).answer.write_text("## Request\n\nNot a handoff.", encoding="utf-8")
    last = launch(argv, capsys)
    assert last.code == 1
    assert "cpos_module_failed: CP-0" in last.err
    assert not (out / "deliveries").exists()


def test_ak17_an_accepted_answer_edited_later_stops_the_run(tmp_path, capsys):
    out = tmp_path / "out"
    argv = host_argv(tmp_path, "--modules", "CP-1", "--no-library")
    first = launch(argv, capsys)
    assert first.code == 3, first.err
    cp0 = asked_of(first, out)
    assert cp0.module == "CP-0"
    cp0.answer.write_text(canned(cp0), encoding="utf-8")
    second = launch(argv, capsys)
    assert second.code == 3, second.err
    assert asked_of(second, out).module == "CP-1"
    with cp0.answer.open("a", encoding="utf-8") as handle:
        handle.write("\nAn edited line.\n")
    third = launch(argv, capsys)
    assert third.code == 1
    assert "cpos_response_changed: CP-0" in third.err


# ---------------------------------------------------------------- AK-18 to AK-20


def test_ak18_host_instructions_differ_from_live_only_by_the_reading_paragraph(tmp_path):
    from deploy_workflow.owners.cpos_launch import HOST_READING, LIVE_READING, for_host

    assert LIVE_READING == LIVE_TEXT
    host = instruction_texts(host_prepare(tmp_path / "host"))
    context, drop = workspace(tmp_path / "live")
    live_run = prepare(
        context,
        drop,
        tmp_path / "live" / "out",
        config="copilot-sol-medium",
        cap="30",
        modules=SEVEN,
        prior="none",
    )
    live = instruction_texts(live_run)
    host_reading, live_reading = HOST_READING.encode(), LIVE_TEXT.encode()
    for module in SEVEN:
        assert host[module].count(host_reading) == 1
        assert live_reading not in host[module]
        assert live[module].count(live_reading) == 1
        assert host[module] == live[module].replace(live_reading, host_reading)
    with pytest.raises(ValueError, match=r"."):
        for_host(b"no paragraph")
    with pytest.raises(ValueError, match=r"."):
        for_host((LIVE_TEXT * 2).encode())


def test_ak19_the_review_line_names_the_flagged_cash_conversion_total():
    from deploy_workflow.owners.cpos_launch import host_review_lines

    pinned = "# CP-1\n\nCash conversion contract G29 v1. Reconcile.\n\n" + METHOD_MARK + "Method."
    bare = "# CP-1\n\nReconcile.\n\n" + METHOD_MARK + "Method."
    flagged = answer_of(C)
    lines = host_review_lines({"CP-1": pinned.encode()}, {"CP-1": flagged.encode()})
    (line,) = lines
    for held in ("FY2024", "Net Cash from Operating Activities", "275", "300"):
        assert held in line
    (flag,) = cash_bridge_flags(flagged)
    assert line == f"Review: CP-1 cash conversion bridge: {flag.text} Check it against the sources."
    assert host_review_lines({"CP-1": bare.encode()}, {"CP-1": flagged.encode()}) == ()
    assert host_review_lines({"CP-1": pinned.encode()}, {"CP-1": answer_of(B).encode()}) == ()


def test_ak20_a_flagged_cash_bridge_is_a_review_line_at_delivery_and_on_relaunch(
    tmp_path, capsys, monkeypatch
):
    monkeypatch.setattr(cpos_launch, "checker", lambda _layout: lambda _task, _raw: ())

    def answer(ask: Ask) -> str:
        text = canned(ask)
        return splice(text, answer_of(C)) if ask.module == "CP-1" else text

    out = tmp_path / "out"
    ran, argv = deliver(tmp_path, capsys, "--modules", "CP-1", "--no-library", answer=answer)
    assert ran.last.code == 0, ran.last.err
    before = snapshot(out)
    again = launch(argv, capsys)
    assert again.code == 0, again.err
    for step in (ran.last, again):
        lines = printed(step.out, "Review: CP-1 cash conversion bridge:")
        assert len(lines) == 1
        assert "275" in lines[0] and "300" in lines[0]
    assert snapshot(out) == before


# ---------------------------------------------------------------- AK-21 to AK-23


def test_ak21_a_delivered_run_in_a_runs_folder_refreshes_the_library(tmp_path, capsys):
    out = tmp_path / "runs" / "one"
    argv = host_argv(tmp_path, "--modules", "CP-1", "--out", str(out))
    ran = Ran()
    for _ in range(6):
        ran.last = launch(argv, capsys)
        if ran.last.code != 3:
            break
        ask = asked_of(ran.last, out)
        ask.answer.write_text(canned(ask), encoding="utf-8")
    assert ran.last.code == 0, ran.last.err
    assert "Library:" in ran.last.out
    assert (tmp_path / "library" / "library.db").is_file()


def test_ak22_a_model_launch_into_a_host_folder_is_refused(tmp_path, capsys):
    argv = host_argv(tmp_path, "--modules", "layer1-cp2")
    assert launch(argv, capsys).code == 3
    other = argv[: argv.index("--modules")] + ["--modules", *SEVEN]
    other[other.index("host")] = "copilot-sol-medium"
    step = launch(other, capsys)
    assert step.code == 2
    assert "holds a different request" in step.err


def test_ak23_the_set_name_is_unknown_to_a_model_config(tmp_path, capsys):
    argv = host_argv(tmp_path, "--modules", "layer1-cp2", "--no-library")
    argv[argv.index("host")] = "copilot-sol-medium"
    step = launch(argv, capsys)
    assert step.code == 2
    assert "Unknown r14 entry: layer1-cp2" in step.err
    assert not (tmp_path / "out").exists()


# ---------------------------------------------------------------- AK-24


def test_ak24_the_existing_replay_into_a_delivered_folder_test_passes_unedited():
    """Guards the live side of the shared finished-folder rule: that test, as it is on the base."""
    project = Path(__file__).resolve().parents[1]
    name = "test_a_replay_into_a_delivered_folder_is_refused_not_passed_unchecked"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            f"tests/test_cpos_launch.py::{name}",
            "-q",
            "-p",
            "no:cacheprovider",
        ],
        cwd=project,
        capture_output=True,
        text=True,
        timeout=250,
        check=False,
    )
    assert result.returncode == 0, result.stdout[-2000:] + result.stderr[-2000:]
    # parametrized over the three widths of the `provider` fixture
    assert "3 passed" in result.stdout
    assert "skipped" not in result.stdout
    assert "failed" not in result.stdout


# Parallel host launcher answer key (D1173, spec sections 4 and 7.2).

SERIAL_BATCHES = (
    ("CP-0",),
    ("CP-1",),
    ("CP-1A",),
    ("CP-1B",),
    ("CP-1C",),
    ("CP-1D",),
    ("CP-2",),
    (),
)
PARALLEL_BATCHES = (("CP-0",), ("CP-1", "CP-1A"), ("CP-1B", "CP-1C"), ("CP-1D",), ("CP-2",), ())
ANSWER_CLOSING = "Write the answer as UTF-8 Markdown at the Answer path, then run the same command."


def waiting_blocks(step: Step, out: Path, expected: tuple[str, ...]) -> list[Ask]:
    # An uncaught ModulesParked also fails: launch calls main without trapping exceptions.
    assert step.code == 3, step.err
    assert "Traceback" not in step.err
    headers = list(ASKED.finditer(step.out))
    assert [match[1] for match in headers] == list(expected), step.out
    blocks = step.out[headers[0].start() :].removesuffix("\n").split("\n\n")
    assert len(blocks) == len(expected), step.out
    out = out.resolve()
    asks = []
    for module, block in zip(expected, blocks, strict=True):
        lines = block.splitlines()
        assert lines[0] == f"Answer needed: {module}, attempt 1/3"
        assert lines[-1] == ANSWER_CLOSING
        assert [line.partition(":")[0] for line in lines[1:4]] == ["Method", "Request", "Answer"]
        assert printed(block, "Method:") == [str(out / "instructions" / f"{module}.md")]
        ask = asked_of(Step(step.code, block, step.err), out)
        assert ask.request["module_id"] == module
        assert ask.request_path.relative_to(out).parts[:2] == ("requests", module)
        assert ask.answer == ask.request_path.with_name("1.response.md")
        assert {name: digest for name, digest, _ in ask.sources} == ask.request["sources"]
        assert {name: digest for name, digest, _ in ask.handoffs} == ask.request["handoffs"]
        for name, digest, path in (*ask.sources, *ask.handoffs):
            assert path.is_file(), (name, path)
            assert hashlib.sha256(path.read_bytes()).hexdigest() == digest, (name, path)
        assert ask.feedback == ask.request["feedback"]
        asks.append(ask)
    return asks


def launch_batches(
    argv: list[str], out: Path, capsys, batches: tuple[tuple[str, ...], ...], parallel: list[str]
) -> dict[str, tuple[str, str]]:
    prior: set[str] = set()
    previous_batch: set[str] = set()
    for batch in batches:
        step = launch(argv, capsys)
        if batch:
            for ask in waiting_blocks(step, out, batch):
                ask.answer.write_text(canned(ask), encoding="utf-8")
        else:
            assert step.code == 0, step.err
            assert not ASKED.search(step.out)
            (report,) = printed(step.out, "Delivery:")
            assert Path(report).is_file()
        assert printed(step.out, "Parallel:") == parallel
        accepted = set(printed(step.out, "Accepted:"))
        assert accepted - prior == previous_batch
        prior.update(previous_batch)
        assert accepted == prior
        previous_batch = set(batch)
    (manifest,) = out.glob("delivery-*.json")
    handoffs = json.loads(manifest.read_text())["handoffs"]
    assert set(handoffs) == set(SEVEN)
    signatures = {}
    for module, pin in handoffs.items():
        response = out / pin["path"]
        digest = hashlib.sha256(response.read_bytes()).hexdigest()
        assert digest == pin["sha256"]
        signatures[module] = (response.parent.name, digest)
    return signatures


def test_s3_width_two_by_flag_matches_the_serial_fingerprints_and_answers(tmp_path, capsys):
    argv = host_argv(tmp_path, "--modules", "layer1-cp2", "--no-library")
    serial = launch_batches(argv, tmp_path / "out", capsys, SERIAL_BATCHES, [])
    parallel_out = tmp_path / "parallel"
    argv[argv.index("--out") + 1] = str(parallel_out)
    parallel = launch_batches(
        [*argv, "--parallel-modules", "2"],
        parallel_out,
        capsys,
        PARALLEL_BATCHES,
        ["up to 2 at once, as asked"],
    )
    assert parallel == serial


@pytest.mark.parametrize("width", (2, 3, 4))
def test_s3_environment_width_delivers_in_six_launches(tmp_path, capsys, monkeypatch, width):
    monkeypatch.setenv("CREDIT_OS_PARALLEL_MODULES", str(width))
    argv = host_argv(tmp_path, "--modules", "layer1-cp2", "--no-library")
    launch_batches(
        argv, tmp_path / "out", capsys, PARALLEL_BATCHES, [f"up to {width} at once, as asked"]
    )


def test_relaunch_with_no_answer_at_full_width_rechecks_every_earlier_answer(tmp_path, capsys):
    out = tmp_path / "out"
    argv = host_argv(tmp_path, "--modules", "layer1-cp2", "--parallel-modules", "2", "--no-library")
    (cp0,) = waiting_blocks(launch(argv, capsys), out, ("CP-0",))
    cp0.answer.write_text(canned(cp0), encoding="utf-8")
    for ask in waiting_blocks(launch(argv, capsys), out, ("CP-1", "CP-1A")):
        ask.answer.write_text(canned(ask), encoding="utf-8")
    waiting_blocks(launch(argv, capsys), out, ("CP-1B", "CP-1C"))

    step = launch(argv, capsys)

    waiting_blocks(step, out, ("CP-1B", "CP-1C"))
    assert set(printed(step.out, "Accepted:")) == {"CP-0", "CP-1", "CP-1A"}


def test_s3_partial_relaunch_reserves_a_request_while_its_producer_rechecks(
    tmp_path, capsys, monkeypatch
):
    out = tmp_path / "out"
    argv = host_argv(
        tmp_path,
        "--modules",
        "CP-1A",
        "CP-DR",
        "CP-1C",
        "CP-2E",
        "CP-4",
        "--parallel-modules",
        "2",
        "--no-library",
    )
    gate_recheck = Event()
    cp_dr_checking = Event()
    cp_1a_dispatch_done = Event()
    take_off = cpos._ModuleLoop._take_off

    def check(task, _raw):
        if gate_recheck.is_set() and task.module_id == "CP-1A":
            assert cp_dr_checking.wait(10), "CP-DR never started its recheck"
        if gate_recheck.is_set() and task.module_id == "CP-DR":
            cp_dr_checking.set()
            assert cp_1a_dispatch_done.wait(10), "CP-1A did not land before CP-DR"
        return ()

    def release_after_dispatch(loop, board, pool, width):
        # Let the scheduler make one dispatch decision after CP-1A lands,
        # with CP-DR still checking and CP-1C blocked on that check.
        take_off(loop, board, pool, width)
        if "CP-1A" in loop.handoffs:
            cp_1a_dispatch_done.set()

    monkeypatch.setattr(cpos_launch, "checker", lambda _layout: check)
    (first,) = waiting_blocks(launch(argv, capsys), out, ("CP-0",))
    first.answer.write_text(canned(first), encoding="utf-8")
    cp_1, _ = waiting_blocks(launch(argv, capsys), out, ("CP-1", "CP-1A"))
    cp_1.answer.write_text(canned(cp_1), encoding="utf-8")
    _, cp_dr = waiting_blocks(launch(argv, capsys), out, ("CP-1A", "CP-DR"))
    cp_dr.answer.write_text(canned(cp_dr), encoding="utf-8")
    cp_1a, cp_1c = waiting_blocks(launch(argv, capsys), out, ("CP-1A", "CP-1C"))
    cp_1a.answer.write_text(canned(cp_1a), encoding="utf-8")
    requests = set(out.glob("requests/*/*/*.request.json"))
    monkeypatch.setattr(cpos._ModuleLoop, "_take_off", release_after_dispatch)
    gate_recheck.set()

    step = launch(argv, capsys)

    cp_2e, still_waiting = waiting_blocks(step, out, ("CP-2E", "CP-1C"))
    assert still_waiting.request_path == cp_1c.request_path
    assert set(out.glob("requests/*/*/*.request.json")) - requests == {cp_2e.request_path}
    assert set(printed(step.out, "Accepted:")) == {"CP-0", "CP-1", "CP-1A", "CP-DR"}


def test_s3_rejected_answer_retries_alongside_unanswered_sibling(tmp_path, capsys):
    out = tmp_path / "out"
    argv = host_argv(tmp_path, "--modules", "layer1-cp2", "--parallel-modules", "2", "--no-library")
    (first,) = waiting_blocks(launch(argv, capsys), out, ("CP-0",))
    first.answer.write_text(canned(first), encoding="utf-8")
    cp_1, cp_1a = waiting_blocks(launch(argv, capsys), out, ("CP-1", "CP-1A"))
    waiting_blocks(launch(argv, capsys), out, ("CP-1", "CP-1A"))
    cp_1.answer.write_text("## Request\n\nNot a handoff.", encoding="utf-8")

    step = launch(argv, capsys)

    assert step.code == 3, step.err
    assert [(match[1], match[2]) for match in ASKED.finditer(step.out)] == [
        ("CP-1", "2"),
        ("CP-1A", "1"),
    ]
    retry, sibling = step.out[step.out.index("Answer needed:") :].strip().split("\n\n")
    assert printed(retry, "Feedback:")
    assert asked_of(Step(step.code, sibling, step.err), out).request_path == cp_1a.request_path
    assert set(printed(step.out, "Accepted:")) == {"CP-0"}


@pytest.mark.parametrize("environment", ("1", "x"))
def test_s3_width_flag_beats_even_an_invalid_environment(
    tmp_path, capsys, monkeypatch, environment
):
    monkeypatch.setenv("CREDIT_OS_PARALLEL_MODULES", environment)
    out = tmp_path / "out"
    argv = host_argv(tmp_path, "--modules", "layer1-cp2", "--parallel-modules", "2")
    (first,) = waiting_blocks(launch(argv, capsys), out, ("CP-0",))
    first.answer.write_text(canned(first), encoding="utf-8")
    step = launch(argv, capsys)
    waiting_blocks(step, out, ("CP-1", "CP-1A"))
    assert set(printed(step.out, "Accepted:")) == {"CP-0"}
    assert printed(step.out, "Parallel:") == ["up to 2 at once, as asked"]


@pytest.mark.parametrize("value", ("0", "5", "x"))
@pytest.mark.parametrize("setting", ("flag", "environment"))
def test_s3_invalid_width_is_refused_before_writing(tmp_path, capsys, monkeypatch, value, setting):
    argv = host_argv(tmp_path, "--modules", "layer1-cp2")
    if setting == "flag":
        argv.extend(("--parallel-modules", value))
    else:
        monkeypatch.setenv("CREDIT_OS_PARALLEL_MODULES", value)
    before = snapshot(tmp_path)
    try:
        code = main(argv)
    except SystemExit as error:
        code = error.code
    assert code == 2, capsys.readouterr()
    assert not (tmp_path / "out").exists()
    assert snapshot(tmp_path) == before


def test_s3_unbounded_default_width_is_refused_before_writing(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("CREDIT_OS_PARALLEL_MODULES")
    monkeypatch.setattr(cpos_launch, "MODULE_WIDTH", None)
    monkeypatch.setattr(cpos_launch, "HOST_MODULE_WIDTH", None)
    argv = host_argv(tmp_path, "--modules", "layer1-cp2")

    step = launch(argv, capsys)

    assert step.code == 2, step.err
    assert step.err.strip() == "host mode needs a bounded module width"
    assert not (tmp_path / "out").exists()


def test_s3_second_block_render_failure_prints_no_blocks(tmp_path, capsys, monkeypatch):
    out = tmp_path / "out"
    argv = host_argv(tmp_path, "--modules", "layer1-cp2", "--parallel-modules", "2", "--no-library")
    (first,) = waiting_blocks(launch(argv, capsys), out, ("CP-0",))
    first.answer.write_text(canned(first), encoding="utf-8")
    waiting_blocks(launch(argv, capsys), out, ("CP-1", "CP-1A"))

    host_request = cpos_launch_host.host_request
    rendered = []

    def fail_second_block(plan, directory, manifest, path):
        block = host_request(plan, directory, manifest, path)
        module = path.parent.parent.name
        rendered.append(module)
        if module == "CP-1A":
            raise OSError("second request cannot be rendered")
        return block

    monkeypatch.setattr(cpos_launch_host, "host_request", fail_second_block)
    step = launch(argv, capsys)
    assert rendered == ["CP-1", "CP-1A"]
    assert step.code == 1, step.err
    assert "cpos_host_state:" in step.err
    assert not printed(step.out, "Answer needed:")


def test_s3_extra_unanswered_request_is_refused_even_within_width(tmp_path, capsys):
    out = tmp_path / "out"
    argv = host_argv(tmp_path, "--modules", "layer1-cp2", "--parallel-modules", "3")
    (first,) = waiting_blocks(launch(argv, capsys), out, ("CP-0",))
    # Simulate an unanswered CP-1 request on disk while CP-0 still blocks it.
    extra = out / "requests" / "CP-1" / first.request_path.parent.name / first.request_path.name
    extra.parent.mkdir(parents=True)
    extra.write_text(json.dumps({**first.request, "module_id": "CP-1"}), encoding="utf-8")
    step = launch(argv, capsys)
    assert step.code == 1, step.err
    assert not printed(step.out, "Answer needed:")
    (diagnostic,) = [line for line in step.err.splitlines() if "cpos_host_state:" in line]
    diagnostic = diagnostic.replace(str(out.resolve()), "")
    assert re.search(r"\b2\b", diagnostic), diagnostic
    assert re.search(r"\b3\b", diagnostic), diagnostic
    assert str(out.resolve()) in step.err


def test_s3_serial_relaunch_refuses_two_waiting_requests(tmp_path, capsys, monkeypatch):
    out = tmp_path / "out"
    argv = host_argv(tmp_path, "--modules", "layer1-cp2")
    monkeypatch.setenv("CREDIT_OS_PARALLEL_MODULES", "2")
    (first,) = waiting_blocks(launch(argv, capsys), out, ("CP-0",))
    first.answer.write_text(canned(first), encoding="utf-8")
    waiting_blocks(launch(argv, capsys), out, ("CP-1", "CP-1A"))
    monkeypatch.setenv("CREDIT_OS_PARALLEL_MODULES", "1")
    before = snapshot(out)
    step = launch(argv, capsys)
    assert step.code == 1, step.err
    assert not printed(step.out, "Answer needed:")
    assert "cpos_host_state:" in step.err
    assert snapshot(out) == before
