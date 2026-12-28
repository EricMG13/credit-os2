"""Frozen end-to-end answer key for PR 4 (CP-8 history in the launcher). The PR 4 writer does not
edit or weaken it.

Source of every expected value: docs/rulings/2026-11-30-cp8-history.md, applied by hand to the
fixtures below. The publication shape (`prior_runs[i]["snapshot"]`) is the one main's publisher
(`changes_publication`) already reads. Synthetic: `make_run` folders and a canned provider; no
provider or network call. It proves launcher wiring, not analytical quality.
"""

import hashlib
import json
import re
from decimal import Decimal
from pathlib import Path

import pytest
from canned_r07_tables import current_answer
from fixtures.canned_provider_launcher import credit_direction_lines
from library_fixtures import make_custom_run, make_run
from test_cpos_launch import (
    AS_OF,
    ISSUER,
    PATHWAY_MODULES,
    ROOT,
    RULING,
    context_file,
    covenant_answer,
    issuer_folder,
    prepare_routes,
    provider,
)

from deploy_workflow import library_index, update_library
from deploy_workflow.model.adapter import AdapterReply
from deploy_workflow.model.copilot_adapter import CopilotAdapter
from deploy_workflow.model.turn import ToolCall, Turn, Usage
from deploy_workflow.owners.cpos_launch import main, prepare

HEADING = "Cross-run trajectory & summary"
CUSTOM_CONFIG = "copilot-sol-medium"
CUSTOM_RULING = ROOT / "docs/rulings/2026-11-16-tdg-subset-copilot-sol.md"

SNAPSHOT_MODULES = PATHWAY_MODULES["credit_snapshot"]


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


# PRIOR_TABLES, LIMITATION_LINE and cp8_answer are copied from tests/test_changes.py at 418039eac
# so that an edit to those helpers cannot change this key.
PRIOR_TABLES = (
    "\n### Chart data: leverage\n\n"
    "| Period | Total debt / EBITDA | Net debt / EBITDA | Reporting unit | Basis and limitation |\n"
    "| --- | --- | --- | --- | --- |\n| FY2023 | 4.20 | 3.85 | x | Synthetic. |\n\n"
    "### Chart data: liquidity\n\n"
    "| Period | Cash | Undrawn committed facilities | Reporting unit | Basis and limitation |\n"
    "| --- | --- | --- | --- | --- |\n| FY2023 | 300 | 450 | US$m | Earlier basis. |\n"
)
# Inputs only, to main's two-line limitation form and current_answer (docs/rulings/
# 2026-12-01-cp8-trajectory-lead-exemption.md, coordinator approval 2026-12-01); outcomes unchanged.
LIMITATION_LINE = re.compile(r"^(?:- |  )(Synthetic data only in the .*)$", re.MULTILINE)


