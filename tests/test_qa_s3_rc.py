"""S3 root-cause regressions for the retained attempt write barrier (D802)."""

import hashlib
import json
import os

import pytest
import test_qa_s3_replay as replay_fixtures
from test_cpos_launch import REVIEW_CP4
from test_qa_s3_replay import (
    _delivery_manifest,
    _manifest,
    _offline_replay,
    _with_origin,
    _write_pin,
)

from deploy_workflow.changes import PACK_NAME, PRIOR_PREFIX
from deploy_workflow.handoff_contract import LegacySignalOrigin
from deploy_workflow.owners import cpos, cpos_retained_origin
from deploy_workflow.owners.cpos_launch import checker
from deploy_workflow.owners.cpos_launch_review import _review_lines

provider = replay_fixtures.provider
six_source_run = replay_fixtures.six_source_run


def _replay(case, out, *, compaction=None):
    root, plan, pins, origins = case
    retained = {module: _with_origin(pin, origins[module]) for module, pin in pins.items()}
    if compaction is not None:
        retained["CP-4"]["compaction"] = compaction.model_dump(mode="json")
    manifest = _manifest(root, _offline_replay(plan), retained)
    return cpos.run_handoffs(
        manifest, out, execute=_unexpected_execution, check=checker(plan.layout), events=out
    )


def _unexpected_execution(task):
    pytest.fail(f"replay called the executor for {task.module_id}")


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores mode 000")
def test_rc1_unreadable_pinned_note_can_be_retried_in_same_folder(tmp_path, six_source_run):
    root, _, _, _ = six_source_run
    pin = _write_pin(root, "bundle/CP-4.compaction.json", '{"tokens_before": 259070}')
    note = root / pin.path
    out = tmp_path / "replayed"
    note.chmod(0)
    try:
        with pytest.raises(ValueError, match=r"^cpos_retained_compaction: CP-4: unreadable$"):
            _replay(six_source_run, out, compaction=pin)
    finally:
        note.chmod(0o644)
    assert not list(out.glob("requests/CP-4/*/1.request.json"))

    _replay(six_source_run, out, compaction=pin)
    assert json.loads(_delivery_manifest(out).read_bytes())["module_compaction"] == {"CP-4": 259070}


def test_rc2_refuses_an_unpinned_note_beside_the_origin(tmp_path, six_source_run):
    root, _, _, origins = six_source_run
    request = root / origins["CP-4"].path
    request.with_name("1.compaction.json").write_bytes(b'{"tokens_before": 259070}')
    out = tmp_path / "replayed"

    with pytest.raises(
        ValueError, match=r"^cpos_retained_compaction: CP-4: origin note not pinned$"
    ):
        _replay(six_source_run, out)
    assert not list(out.glob("requests/CP-4/*/1.request.json"))


@pytest.mark.parametrize(
    ("body", "error"),
    [
        ('{"tokens_before": 7}'.ljust(4097), "note too large"),
        ('{"tokens_before": "7"}', "invalid note"),
        ('{"tokens_before": true}', "invalid note"),
        ('{"tokens_before": -1}', "invalid note"),
        ("{}", "invalid note"),
        ("[" * 2048 + "]" * 2048, "invalid note"),
    ],
    ids=["oversized", "string", "bool", "negative", "missing", "deep-json"],
)
def test_rc2_refuses_invalid_pinned_notes_before_retaining_request(
    tmp_path, six_source_run, body, error
):
    root, _, _, _ = six_source_run
    pin = _write_pin(root, "bundle/CP-4.compaction.json", body)
    out = tmp_path / "replayed"

    with pytest.raises(ValueError, match=rf"^cpos_retained_compaction: CP-4: {error}$"):
        _replay(six_source_run, out, compaction=pin)
    assert not list(out.glob("requests/CP-4/*/1.request.json"))


def test_rc2_preserves_hash_mismatch_error_for_a_changed_note(tmp_path, six_source_run):
    root, _, _, _ = six_source_run
    pin = _write_pin(root, "bundle/CP-4.compaction.json", '{"tokens_before": 7}')
    (root / pin.path).write_bytes(b'{"tokens_before": 8}')
    out = tmp_path / "replayed"

    with pytest.raises(ValueError, match=r"^cpos_input_changed: CP-4 compaction$"):
        _replay(six_source_run, out, compaction=pin)
    assert not list(out.glob("requests/CP-4/*/1.request.json"))


def test_rc2_treats_a_symlinked_pin_as_unreadable(tmp_path, six_source_run):
    root, _, _, _ = six_source_run
    pin = _write_pin(root, "bundle/CP-4.compaction.json", '{"tokens_before": 7}')
    path = root / pin.path
    target = path.rename(path.with_name("note.json"))
    path.symlink_to(target)
    out = tmp_path / "replayed"

    with pytest.raises(ValueError, match=r"^cpos_retained_compaction: CP-4: unreadable$"):
        _replay(six_source_run, out, compaction=pin)
    assert not list(out.glob("requests/CP-4/*/1.request.json"))


