"""Frozen CP-8 launch, approval, cap and resume examples using offline source folders."""

import hashlib
import json

import pytest
from library_fixtures import make_run
from test_changes import PATHWAY, handoff, snapshot_context, two_priors

from deploy_workflow.model.pricing import handoff_reservation_usd
from deploy_workflow.owners import cpos_history, cpos_launch
from deploy_workflow.owners.cpos import HandoffPlan


def test_completed_history_set_is_frozen_across_approval_and_resume(tmp_path):
    workspace, context, folder = two_priors(tmp_path)
    kwargs = {"config": "sol-medium", "cap": "15"}
    first = cpos_launch.prepare(context, folder, workspace / "runs/review", **kwargs)
    frozen = cpos_history.store_approved(
        workspace, first.directory, first.plan, hashlib.sha256(context.read_bytes()).hexdigest()
    )
    make_run(workspace, "appeared-later", as_of="2025-02-28", pathway=PATHWAY)
    launch = cpos_launch.prepare(
        context, folder, workspace / "runs/launch", approved_history=frozen, **kwargs
    )
    assert [pin.folder for pin in launch.plan.prior_runs] == ["older", "newer"]
    for pin in launch.plan.prior_runs:
        source_folder = workspace / "runs" / pin.folder
        (manifest,) = source_folder.glob("delivery-*.json")
        assert pin.manifest_sha256 == hashlib.sha256(manifest.read_bytes()).hexdigest()
        declared = json.loads(manifest.read_bytes())["handoffs"]
        for module, digest in pin.handoff_sha256.items():
            raw = (source_folder / declared[module]["path"]).read_bytes()
            assert digest == hashlib.sha256(raw).hexdigest()
    assert sorted(p.name for p in (launch.directory / "prior").iterdir()) == ["CP-0.md", "CP-1.md"]
    prior = {
        name: (launch.directory / name).read_bytes()
        for name in launch.plan.sources
        if name.startswith("prior/")
    }
    pack = launch.plan.comparison_pack(prior, {})
    before = launch.manifest.read_bytes()
    resumed = cpos_launch.prepare(context, folder, launch.directory, **kwargs)
    assert resumed.manifest.read_bytes() == before
    assert resumed.plan.comparison_pack(prior, {}) == pack
    assert [r["run"] for r in json.loads(pack)["run_history"][:-1]] == ["older", "newer"]


def test_approved_snapshot_mutation_refuses_launch(tmp_path):
    workspace, context, folder = two_priors(tmp_path)
    review = cpos_launch.prepare(
        context, folder, workspace / "runs/review", config="sol-medium", cap="15"
    )
    ref = cpos_history.store_approved(
        workspace, review.directory, review.plan, hashlib.sha256(context.read_bytes()).hexdigest()
    )
    path = workspace / "comparison-approvals" / ref.partition(":")[2]
    assert b"# CP-1 for" not in path.read_bytes()
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="reviewed comparison changed"):
        cpos_launch.prepare(
            context,
            folder,
            workspace / "runs/launch",
            config="sol-medium",
            cap="15",
            approved_history=ref,
        )
    assert not (workspace / "runs/launch/workflow.json").exists()