def cp8_answer(context: dict, out: Path) -> str:
    """CP-8's answer to the pair of runs below, hand-written. The ledger rows are read off the
    handoffs CP-OS supplied (every current limitation is new; the earlier one is not stated)."""
    pack = json.loads((out / "inputs" / context["sources"]["changes.json"]).read_bytes())
    modules = list(context["handoffs"])
    lines = ["# CP-8", "", "## Request", f"{ISSUER} as of {AS_OF}.", "", "## Sources", ""]
    lines += [f"- {n} {h}" for n, h in context["sources"].items()]
    lines += [f"- {n} {h['sha256']}" for n, h in context["handoffs"].items()]
    lines += [
        "",
        "## Findings",
        "",
        "### Bottom line",
        "",
        (
            "Credit metrics improved since the earlier run, which eases creditor exposure, "
            "and the change is the issuer's, not the analysis'."
        ),
        "",
        "### Key findings",
        "",
        "Leverage fell from 4.20x to 2.80x because a new period was reported.",
        "",
        "### Contrary evidence and what would change the view",
        "",
        "Nothing in the comparison contradicts the view; a weaker cash position would.",
        "",
        "### Limitations",
        "",
        "- The earlier run was in the earlier format, so wording differences are not compared.",
        "",
        "### What changed: the issuer",
        "",
        "| Measure or fact | Earlier | Current | Cause | Effect on the credit view |",
        "| --- | --- | --- | --- | --- |",
        (
            "| Total debt / EBITDA | 4.20x (FY2023) | 2.80x (FY2024) | New period "
            "| Leverage fell by 1.40x. |"
        ),
        (
            "| Net debt / EBITDA | 3.85x (FY2023) | 2.25x (FY2024) | New period "
            "| Net leverage fell by 1.60x. |"
        ),
        (
            "| Cash | 300 US$m (FY2023) | 275 US$m (FY2024) | Unresolved "
            "| Not comparable: definition differs. |"
        ),
        (
            "| Undrawn committed facilities | 450 US$m (FY2023) | 400 US$m (FY2024) | Unresolved "
            "| Not comparable: the facility definitions differ. |"
        ),
        (
            "| EBITDA / cash interest | Not stated | 4.00x (FY2024) | New source "
            "| Not comparable: the earlier run does not state it. |"
        ),
        (
            "| Gross debt | Not stated | 1400 US$m (FY2024) | New source "
            "| Not comparable: the earlier run does not state it. |"
        ),
        (
            "| Net debt | Not stated | 1125 US$m (FY2024) | New source "
            "| Not comparable: the earlier run does not state it. |"
        ),
        "",
        "### What changed: the analysis",
        "",
        "| Module | Status | Cause | Why |",
        "| --- | --- | --- | --- |",
    ]
    for module in modules:
        old = module in ("CP-0", "CP-1")
        lines.append(
            f"| Module ({module}) | {'Unchanged' if old else 'New'} | "
            f"{'Presentation' if old else 'Method change'} | "
            f"{'Only the format differs.' if old else 'The earlier run did not include it.'} |"
        )
    lines += [
        "",
        "### Limitations ledger",
        "",
        "| Earlier ref | Current ref | Limitation | Status | What closed it |",
        "| --- | --- | --- | --- | --- |",
        # The earlier run's CP-0 and CP-1 each stated "Synthetic fixture only." (E1, E2).
        "| E1, E2 | — | Synthetic fixture only. | No longer stated | — |",
    ]
    number = 0  # C1, C2 ...: module order, then order in the handoff
    for module in modules:
        for text in LIMITATION_LINE.findall(context["handoffs"][module]["markdown"]):
            number += 1
            lines.append(f"| — | C{number} | {text} | New | — |")
    lines += [
        *credit_direction_lines(pack),
        "",
        "## Calculations",
        "",
        "None.",
        "",
        "## Gaps",
        "",
        "None.",
        "",
        "## Next module",
        "",
        "None.",
        "",
    ]
    return "\n".join(lines)


def across_pathways(text: str) -> str:
    """The earlier run (CP-0, CP-1) is of another pathway, so a module that ran once has the
    cause `Unresolved` (CP-8 prompt on this tree: differences of pathway scope)."""
    changed = text.replace("| New | Method change |", "| New | Unresolved |")
    assert changed != text
    return changed


# Hand-written. FY2022 figures differ from PRIOR_TABLES (4.20 / 3.85 / 300 / 450). Cash is a
# genuine zero; the undrawn facilities are missing.
OLDEST_TABLES = (
    "\n### Chart data: leverage\n\n"
    "| Period | Total debt / EBITDA | Net debt / EBITDA | Reporting unit | Basis and limitation |\n"
    "| --- | --- | --- | --- | --- |\n| FY2022 | 5.10 | 4.70 | x | Synthetic. |\n\n"
    "### Chart data: liquidity\n\n"
    "| Period | Cash | Undrawn committed facilities | Reporting unit | Basis and limitation |\n"
    "| --- | --- | --- | --- | --- |\n"
    "| FY2022 | 0 | Not supplied: not disclosed | US$m | Earlier basis. |\n"
)


def with_trajectory(text: str, rows: list[tuple[str, str]]) -> str:
    """One paragraph per run, in order, with no figure, each under the ruling's dated scope."""
    block = [f"### {HEADING}", ""]
    for as_of, pathway in rows:
        block += [
            "The assessment set out its credit view within the scope of its pathway.",
            f"Basis: Cross-run trajectory ({as_of}, {pathway})",
            "",
        ]
    marker = "### What changed: the issuer"
    assert marker in text
    return text.replace(marker, "\n".join(block) + "\n" + marker, 1)


def canned(base, cp8, rows, longitudinal=lambda text: text):
    """A model that writes the longitudinal answer only when CP-8's instructions ask for it."""

    def respond(context, systems=None):
        if context["module_id"] != "CP-8":
            return base(context)
        text = cp8(context)
        asked = HEADING in (provider.systems if systems is None else systems)["CP-8"]
        return with_trajectory(longitudinal(text), rows) if asked else text

    return respond


