"""S8c fix 1 (S8-R11): the scope names a writer only for the execution the delivery records.

A run whose delivered execution is `synthetic` made no model call, so its scope must not name the
config's model (E-DL-08b: the one rule the app, the Library and the workbook share)."""

from __future__ import annotations

import json
import os
import shutil
from contextlib import closing
from decimal import Decimal
from pathlib import Path

import pytest
from test_cpos_launch import (  # noqa: F401
    RULING,
    answer,
    covenant_answer,
    prepare_routes,
    provider,
    published_models,
)
from test_cpos_launch import launch as live_argv
from test_cpos_launch_host import host_argv
from test_qa_s8a_scope_writer import MODULE_ID, written_by

from deploy_vii.contracts import PATHWAY_CAP_USD
from deploy_workflow.credit_os import library_store
from deploy_workflow.handoff_delivery import HandoffInput
from deploy_workflow.owners import cpos
from deploy_workflow.owners.cpos_launch import checker, main, prepare, run_live_handoffs
from deploy_workflow.run_start.submissions import _read_staged_handoff, _stage_accepted_handoffs

SYNTHETIC = "synthetic test content (no model call)"


def test_a_synthetic_run_does_not_name_the_configs_model(
    tmp_path: Path,
    provider,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real = cpos._delivered_execution
    monkeypatch.setattr(
        cpos,
        "_delivered_execution",
        lambda d, r, e: {m: "synthetic" for m in real(d, r, e)},
    )
    argv = live_argv(tmp_path, "--live", "--ruling", str(RULING))
    routes = prepare_routes(tmp_path, "sol-medium", modules=None)
    provider.answer = lambda context: covenant_answer(context, routes)
    assert main(argv) == 0
    receipt = next((tmp_path / "out/deliveries").glob("*/delivery.json"))
    scope = json.loads(receipt.read_text())["scope"]
    assert "gpt-6.1-sol" not in scope
    groups = written_by(scope)
    assert [w for w, _ in groups] == [SYNTHETIC]
    assert all(MODULE_ID.fullmatch(m) for m in groups[0][1])


def receipt(run):
    return json.loads(next(run.glob("deliveries/*/delivery.json")).read_text())


@pytest.mark.parametrize("flags", [("--high-modules", "CP-4"), ("--balanced",)])
def test_scope_uses_the_effort_actually_sent(tmp_path, provider, flags):  # noqa: F811
    argv = live_argv(tmp_path, "--modules", "CP-4", "--live", "--ruling", str(RULING), *flags)
    routes = prepare_routes(tmp_path, "sol-medium")
    provider.answer = lambda context: answer(context, routes)
    assert main(argv) == 0
    run = tmp_path / "out"
    assert ("gpt-6.1-sol · high", ["CP-4"]) in written_by(receipt(run)["scope"])
    assert "writer" not in json.loads((run / "workflow.json").read_text())


def _writer_case(tmp_path, adapter, origin):
    argv = live_argv(tmp_path, "--live", "--ruling", str(RULING))
    argv[argv.index("--out") + 1] = str(origin)
    routes = prepare_routes(tmp_path, "sol-medium", modules=None)
    adapter.answer = lambda context: covenant_answer(context, routes)
    assert main(argv) == 0
    return cpos.HandoffPlan.model_validate_json((origin / "workflow.json").read_bytes())


def _pin(path, base):
    return {"path": os.path.relpath(path, base), "sha256": cpos._sha(path.read_bytes())}


def _continue_run(folder, origin, plan, **changes):
    manifest = folder / "workflow.json"
    manifest.write_text(
        plan.model_copy(
            update={
                "instructions": {
                    m: HandoffInput(**_pin(origin / item.path, folder))
                    for m, item in plan.instructions.items()
                },
                **changes,
            }
        ).model_dump_json()
    )
    if changes.get("execution") == "synthetic":
        modules = json.loads(next(origin.glob("completed-*.json")).read_text())["modules"]
        cpos.run_handoffs(
            manifest,
            folder,
            execute=lambda task: (origin / modules[task.module_id]).read_bytes(),
            check=checker(plan.layout),
        )
    else:
        run_live_handoffs(
            manifest,
            folder,
            ruling=RULING,
            check=checker(plan.layout),
            max_turns=4,
            max_output_tokens=4096,
            effort_by_module={"CP-1": "high"},
        )
    return {m: w for w, modules in written_by(receipt(folder)["scope"]) for m in modules}


@pytest.mark.parametrize(("depth", "legacy_over_cap"), [(1, False), (2, False), (1, True)])
def test_scope_follows_inbox_resume(tmp_path, provider, depth, legacy_over_cap):  # noqa: F811
    runs = tmp_path / "engine/runs"
    state = runs.parent / "state"
    state.mkdir(parents=True)
    origin = previous = runs / "a"
    plan = _writer_case(tmp_path, provider, origin)
    if legacy_over_cap:
        old_manifest = origin / "workflow.json"
        old_plan = json.loads(old_manifest.read_text())
        old_plan["provider_cap_usd"] = str(PATHWAY_CAP_USD[plan.run.pathway] + 1)
        old_manifest.write_text(json.dumps(old_plan))
    (state / "a.json").write_text('{"id":"a"}')
    for index in range(depth):
        resumed = runs / f"resume-{index}"
        modules = ("CP-0", "CP-1") if index else ("CP-0",)
        accepted = tuple(_read_staged_handoff(previous / "requests", m)[0] for m in modules)
        _stage_accepted_handoffs(resumed, accepted)
        record = {"id": resumed.name, "resumed_from": previous.name}
        (state / f"{resumed.name}.json").write_text(json.dumps(record))
        writers = _continue_run(resumed, origin, plan)
        previous = resumed
    assert (writers["CP-0"], writers["CP-1"]) == (
        "gpt-6.1-sol · medium",
        "gpt-6.1-sol · high",
    )


@pytest.mark.parametrize(
    ("case", "expected"),
    [
        ("chain", "gpt-6.1-sol · medium (replayed)"),
        ("hop-2-link", "writer not recorded (replayed)"),
        ("local-copy", "gpt-6.1-sol · medium (replayed)"),
        ("unrelated-parent", "writer not recorded (replayed)"),
        ("synthetic", "gpt-6.1-sol · medium (replayed)"),
    ],
)
def test_scope_follows_replayed_handoffs(tmp_path, provider, case, expected):  # noqa: F811
    origin = previous = tmp_path / "out"
    plan = _writer_case(tmp_path, provider, origin)
    count = 1 if case in {"local-copy", "unrelated-parent"} else 2
    for index in range(count):
        replay = tmp_path / f"replay-{index}"
        replay.mkdir()
        completion = json.loads(next(previous.glob("completed-*.json")).read_text())
        asked = next(previous.glob("requests/CP-0/*/1.request.json"))
        request = json.loads(asked.read_text())
        response = previous / completion["modules"]["CP-0"]
        if case == "local-copy":
            response = Path(shutil.copyfile(response, replay / "copied.md"))
        if case == "unrelated-parent":
            archive = previous / "archive"
            shutil.copytree(asked.parent, archive)
            asked, response = archive / asked.name, archive / response.name
        retained = cpos.RetainedHandoff(
            **_pin(response, replay),
            source_hashes=request["sources"],
            upstream=request["handoffs"],
            origin_request=_pin(asked, replay),
            review=_pin(asked.with_name("1.review.json"), replay),
            signal_authority=_pin(asked.with_name("1.signal_authority.json"), replay),
        )
        changes = (
            {"execution": "synthetic", "provider_cap_usd": Decimal(0)}
            if (case == "synthetic" and not index)
            else {}
        )
        if case == "hop-2-link" and index:
            moved = origin.rename(tmp_path / "moved")
            origin.symlink_to(moved, target_is_directory=True)
        writers = _continue_run(
            replay, origin, plan, retained_handoffs={"CP-0": retained}, **changes
        )
        previous = replay
        assert writers["CP-1"] == (SYNTHETIC if changes else "gpt-6.1-sol · high")
    assert writers["CP-0"] == expected


@pytest.mark.parametrize("declaration", [None, "Codex Sol"])
def test_host_relaunch_preserves_the_manifest(tmp_path, capsys, declaration):
    argv = host_argv(tmp_path, "--modules", "layer1-cp2", "--no-library")
    flag = ["--host-writer", declaration] if declaration else []
    assert main(argv + flag) == 3
    manifest = tmp_path / "out/workflow.json"
    held = json.loads(manifest.read_text())
    if declaration is None:
        held.pop("writer", None)
        manifest.write_text(json.dumps(held, ensure_ascii=False, indent=2))
    else:
        assert held["writer"] == declaration
    before = manifest.read_bytes()
    assert main(argv) == 3
    assert manifest.read_bytes() == before
    assert main(argv + ["--host-writer", "Different Sol"]) == 2
    assert "--host-writer" in capsys.readouterr().err
    assert manifest.read_bytes() == before


@pytest.mark.parametrize(
    "name", ["", " ", "x" * 121, "Sol\nLuna", "Sol; Luna", "Sol (host)", "Sol\t"]
)
def test_host_writer_rejected_before_prepare_writes(tmp_path, capsys, name):
    argv = host_argv(tmp_path, "--modules", "layer1-cp2", "--no-library")
    assert main(argv + ["--host-writer", name]) == 2
    assert "--host-writer" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize(("config", "name"), [("host", "Sol(1)"), ("sol-medium", "Sol")])
def test_direct_prepare_checks_host_writer(tmp_path, config, name):
    argv = host_argv(tmp_path)
    with pytest.raises(ValueError, match="--host-writer"):
        prepare(
            argv[1],
            argv[3],
            argv[9],
            config=config,
            cap=None if config == "host" else "15",
            host_writer=name,
        )
    assert not (tmp_path / "out").exists()


def test_verified_delivery_scope_reaches_snapshot_without_forecast(tmp_path, provider):  # noqa: F811
    argv = live_argv(tmp_path, "--live", "--ruling", str(RULING))
    run = tmp_path / "runs/case"
    argv[argv.index("--out") + 1] = str(run)
    routes = prepare_routes(tmp_path, "sol-medium", modules=None)
    provider.answer = lambda context: covenant_answer(context, routes)
    assert main(argv) == 0
    with closing(library_store.open_db(tmp_path / "library", immutable=True)) as db:
        payload = library_store.get_run_payload(db, "case")
    assert payload is not None
    assert published_models(tmp_path)["workspace"]["models"] == []
    assert payload["run"]["scope"] == receipt(run)["scope"]