def test_26_runs_charge_the_packed_25_and_publish_an_overflow(tmp_path, monkeypatch):
    workspace = tmp_path / "ws"
    for i in range(1, 27):
        make_run(
            workspace,
            f"prior-{i:02d}",
            as_of=f"2024-12-{i:02d}",
            pathway=PATHWAY,
            answers={
                "CP-1": handoff("CP-1", "Credit holds.", "- " + "historical qualification " * 500)
            }
            if i < 26
            else {},
        )
    context, folder = snapshot_context(tmp_path)
    charged = []
    original = cpos_launch._cp8_request_bytes

    def measure(instructions, ordered, earlier, pack_bytes):
        total = original(instructions, ordered, earlier, pack_bytes)
        charged.append((total, pack_bytes, original(instructions, ordered, earlier, 0)))
        return total

    monkeypatch.setattr(cpos_launch, "_cp8_request_bytes", measure)
    launch = cpos_launch.prepare(
        context, folder, workspace / "runs/current", config="opus-medium", cap="20"
    )
    assert [pin.folder for pin in launch.plan.prior_runs] == [
        f"prior-{i:02d}" for i in range(2, 27)
    ]
    assert launch.plan.overflow_count == 1
    total, pack_size, without_pack = charged[0]
    assert total - without_pack == pack_size and pack_size > 100_000
    assert launch.hold >= handoff_reservation_usd(
        "opus-medium", total, cpos_launch.output_limit("opus-medium")
    )
    cap = "3"
    assert (
        handoff_reservation_usd(
            "opus-medium", without_pack, cpos_launch.output_limit("opus-medium")
        )
        < 3
    )
    smaller = cpos_launch.prepare(
        context, folder, workspace / "runs/smaller", config="opus-medium", cap=cap
    )
    assert "CP-8" not in smaller.ordered
    assert "over the cap" in smaller.changes


def test_legacy_manifest_rebuilds_a_pair_pack(tmp_path):
    workspace, context, folder = two_priors(tmp_path)
    fresh = cpos_launch.prepare(
        context, folder, workspace / "runs/legacy", config="sol-medium", cap="15", prior="older"
    )
    doc = json.loads(fresh.manifest.read_bytes())
    del doc["prior_runs"]
    legacy = HandoffPlan.model_validate_json(json.dumps(doc))
    assert "prior_runs" not in json.loads(legacy.model_dump_json())
    sources = {
        name: (fresh.directory / name).read_bytes()
        for name in legacy.sources
        if name.startswith("prior/")
    }
    pack = json.loads(legacy.comparison_pack(sources, {}))
    assert pack["schema"] == "cpos-changes/3" and "run_history" not in pack


def test_assembled_pack_over_context_is_refused_before_any_call(tmp_path):
    from dataclasses import replace
    from decimal import Decimal

    from test_handoff_loop import Adapter, check, task

    from deploy_workflow.model.handoff import HandoffExecutor
    from deploy_workflow.model.pricing import ContextTooLong, handoff_largest_request_bytes
    from deploy_workflow.owners.cpos import _cp8_unaccepted

    adapter = Adapter()
    loop = HandoffExecutor(tmp_path / "live", adapter=adapter, cap_usd=Decimal(15), check=check)
    largest = handoff_largest_request_bytes(adapter.config_id)
    assert largest is not None
    measured = replace(
        task(),
        module_id="CP-8",
        sources={"changes.json": b" " * largest},
        first_turn_source="changes.json",
    )
    with pytest.raises(ContextTooLong) as caught:
        loop(measured)
    assert _cp8_unaccepted(caught.value)
    assert adapter.requests == []


def test_history_rejects_mismatched_original_identity_and_immediate_source_pin(tmp_path):
    workspace, context, folder = two_priors(tmp_path)
    clear = cpos_launch.prepare(
        context, folder, workspace / "runs/current", config="sol-medium", cap="15"
    )
    doc = json.loads(clear.manifest.read_bytes())
    doc["prior_runs"][0]["snapshot"]["summary"]["run"] = "somebody-else"
    with pytest.raises(ValueError, match="snapshot does not name"):
        HandoffPlan.model_validate_json(json.dumps(doc))
    doc = json.loads(clear.manifest.read_bytes())
    doc["sources"]["prior/CP-1.md"]["sha256"] = "0" * 64
    with pytest.raises(ValueError, match="immediate handoff differs"):
        HandoffPlan.model_validate_json(json.dumps(doc))
    doc = json.loads(clear.manifest.read_bytes())
    doc["run"]["case_kind"] = "private"
    with pytest.raises(ValueError, match="outside the requested comparison scope"):
        HandoffPlan.model_validate_json(json.dumps(doc))
