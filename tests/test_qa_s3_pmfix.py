"""D808 replay preflight and resume regressions."""

import json
from pathlib import Path
from shutil import copytree

import pytest
import test_qa_s3_replay as replay_fixtures
from test_cp8_comparison import ALL_DIMENSIONS, answer
from test_cpos_launch import RULING
from test_qa_s3_fix1 import _retained, _rewrite_origin
from test_qa_s3_rc import _replay, _unexpected_execution
from test_qa_s3_replay import _delivery_manifest, _manifest, _offline_replay, _write_pin

from deploy_workflow.changes import PACK_NAME
from deploy_workflow.owners import cpos, cpos_retained_origin
from deploy_workflow.owners.cpos_launch import checker

provider = replay_fixtures.provider
six_source_run = replay_fixtures.six_source_run


@pytest.mark.parametrize("spelling", ["1.request.json/.", "1.request.JSON"])
def test_origin_spelling_cannot_hide_unpinned_compaction(tmp_path, six_source_run, spelling):
    root, _, _, origins = six_source_run
    origin = _rewrite_origin(root, origins["CP-4"], f"bundle/{spelling.removesuffix('/.')}")
    origins["CP-4"] = origin.model_copy(update={"path": f"bundle/{spelling}"})
    _write_pin(root, "bundle/1.compaction.json", '{"tokens_before": 7}')
    out = tmp_path / "replayed"

    with pytest.raises(
        ValueError, match=r"^cpos_retained_compaction: CP-4: origin note not pinned$"
    ):
        _replay(six_source_run, out)
    assert not list(out.glob("requests/*/*/*.request.json"))


def test_relative_manifest_accepts_parent_relative_origin(tmp_path, six_source_run, monkeypatch):
    root, plan, pins, origins = six_source_run
    origin = origins["CP-4"]
    origins["CP-4"] = origin.model_copy(update={"path": f"../{root.name}/{origin.path}"})
    manifest = _manifest(root, _offline_replay(plan), _retained(pins, origins))
    monkeypatch.chdir(root)

    assert cpos.run_handoffs(
        Path(manifest.name),
        tmp_path / "replayed",
        execute=_unexpected_execution,
        check=checker(plan.layout),
    ).is_file()


def test_manifest_base_refuses_symlink_before_parent(tmp_path, six_source_run):
    root, plan, pins, origins = six_source_run
    manifest = _manifest(root, _offline_replay(plan), _retained(pins, origins))
    other = copytree(root, tmp_path / "other")
    (root / "link").symlink_to(other / "requests", target_is_directory=True)
    out = tmp_path / "replayed"

    with pytest.raises(
        ValueError, match=r"^cpos_retained_origin: CP-[0-9A-Z-]+: invalid request pin or JSON$"
    ):
        cpos.run_handoffs(
            root / "link" / ".." / manifest.name,
            out,
            execute=_unexpected_execution,
            check=checker(plan.layout),
        )
    assert not (out / "identity.json").exists()


@pytest.mark.parametrize("relative_manifest", [False, True], ids=["absolute", "parent-relative"])
def test_symlinked_origin_directory_refused_in_preflight(
    tmp_path, six_source_run, monkeypatch, relative_manifest
):
    root, plan, pins, origins = six_source_run
    origin = origins["CP-4"]
    (root / "linked").symlink_to(root / "requests", target_is_directory=True)
    path = f"linked/{origin.path.removeprefix('requests/')}"
    if relative_manifest:
        path = f"../{root.name}/{path}"
    origins["CP-4"] = origin.model_copy(update={"path": path})
    manifest = _manifest(root, _offline_replay(plan), _retained(pins, origins))
    if relative_manifest:
        monkeypatch.chdir(root)
        manifest = Path(manifest.name)
    out = tmp_path / "replayed"

    with pytest.raises(
        ValueError, match=r"^cpos_retained_origin: CP-4: invalid request pin or JSON$"
    ):
        cpos.run_handoffs(manifest, out, execute=_unexpected_execution, check=checker(plan.layout))
    assert not out.exists()


