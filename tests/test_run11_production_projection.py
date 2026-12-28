"""LP-1 regression through the offline CP-OS publication and scoped report reader."""

import hashlib
import json
from collections.abc import Callable, Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from test_cpdr_open_fetch_pdf import _build_synthetic_pdf
from test_cpos_launch_host import asked_of, canned, host_argv, launch, printed
from test_cpos_launch_host import offline as host_offline

from deploy_workflow import credit_snapshot, library_index, update_library
from deploy_workflow.credit_os import library_store
from deploy_workflow.handoff_contract import parse_readiness_blockers
from deploy_workflow.inbox.layout import Layout
from react_frontend.library import library_index_reply
from react_frontend.routes_deliverables import _visible_scope

offline = host_offline

BLOCKER = {
    "id": "acquisition-financing-terms",
    "item": "Acquisition financing terms are unavailable",
    "severity": "conditional",
    "module": "CP-0",
    "locator": "Source-readiness summary",
}


def test_verified_host_run_publishes_trust_strip(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    layout = Layout(tmp_path)
    out = layout.runs / "one"
    argv = host_argv(tmp_path, "--modules", "CP-1", "--out", str(out))
    context_file = tmp_path / "context.json"
    context = json.loads(context_file.read_bytes())
    context["run"].update(run_type="secondary", deal_stage="secondary")
    context_file.write_text(json.dumps(context), encoding="utf-8")

    for _ in range(6):
        step = launch(argv, capsys)
        if step.code != 3:
            break
        ask = asked_of(step, out)
        answer = canned(ask)
        # CP-0 already identifies missing acquisition financing terms in the canned handoff.
        blockers = [BLOCKER] if ask.module == "CP-0" else []
        front_matter = f"---\nreadiness_blockers: {json.dumps(blockers)}\n---\n"
        ask.answer.write_text(front_matter + answer, encoding="utf-8")

    assert step.code == 0, step
    (receipt_path,) = printed(step.out, "Delivery:")
    completion = library_index.report_completion(out)
    delivery = library_index.verified_delivery(out, completion)
    assert Path(receipt_path) == out / delivery["folder"] / "delivery.json"
    receipt_digest = hashlib.sha256(Path(receipt_path).read_bytes()).hexdigest()
    assert completion["delivery_sha256"] == receipt_digest

    workflow_raw, workflow, _ = library_index.workflow_run(out)
    assert completion["workflow_sha256"] == hashlib.sha256(workflow_raw).hexdigest()
    context_digest = workflow["sources"]["context"]["sha256"]
    pinned_context = json.loads(
        library_index.read_pinned(out, f"inputs/{context_digest}", context_digest)
    )
    assert pinned_context["run"]["deal_stage"] == "secondary"
    pin = delivery["handoffs"]["CP-0"]
    accepted = library_index.read_pinned(out, pin["path"], pin["sha256"])
    (blocker,) = parse_readiness_blockers(accepted.decode("utf-8"), required=True)
    assert blocker.to_dict() == BLOCKER

    with closing(library_store.open_db(layout.engine / "library", read_only=True)) as db:
        row = library_store.get_run_row(db, "one")
    assert row is not None and row["delivery_sha256"] == receipt_digest
    _, report = _visible_scope(layout, "one")
    assert report is not None and report["reportFolder"] == "one"
    run = report["workspace"]["runs"][row["run_key"]]
    assert run["folder"] == "one" and run["publicationVerified"] is True

    assert "trust_strip" in run, "The verified current run must publish a Trust Strip"
    trust = run["trust_strip"]
    assert not (trust.get("legacy_archive") or trust.get("legacy"))
    assert trust["grounding"]["band"] == "Not Assessed"
    assert (BLOCKER["id"], BLOCKER["severity"]) in {
        (item["id"], item["severity"]) for item in trust["readiness"]["blockers"]
    }


def test_missing_pinned_source_withdraws_evidence_from_warm_library_and_report(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    layout = Layout(tmp_path)
    run_dir = layout.runs / "source-withdrawn"
    argv = host_argv(tmp_path, "--modules", "CP-1", "--out", str(run_dir))
    context_file = tmp_path / "context.json"
    context = json.loads(context_file.read_bytes())
    context["run"].update(run_type="secondary", deal_stage="secondary")
    context_file.write_text(json.dumps(context), encoding="utf-8")
    source = tmp_path / "drop" / "reported-balances.pdf"
    revenue = "FY2025 revenue was USD 115 million."
    debt = "Total debt was USD 70 million."
    source.write_bytes(
        _build_synthetic_pdf(
            [f"{revenue}\n{debt}\nThe financial statements cover the synthetic issuer only."]
        )
    )
    coverage = {
        "version": 1,
        "facts": {
            **dict.fromkeys(("core_1", "core_2", "core_3", "core_4")),
            **dict.fromkeys(("supporting_1", "supporting_2", "supporting_3")),
            "solvency_financials": {"source": source.name, "excerpt": revenue},
            "solvency_capital_structure": {"source": source.name, "excerpt": debt},
        },
    }

    for _ in range(6):
        step = launch(argv, capsys)
        if step.code != 3:
            break
        ask = asked_of(step, run_dir)
        authority = f"document_coverage: {json.dumps(coverage)}\n" if ask.module == "CP-0" else ""
        blockers = [BLOCKER] if ask.module == "CP-0" else []
        front_matter = f"---\nreadiness_blockers: {json.dumps(blockers)}\n{authority}---\n"
        ask.answer.write_text(front_matter + canned(ask), encoding="utf-8")
    assert step.code == 0, step

    def visible_trust() -> Iterator[dict[str, Any]]:
        _, report = _visible_scope(layout, run_dir.name)
        assert report is not None
        (run_key,) = report["workspace"]["runs"]
        yield report["workspace"]["runs"][run_key]["trust_strip"]
        yield library_index_reply(layout).body["workspace"]["runs"][run_key]["trust_strip"]
        snapshot = credit_snapshot.load_run(run_dir, ())
        snapshot_trust = snapshot.analysis["trust_strip"]
        assert isinstance(snapshot_trust, dict)
        yield snapshot_trust

    for trust in visible_trust():
        assert trust["evidence"]["band"] == "Sparse"
        assert trust["evidence"]["solvency_core_ok"] is True
    _, workflow, _ = library_index.workflow_run(run_dir)
    pin = workflow["source_text_pins"][source.name]
    extract = library_index.read_pinned(run_dir, pin["path"], pin["sha256"])
    assert revenue.encode() in extract and debt.encode() in extract
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    for path in (run_dir / "inputs" / digest, run_dir / pin["path"]):
        raw = path.read_bytes()
        path.unlink()
        for trust in visible_trust():
            assert trust["evidence"] is None, path.name
            assert trust["grounding"]["band"] == "Not Assessed"
            assert (BLOCKER["id"], BLOCKER["severity"]) in {
                (item["id"], item["severity"]) for item in trust["readiness"]["blockers"]
            }
        path.write_bytes(raw)

    _assert_restored_context(layout, run_dir, workflow, visible_trust)


def _assert_restored_context(
    layout: Layout,
    run_dir: Path,
    workflow: dict[str, Any],
    visible_trust: Callable[[], Iterator[dict[str, Any]]],
) -> None:
    # The run has no market extract. The run context alone controls this Trust Strip.
    assert workflow.get("valuation_market") is None
    context_digest = workflow["sources"]["context"]["sha256"]
    context_path = run_dir / "inputs" / context_digest
    context_raw = context_path.read_bytes()
    expected, _, _ = visible_trust()
    context_path.unlink()
    update_library.update_library(layout.engine, rebuild=True)
    _, report = _visible_scope(layout, run_dir.name)
    assert report is not None
    (run,) = report["workspace"]["runs"].values()
    assert "trust_strip" not in run

    context_path.write_bytes(context_raw)
    assert list(visible_trust()) == [expected, expected, expected]