def delivered_handoffs(run_dir: Path) -> dict[str, bytes]:
    (delivery,) = (run_dir / "deliveries").iterdir()
    return {p.stem: p.read_bytes() for p in delivery.glob("CP-*.md")}


def result(out: Path) -> tuple[dict, dict]:
    """(workflow.json, delivered changes.json) of a finished run."""
    workflow = json.loads((out / "workflow.json").read_bytes())
    (receipt,) = (out / "deliveries").glob("*/delivery.json")
    assert (receipt.parent / "CP-8.md").is_file(), "CP-8 was not delivered"
    return workflow, json.loads((receipt.parent / "changes.json").read_bytes())


def assert_history(
    workspace: Path,
    out: Path,
    priors: list[str],
    dates: list[tuple[str, str]],
    *,
    direction_reason: str = "A Credit Direction view is missing from the earlier run.",
):
    """`priors`: the admitted run folders, oldest first; `dates`: (as_of, pathway) of every row."""
    workflow, pack = result(out)
    assert pack["schema"] == "cpos-changes/4"
    history = pack["run_history"]
    assert [r["run"] for r in history[:-1]] == priors
    assert history[-1]["run"] in ("cur", workflow["run"]["run_id"])
    assert [(r["as_of"], r["pathway"]) for r in history] == dates
    assert pack["overflow_count"] == 0
    assert pack["prior"]["run"] == priors[-1]  # the immediate comparison
    pins = workflow.get("prior_runs")
    assert isinstance(pins, list) and len(pins) == len(priors), pins
    assert [p["snapshot"]["summary"]["run"] for p in pins] == priors
    # Source hashes are pinned: each admitted run's own delivered handoffs.
    for folder, pin in zip(priors, pins, strict=True):
        held = json.dumps(pin)
        for module, raw in delivered_handoffs(workspace / "runs" / folder).items():
            if module != "CP-8":
                assert sha(raw) in held, f"{folder}: {module} is not pinned"
    # Raw handoffs are retained and sent for the immediate prior only.
    immediate = delivered_handoffs(workspace / "runs" / priors[-1])
    copies = {n: s for n, s in workflow["sources"].items() if n.startswith("prior/")}
    assert {n: s["sha256"] for n, s in copies.items()} == {
        f"prior/{m}.md": sha(raw) for m, raw in immediate.items() if m != "CP-8"
    }
    (request,) = (out / "requests/CP-8").glob("*/1.request.json")
    sent = json.loads(request.read_bytes())["sources"]
    assert {n for n in sent if n.startswith("prior/")} == set(copies)
    # The publisher accepts exactly what was delivered.
    library = library_index.build_library(workspace, workspace / "library")
    listed = {r["id"]: r for r in library.runs}
    assert "cur" in listed, library.excluded
    published, problem = update_library.pack_of(workspace, listed["cur"], library.deliveries["cur"])
    assert problem is None
    assert published == pack
    update_library.publish(workspace, write_legacy_data_js=True)
    raw = (workspace / "library/data.js").read_text(encoding="utf-8")
    data = json.loads(raw.removeprefix("window.CREDIT_OS_DATA=").rstrip().removesuffix(";"))
    direction = data["workspace"]["runs"]["cur"]["changes"]["verdicts"]["credit_direction"]
    assert (
        direction["earlier"]["assessment"],
        direction["current"]["assessment"],
        direction["state"],
        direction["reason"],
    ) == (None, "Stable", "not_assessed", direction_reason)
    return pack


def snapshot_workspace(tmp_path: Path, *, matching: str):
    """Two eligible earlier runs, folder names in reverse of as-of order, plus two runs the ruling
    excludes. `matching` holds PRIOR_TABLES, the figures `cp8_answer` compares with."""
    workspace = tmp_path / "ws"
    for folder, as_of, pathway in (
        ("z-older", "2024-09-30", "earnings_update"),  # another preset pathway is eligible
        ("a-newer", "2024-12-31", "credit_snapshot"),
    ):
        make_run(
            workspace,
            folder,
            as_of=as_of,
            pathway=pathway,
            cp1_extra=PRIOR_TABLES if folder == matching else OLDEST_TABLES,
        )
    make_run(workspace, "after-as-of", as_of="2025-06-30")  # past the current as-of date
    make_custom_run(workspace, "custom-one", ("CP-0", "CP-1"), as_of="2024-11-30")
    context = context_file(tmp_path, "credit_snapshot")
    folder = issuer_folder(tmp_path)
    routes = prepare_routes(tmp_path, "sol-medium", modules=None)
    out = workspace / "runs/cur"
    argv = [
        *("--context", str(context), "--sources", str(folder)),
        *("--config", "sol-medium", "--cap", "15", "--out", str(out), "--no-library"),
    ]
    return workspace, out, argv, routes


