import hashlib
import json
import shutil
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import closing, contextmanager
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest

from deploy_vii.context import load_context
from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.inbox.runs import Record, cap_of, load_all
from deploy_workflow.inbox.scheduler import Scheduler, Settings
from deploy_workflow.model.adapter import KEY_VARIABLES
from deploy_workflow.run_start import submissions
from proof import DUMMY_KEY, launcher, launcher_command
from proof.admission import (
    MARKET_MODULES,
    RATINGS_MODULES,
    RECOVERY_MODULES,
    RECOVERY_NOTICE,
    submission_blocker,
    verify_case,
)
from proof.launcher import AGREEMENT, FILING, HANDOFFS, canned_handoff, verify_upload

PROJECT = Path(__file__).resolve().parents[1]
# The full credit assessment's modules. Owner, 2026-11-25: with CP-1B, CP-1C and CP-1D
# (docs/rulings/2026-11-25-layer-1-in-all-assessment-pathways.md).
MODULES = (
    *("CP-0", "CP-1", "CP-1A", "CP-1B", "CP-1C", "CP-1D", "CP-2", "CP-2A", "CP-2D", "CP-2E"),
    *("CP-2G", "CP-3", "CP-3C", "CP-4", "CP-5", "CP-6", "CP-DR", "CP-NEWS"),
)