@pytest.mark.parametrize(
    ("body", "tokens"),
    [('{"tokens_before": 259070}\n', 259070), ('{"tokens_before": null}', None)],
    ids=["known-tokens", "null-tokens"],
)
def test_rc3_carries_pinned_note_bytes_from_a_bundle(tmp_path, six_source_run, body, tokens):
    root, _, _, origins = six_source_run
    request = (root / origins["CP-4"].path).read_text(encoding="utf-8")
    origins["CP-4"] = _write_pin(root, "bundle/CP-4.request.json", request)
    pin = _write_pin(root, "bundle/CP-4.compaction.json", body)
    out = tmp_path / "replayed"

    _replay(six_source_run, out, compaction=pin)
    assert json.loads(_delivery_manifest(out).read_bytes())["module_compaction"] == {"CP-4": tokens}
    (copied,) = out.glob("requests/CP-4/*/1.compaction.json")
    assert copied.read_bytes() == body.encode()
    if tokens is not None:
        assert _review_lines(out) == (REVIEW_CP4,)


def test_rc4_interrupted_legacy_attempt_keeps_the_request(tmp_path, six_source_run):
    _, plan, _, _ = six_source_run
    task = cpos.HandoffTask(plan.run, "CP-1", b"# CP-1", {"a.txt": b"A"}, {}, 1, ())

    def crash(_task):
        raise RuntimeError("simulated interruption")

    def check(_task, _raw):
        return ()

    with pytest.raises(RuntimeError, match=r"^simulated interruption$"):
        cpos._handoff(task, tmp_path, crash, check, 1)
    (request,) = tmp_path.glob("requests/CP-1/*/1.request.json")
    raw_request = request.read_bytes()
    origin = LegacySignalOrigin(
        run_id=plan.run.run_id,
        fingerprint=request.parent.name,
        request_sha256=hashlib.sha256(raw_request).hexdigest(),
        response_sha256=hashlib.sha256(b"response").hexdigest(),
        review_sha256=hashlib.sha256(b"review").hexdigest(),
    )

    with pytest.raises(ValueError, match=r"^cpos_interrupted: response not retained for CP-1$"):
        cpos._handoff(task, tmp_path, _unexpected_execution, check, 1, legacy_signal_origin=origin)
    assert request.read_bytes() == raw_request


def test_dispatch_refuses_changed_generated_pack_before_retaining_request(tmp_path, six_source_run):
    root, plan, pins, _ = six_source_run
    pin = pins["CP-0"]
    sources = {"a.txt": b"A", PACK_NAME: b"new"}
    task = cpos.HandoffTask(plan.run, "CP-0", b"", sources, {}, 1, ())
    ctx = cpos._AttemptCtx(
        retained=(root / pin.path).read_bytes(),
        retained_spec=pin,
        module_id="CP-0",
        manifest_dir=root,
        retained_origin={
            "a.txt": hashlib.sha256(b"A").hexdigest(),
            PACK_NAME: hashlib.sha256(b"old").hexdigest(),
        },
    )
    folder = tmp_path / "attempt"
    folder.mkdir()

    with pytest.raises(ValueError, match=r"^cpos_retained_sources: CP-0: changes\.json$"):
        cpos._prepare_attempt_response(task, folder, _unexpected_execution, ctx, b"{}")
    assert not list(folder.iterdir())


def test_cp8_static_origin_excludes_the_generated_history():
    sources = {f"{PRIOR_PREFIX}one.md": "prior", PACK_NAME: "changes", "10-K.txt": "filing"}
    assert cpos_retained_origin._static_origin("CP-8", sources) == {"10-K.txt": "filing"}


@pytest.mark.parametrize(
    ("case", "error"),
    [
        ("non-object", "request module does not match"),
        ("bad-source-hash", "sources must map names to SHA-256 hashes"),
        ("changed-bytes", "invalid request pin or JSON"),
    ],
)
def test_verify_origins_refuses_invalid_requests(six_source_run, case, error):
    root, plan, pins, origins = six_source_run
    original = json.loads((root / origins["CP-1"].path).read_bytes())
    body = [] if case == "non-object" else {**original, "sources": {"annual.txt": "bad hash"}}
    origin = _write_pin(root, "origin/CP-1.request.json", json.dumps(body))
    if case == "changed-bytes":
        (root / origin.path).write_text(json.dumps(original), encoding="utf-8")
    pin = pins["CP-1"].model_copy(update={"origin_request": origin})

    with pytest.raises(ValueError, match=rf"^cpos_retained_origin: CP-1: {error}$"):
        cpos_retained_origin.verify_origins(
            root, plan.sources, {"CP-1": pin}, cpos._read_verified_pin
        )


def test_compare_sources_reports_all_different_names_in_sorted_order():
    with pytest.raises(ValueError, match=r"^cpos_retained_sources: CP-1: a\.txt, z\.txt$"):
        cpos_retained_origin._compare_sources(
            "CP-1", {"z.txt": "before", "a.txt": "before"}, {"z.txt": "after", "a.txt": "after"}
        )
