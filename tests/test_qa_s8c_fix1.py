"""S8c fix 1 (S8-R11): the scope names a writer only for the execution the delivery records.

A run whose delivered execution is `synthetic` made no model call, so its scope must not name the
config's model (E-DL-08b: the one rule the app, the Library and the workbook share)."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from test_cpos_launch import RULING, answer, covenant_answer, prepare_routes, provider  # noqa: F401
from test_cpos_launch import launch as live_argv
from test_cpos_launch_host import host_argv
from test_qa_s8a_scope_writer import MODULE_ID, written_by

from deploy_workflow.handoff_delivery import HandoffInput
from deploy_workflow.owners import cpos
from deploy_workflow.owners.cpos_launch import checker, main, prepare, run_live_handoffs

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


def test_scope_follows_replayed_handoffs(tmp_path, provider):  # noqa: F811
    argv = live_argv(tmp_path, "--live", "--ruling", str(RULING))
    routes = prepare_routes(tmp_path, "sol-medium", modules=None)
    provider.answer = lambda context: covenant_answer(context, routes)
    assert main(argv) == 0
    origin = previous = tmp_path / "out"
    plan = cpos.HandoffPlan.model_validate_json((origin / "workflow.json").read_bytes())
    for index in range(2):
        replay = tmp_path / f"replay-{index}"
        replay.mkdir()

        def pin(path, base=replay):
            return {"path": os.path.relpath(path, base), "sha256": cpos._sha(path.read_bytes())}

        completion = json.loads(next(previous.glob("completed-*.json")).read_text())
        asked = next(previous.glob("requests/CP-0/*/1.request.json"))
        request = json.loads(asked.read_text())
        retained = cpos.RetainedHandoff(
            **pin(previous / completion["modules"]["CP-0"]),
            source_hashes=request["sources"],
            upstream=request["handoffs"],
            origin_request=pin(asked),
            review=pin(asked.with_name("1.review.json")),
            signal_authority=pin(asked.with_name("1.signal_authority.json")),
        )
        manifest = replay / "workflow.json"
        manifest.write_text(
            plan.model_copy(
                update={
                    "instructions": {
                        m: HandoffInput(**pin(origin / item.path))
                        for m, item in plan.instructions.items()
                    },
                    "retained_handoffs": {"CP-0": retained},
                }
            ).model_dump_json()
        )
        run_live_handoffs(
            manifest,
            replay,
            ruling=RULING,
            check=checker(plan.layout),
            max_turns=4,
            max_output_tokens=4096,
            effort_by_module={"CP-1": "high"},
        )
        previous = replay
        groups = written_by(receipt(previous)["scope"])
        assert ("gpt-6.1-sol · medium (replayed)", ["CP-0"]) in groups
        assert ("gpt-6.1-sol · high", ["CP-1"]) in groups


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
    snapshot = json.loads(
        (tmp_path / "library/data.js")
        .read_text()
        .removeprefix("window.CREDIT_OS_DATA=")
        .removesuffix(";\n")
    )
    assert snapshot["workspace"]["models"] == []
    assert snapshot["workspace"]["runs"]["case"]["scope"] == receipt(run)["scope"]