def test_cp8_preflight_filters_changes_on_both_sides(tmp_path):
    filing = _write_pin(tmp_path, "filing.txt", "Net debt was $10 million.")
    changes = _write_pin(tmp_path, PACK_NAME, '{"issuer_changes": "None stated"}')
    sources = {"filing.txt": filing, PACK_NAME: changes}
    hashes = {name: pin.sha256 for name, pin in sources.items()}
    reply = _write_pin(tmp_path, "CP-8.md", answer(ALL_DIMENSIONS).decode())
    origin = _write_pin(
        tmp_path,
        "origin/1.request.json",
        json.dumps({"module_id": "CP-8", "sources": hashes, "handoffs": {}}),
    )
    retained = {
        "CP-8": cpos.RetainedHandoff(
            **reply.model_dump(), source_hashes=hashes, upstream={}, origin_request=origin
        )
    }

    def preflight(source_pins):
        return cpos_retained_origin.verify_origins(
            tmp_path, source_pins, retained, cpos._read_verified_pin
        )

    assert preflight(sources) == {"CP-8": hashes}
    updated = _write_pin(tmp_path, "updated.txt", "Net debt was $11 million.")
    with pytest.raises(ValueError, match=r"^cpos_retained_sources: CP-8: filing\.txt$"):
        preflight({**sources, "filing.txt": updated})
    with pytest.raises(ValueError, match=r"^cpos_retained_sources: CP-8: changes\.json$"):
        cpos_retained_origin.verify_dispatch_sources(
            "CP-8",
            hashes,
            {"filing.txt": b"Net debt was $10 million.", PACK_NAME: b'{"prior": []}'},
        )


def test_live_replay_refuses_unpinned_note_before_executor_state(tmp_path, six_source_run):
    root, plan, pins, origins = six_source_run
    (root / origins["CP-4"].path).with_name("1.compaction.json").write_bytes(
        b'{"tokens_before": 7}'
    )
    manifest = _manifest(root, plan, _retained(pins, origins))
    out = tmp_path / "replayed"

    with pytest.raises(
        ValueError, match=r"^cpos_retained_compaction: CP-4: origin note not pinned$"
    ):
        cpos.run_live_handoffs(manifest, out, ruling=RULING, check=checker(plan.layout))
    assert not (out / "identity.json").exists()
    assert not (out / "live").exists()


class ReplayStopped(Exception):
    """Stop once CP-4's first response is durable."""


@pytest.mark.parametrize(
    ("first_body", "revised_body"),
    [
        ('{"tokens_before": 7}', '{"tokens_before": 9}'),
        (None, '{"tokens_before": 7}'),
        ('{"tokens_before": 7}', None),
        ('{"tokens_before": 7}', '{"tokens_before": 7}\n'),
        ('{"tokens_before": 7}', '{"tokens_before": 7}'),
    ],
    ids=["changed", "added", "removed", "reformatted", "identical"],
)
def test_resume_requires_same_compaction_bytes(tmp_path, six_source_run, first_body, revised_body):
    root, plan, pins, origins = six_source_run
    out = tmp_path / "replayed"

    def stop_after_cp4(task, _raw):
        if task.module_id == "CP-4":
            raise ReplayStopped

    def launch(body, filename, *, on_handoff=None):
        retained = _retained(pins, origins)
        if body is not None:
            pin = _write_pin(root, f"bundle/{filename}.compaction.json", body)
            retained["CP-4"]["compaction"] = pin.model_dump(mode="json")
        manifest = _manifest(root, _offline_replay(plan), retained)
        return cpos.run_handoffs(
            manifest,
            out,
            execute=_unexpected_execution,
            check=checker(plan.layout),
            on_handoff=on_handoff,
        )

    with pytest.raises(ReplayStopped):
        launch(first_body, "first", on_handoff=stop_after_cp4)
    if first_body == revised_body:
        assert launch(revised_body, "revised").is_file()
        assert json.loads(_delivery_manifest(out).read_bytes())["module_compaction"] == {"CP-4": 7}
    else:
        with pytest.raises(ValueError, match=r"^cpos_input_changed: CP-4 compaction$"):
            launch(revised_body, "revised")
        assert not list(out.glob("completed-*.json"))


