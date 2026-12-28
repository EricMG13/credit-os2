"""Regression checks for the projection's report and resume boundaries."""

import json
import runpy
from pathlib import Path
from typing import Any

import library_fixtures
import pytest
from credit_snapshot_case import context_bytes
from test_cpos_cash_bridge_record import workspace

from deploy_workflow import analysis_projection, credit_snapshot, library_index, update_library
from deploy_workflow.analysis_projection import _converted_source
from deploy_workflow.credit_os.source import parse_source, structured
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.owners.cpos_launch import Prepared, prepare, retained_trust_prompts
from react_frontend.routes_deliverables import _visible_scope


def test_report_keeps_locators_and_hides_raw_projection_operands() -> None:
    text = (
        "---\n"
        'document_coverage: {"private":"source excerpt"}\n'
        "committee_status: Draft only\n"
        'grounding_review: {"private":"claim inventory"}\n'
        'grounding_claims: ["private claim list"]\n'
        "---\n"
        "## Findings\nThe financing terms are pending.\n"
    )
    front, findings = parse_source(text)
    assert front["blocks"][0]["text"] == "committee_status: Draft only"
    assert front["blocks"][0]["line"] == 3
    assert findings["line"] == 7


def test_invalid_multiline_authority_is_removed_with_its_continuation() -> None:
    front, findings = parse_source(
        "---\n"
        "document_coverage: {\n"
        '  "excerpt": "private text"\n'
        "}\n"
        "committee_status: Draft only\n"
        "---\n"
        "## Findings\nThe financing terms are pending.\n"
    )
    assert front["blocks"][0]["text"] == "committee_status: Draft only"
    assert front["blocks"][0]["line"] == 5
    assert findings["line"] == 7


@pytest.mark.parametrize("opening", [b"---", b"--- \t"])
def test_unstructured_handoff_keeps_visible_lines_and_redacts_authority(opening: bytes) -> None:
    raw = opening + (
        b"\n"
        b"document_coverage: {\n"
        b'  "excerpt": "private issuer text"\n'
        b"}\n"
        b"committee_status: Draft only\n"
        b'grounding_review: {"claim":"private QA inventory"}\n'
        b"---\n"
        b"This summary precedes the first heading.\n"
        b"## Findings\n"
        b"Terms are pending.\n"
    )
    (section,), error = structured(raw, strict=False)
    assert error == "Body before first heading"
    assert section["heading"] == "Unstructured handoff"
    (block,) = section["blocks"]
    assert block["line"] == 1 and block["end"] == 11
    assert block["text"].splitlines() == [
        opening.decode("ascii"),
        "",
        "",
        "",
        "committee_status: Draft only",
        "",
        "---",
        "This summary precedes the first heading.",
        "## Findings",
        "Terms are pending.",
    ]


def test_fresh_resume_preview_preserves_pre_projection_instruction_pins(tmp_path: Path) -> None:
    context, drop = workspace(tmp_path)
    data = json.loads(context.read_bytes())
    data["run"].update(run_type="secondary", deal_stage="secondary")
    context.write_text(json.dumps(data), encoding="utf-8")

    def stage(folder: str, resume: tuple[str, ...] | None = None) -> Prepared:
        return prepare(
            context,
            drop,
            tmp_path / folder,
            config="host",
            cap=None,
            prior="none",
            modules=("CP-1",),
            resume_trust=resume,
        )

    old = stage("old", ())
    selected = retained_trust_prompts(old.directory, old.plan)
    fresh = stage("fresh")
    resumed = stage("preview", selected)
    assert selected == ()
    assert resumed.plan.instructions == old.plan.instructions
    assert fresh.plan.instructions["CP-0"].sha256 != old.plan.instructions["CP-0"].sha256


def test_accepted_converted_source_and_cp3_with_bom() -> None:
    source = json.dumps(
        {"page": 1, "text": f"Text of filing.docx, sha256 {'a' * 64}.\nRevenue was GBP 25m."}
    ).encode()
    assert b"Revenue was GBP 25m." in (_converted_source("filing.docx.jsonl", source) or b"")
    body = "\ufeff---\nmodule_status: Complete\n---\n## Findings\nPricing is current.\n"
    assert analysis_projection._cp3_reason(body.encode()) is None


def test_method_stop_has_its_own_reason() -> None:
    raw = b"---\nmodule_status: Blocked\n---\n"
    reason = analysis_projection._cp3_reason(raw)
    assert reason == "The instrument assessment was stopped before completion."


@pytest.mark.parametrize("kind", ["primary", "secondary", None])
def test_report_receipt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str | None) -> None:
    context = json.loads(context_bytes())
    folder = library_fixtures.make_run(
        tmp_path,
        "legacy",
        issuer_name=context["identity"]["issuer_name"],
        issuer_id=context["identity"]["issuer_id"],
        as_of=context["run"]["as_of"],
        case_kind="synthetic",
    )
    _, workflow, _ = library_index.workflow_run(folder)
    if kind is not None:
        context["run"].update(run_type=kind, deal_stage="marketed" if kind == "primary" else kind)
        raw = json.dumps(context).encode()
        digest = library_fixtures.sha(raw)
        library_fixtures.put(folder / "inputs" / digest, raw)
        workflow["sources"] = {"context": {"path": "context.json", "sha256": digest}}
    pin = library_fixtures.put(folder / "workflow.json", json.dumps(workflow).encode())
    library_fixtures.rewrite_completion(folder, lambda record: record.update(workflow_sha256=pin))
    for enabled in (False, True):
        monkeypatch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", enabled, raising=False)
        run = credit_snapshot.load_run(folder, ())
        if kind == "primary" and not enabled:
            assert run.analysis == {
                "deal_hold": "Deal fields for new-issue runs are not released yet."
            }
        else:
            assert run.analysis == {}
    if kind is not None:
        (folder / "inputs" / digest).unlink()
        expected = {"deal_hold": "The sealed run could not be verified."}
        assert credit_snapshot.load_run(folder, ()).analysis == expected
        delivery = library_index.verified_delivery(folder, library_index.report_completion(folder))
        assert credit_snapshot.delivery_analysis(folder, delivery) == expected


def test_report_restores_a_market_projection_from_its_intact_pin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", True, raising=False)
    scripts = Path(__file__).resolve().parents[1] / "web" / "scripts"
    script = scripts / "iq-proof-p4-overview-snapshot-seed.py"
    run = runpy.run_path(str(script))["_publish_run"](tmp_path)
    layout = Layout(tmp_path)
    folder = layout.runs / run.folder
    _, workflow, _ = library_index.workflow_run(folder)
    pin = workflow["valuation_market"]
    source = folder / pin["path"]
    raw = source.read_bytes()

    def report_run() -> dict[str, Any]:
        _, report = _visible_scope(layout, run.folder)
        assert report is not None
        return next(iter(report["workspace"]["runs"].values()))

    expected = report_run()["tranche_proposals"]
    source.unlink()
    update_library.update_library(layout.engine, rebuild=True)
    assert "tranche_proposals" not in report_run()
    source.write_bytes(raw)
    snapshot = credit_snapshot.load_run(folder, ())
    assert report_run()["tranche_proposals"] == snapshot.analysis["tranche_proposals"] == expected
