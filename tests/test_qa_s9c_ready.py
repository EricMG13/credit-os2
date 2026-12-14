"""S9c CP-5 hybrid readiness regressions. Offline, using synthetic issuer handoffs."""

import json
import socket
from dataclasses import replace
from decimal import Decimal
from subprocess import CompletedProcess

import pytest
from test_cpos_launch_host import KEYS, host_argv, launch, printed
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


@pytest.mark.parametrize(
    ("instructions", "error"),
    [
        ([], "launcher manifest has no instructions object"),
        ({}, "launcher manifest instructions differ from the Modules: line"),
    ],
)
def test_driver_refuses_invalid_manifest_instructions(
    tmp_path, monkeypatch, capsys, instructions, error
):
    argv = host_argv(tmp_path, "--no-library", "--modules", *SELECTION)
    first = launch(argv, capsys)
    assert first.code == 3, first.err
    run = tmp_path / "out"
    (manifest_name,) = printed(first.out, "Manifest:")
    manifest = run / manifest_name
    record = json.loads(manifest.read_text())
    record.pop("cp5_hybrid", None)
    record["instructions"] = instructions
    manifest.write_text(json.dumps(record))
    pins = tmp_path / "pins"
    pins.write_text(str(tmp_path / "context.json") + "\n")
    launcher_reply = iter([CompletedProcess([], 3, first.out, first.err)])
    monkeypatch.setattr(driver.subprocess, "run", lambda *args, **kwargs: next(launcher_reply))

    def unexpected_answer(*args, **kwargs):
        pytest.fail("The driver tried to answer despite the invalid manifest")

    monkeypatch.setattr(driver.Driver, "answer", unexpected_answer)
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
    assert capsys.readouterr().err.strip().endswith(error)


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


def test_resume_advice_skips_an_over_cap_balanced_choice(tmp_path, monkeypatch):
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


@pytest.mark.parametrize(
    ("stated", "quote", "accepted"),
    [
        ("| FCF | (US$50m) |", "US$50m", False),
        ("| FCF | (US$50m) |", "(US$50m)", True),
        ("| FCF | (EUR 50 million) |", "EUR 50 million", False),
        ("| FCF | ($50 million) |", "$50 million", False),
        ("| FCF | (1,250) |", "1,250", False),
        ("| FCF | ($50 mm) |", "$50 mm", False),
        ("| FCF | ($50 mm) |", "($50 mm)", True),
        ("| FCF | (1,250 USD) |", "1,250 USD", False),
        ("| FCF | (50 million USD) |", "50 million USD", False),
        ("| FCF | (SEK 50m) |", "SEK 50m", False),
        ("| Margin | (5.1 %) |", "5.1 %", False),
        ("| Margin | (50 bps) |", "50 bps", False),
        ("| Margin | (50 basis points) |", "50 basis points", False),
        ("| FCF | (€50 mln) |", "€50 mln", False),
        ("| FCF | (€50 mln) |", "(€50 mln)", True),
        ("| FCF | (1 250) |", "1 250", False),
        ("| FCF | (1,250) fell |", "1,250) fell", False),
        ("Cash fell (€50 mln lower than in 2023).", "€50 mln lower than in 2023", True),
        ("Cash lasts (for 12 months) at most.", "12 months", True),
        ("Debt was $125m (5.1x reported; 4.8x adjusted).", "5.1x reported", True),
        ("Debt was $125m (5.1x reported; 4.8x adjusted).", "5.1x", False),
        ("Cash rose in the year (FY2025).", "FY2025", True),
    ],
)
def test_an_amount_alone_after_a_bracket_is_quoted_with_it(stated, quote, accepted):
    assert (_major(stated, quote) == ()) is accepted


def test_rows_that_share_a_number_and_a_wrong_quote_are_each_named():
    row = "| 1 | Major | A fault. | Cash fell |"
    head = "| # | Severity | Finding | Quoted text |\n| --- | --- | --- | --- |"
    (issue,) = audit_issues(
        "### Key findings\n\nCash was flat.\n", f"### Audit findings\n\n{head}\n{row}\n{row}"
    )
    assert issue.startswith("Findings 1, 1: ")
    assert issue.endswith("Not found: 1 (`cash fell`); 1 (`cash fell`).")