@pytest.mark.parametrize(
    ("numbers", "market", "stage"),
    [
        ("01 02 03 04", "05", "P"),
        ("01 02 03", "05-no-talk", "P"),
        ("02 11 12 13", "15", "E"),
    ],
)
def test_k3_admission(
    tmp_path: Path, numbers: str, market: str, stage: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CREDIT_OS_PROOF_HANDOFFS", str(PROJECT / "proof" / "syn-k3"))
    frozen = PROJECT / "proof" / "syn-k3"
    for number in numbers.split():
        shutil.copy(frozen / f"SYN-K3-{number}.txt", tmp_path)
    extract = tmp_path / "valuation-market.json"
    shutil.copy(frozen / f"SYN-K3-{market}", extract)
    path = tmp_path / "context.json"
    modules = ["CP-2", "CP-3", "CP-4", "CP-4B", "CP-5"]
    reduced = ["CP-1A", "CP-4", "CP-4B", "CP-5"]

    def admit(which: str, selection: list[str]) -> str:
        path.write_bytes((frozen / f"context-K3-{which}.json").read_bytes())
        return verify_case(tmp_path, path, load_context(path.read_bytes()), selection, "none")

    digest = hashlib.sha256((frozen / "SYN-K3-02.txt").read_bytes()).hexdigest()
    assert admit(stage, modules) == digest
    if market == "05":
        assert admit(stage, reduced) == digest
    else:
        with pytest.raises(ValueError):
            admit(stage, reduced)
    with pytest.raises(ValueError):
        admit("E" if stage == "P" else "P", modules)
    with pytest.raises(ValueError):
        admit(stage, modules[:-1])
    with pytest.raises(ValueError):
        admit(stage, [m for m in modules if m != "CP-4B"])
    for file in (*tmp_path.glob("*.txt"), extract):
        raw = file.read_bytes()
        file.write_bytes(raw[:-1] + b" ")
        with pytest.raises(ValueError):
            admit(stage, modules)
        file.write_bytes(raw)
    monkeypatch.delenv("CREDIT_OS_PROOF_HANDOFFS")
    with pytest.raises(ValueError, match="requires its frozen handoffs"):
        admit(stage, modules)
    (tmp_path / "extra.txt").write_bytes(b"extra")
    with pytest.raises(ValueError):
        admit(stage, modules)


def test_rejects_a_changed_or_additional_upload(tmp_path):
    context = tmp_path / "context.json"
    context.write_text("{}")
    source = tmp_path / FILING.name
    source.write_bytes(b"This is a different filing.\n")
    with pytest.raises(ValueError, match="differs"):
        verify_upload(tmp_path, context)

    source.write_bytes(FILING.read_bytes())
    (tmp_path / "additional.txt").write_text("another file")
    with pytest.raises(ValueError, match="exactly one"):
        verify_upload(tmp_path, context)


def test_accepts_the_synthetic_agreement_only_byte_identical(tmp_path):
    context = tmp_path / "context.json"
    context.write_text("{}")
    (tmp_path / FILING.name).write_bytes(FILING.read_bytes())
    (tmp_path / AGREEMENT.name).write_bytes(AGREEMENT.read_bytes())
    assert verify_upload(tmp_path, context)
    (tmp_path / AGREEMENT.name).write_text("Credit Agreement\nEXECUTION VERSION\nother\n")
    with pytest.raises(ValueError, match="differs"):
        verify_upload(tmp_path, context)


@contextmanager
def open_offline_scheduler() -> Iterator[Scheduler]:
    short_temp = None if sys.platform == "win32" else "/tmp"
    with (
        pytest.MonkeyPatch.context() as patch,
        tempfile.TemporaryDirectory(prefix="cos-proof-", dir=short_temp) as root,
    ):
        patch.setattr(sys, "dont_write_bytecode", True)
        patch.setenv("COPILOT_GITHUB_TOKEN", DUMMY_KEY)
        patch.setenv("COPILOT_CLI_PATH", str(Path(__file__)))
        for key in KEY_VARIABLES.values():
            if key != "COPILOT_GITHUB_TOKEN":
                patch.delenv(key, raising=False)
        scheduler = Scheduler(
            Settings(
                Path(root),
                launcher=launcher_command(),
                copilot_models=None,
                submission_blocker=submission_blocker,
            )
        )
        try:
            yield scheduler
        finally:
            for child in scheduler._children.values():
                if child.poll() is None:
                    child.kill()
                    child.wait(timeout=10)
            scheduler.close()


@pytest.fixture
def offline_scheduler() -> Iterator[Scheduler]:
    with open_offline_scheduler() as scheduler:
        yield scheduler


def upload_case(scheduler: Scheduler, *files: Path) -> str:
    sid = submissions.new(scheduler.layout)
    for path in files:
        raw = path.read_bytes()
        assert submissions.add_file(scheduler.layout, sid, path.name, BytesIO(raw), len(raw)) == (
            path.name
        )
    return sid


def finished_run(scheduler: Scheduler, submitted: Record) -> Record:
    deadline = time.monotonic() + 20
    for _ in range(400):
        scheduler.step()
        [record] = load_all(scheduler.layout)
        if record.status not in {"queued", "running"} or time.monotonic() >= deadline:
            break
        time.sleep(0.05)
    log = (scheduler.layout.logs / f"{submitted.id}.log").read_text()
    reviews = scheduler.layout.runs / submitted.id / "live" / "modules"
    assert record.status == "finished", (
        record.reason,
        log,
        [p.read_text() for p in reviews.glob("*/1.tools.json")],
    )
    assert "Charged:  USD 0" in log.splitlines()
    return record


def run_full_assessment(scheduler: Scheduler, legal: str, model: str, effort: str) -> Record:
    """Submit and finish the offline Example Synthetic Group case dated 2025-04-30."""
    files = (FILING, AGREEMENT) if legal == "executed" else (FILING,)
    sid = upload_case(scheduler, *files)
    data = json.loads((PROJECT / "cases/context/research-minimal.json").read_text())
    data["run"].update(
        pathway="credit_snapshot", as_of="2025-04-30", cutoff="", case_kind="synthetic"
    )
    data["identity"].update(issuer_name="Example Synthetic Group", issuer_id="example")
    data["attachments"]["legal_documents"] = legal
    answers = submissions.validated(
        {
            "context": data,
            "modules": [],
            "max_turns": 32,
            "level": "advanced",
            "model": model,
            "effort": effort,
            "submitted_by": "Proof T",
        }
    )
    summary = scheduler.issue_summary(sid, answers)
    assert not summary["error"], summary["error"]
    assert "synthetic_blocker" not in summary
    submitted = scheduler.submit(sid, answers, summary["digest"])
    assert scheduler.submit(sid, answers, summary["digest"]) == submitted
    return finished_run(scheduler, submitted)


@pytest.mark.parametrize(
    ("legal", "model", "effort", "config"),
    [
        ("executed", "luna", "xhigh", "copilot-luna-xhigh"),
        ("none", "gpt", "balanced", "copilot-sol-medium"),
    ],
)
def test_real_scheduler_exports_the_submitted_run(
    offline_scheduler: Scheduler, legal: str, model: str, effort: str, config: str
) -> None:
    record = run_full_assessment(offline_scheduler, legal, model, effort)
    assert record.cap == "30"  # Full's cap (owner, 2026-11-25)
    assert (record.config, record.effort) == (config, effort)
    layout = offline_scheduler.layout
    loop_record = layout.runs / record.id / "live" / "loop.json"
    assert json.loads(loop_record.read_text())["config"] == config
    assert cap_of(record) == Decimal(30)
    assert_exported_report(layout, record.id, legal)


def test_real_scheduler_exports_only_the_approved_structural_phase(
    offline_scheduler: Scheduler,
) -> None:
    """Synthetic Northbridge Synthetic Group, 2025-03-31. CP-4B with its parent core."""
    layout = offline_scheduler.layout
    sid = upload_case(offline_scheduler, FILING, AGREEMENT)
    data = json.loads((PROJECT / "cases/context/research-minimal.json").read_text())
    data["run"].update(pathway="custom", as_of="2025-03-31", case_kind="synthetic")
    data["identity"].update(
        issuer_name="Northbridge Synthetic Group", issuer_id="northbridge-synthetic-group"
    )
    answers = submissions.validated(
        {
            "context": data,
            "modules": ["CP-4", "CP-4B"],
            "max_turns": 32,
            "level": "advanced",
            "model": "gpt",
            "effort": "fast",
            "submitted_by": "Proof T",
        }
    )
    summary = offline_scheduler.issue_summary(sid, answers)
    assert not summary["error"], summary["error"]
    assert summary["estimate"]["rows"][-1]["phases"] == [
        {"name": "Structural priority", "added": None}
    ]
    assert "synthetic_blocker" not in summary
    submitted = offline_scheduler.submit(sid, answers, summary["digest"])
    record = finished_run(offline_scheduler, submitted)
    assert record.modules == ("CP-4", "CP-4B")
    assert record.config == "copilot-sol-medium"
    assert cap_of(record) == Decimal(9)
    assert_scoped_invocation(layout.runs / record.id)
    assert_scoped_report(layout, record.id)


def submit_filing_only_proof(scheduler: Scheduler, module: str) -> Record:
    sid = upload_case(scheduler, FILING)
    data = json.loads((PROJECT / "cases/context/research-minimal.json").read_text())
    data["run"].update(pathway="custom", as_of="2025-04-30", cutoff="", case_kind="synthetic")
    data["identity"].update(issuer_name="Example Synthetic Group", issuer_id="example")
    data["attachments"]["legal_documents"] = "none"
    answers = submissions.validated(
        {
            "context": data,
            "modules": [module],
            "max_turns": 32,
            "level": "advanced",
            "model": "gpt",
            "effort": "balanced",
            "submitted_by": "Proof T",
        }
    )
    summary = scheduler.issue_summary(sid, answers)
    assert not summary["error"], summary["error"]
    assert "synthetic_blocker" not in summary
    return finished_run(scheduler, scheduler.submit(sid, answers, summary["digest"]))


def submit_ratings_proof(scheduler: Scheduler) -> Record:
    return submit_filing_only_proof(scheduler, "CP-2H")


def published_run(layout: Layout, run_id: str) -> dict[str, Any]:
    with closing(library_store.open_db(layout.engine / "library", immutable=True)) as db:
        payload = library_store.get_run_payload(db, run_id)
        row = library_store.get_run_row(db, run_id)
        assert payload is not None and row is not None
        return {
            **payload,
            "catalogue": json.loads(row["catalogue_json"]),
            "models": json.loads(library_store.read_meta(db)["models_json"]),
        }


def test_real_scheduler_publishes_dated_market_risk(offline_scheduler: Scheduler) -> None:
    record = submit_filing_only_proof(offline_scheduler, "CP-3D")
    workflow = offline_scheduler.layout.runs / record.id / "workflow.json"
    assert json.loads(workflow.read_text())["run"]["requested_modules"] == list(MARKET_MODULES)
    [request_path] = workflow.parent.glob("requests/CP-3D/*/1.request.json")
    instructions = json.loads(request_path.read_text())["instructions"]
    assert "\n\nMarket yield chart contract R07 v1." in instructions
    workspace = published_run(offline_scheduler.layout, record.id)
    published = published_table(workspace, "CP-3D", "Chart data: yield against maturity")
    [secured, unsecured, loan] = [row["cells"] for row in published["rows"]]
    assert secured[:3] == ["Synthetic secured notes", "2030-06-30", "7.0100"]
    assert unsecured[:3] == ["Synthetic unsecured notes", "2032-12-31", "8.9000"]
    assert secured[4:7] == ["2025-03-31", "Last trade", "%"]
    assert loan[2] == "Not supplied: the EUR bid is outside the USD last-trade comparison"
    [outcome] = [x for x in workspace["outputs"].values() if x["module"] == "CP-3D"]
    assert all(
        section["heading"] != "Coverage data"
        for section in workspace["handoffs"][outcome["sha256"]]
    )


def test_real_scheduler_publishes_scoped_ratings_coverage(offline_scheduler: Scheduler) -> None:
    record = submit_ratings_proof(offline_scheduler)
    assert record.modules == ("CP-2H",)
    workflow = offline_scheduler.layout.runs / record.id / "workflow.json"
    assert json.loads(workflow.read_text())["run"]["requested_modules"] == list(RATINGS_MODULES)
    workspace = published_run(offline_scheduler.layout, record.id)
    coverage = published_table(workspace, "CP-2H", "Coverage data")
    rows = {row["cells"][0]: row["cells"][1:4] for row in coverage["rows"]}
    assert len(rows) == 8
    assert rows["rating (Example Ratings / Issuer)"] == ["2025-04-30", "B2", "text"]
    assert rows["notches to next trigger (Example Ratings / Issuer)"] == [
        "2025-04-30",
        "1",
        "notches",
    ]
    assert rows["rating (Example Ratings / Term Loan B)"] == ["2025-04-30", "B1", "text"]
    assert rows["rating date (Example Ratings / Term Loan B)"] == [
        "2025-04-30",
        "Not supplied: observation date only",
        "date",
    ]


def submit_recovery_proof(scheduler: Scheduler) -> Record:
    sid = upload_case(scheduler, FILING, AGREEMENT, RECOVERY_NOTICE)
    data = json.loads((PROJECT / "cases/context/research-minimal.json").read_text())
    data["run"].update(pathway="custom", as_of="2025-04-30", cutoff="", case_kind="synthetic")
    data["identity"].update(
        issuer_name="Northbridge Synthetic Group", issuer_id="northbridge-synthetic-group"
    )
    data["attachments"]["legal_documents"] = "executed"
    answers = submissions.validated(
        {
            "context": data,
            "modules": ["CP-4C"],
            "max_turns": 32,
            "level": "advanced",
            "model": "gpt",
            "effort": "balanced",
            "submitted_by": "Proof T",
        }
    )
    summary = scheduler.issue_summary(sid, answers)
    assert not summary["error"], summary["error"]
    assert "synthetic_blocker" not in summary
    return finished_run(scheduler, scheduler.submit(sid, answers, summary["digest"]))


def test_real_scheduler_publishes_recovery_coverage(offline_scheduler: Scheduler) -> None:
    record = submit_recovery_proof(offline_scheduler)
    workflow = offline_scheduler.layout.runs / record.id / "workflow.json"
    assert json.loads(workflow.read_text())["run"]["requested_modules"] == list(RECOVERY_MODULES)
    [request_file] = workflow.parent.glob("requests/CP-4C/*/1.request.json")
    request = json.loads(request_file.read_text())
    assert (
        request["sources"][RECOVERY_NOTICE.name]
        == hashlib.sha256(RECOVERY_NOTICE.read_bytes()).hexdigest()
    )
    workspace = published_run(offline_scheduler.layout, record.id)
    coverage = published_table(workspace, "CP-4C", "Coverage data")
    assert [row["cells"][:4] for row in coverage["rows"]] == [
        ["recovery (Base / Senior secured term loan)", "2025-04-30", "100.00", "%"],
        ["recovery (Base / Senior unsecured notes)", "2025-04-30", "37.50", "%"],
        ["recovery (Downside / Senior secured term loan)", "2025-04-30", "75.00", "%"],
        ["recovery (Downside / Senior unsecured notes)", "2025-04-30", "0.00", "%"],
        ["fulcrum class (Base)", "2025-04-30", "Senior unsecured notes", "text"],
        ["fulcrum class (Downside)", "2025-04-30", "Senior secured term loan", "text"],
    ]


@pytest.mark.parametrize(
    ("case", "message"),
    [
        ("lite", "exploration only"),
        ("extra", "exactly one"),
        ("changed", "differs"),
        ("prior", "first run"),
        ("whole_module", "Structural priority"),
        ("wrong_issuer", "Structural priority"),
        ("wrong_date", "Structural priority"),
        ("wrong_kind", "Structural priority"),
        ("no_agreement", "Structural priority"),
        ("unexecuted", "Structural priority"),
        ("extra_portfolio", "Structural priority"),
        ("recovery_notice_in_full", "belongs to the Recovery walkthrough"),
    ],
)
def test_exploration_can_review_but_direct_submit_never_registers(
    offline_scheduler: Scheduler, case: str, message: str
) -> None:
    layout = offline_scheduler.layout
    data = json.loads((PROJECT / "cases/context/research-minimal.json").read_text())
    pathways = {
        "recovery_notice_in_full": "credit_snapshot",
        "lite": "lite_credit_assessment",
        "prior": "credit_snapshot",
        "changed": "credit_snapshot",
        "extra": "credit_snapshot",
    }
    data["run"].update(
        pathway=pathways.get(case, "custom"), as_of="2025-03-31", case_kind="synthetic"
    )
    data["identity"].update(issuer_name="Northbridge Synthetic Group", issuer_id="northbridge")
    data["attachments"]["legal_documents"] = "none" if case == "unexecuted" else "executed"
    if case == "wrong_issuer":
        data["identity"]["issuer_name"] = "Different Issuer"
    if case == "wrong_date":
        data["run"]["as_of"] = "2025-04-30"
    if case == "wrong_kind":
        data["run"]["case_kind"] = "private"
    files = [FILING] if case == "no_agreement" else [FILING, AGREEMENT]
    if case == "extra_portfolio":
        files.append(launcher.PORTFOLIO)
    if case == "recovery_notice_in_full":
        files.append(RECOVERY_NOTICE)
    sid = upload_case(offline_scheduler, *files)
    sources = submissions.files_folder(layout, sid)
    if case == "extra":
        submissions.add_file(layout, sid, "notes.txt", BytesIO(b"other"), 5)
    if case == "changed":
        (sources / FILING.name).write_bytes(FILING.read_bytes() + b" changed")
    if case == "prior":
        run_full_assessment(offline_scheduler, "none", "gpt", "balanced")
        data["identity"].update(issuer_name="Example Synthetic Group", issuer_id="example")
        data["run"]["as_of"] = "2025-05-31"
    existing = load_all(layout)
    custom_modules = ["CP-4"] if case == "whole_module" else ["CP-4", "CP-4B"]
    answers = submissions.validated(
        {
            "context": data,
            "modules": [] if case in pathways else custom_modules,
            "max_turns": 32,
            "level": "advanced",
            "model": "gpt",
            "effort": "fast",
            "submitted_by": "Proof T",
        }
    )
    review = offline_scheduler.issue_summary(sid, answers)
    assert not review["error"]
    assert message in review["synthetic_blocker"]
    with pytest.raises(submissions.Refused, match=message):
        offline_scheduler.submit(sid, answers, review["digest"])
    assert load_all(layout) == existing
    assert submissions.files_folder(layout, sid).is_dir()


def assert_scoped_invocation(output: Path) -> None:
    requests = [
        json.loads(path.read_text())["messages"]
        for path in (output / "live" / "modules").glob("*/invocation.json")
    ]
    [messages] = [m for m in requests if json.loads(m[1]["text"])["module_id"] == "CP-4"]
    assert json.loads(messages[1]["text"])["run"]["phase_selection"] == {"CP-4": ["CP-4B"]}
    assert "Custom method scope: CP-4B with the parent core." in messages[0]["text"]
    assert "**T4D.2**:" in messages[0]["text"]
    assert "**T4F.2**:" not in messages[0]["text"]
    assert "**T4C.4**:" not in messages[0]["text"]


def assert_scoped_report(layout: Layout, run_id: str) -> None:
    output = layout.runs / run_id
    requests = output / "requests"
    assert {path.name for path in requests.iterdir()} == {"CP-0", "CP-1", "CP-4"}
    [request_path] = requests.glob("CP-4/*/*.request.json")
    request = json.loads(request_path.read_text())
    assert request["run"]["phase_selection"] == {"CP-4": ["CP-4B"]}
    assert request["run"]["case_kind"] == "synthetic"
    assert request["sources"][AGREEMENT.name] == hashlib.sha256(AGREEMENT.read_bytes()).hexdigest()
    assert set(request["handoffs"]) == {"CP-0", "CP-1"}
    assert "**T4D.2**:" in request["instructions"]
    assert "**T4F.2**:" not in request["instructions"]
    assert "**T4C.4**:" not in request["instructions"]
    response = request_path.with_name("1.response.md").read_text()
    assert "Analysis scope: Core analysis and Structural priority." in response
    assert "### T4D.2 Legal entity perimeter" in response
    assert "### T4F." not in response and "### T4C." not in response
    workspace = published_run(layout, run_id)
    report = workspace["catalogue"]
    assert (report["id"], report["name"], report["date"]) == (
        run_id,
        "Northbridge Synthetic Group",
        "2025-03-31",
    )
    assert_published_coverage(workspace)
    reader = workspace["run"]
    assert reader["folder"] == run_id
    assert {row["module"] for row in reader["evidence"]["handoffs"]} == {"CP-0", "CP-1", "CP-4"}
    [legal] = [row for row in reader["evidence"]["handoffs"] if row["module"] == "CP-4"]
    assert (layout.engine / "library" / legal["href"]).read_text() == response


def published_table(workspace: dict[str, Any], module: str, heading: str) -> dict[str, Any]:
    [output] = [entry for entry in workspace["outputs"].values() if entry["module"] == module]
    [selected] = [
        section
        for section in workspace["handoffs"][output["sha256"]]
        if section["heading"] == heading
    ]
    [table] = [block for block in selected["blocks"] if block["type"] == "table"]
    return table


def assert_published_coverage(workspace: dict[str, Any]) -> None:
    """The publication keeps the authored fields, exact digits, periods, units and gaps."""
    table = published_table(workspace, "CP-1", "Coverage data")
    assert table["headers"] == ["Field", "Period", "Value", "Unit", "Basis"]
    rows = [row["cells"] for row in table["rows"]]
    assert ["net leverage", "FY2024", "2.25", "x", "Leverage table"] in rows
    assert ["period end date", "FY2024", "2024-09-30", "date", "Period table"] in rows
    # G-29: S7 supplies FY2024 capex
    assert ["capex", "FY2024", "90", "US$m", "Cash flow statement"] in rows
    assert [
        "EBITDA margin",
        "FY2024",
        "Not supplied: no EBITDA margin is stated in this module",
        "%",
        "Income statement",
    ] in rows


def assert_forward_coverage(workspace: dict[str, Any]) -> None:
    table = published_table(workspace, "CP-2G", "Coverage data")
    rows = [row["cells"][:4] for row in table["rows"]]
    assert ["net leverage (Downside)", "FY2026E", "1.80", "x"] in rows
    assert ["interest cover (Base)", "FY2027E", "10.26", "x"] in rows
    assert {period for _, period, _, _ in rows} == {"FY2026E", "FY2027E"}


def assert_credit_and_downside(workspace: dict[str, Any]) -> None:
    credit = published_table(workspace, "CP-2", "Coverage data")
    levels = [row["cells"] for row in credit["rows"]]
    assert len(levels) == 17
    assert ["Leverage", "2025-04-30", "4", "level", "Filing p.2; synthetic record"] in levels
    downside = published_table(workspace, "CP-2A", "Coverage data")
    stresses = [row["cells"] for row in downside["rows"]]
    assert len(stresses) == 9
    assert [
        "interest cover (Cost shock)",
        "LTM to 2025-03-31",
        "2.00",
        "x",
        "T2DS.4 all-in cover; Filing p.1",
    ] in stresses
    assert [
        "stressed net leverage (Cost and rate shock)",
        "LTM to 2025-03-31",
        "Not supplied: net debt is missing",
        "x",
        "T2DS.4; Filing p.1",
    ] in stresses


def assert_liquidity_and_refinancing(workspace: dict[str, Any]) -> None:
    liquidity = published_table(workspace, "CP-2D", "Coverage data")
    assert [
        "runway in months",
        "2025-04-30",
        "Not supplied: the synthetic liquidity bridge has no minimum cash assessment",
        "months",
        "Chart data: liquidity bridge",
    ] in [row["cells"] for row in liquidity["rows"]]
    refinancing = published_table(workspace, "CP-3C", "Coverage data")
    assert [
        "maturities in the next 24 months",
        "2025-04-30",
        "Not supplied: FY2027 maturities have no within-year dates",
        "US$m",
        "Chart data: refinancing need",
    ] in [row["cells"] for row in refinancing["rows"]]
    paths = published_table(workspace, "CP-3C", "Refinancing paths")
    assert paths["headers"] == ["Path", "Feasibility", "Likelihood"]
    assert [row["cells"] for row in paths["rows"]] == [
        [
            "No path assessed",
            "Not assessed",
            "Not assessed",
        ]
    ]


def assert_legal_coverage(workspace: dict[str, Any], legal: str) -> None:
    coverage = published_table(workspace, "CP-4", "Coverage data")
    baskets = published_table(workspace, "CP-4", "Covenant baskets")
    assert baskets["headers"] == ["Basket", "Type", "Floor", "Share of EBITDA", "Ratio test"]
    values = {row["cells"][0]: row["cells"][2:4] for row in coverage["rows"]}
    if legal == "none":
        assert len(values) == 7
        assert all(
            value == "Not supplied: no executed governing document" for value, _ in values.values()
        )
        assert [row["cells"] for row in baskets["rows"]] == [
            ["No basket assessed", *(["Not supplied: no executed governing document"] * 4)]
        ]
        return
    assert values["tightest test level"] == ["2.0", "x"]
    assert values["tightest test headroom"] == ["0.6", "x"]
    assert values["MFN"] == [
        "Applies to qualifying new loans until the first anniversary",
        "text",
    ]
    assert values["debt basket capacity"] == [
        "Not supplied: legal EBITDA and current debt basket usage unavailable",
        "US$m",
    ]
    assert [row["cells"] for row in baskets["rows"]] == [
        [
            "General debt basket",
            "Grower",
            "250 USD million",
            "10%",
            "Secured leverage at or below 4.75x",
        ]
    ]


def assert_security_coverage(workspace: dict[str, Any]) -> None:
    coverage = published_table(workspace, "CP-3", "Coverage data")
    rows = {row["cells"][0]: row["cells"][1:4] for row in coverage["rows"]}
    assert len(rows) == 39
    assert rows["yield (Synthetic secured notes)"] == ["2025-04-30", "7.0100", "%"]
    assert rows["size (Synthetic term loan)"] == ["2025-04-30", "850", "EUR million"]
    assert rows["rating (Synthetic unsecured notes / DBRS)"] == ["2025-04-30", "B (high)", "text"]
    assert rows["DM (Synthetic term loan)"] == ["2025-04-30", "260", "bp"]
    assert rows["spread (Synthetic term loan)"] == [
        "2025-04-30",
        "Not supplied: no separately quoted credit spread",
        "bp",
    ]
    comparables = published_table(workspace, "CP-3", "Descriptive peer and benchmark evidence")
    assert [row["cells"][:3] for row in comparables["rows"]] == [
        ["Synthetic term loan", "Issuer", "Synthetic term loan"],
        ["Example Peer Term Loan", "Peer", "Synthetic term loan"],
        ["EUR Loan Index", "Benchmark", "Synthetic term loan"],
    ]
    assert [row["cells"][12] for row in comparables["rows"]] == [
        "Not supplied: reference observation",
        "+17",
        "-10",
    ]


def assert_macro_sensitivity(workspace: dict[str, Any]) -> None:
    rates = published_table(workspace, "CP-2E", "Interest rate shock")
    first, second = [row["cells"][1:9] for row in rates["rows"]]
    assert first == [
        "100 bp",
        "USD 8.00m",
        "USD 5.00m",
        "USD 85.00m",
        "3.06x",
        "-0.19x",
        "USD 45.00m",
        "1.92%",
    ]
    assert second == [
        "200 bp",
        "USD 16.00m",
        "Not supplied: no hedge sensitivity retained",
        *(["Not supplied: no after-hedge interest"] * 5),
    ]
    currency = published_table(workspace, "CP-2E", "Currency shock")
    assert [row["cells"][1:6] for row in currency["rows"]] == [
        ["5%", "USD 0.00m", "USD 800.00m", "USD 2.00m", "3.05x"],
        ["10%", "USD 0.00m", "USD 800.00m", "USD 4.00m", "3.03x"],
    ]


def assert_exported_report(layout: Layout, run_id: str, legal: str) -> None:
    output = layout.runs / run_id
    request = json.loads(next((output / "requests").glob("CP-0/*/1.request.json")).read_text())
    assert request["run"]["as_of"] == "2025-04-30"
    drop = layout.drops / run_id
    assert request["sources"][FILING.name] == verify_upload(drop, drop / "context.json")
    workspace = published_run(layout, run_id)
    report = workspace["catalogue"]
    assert report["id"] == run_id
    assert report["name"] == "Example Synthetic Group"
    assert report["date"] == "2025-04-30"
    assert_published_coverage(workspace)
    assert_forward_coverage(workspace)
    assert_credit_and_downside(workspace)
    assert_liquidity_and_refinancing(workspace)
    assert_legal_coverage(workspace, legal)
    assert_security_coverage(workspace)
    assert_macro_sensitivity(workspace)
    reader = workspace["run"]
    assert reader["folder"] == run_id
    [evidence] = [row for row in reader["evidence"]["handoffs"] if row["module"] == "CP-2"]
    delivered = (layout.engine / "library" / evidence["href"]).read_text()
    assert "The synthetic issuer shows one observed item." in delivered
    [financials] = [value for value in workspace["outputs"].values() if value["module"] == "CP-1"]
    assert "Debt maturities" in [chart["title"] for chart in financials["charts"]]
    [model] = [model for model in workspace["models"] if model["cashflow"]]
    [revenue] = [row for row in model["cashflow"]["rows"] if row["label"] == "Revenue"]
    assert "1050" in [cell["exact"] for cell in revenue["cells"]]
    statement = model["cashflow"]["written"]
    assert statement["units"] == "USD millions"
    [column] = [
        index
        for index, entry in enumerate(statement["columns"])
        if (entry["case"], entry["label"]) == ("REFERENCE", "FY2026E")
    ]
    rows = {row["id"]: row["cells"][column] for row in statement["rows"]}
    assert rows["revenue"]["exact"] == "1050.00"
    assert rows["revenue"]["basis"] == (
        "Synthetic FY2025 revenue of 1000 increased by the 5% revenue assumption."
    )
    assert rows["fcf"]["reason"] == "No independently stated amount in this proof case."
    [exact] = (output / "deliveries").glob("*/forecast_exact.json")
    written = json.loads(exact.read_text())["written_forecast"]
    assert written["unit"] == "USD millions"
    [reference] = [
        year for year in written["years"] if (year["case"], year["year"]) == ("REFERENCE", 2026)
    ]
    assert reference["lines"]["revenue"]["amount"] == "1050.00"
    assert reference["lines"]["fcf"]["amount"] is None
    assert (
        reference["lines"]["fcf"]["reason"] == "No independently stated amount in this proof case."
    )
    [research] = [row for row in reader["evidence"]["handoffs"] if row["module"] == "CP-DR"]
    published = (layout.engine / "library" / research["href"]).read_bytes()
    [response] = (output / "requests").glob("CP-DR/*/1.response.md")
    assert published == response.read_bytes()
    assert b"### TDR.1 - Register" in published and b"### TDR.3 - Register" in published
    assert_legal_handoffs(layout, reader, legal)


def assert_legal_handoffs(layout: Layout, reader: dict[str, Any], legal: str) -> None:
    """A run that declares no legal documents stops CP-4 at its source gate (a blocked handoff the
    checker accepts at once) and CP-3 delivers the report's Capital structure; a run that supplies
    an agreement keeps CP-4's own findings and its Capital structure."""
    delivered = {
        row["module"]: (layout.engine / "library" / row["href"]).read_text()
        for row in reader["evidence"]["handoffs"]
    }
    assert len(delivered) == len(MODULES) == 18
    gated = legal == "none"
    assert ("module_status: Blocked" in delivered["CP-4"]) == gated
    assert ("Not assessable: no executed governing document was supplied" in delivered["CP-4"]) == (
        gated
    )
    assert ("### Capital structure" in delivered["CP-3"]) == gated
    assert ("### Capital structure" in delivered["CP-4"]) == (not gated)


def request_context(module):
    """What a CP-OS request carries that the launcher reads: the module, sources and handoffs."""
    return {
        "module_id": module,
        "run": {"requested_modules": MODULES},
        "sources": {FILING.name: "a" * 64},
        "handoffs": {"CP-0": {"sha256": "b" * 64}},
    }


def canned(module):
    """The canned handoff in the wrapper every reply has, written out apart from the launcher."""
    text = (HANDOFFS / f"{module}.md").read_text(encoding="utf-8")
    sources = f"- {FILING.name} {'a' * 64}\n- CP-0 {'b' * 64}"
    return f"# {module}\n\n## Request\nCase.\n\n## Sources\n\n{sources}\n\n{text}"


def test_synthetic_earnings_quality_copies_the_bridge_ids():
    """Synthetic Example Synthetic Group, 2025-04-30."""
    from deploy_workflow.method_scripts import register_table

    reply = canned_handoff(request_context("CP-1D"), "Case.")
    for register in ("T1D.1", "T1D.2"):
        table = register_table(reply, register)
        assert not isinstance(table, str), table
        headings, rows = table
        column = headings.index("Add-Back ID")
        assert [row[column] for row in rows] == ["AB-1", "AB-2"]


def test_march_security_assessment_keeps_the_observation_date_and_terms():
    context = request_context("CP-3")
    march = canned_handoff({**context, "run": {"as_of": "2025-03-31"}}, "Case.")
    april = canned_handoff({**context, "run": {"as_of": "2025-04-30"}}, "Case.")
    assert april == canned("CP-3")
    assert "| yield (Synthetic secured notes) | 2025-03-31 | 7.0100 | % |" in march
    assert "| +17 | 2025-03-31 | Synthetic filing, line 7 |" in march
    assert "| Bid | 6.08 | YTM | 260 | 3Y |" in march


def capital_structure_of_cp4(handoffs=HANDOFFS):
    """CP-4's `### Capital structure` section, cut out by its neighbouring headings."""
    text = (handoffs / "CP-4.md").read_text(encoding="utf-8")
    body = text.split("### Capital structure\n", 1)[1].split("### Chart data", 1)[0]
    return "### Capital structure\n" + body.rstrip() + "\n"


@pytest.mark.parametrize(
    ("legal", "gated"), [("executed", False), ("draft", False), ("none", True)]
)
def test_replies_differ_from_the_canned_handoffs_only_when_no_legal_documents(legal, gated):
    """With an agreement (or a draft one) every reply is the canned handoff; with none, CP-3 and
    CP-4 differ and no other module does."""
    from deploy_workflow.run_expectations import no_legal_documents

    data = json.loads((PROJECT / "cases/context/research-minimal.json").read_text())
    data["attachments"]["legal_documents"] = legal
    assert no_legal_documents(load_context(json.dumps(data).encode())) is gated
    replies = {m: canned_handoff(request_context(m), "Case.", gated=gated) for m in MODULES}
    assert {m for m in MODULES if replies[m] != canned(m)} == ({"CP-3", "CP-4"} if gated else set())
    if not gated:
        return
    section = "### Capital structure\n\n| Item | Value |\n| --- | --- |\n| Observed | 1 |\n"
    assert section in canned("CP-4")
    assert capital_structure_of_cp4() == section
    assert replies["CP-3"] == canned("CP-3").replace(
        "\n## Calculations", f"\n{section}\n## Calculations", 1
    )
    blocked = replies["CP-4"]
    assert blocked.startswith("---\nmodule_id: CP-4\nmodule_status: Blocked\n---\n# CP-4\n")
    assert (
        "### Bottom line\n\n"
        "Lead: No executed governing document was supplied\n"
        "Not assessable: no executed governing document was supplied,"
    ) in blocked
    assert "| Critical | Not supplied: no executed governing document. |" in blocked
    assert "### Capital structure" not in blocked


def test_the_gated_cp3_section_is_read_from_the_canned_cp4(tmp_path, monkeypatch):
    """One source: changing the canned CP-4 section changes what CP-3 delivers."""
    handoffs = tmp_path / "handoffs"
    shutil.copytree(HANDOFFS, handoffs)
    cp4 = handoffs / "CP-4.md"
    text = cp4.read_text(encoding="utf-8")
    assert "| Observed | 1 |" in text
    cp4.write_text(text.replace("| Observed | 1 |", "| Observed | 7 |"), encoding="utf-8")
    monkeypatch.setattr(launcher, "HANDOFFS", handoffs)
    reply = canned_handoff(request_context("CP-3"), "Case.", gated=True)
    assert capital_structure_of_cp4(handoffs) in reply
    assert "| Observed | 7 |" in reply
    assert "| Observed | 1 |" not in reply


def test_browser_proof_refuses_an_existing_workspace(tmp_path, monkeypatch):
    from proof.serve import main

    (tmp_path / "keep.txt").write_text("existing workspace", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["proof.serve", "--root", str(tmp_path)])
    monkeypatch.setattr(
        "react_frontend.serve", lambda *args, **kwargs: pytest.fail("service started")
    )
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2
    assert (tmp_path / "keep.txt").read_text(encoding="utf-8") == "existing workspace"
