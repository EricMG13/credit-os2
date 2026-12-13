"""Regression checks for the S3 replay review rulings."""

import hashlib
import json
from decimal import Decimal

import pytest
import test_qa_s3_replay as replay_fixtures
from test_cpos_launch import REVIEW_CP4, RULING
from test_qa_s3_replay import (
    _delivery_manifest,
    _manifest,
    _offline_replay,
    _with_origin,
    _write_pin,
)

from deploy_workflow.handoff_delivery import HandoffInput
from deploy_workflow.owners import cpos
from deploy_workflow.owners.cpos_launch import checker
from deploy_workflow.owners.cpos_launch_review import _review_lines
from deploy_workflow.run_events import read_events

provider = replay_fixtures.provider
six_source_run = replay_fixtures.six_source_run


def _unexpected_execution(task):
    pytest.fail(f"replay called the executor for {task.module_id}")


def _retained(pins, origins):
    return {module: _with_origin(pin, origins[module]) for module, pin in pins.items()}


def _rewrite_origin(root, pin, filename, **changes):
    asked = json.loads((root / pin.path).read_bytes())
    return _write_pin(root, filename, json.dumps({**asked, **changes}))


def test_d787_refuses_same_module_origin_with_different_handoffs(tmp_path, six_source_run):
    root, plan, pins, origins = six_source_run
    origins["CP-1"] = _rewrite_origin(
        root,
        origins["CP-1"],
        "other-run/1.request.json",
        handoffs={"CP-0": pins["CP-4"].sha256},
    )
    manifest = _manifest(root, _offline_replay(plan), _retained(pins, origins))
    out = tmp_path / "replayed"

    with pytest.raises(ValueError, match=r"^cpos_retained_origin: CP-1: request handoffs differ$"):
        cpos.run_handoffs(manifest, out, execute=_unexpected_execution, check=checker(plan.layout))
    assert not out.exists()


def test_replay_preserves_changes_json_as_an_ordinary_source(tmp_path, six_source_run):
    root, plan, pins, origins = six_source_run
    source = _write_pin(root, "ordinary/changes.json", '{"issuer_changes": "None stated"}')
    sources = {**plan.sources, "changes.json": source}
    plan = _offline_replay(plan).model_copy(update={"sources": sources})
    for module, origin in origins.items():
        origins[module] = _rewrite_origin(
            root,
            origin,
            f"with-changes/{module}/1.request.json",
            sources={name: pin.sha256 for name, pin in sources.items()},
        )
    manifest = _manifest(root, plan, _retained(pins, origins))

    assert cpos.run_handoffs(
        manifest, tmp_path / "replayed", execute=_unexpected_execution, check=checker(plan.layout)
    ).is_file()


def test_d786_response_manifest_refuses_an_answer_pinned_as_a_source(tmp_path, six_source_run):
    root, plan, pins, _ = six_source_run
    responses = root / "responses.json"
    answers = {module: {"path": pin.path, "sha256": pin.sha256} for module, pin in pins.items()}
    responses.write_text(json.dumps(answers), encoding="utf-8")
    sources = {**plan.sources, "market.md": HandoffInput.model_validate(answers["CP-4"])}
    plan = _offline_replay(plan).model_copy(update={"sources": sources})
    manifest = _manifest(root, plan, {})
    out = tmp_path / "replayed"

    with pytest.raises(ValueError, match=r"^cpos_retained_self_source: CP-4$"):
        cpos.replay_handoffs(manifest, out, responses)
    assert not out.exists()


