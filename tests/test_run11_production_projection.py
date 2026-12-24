"""LP-1 regression through the offline CP-OS publication and scoped report reader."""

import hashlib
import json
from contextlib import closing
from pathlib import Path

import pytest
from test_cpos_launch_host import asked_of, canned, host_argv, launch, printed
from test_cpos_launch_host import offline as host_offline

from deploy_workflow import library_index
from deploy_workflow.credit_os import library_store
from deploy_workflow.handoff_contract import parse_readiness_blockers
from deploy_workflow.inbox.layout import Layout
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