LIVE = ["--live", "--ruling", str(RULING)]


@pytest.mark.usefixtures("provider")
def test_two_eligible_earlier_runs_are_pinned_compared_and_published(tmp_path):
    workspace, out, argv, routes = snapshot_workspace(tmp_path, matching="a-newer")
    dates = [
        ("2024-09-30", "earnings_update"),
        ("2024-12-31", "credit_snapshot"),
        (AS_OF, "credit_snapshot"),
    ]
    provider.answer = canned(
        lambda c: covenant_answer(c, routes), lambda c: cp8_answer(c, out), dates
    )
    assert main([*argv, *LIVE]) == 0
    assert tuple(c[0] for c in provider.calls) == (*SNAPSHOT_MODULES, "CP-8")
    pack = assert_history(workspace, out, ["z-older", "a-newer"], dates)
    series = {s["key"]: [p["value"] for p in s["points"]] for s in pack["measure_series"]}
    # By hand from OLDEST_TABLES, PRIOR_TABLES and the current run's chart tables (FY2024).
    assert series["leverage"] == ["5.10", "4.20", "2.80"]
    assert series["net_leverage"] == ["4.70", "3.85", "2.25"]
    assert series["cash"] == ["0", "300", "275"]  # a genuine zero stays zero
    assert series["undrawn"] == [None, "450", "400"]  # missing stays missing


@pytest.mark.usefixtures("provider")
def test_a_named_prior_folder_pins_only_that_run(tmp_path):
    # "z-older" is not the run a search would take as the immediate prior.
    workspace, out, argv, routes = snapshot_workspace(tmp_path, matching="z-older")
    dates = [("2024-09-30", "earnings_update"), (AS_OF, "credit_snapshot")]
    provider.answer = canned(
        lambda c: covenant_answer(c, routes),
        lambda c: cp8_answer(c, out),
        dates,
        longitudinal=across_pathways,
    )
    assert main([*argv, "--prior", "z-older", *LIVE]) == 0
    assert_history(workspace, out, ["z-older"], dates)


@pytest.mark.usefixtures("provider")
def test_prior_none_produces_no_cp8_although_history_is_eligible(tmp_path):
    workspace, out, argv, routes = snapshot_workspace(tmp_path, matching="a-newer")
    # Control, offline: without the flag this workspace pins both runs. Without it "no CP-8"
    # could pass only because nothing was eligible.
    control = workspace / "runs/control"
    at = argv.index("--out")
    assert main([*argv[:at], "--out", str(control), "--no-library"]) == 0
    planned = json.loads((control / "workflow.json").read_bytes())
    assert len(planned.get("prior_runs") or []) == 2, "control: history is not pinned"
    assert provider.calls == []

    provider.answer = lambda c: covenant_answer(c, routes)
    assert main([*argv, "--prior", "none", *LIVE]) == 0
    assert tuple(c[0] for c in provider.calls) == SNAPSHOT_MODULES
    workflow = json.loads((out / "workflow.json").read_bytes())
    assert not workflow.get("prior_runs")
    assert "CP-8" not in workflow["run"]["requested_modules"]
    assert not [n for n in workflow["sources"] if n.startswith("prior/")]
    (receipt,) = (out / "deliveries").glob("*/delivery.json")
    assert not (receipt.parent / "CP-8.md").exists()
    assert not (receipt.parent / "changes.json").exists()


# What the registry completes the chosen CP-2 to (hand-written, as in test_changes).
CUSTOM = ("CP-0", "CP-1", "CP-1A", "CP-2")


def custom_cp8(context: dict, out: Path) -> str:
    """`cp8_answer` for a pair of custom runs with the same modules: no module is new, and the
    four earlier new-format handoffs each state the limitation "Synthetic." (E1 to E4)."""
    lines = []
    for line in cp8_answer(context, out).split("\n"):
        if line.startswith("| Module ("):
            name = line.split("|")[1].strip()
            line = f"| {name} | Unchanged | None | No material change. |"
        elif line.startswith("| E1, E2 |"):
            line = "| E1, E2, E3, E4 | — | Synthetic. | No longer stated | — |"
        elif line.startswith("| Credit Direction |"):
            line = line.replace(
                "| A Credit Direction view is missing from the earlier run. |",
                "| The earlier credit analysis has no credit assessment table. |",
            )
        elif line.startswith("- The earlier run was in the earlier format"):
            line = "- Lead: Synthetic data only\n  Synthetic data only."
        elif line in LEADS:
            lines.append(LEADS[line])
        lines.append(line)
    return "\n".join(lines)