@pytest.mark.parametrize(
    ("kind", "expected"),
    [("regular", {"CP-4": 259070}), ("unreadable", {"CP-4": None}), ("symlink", None)],
)
def test_replay_preserves_origin_compaction(tmp_path, six_source_run, kind, expected):
    root, plan, pins, origins = six_source_run
    note = (root / origins["CP-4"].path).with_name("1.compaction.json")
    body = b"{not JSON" if kind == "unreadable" else b'{"tokens_before": 259070}\n'
    if kind == "symlink":
        target = note.with_name("outside-note.json")
        target.write_bytes(body)
        note.symlink_to(target)
    else:
        note.write_bytes(body)
    manifest = _manifest(root, _offline_replay(plan), _retained(pins, origins))
    out = tmp_path / "replayed"

    cpos.run_handoffs(
        manifest, out, execute=_unexpected_execution, check=checker(plan.layout), events=out
    )

    delivery = json.loads(_delivery_manifest(out).read_bytes())
    assert delivery.get("module_compaction") == expected
    accepted = [e for e in read_events(out / "events.jsonl") if e["event"] == "module_accepted"]
    flagged = [e["module"] for e in accepted if e.get("written_after_compaction")]
    assert flagged == ([] if expected is None else ["CP-4"])
    copied = list(out.glob("requests/*/*/*.compaction.json"))
    if expected is None:
        assert not copied and not _review_lines(out)
    else:
        assert len(copied) == 1 and copied[0].read_bytes() == body
        (line,) = _review_lines(out)
        if kind == "regular":
            assert line == REVIEW_CP4
        else:
            assert line.startswith("Review: CP-4 was written after GitHub Copilot summarised")


def test_attempt_refuses_missing_origin_before_writing(tmp_path, six_source_run):
    root, plan, pins, _ = six_source_run
    task = cpos.HandoffTask(
        run=plan.run,
        module_id="CP-0",
        instructions=b"",
        sources={},
        handoffs={},
        attempt=1,
        feedback=(),
    )
    pin = pins["CP-0"]
    ctx = cpos._AttemptCtx(
        retained=(root / pin.path).read_bytes(),
        retained_spec=pin,
        module_id="CP-0",
        manifest_dir=root,
    )
    folder = tmp_path / "attempt"
    folder.mkdir()

    with pytest.raises(ValueError, match=r"^cpos_retained_origin: CP-0$"):
        cpos._prepare_attempt_response(task, folder, _unexpected_execution, ctx, b"{}")
    assert not list(folder.iterdir())


def test_live_replay_missing_origin_leaves_no_run_state(tmp_path, provider, six_source_run):
    root, plan, pins, _ = six_source_run
    manifest = _manifest(root, plan, {"CP-0": pins["CP-0"].model_dump(mode="json")})
    out = tmp_path / "replayed"
    calls = list(provider.calls)

    with pytest.raises(ValueError, match=r"^cpos_retained_origin: CP-0$"):
        cpos.run_live_handoffs(manifest, out, ruling=RULING, check=checker(plan.layout))
    assert provider.calls == calls
    assert all(not (out / path).exists() for path in ("identity.json", "inputs", "live"))


def test_finished_host_run_with_originless_pins_returns_delivery(tmp_path, six_source_run):
    root, plan, pins, origins = six_source_run
    plan = plan.model_copy(update={"execution": "host-session", "provider_cap_usd": Decimal(0)})
    manifest = _manifest(root, plan, _retained(pins, origins))
    out = tmp_path / "finished"
    check = checker(plan.layout)
    receipt = cpos.run_handoffs(manifest, out, execute=_unexpected_execution, check=check)

    # Reconstruct the pre-S3 manifest and its completion digest around the real delivery.
    _manifest(root, plan, {module: pin.model_dump(mode="json") for module, pin in pins.items()})
    (completed,) = out.glob("completed-*.json")
    record = json.loads(completed.read_bytes())
    record["workflow_sha256"] = hashlib.sha256(manifest.read_bytes()).hexdigest()
    raw = json.dumps(record).encode()
    completed.unlink()
    (out / f"completed-{hashlib.sha256(raw).hexdigest()}.json").write_bytes(raw)
    (out / "identity.json").unlink()

    assert cpos.run_handoffs(manifest, out, execute=_unexpected_execution, check=check) == receipt
    assert not (out / "identity.json").exists()
