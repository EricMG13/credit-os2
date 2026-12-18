"""Frozen CP-8 launch, approval, cap and resume examples using offline source folders."""

import hashlib
import json
import shutil
from decimal import Decimal

import pytest
from library_fixtures import make_custom_run, make_run
from test_changes import PATHWAY, handoff, snapshot_context, two_priors
from test_cpos_launch import context_file, issuer_folder
from test_run_start_submissions import answers_for, layout, summary, upload_issuer

from deploy_workflow.inbox import runs
from deploy_workflow.model.pricing import handoff_reservation_usd
from deploy_workflow.owners import cpos_history, cpos_launch
from deploy_workflow.owners.cpos import HandoffPlan
from deploy_workflow.owners.cpos_launch_prompts import CP8_TRAJECTORY_BLOCK
from deploy_workflow.run_start import submissions

__all__ = ["layout"]  # the fixture, shared with the run start tests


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
    # Folder names run opposite to the as-of dates (day d is folder prior-(27-d)), so only the
    # as-of date, not the folder name, puts these runs in chronological order.
    for day in range(1, 27):
        make_run(
            workspace,
            f"prior-{27 - day:02d}",
            as_of=f"2024-12-{day:02d}",
            pathway=PATHWAY,
            answers={
                "CP-1": handoff("CP-1", "Credit holds.", "- " + "historical qualification " * 500)
            }
            if day < 26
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
    # The 25 latest by as-of (days 2..26), oldest first: folders prior-25 down to prior-01.
    # Day 1 (folder prior-26) is the overflow.
    assert [pin.folder for pin in launch.plan.prior_runs] == [
        f"prior-{n:02d}" for n in range(25, 0, -1)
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


def sol(context, folder, out, **kwargs):
    return cpos_launch.prepare(context, folder, out, config="sol-medium", cap="15", **kwargs)


def pre_history(monkeypatch):
    """The launcher as it planned before this change: one immediate prior and no frozen history."""
    selected = cpos_history.selected

    def pair(found, overflow, note):
        return selected(found[-1:], 0, note).model_copy(update={"runs": ()})

    monkeypatch.setattr(cpos_history, "selected", pair)


def test_cp8_is_sent_the_longitudinal_and_figure_instructions_for_a_history_pack(tmp_path):
    workspace, context, folder = two_priors(tmp_path)
    prepared = sol(context, folder, workspace / "runs/current")
    sent = (prepared.directory / prepared.plan.instructions["CP-8"].path).read_text()
    assert CP8_TRAJECTORY_BLOCK in sent
    for words in (
        "a sentence or register prose cell that opens `<name> is <figure>`",
        "must give the pack's value, unit and period or its difference",
        "Cite a historical figure only under that run's one dated Basis.",
    ):
        assert words in sent
    # The launcher's own block; the packaged CP-8 method text is not changed by this slice.
    assert "This run compares with an earlier run of the same issuer: " in sent
    sources = {
        name: (prepared.directory / name).read_bytes()
        for name in prepared.plan.sources
        if name.startswith("prior/")
    }
    assert json.loads(prepared.plan.comparison_pack(sources, {}))["schema"] == "cpos-changes/4"
    others = [m for m in prepared.ordered if m != "CP-8"]
    for module in others:
        text = (prepared.directory / prepared.plan.instructions[module].path).read_text()
        assert CP8_TRAJECTORY_BLOCK not in text


def test_a_run_finishing_after_launch_does_not_enter_the_resumed_run(tmp_path):
    workspace, context, folder = two_priors(tmp_path)
    launched = sol(context, folder, workspace / "runs/current")
    before = launched.manifest.read_bytes()
    make_run(workspace, "finished-later", as_of="2025-03-31", pathway=PATHWAY)
    resumed = sol(context, folder, launched.directory)
    assert resumed.manifest.read_bytes() == before
    assert [pin.folder for pin in resumed.plan.prior_runs] == ["older", "newer"]
    fresh = sol(context, folder, workspace / "runs/fresh")  # control: a new run does admit it
    assert "finished-later" in [pin.folder for pin in fresh.plan.prior_runs]


def test_a_changed_pinned_copy_refuses_the_resume(tmp_path):
    workspace, context, folder = two_priors(tmp_path)
    launched = sol(context, folder, workspace / "runs/current")
    (launched.directory / "prior/CP-1.md").write_bytes(b"changed")
    with pytest.raises(cpos_launch.LaunchRefused, match="pinned earlier handoff.*changed"):
        sol(context, folder, launched.directory)


@pytest.mark.parametrize("which", ["older", "newer"])
def test_a_changed_pinned_source_run_refuses_the_reviewed_launch(tmp_path, which):
    workspace, context, folder = two_priors(tmp_path)
    review = sol(context, folder, workspace / "runs/review")
    ref = cpos_history.store_approved(
        workspace, review.directory, review.plan, hashlib.sha256(context.read_bytes()).hexdigest()
    )
    workflow = workspace / "runs" / which / "workflow.json"
    workflow.write_bytes(workflow.read_bytes() + b" ")
    with pytest.raises(ValueError, match="reviewed earlier delivery changed or is missing"):
        sol(context, folder, workspace / "runs/launch", approved_history=ref)
    assert not (workspace / "runs/launch/workflow.json").exists()


def test_a_run_planned_before_history_resumes_and_reproduces_its_pair_pack(tmp_path, monkeypatch):
    workspace, context, folder = two_priors(tmp_path)
    with monkeypatch.context() as before_change:
        pre_history(before_change)
        old = sol(context, folder, workspace / "runs/current")
    manifest = old.manifest.read_bytes()
    assert "prior_runs" not in json.loads(manifest)
    sources = {
        name: (old.directory / name).read_bytes()
        for name in old.plan.sources
        if name.startswith("prior/")
    }
    pack = old.plan.comparison_pack(sources, {})
    resumed = sol(context, folder, old.directory)
    assert resumed.manifest.read_bytes() == manifest
    assert resumed.plan.comparison_pack(sources, {}) == pack
    assert json.loads(pack)["schema"] == "cpos-changes/3"
    sent = (resumed.directory / resumed.plan.instructions["CP-8"].path).read_text()
    assert CP8_TRAJECTORY_BLOCK not in sent
    # The resume review stores the same legacy choice and the reviewed launch rebuilds it.
    ref = cpos_history.store_approved(
        workspace, resumed.directory, resumed.plan, hashlib.sha256(context.read_bytes()).hexdigest()
    )
    again = sol(context, folder, workspace / "runs/again", approved_history=ref)
    assert again.manifest.read_bytes() == manifest


def test_a_custom_history_admits_only_custom_runs_of_the_same_completed_modules(tmp_path):
    workspace = tmp_path / "ws"
    chosen = ("CP-0", "CP-1", "CP-1A", "CP-2")  # what the registry completes CP-2 to
    make_custom_run(workspace, "same-a", chosen, as_of="2024-09-30")
    make_custom_run(workspace, "same-b", chosen, as_of="2024-12-31")
    make_custom_run(workspace, "fewer", ("CP-0", "CP-1"), as_of="2024-10-31")
    make_custom_run(workspace, "more", (*chosen, "CP-4"), as_of="2024-11-15")
    make_run(workspace, "preset", as_of="2024-11-30", modules=chosen)
    prepared = cpos_launch.prepare(
        context_file(tmp_path, "custom"),
        issuer_folder(tmp_path),
        workspace / "runs/current",
        config="copilot-sol-medium",
        cap=None,
        modules=("CP-2",),
    )
    assert [pin.folder for pin in prepared.plan.prior_runs] == ["same-a", "same-b"]


def test_a_pair_comparison_holds_cp8_to_the_runs_own_cap(tmp_path, monkeypatch):
    """With no frozen history, CP-8's hold is compared with the cap the run records (a custom
    run's computed one), not with the custom pathway's ceiling."""
    workspace = tmp_path / "ws"
    chosen = ("CP-0", "CP-1", "CP-1A", "CP-2")
    make_custom_run(workspace, "same-a", chosen, as_of="2024-09-30")
    pre_history(monkeypatch)
    context, folder = context_file(tmp_path, "custom"), issuer_folder(tmp_path)

    def custom(out):
        return cpos_launch.prepare(
            context,
            folder,
            workspace / "runs" / out,
            config="copilot-sol-medium",
            cap=None,
            modules=("CP-2",),
        )

    control = custom("control")  # CP-8 planned: the cap a run that holds CP-8 records
    assert "CP-8" in control.ordered and control.plan.provider_cap_usd < 40
    # The only caller in the launcher is CP-8's hold: USD 40 is under 50 and over the run's cap.
    monkeypatch.setattr(cpos_launch, "handoff_reservation_usd", lambda *_: Decimal(40))
    prepared = custom("current")
    assert "CP-8" not in prepared.ordered
    assert (
        f"would hold up to USD 40.00, over the cap USD {control.plan.provider_cap_usd};"
        in prepared.changes
    )


@pytest.mark.parametrize("failure", [ValueError, ArithmeticError])
def test_a_pack_that_cannot_be_projected_leaves_cp8_out_or_refuses_a_frozen_run(
    tmp_path, monkeypatch, caplog, failure
):
    workspace, context, folder = two_priors(tmp_path)
    reviewed = sol(context, folder, workspace / "runs/review")
    ref = cpos_history.store_approved(
        workspace,
        reviewed.directory,
        reviewed.plan,
        hashlib.sha256(context.read_bytes()).hexdigest(),
    )

    def builder(*_):
        def build(sources, handoffs):
            raise failure("a handoff is not readable")

        return build

    monkeypatch.setattr(cpos_history, "comparison_builder", builder)
    planned = sol(context, folder, workspace / "runs/current")
    assert "CP-8" not in planned.ordered and planned.plan.prior is None
    assert planned.plan.changes_note == (
        "changes: not compared: the comparison pack could not be built "
        "(a handoff is not readable); the run is planned without CP-8"
    )
    assert "a handoff is not readable" in caplog.text
    for kwargs, out in (
        ({"approved_history": ref}, workspace / "runs/approved"),
        ({}, reviewed.directory),  # a held manifest
    ):
        with pytest.raises(cpos_launch.LaunchRefused, match="pack could not be built"):
            sol(context, folder, out, **kwargs)
    assert not (workspace / "runs/approved/workflow.json").exists()


def test_a_summary_whose_pinned_copy_changed_is_refused_without_server_paths(
    layout, tmp_path, monkeypatch
):
    sid, _ = upload_issuer(layout, tmp_path)
    make_run(layout.engine, "prior-1", as_of="2024-12-31", pathway="covenant_refinancing")
    original = submissions.prepare

    def tamper(*args, **kwargs):
        prepared = original(*args, **kwargs)
        (prepared.directory / "prior/CP-1.md").write_bytes(b"changed")
        return prepared

    monkeypatch.setattr(submissions, "prepare", tamper)
    result = summary(layout, sid, answers_for(tmp_path))
    assert set(result) == {"error"}
    assert "pinned earlier handoff prior/CP-1.md changed" in result["error"]
    assert str(layout.root) not in result["error"]
    assert str(layout.root.resolve()) not in result["error"]
    assert submissions.issued(layout, sid) == ""


def test_a_resume_whose_pinned_copy_changed_is_refused_without_server_paths(layout, tmp_path):
    make_run(layout.engine, "prior-1", as_of="2024-12-31", pathway="covenant_refinancing")
    rid = "0123456789abcdef0123456789abcdef"
    drop = layout.drops / rid
    shutil.copytree(issuer_folder(tmp_path), drop)
    shutil.copy(context_file(tmp_path), drop / "context.json")
    old = sol(drop / "context.json", drop, layout.runs / rid)
    (old.directory / "prior/CP-1.md").write_bytes(b"changed")
    record = runs.Record(
        rid,
        "covenant_refinancing",
        "Synthetic",
        "failed",
        "2025-04-01T00:00:00Z",
        model="gpt",
        effort="balanced",
        cap="15",
        preset_modules=old.ordered,
    )
    with pytest.raises(submissions.Refused, match="pinned earlier handoff") as caught:
        submissions._prepare_resume_candidate(layout, tmp_path / "work", drop, record)
    assert str(layout.root) not in str(caught.value)
    assert str(layout.root.resolve()) not in str(caught.value)