# Inputs only, updated to main's Lead rule on 2026-12-01 (coordinator ruling, see
# docs/rulings/2026-12-01-cp8-trajectory-lead-exemption.md): a `Lead:` line before each prose
# paragraph of the custom run's CP-8 answer. No expected value changes.
LEADS = {
    (
        "Credit metrics improved since the earlier run, which eases creditor exposure, "
        "and the change is the issuer's, not the analysis'."
    ): "Lead: Credit metrics improved since the earlier run",
    "Leverage fell from 4.20x to 2.80x because a new period was reported.": (
        "Lead: Leverage fell from 4.20x to 2.80x"
    ),
    "Nothing in the comparison contradicts the view; a weaker cash position would.": (
        "Lead: Nothing contradicts the view"
    ),
}


def canned_copilot(monkeypatch, respond) -> list[str]:
    """A custom selection is offered on the GPT Copilot configs only. The real launcher route runs;
    only `CopilotAdapter.complete` is replaced, as in test_run_fault_resume. The token is not a
    credential and nothing is sent."""
    monkeypatch.setenv("COPILOT_GITHUB_TOKEN", "not-a-real-key")
    monkeypatch.setenv("COPILOT_CLI_PATH", __file__)
    calls: list[str] = []

    def complete(adapter, request, **_):
        context = json.loads(request.messages[1].text)
        calls.append(context["module_id"])
        systems = {context["module_id"]: request.messages[0].text}
        usage = Usage(
            input_tokens=10,
            cached_read_tokens=0,
            cache_write_tokens=0,
            output_tokens=5,
            reasoning_tokens=0,
        )
        call = ToolCall(str(len(calls)), "write_handoff", {"markdown": respond(context, systems)})
        billed = Decimal("0.001")
        turn = Turn("", (call,), usage, "tool_use", adapter._model.model, "fake", 200, billed)
        return AdapterReply(
            "ok", turn, None, 200, None, None, 1, 2, usage, billed_usd=turn.billed_usd
        )

    monkeypatch.setattr(CopilotAdapter, "complete", complete)
    return calls


def test_a_custom_run_takes_only_earlier_custom_runs_of_the_same_completed_modules(
    tmp_path, monkeypatch
):
    workspace = tmp_path / "ws"
    make_custom_run(workspace, "z-older", CUSTOM, as_of="2024-09-30", cp1_extra=OLDEST_TABLES)
    make_custom_run(workspace, "a-newer", CUSTOM, as_of="2024-12-31", cp1_extra=PRIOR_TABLES)
    make_custom_run(workspace, "fewer", ("CP-0", "CP-1"), as_of="2024-10-31")
    make_custom_run(workspace, "more", (*CUSTOM, "CP-4"), as_of="2024-11-15")
    make_run(workspace, "preset", as_of="2024-11-30", modules=CUSTOM)
    context = context_file(tmp_path, "custom")
    folder = issuer_folder(tmp_path)
    routes = list(
        prepare(
            context,
            folder,
            tmp_path / "preview",
            config=CUSTOM_CONFIG,
            cap=None,
            modules=("CP-2",),
        ).plan.layout.routes
    )
    out = workspace / "runs/cur"
    dates = [("2024-09-30", "custom"), ("2024-12-31", "custom"), (AS_OF, "custom")]
    calls = canned_copilot(
        monkeypatch,
        canned(lambda c: current_answer(c, routes), lambda c: custom_cp8(c, out), dates),
    )
    argv = [
        *("--context", str(context), "--sources", str(folder)),
        *("--config", CUSTOM_CONFIG, "--modules", "CP-2", "--out", str(out), "--no-library"),
    ]
    assert main([*argv, "--live", "--ruling", str(CUSTOM_RULING)]) == 0
    assert sorted(calls) == sorted((*CUSTOM, "CP-8"))
    assert calls[-1] == "CP-8"
    assert_history(
        workspace,
        out,
        ["z-older", "a-newer"],
        dates,
        direction_reason="The earlier credit analysis has no credit assessment table.",
    )