def test_pinned_zero_compaction_tokens_are_delivered(tmp_path, six_source_run):
    root, _, _, _ = six_source_run
    pin = _write_pin(root, "bundle/CP-4.compaction.json", '{"tokens_before": 0}')
    out = tmp_path / "replayed"

    _replay(six_source_run, out, compaction=pin)

    assert json.loads(_delivery_manifest(out).read_bytes())["module_compaction"] == {"CP-4": 0}


def test_pinned_negative_compaction_tokens_are_refused(tmp_path, six_source_run):
    root, _, _, _ = six_source_run
    pin = _write_pin(root, "bundle/CP-4.compaction.json", '{"tokens_before": -1}')
    out = tmp_path / "replayed"

    with pytest.raises(ValueError, match=r"^cpos_retained_compaction: CP-4: invalid note$"):
        _replay(six_source_run, out, compaction=pin)
    assert not list(out.glob("requests/CP-4/*/*.request.json"))


@pytest.mark.parametrize(
    "spelling", ["bundle/missing/../1.request.json", "bundle/1.request.json/x/.."]
)
def test_m1_dotdot_cannot_hide_unpinned_note(tmp_path, six_source_run, spelling):
    root, _, _, origins = six_source_run
    origin = _rewrite_origin(root, origins["CP-4"], "bundle/1.request.json")
    origins["CP-4"] = origin.model_copy(update={"path": spelling})
    _write_pin(root, "bundle/1.compaction.json", '{"tokens_before": 7}')
    out = tmp_path / "replayed"

    with pytest.raises(
        ValueError, match=r"^cpos_retained_compaction: CP-4: origin note not pinned$"
    ):
        _replay(six_source_run, out)
    assert not list(out.glob("requests/*/*/*.request.json"))


def test_m2_parent_manifest_base_accepts_origin(tmp_path, six_source_run, monkeypatch):
    root, plan, pins, origins = six_source_run
    origin = origins["CP-4"]
    origins["CP-4"] = origin.model_copy(update={"path": f"../{root.name}/{origin.path}"})
    manifest = _manifest(root, _offline_replay(plan), _retained(pins, origins))
    monkeypatch.chdir(root / "requests")

    assert cpos.run_handoffs(
        Path("..") / manifest.name,
        tmp_path / "replayed",
        execute=_unexpected_execution,
        check=checker(plan.layout),
    ).is_file()


def test_l3_note_mismatch_refused_before_request_recreated(tmp_path, six_source_run):
    root, plan, pins, origins = six_source_run
    out = tmp_path / "replayed"

    def stop_after_cp4(task, _raw):
        if task.module_id == "CP-4":
            raise ReplayStopped

    def launch(body, name, *, on_handoff=None):
        retained = _retained(pins, origins)
        pin = _write_pin(root, f"bundle/{name}.compaction.json", body)
        retained["CP-4"]["compaction"] = pin.model_dump(mode="json")
        manifest = _manifest(root, _offline_replay(plan), retained)
        return cpos.run_handoffs(
            manifest,
            out,
            execute=_unexpected_execution,
            check=checker(plan.layout),
            on_handoff=on_handoff,
        )

    with pytest.raises(ReplayStopped):
        launch('{"tokens_before": 7}', "first", on_handoff=stop_after_cp4)
    [request] = list(out.glob("requests/CP-4/*/1.request.json"))
    request.unlink()
    with pytest.raises(ValueError, match=r"^cpos_input_changed: CP-4 compaction$"):
        launch('{"tokens_before": 9}', "revised")
    assert not request.exists()
