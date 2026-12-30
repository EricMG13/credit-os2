"""Verify restored Phase 7 completion records through the production report readers."""

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
from library_fixtures import method, method_block, model_call
from test_iq_70a_sealed_archive import HANDOFF, NEWS, RUN, SELECTED, populate, sha

from deploy_workflow import library_index
from deploy_workflow.owners import cpos_history
from tools import sealed_archive as archive

_SIGNAL = {"schema": "signal_authority/1", "signal_store_id": "store-1", "items": []}
_SIGNAL_SEAL = {"signal_authority_schema": "signal_authority/1", "signal_authority": _SIGNAL}
_LEGACY_HANDOFF = b"Legacy handoff"
_RUN = {
    "run_id": "r1",
    "issuer_id": "issuer",
    "issuer_name": "Issuer Corp",
    "as_of": "2026-12-30",
    "pathway": "full",
}
_REPORT = b"<title>Issuer report</title>"
_REPORT_VIEW = {"mode": "analysis", "run": _RUN}
_CALLS = "live/calls.jsonl"
_LOOP = "live/loop.json"


def _completion_file(completion: dict[str, object]) -> tuple[str, bytes]:
    raw = json.dumps(completion).encode()
    return f"completed-{sha(raw)}.json", raw


def _replace_completion(folder: Path, original: str, completion: dict[str, object]) -> None:
    name, raw = _completion_file(completion)
    (folder / original).unlink()
    (folder / name).write_bytes(raw)


def _pin_delivery_file(folder: Path, name: str, raw: bytes) -> str:
    delivery = folder / "deliveries/completed"
    receipt_path = delivery / "delivery.json"
    receipt = json.loads(receipt_path.read_bytes())
    (delivery / name).write_bytes(raw)
    receipt["files"][name] = sha(raw)
    receipt_raw = json.dumps(receipt).encode()
    receipt_path.write_bytes(receipt_raw)
    return sha(receipt_raw)


def _sealed_handoff(fault: str) -> dict[str, bytes]:
    signal = b"{}" if fault == "invalid_signal" else json.dumps(_SIGNAL).encode()
    files = {
        SELECTED + ".response.md": b"md",
        SELECTED + ".request.json": b"{}",
        SELECTED + ".review.json": json.dumps(
            {"signal_authority_sha256": sha(signal), "response_sha256": sha(b"md")}
        ).encode(),
    }
    if fault != "missing_signal":
        files[SELECTED + ".signal_authority.json"] = signal
    if fault == "invalid_news_signal":
        files[NEWS + ".signal_authority.json"] = b"{}"
        files[NEWS + ".review.json"] = json.dumps({"signal_authority_sha256": sha(b"{}")}).encode()
    return files


def _answered_handoff(run: object) -> tuple[dict[str, bytes], dict[str, str], str]:
    instructions = f"Selected method, verbatim:\n\n{method_block('CP-1')}\n"
    inputs = {
        "run": run,
        "module_id": "CP-1",
        "instructions": instructions,
        "sources": {},
        "handoffs": {},
        "retained_response_sha256": None,
    }
    fingerprint = sha(json.dumps(inputs, sort_keys=True).encode())
    stem = f"requests/CP-1/{fingerprint}/1"
    files = {
        path.replace(SELECTED, f"{RUN}/{stem}"): raw for path, raw in _sealed_handoff("").items()
    }
    files[f"{RUN}/{stem}.request.json"] = json.dumps(inputs | {"attempt": 1}).encode()
    return files, HANDOFF | {"path": f"{stem}.response.md"}, instructions


def _report_handoff(
    fault: str, run: object, *, answered: bool
) -> tuple[dict[str, bytes], dict[str, str], dict[str, object]]:
    workflow: dict[str, object] = {"run": run}
    if answered:
        files, handoff, instructions = _answered_handoff(run)
        path = "instructions/CP-1.md"
        files[f"{RUN}/{path}"] = instructions.encode()
        workflow.update(
            execution="live-provider",
            instructions={"CP-1": {"path": path, "sha256": sha(files[f"{RUN}/{path}"])}},
        )
    else:
        files, handoff = _sealed_handoff(fault), dict(HANDOFF)
    if fault == "backslash":
        handoff["path"] = HANDOFF["path"].replace("/", "\\")
    return files, handoff, workflow


def _legacy_handoff(
    module: str, fault: str
) -> tuple[dict[str, str], dict[str, str], dict[str, bytes]]:
    fingerprint = "0" * 64
    attempt = f"requests/{module}/{fingerprint}/1"
    request = b'{"attempt": 1}'
    response_pin = sha(_LEGACY_HANDOFF)
    review: dict[str, object] = {
        "issues": ["unresolved"] if fault == "issues" else [],
        "response_sha256": response_pin,
    }
    if fault == "signal_pin":
        review["signal_authority_sha256"] = sha(json.dumps(_SIGNAL).encode())
    review_bytes = json.dumps(review).encode()
    origin = {
        "run_id": "original-run",
        "fingerprint": fingerprint,
        "request_sha256": sha(request),
        "response_sha256": response_pin,
        "review_sha256": sha(review_bytes),
    }
    if fault in {"request_sha256", "response_sha256", "review_sha256"}:
        origin[fault] = "1" * 64
    handoff = {"path": attempt + ".response.md", "sha256": response_pin}
    response = b"Changed response" if fault == "response_bytes" else _LEGACY_HANDOFF
    files = {
        f"{RUN}/{handoff['path']}": response,
        f"{RUN}/{attempt}.request.json": request,
        f"{RUN}/{attempt}.review.json": review_bytes,
    }
    if fault == "stray_signal":
        files[f"{RUN}/{attempt}.signal_authority.json"] = json.dumps(_SIGNAL).encode()
    return handoff, origin, files


def _apply_completion_fault(completion: dict[str, object], fault: str) -> None:
    if fault == "kind":
        completion["kind"] = "cpos-handoff-snapshot/1"
    elif fault == "manifest":
        completion["delivery_manifest_sha256"] = "0" * 64
    elif fault == "receipt":
        completion["delivery_sha256"] = "1" * 64


def _completed_run(
    root: Path,
    fault: str = "",
    *,
    legacy: bool = False,
    identities: Mapping[str, object] | None = None,
    answered: bool = False,
) -> tuple[str, str, dict[str, object]]:
    overrides = identities or {}
    files, handoff, workflow_record = _report_handoff(
        fault, overrides.get("workflow", _RUN), answered=answered
    )
    handoffs = {"CP-1": handoff}
    outputs = {
        "CP-1.md": b"md",
        "report.html": _REPORT,
        "view.json": json.dumps(_REPORT_VIEW | {"run": overrides.get("view", _RUN)}).encode(),
    }
    origins: dict[str, dict[str, str]] = {}
    if legacy:
        module = "CP-NEWS" if fault == "news" else "CP-0"
        handoff, origin, legacy_files = _legacy_handoff(module, fault)
        handoffs[module] = handoff
        origins["CP-2" if fault == "extra_origin" else module] = origin
        outputs[f"{module}.md"] = _LEGACY_HANDOFF
        files.update(legacy_files)
    seal_record: dict[str, object] = {
        "run": overrides.get("seal", _RUN),
        "layout": {},
        "handoffs": handoffs,
        **_SIGNAL_SEAL,
    }
    if origins:
        seal_record["legacy_signal_origins"] = origins
    seal = json.dumps(seal_record).encode()
    digest = sha(seal)
    delivery = f"{RUN}/deliveries/completed"
    receipt_signal = _SIGNAL_SEAL
    if fault == "receipt_signal":
        receipt_signal = _SIGNAL_SEAL | {"signal_authority": _SIGNAL | {"signal_store_id": "other"}}
    receipt = json.dumps(
        {"files": {name: sha(raw) for name, raw in outputs.items()}, **receipt_signal}
    ).encode()
    workflow = json.dumps(workflow_record).encode()
    completion: dict[str, object] = {
        "kind": "cpos-markdown-delivery/1",
        "delivery_manifest_sha256": digest,
        "delivery_sha256": sha(receipt),
        "workflow_sha256": sha(workflow),
        "modules": {module: handoff["path"] for module, handoff in handoffs.items()},
        "module_execution": dict.fromkeys(
            handoffs, "live-provider" if answered else "retained-response-replay"
        ),
    }
    _apply_completion_fault(completion, fault)
    name, raw = _completion_file(completion)
    files.update(
        {
            f"{RUN}/delivery-{digest}.json": seal,
            f"{RUN}/workflow.json": workflow,
            f"{delivery}/delivery.json": receipt,
            **{f"{delivery}/{name}": raw for name, raw in outputs.items()},
        }
    )
    if fault != "missing":
        files[f"{RUN}/{name}"] = raw + b" " if fault == "tampered" else raw
    populate(root, files)
    return digest, name, completion


def _snapshot_run(
    root: Path, *, legacy: bool, view_has_run: bool = True
) -> tuple[str, dict[str, object], dict[str, bytes]]:
    delivered = ("CP-1", "CP-1A", "CP-2")
    handoffs = {
        module: HANDOFF | {"path": HANDOFF["path"].replace("/CP-1/", f"/{module}/")}
        for module in delivered
    }
    attempts = {
        path.replace("/CP-1/", f"/{module}/"): data
        for module in ("CP-0", *delivered)
        for path, data in _sealed_handoff("").items()
    }
    cp0 = HANDOFF["path"].replace("/CP-1/", "/CP-0/")
    seal: dict[str, object] = {
        "run": _RUN,
        "layout": None,
        "handoffs": handoffs,
        **_SIGNAL_SEAL,
    }
    if legacy:
        handoff, origin, legacy_files = _legacy_handoff("CP-0", "")
        attempts = {path: raw for path, raw in attempts.items() if "/CP-0/" not in path}
        attempts.update(legacy_files)
        seal["legacy_signal_origins"] = {"CP-0": origin}
        cp0 = handoff["path"]
    sealed = json.dumps(seal).encode()
    digest = sha(sealed)
    outputs = dict.fromkeys((f"{module}.md" for module in delivered), b"md")
    view = json.dumps(_REPORT_VIEW).encode()
    outputs["view.json"] = view if view_has_run else b'{"mode":"candidate"}'
    outputs["report-view.json"] = b'{"blocks":[]}'
    pins = {name: sha(raw) for name, raw in outputs.items()}
    receipt_record = {"files": pins, "kind": "manual_handoff_delivery", **_SIGNAL_SEAL}
    receipt = json.dumps(receipt_record).encode()
    workflow = json.dumps({"run": _RUN}).encode()
    modules = {m: handoff["path"] for m, handoff in handoffs.items()} | {"CP-0": cp0}
    expected: dict[str, object] = {
        "kind": "cpos-handoff-snapshot/1",
        "modules": modules,
        "module_execution": dict.fromkeys(modules, "retained-response-replay"),
        "delivery_manifest_sha256": digest,
        "delivery_sha256": sha(receipt),
        "workflow_sha256": sha(workflow),
    }
    name, raw = _completion_file(expected)
    delivery = f"{RUN}/deliveries/completed"
    populate(
        root,
        attempts
        | {f"{delivery}/{name}": raw for name, raw in outputs.items()}
        | {
            f"{delivery}/delivery.json": receipt,
            f"{RUN}/{name}": raw,
            f"{RUN}/delivery-{digest}.json": sealed,
            f"{RUN}/workflow.json": workflow,
        },
    )
    return digest, expected, attempts


@pytest.mark.parametrize("legacy", [False, True], ids=["sealed-cp0", "legacy-cp0"])
@pytest.mark.parametrize("view_has_run", [True, False], ids=["run-in-view", "legacy-view"])
def test_restored_snapshot_keeps_undelivered_module_attempt(
    tmp_path: Path, legacy: bool, view_has_run: bool
) -> None:
    source, bundle, restored = (tmp_path / name for name in ("source", "archive", "restored"))
    digest, expected, attempts = _snapshot_run(source, legacy=legacy, view_has_run=view_has_run)
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})
    assert archive.verify_sealed_archive(bundle) == manifest
    assert archive.restore_sealed_archive(archive_dir=bundle, root=restored) == manifest
    folder = restored / RUN
    [(_, completion)] = library_index.completion_records(folder)
    assert completion == expected
    delivery, pins = library_index.delivery_folder(
        folder, completion["delivery_sha256"], receipt_hash=True
    )
    assert delivery == "deliveries/completed"
    view = json.dumps(_REPORT_VIEW).encode() if view_has_run else b'{"mode":"candidate"}'
    assert pins == {
        "CP-1.md": sha(b"md"),
        "CP-1A.md": sha(b"md"),
        "CP-2.md": sha(b"md"),
        "view.json": sha(view),
        "report-view.json": sha(b'{"blocks":[]}'),
    }
    assert {path: (restored / path).read_bytes() for path in attempts} == attempts


def test_snapshot_legacy_origin_still_requires_matching_attempt_store(tmp_path: Path) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, _, attempts = _snapshot_run(source, legacy=True)
    signal = json.dumps(_SIGNAL | {"signal_store_id": "other"}).encode()
    for path, raw in attempts.items():
        if path.endswith(".signal_authority.json"):
            (source / path).write_bytes(signal)
        if path.endswith(".review.json") and "/CP-0/" not in path:
            review = json.loads(raw) | {"signal_authority_sha256": sha(signal)}
            (source / path).write_text(json.dumps(review), encoding="utf-8")
    with pytest.raises(archive.SealedArchiveError, match="Invalid run signal authority"):
        archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})
    assert not bundle.exists()


def test_restored_completion_reopens_verified_delivery(tmp_path: Path) -> None:
    source, bundle, restored = (tmp_path / name for name in ("source", "archive", "restored"))
    digest, name, expected = _completed_run(source)
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})
    assert f"{RUN}/{name}" in {entry["path"] for entry in manifest["runs"][0]["files"]}
    assert archive.restore_sealed_archive(archive_dir=bundle, root=restored) == manifest
    folder = restored / RUN
    completion = library_index.report_completion(folder)
    assert completion == expected
    delivery = library_index.verified_delivery(folder, completion)
    assert delivery["manifest_sha256"] == digest
    assert delivery["folder"] == "deliveries/completed"
    assert delivery["view"] == _REPORT_VIEW
    assert delivery["files"]["CP-1.md"] == sha(b"md")
    assert (folder / "workflow.json").read_bytes() == (source / RUN / "workflow.json").read_bytes()


def _call_log(*, synthetic: bool) -> bytes:
    marks = {"provider": "synthetic", "reported_model": "synthetic", "request_id": "synthetic"}
    call = model_call(_RUN, "CP-1", **(marks if synthetic else {}))
    return json.dumps(call).encode() + b"\n"


def _resumed_run(root: Path, *, select_ancestor: bool = False, ancestor_calls: bool = True) -> str:
    digest, _, _ = _completed_run(root, answered=True)
    child = (root / RUN).with_name("r2")
    (root / RUN).rename(child)
    if select_ancestor:
        _completed_run(root, answered=True)
    populate(
        root,
        {
            "_engine/state/r2.json": b'{"id":"r2","resumed_from":"r1"}',
            "_engine/state/r1.json": b'{"id":"r1","resumed_from":""}',
            f"{RUN}/workflow.json": (child / "workflow.json").read_bytes(),
        },
    )
    if ancestor_calls:
        populate(root, {f"{RUN}/{_CALLS}": _call_log(synthetic=True)})
    return digest


def _assert_execution(folder: Path, expected: str, label: str) -> None:
    _, workflow, _ = library_index.workflow_run(folder)
    completion = library_index.report_completion(folder)
    assert completion["module_execution"] == {"CP-1": "live-provider"}
    shown = library_index.displayed_execution(folder, workflow, completion["module_execution"])
    assert shown == {"CP-1": expected}
    admitted = library_index.admit_run(folder, folder.parent, method())
    assert [module["execution"] for module in admitted["modules"]] == [label]


@pytest.mark.parametrize("case", ["provider", "synthetic", "resumed", "resumed-selected"])
def test_answered_run_preserves_library_execution_after_restore(tmp_path: Path, case: str) -> None:
    source, bundle, restored = (tmp_path / name for name in ("source", "archive", "restored"))
    resumed = case.startswith("resumed")
    selected = case == "resumed-selected"
    synthetic = case != "provider"
    name = "r2" if resumed else "r1"
    folder = f"_engine/runs/{name}"
    if resumed:
        digest = _resumed_run(source, select_ancestor=selected)
    else:
        digest, _, _ = _completed_run(source, answered=True)
        populate(source, {f"{folder}/{_CALLS}": _call_log(synthetic=synthetic)})
    expected = "synthetic" if synthetic else "live-provider"
    label = "Synthetic test" if synthetic else "Model provider"
    _assert_execution(source / folder, expected, label)

    runs = {name: digest}
    if selected:
        runs["r1"] = digest
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs=runs)
    assert archive.verify_sealed_archive(bundle) == manifest
    assert archive.restore_sealed_archive(archive_dir=bundle, root=restored) == manifest
    _assert_execution(restored / folder, expected, label)

    calls = f"{RUN}/{_CALLS}"
    run_paths = {entry["path"] for run in manifest["runs"] for entry in run["files"]}
    assert (calls in run_paths) is (not resumed or selected)
    assert (restored / calls).read_bytes() == (source / calls).read_bytes()
    if resumed:
        provenance = {"_engine/state/r1.json", "_engine/state/r2.json"}
        if not selected:
            provenance.update({f"{RUN}/workflow.json", calls})
        assert {entry["path"] for entry in manifest["execution_provenance"]} == provenance
        assert not (restored / folder / _CALLS).exists()
    else:
        assert "execution_provenance" not in manifest


def test_archive_and_verify_refuse_corrupt_call_log(tmp_path: Path) -> None:
    source, bundle, rejected = (tmp_path / name for name in ("source", "archive", "rejected"))
    digest, _, _ = _completed_run(source, answered=True)
    calls = f"{RUN}/{_CALLS}"
    populate(source, {calls: _call_log(synthetic=True)})
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})

    for root in (source, bundle):
        (root / calls).write_bytes(b"{not json\n")
    with pytest.raises(archive.SealedArchiveError, match="Invalid run call log"):
        archive.archive_sealed_files(root=source, destination=rejected, runs={"r1": digest})
    assert not rejected.exists()

    _relist_archive_files(bundle, manifest)
    with pytest.raises(archive.SealedArchiveError, match="Invalid run call log"):
        archive.verify_sealed_archive(bundle)


@pytest.mark.parametrize("resumed", [False, True], ids=["direct", "ancestor"])
@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({"run_id": "other"}, id="run"),
        pytest.param({"case_id": "other"}, id="issuer"),
        pytest.param({"pathway": "other"}, id="pathway"),
        pytest.param({"module_id": "CP-9"}, id="module"),
    ],
)
def test_archive_and_verify_bind_provider_calls_to_the_workflow(
    tmp_path: Path, resumed: bool, changes: dict[str, str]
) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    if resumed:
        digest = _resumed_run(source)
    else:
        digest, _, _ = _completed_run(source, answered=True)
    runs = {"r2" if resumed else "r1": digest}
    calls = f"{RUN}/{_CALLS}"
    populate(source, {calls: _call_log(synthetic=False)})
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs=runs)
    assert archive.verify_sealed_archive(bundle) == manifest

    call = model_call(_RUN, "CP-1") | changes
    for root in (source, bundle):
        (root / calls).write_bytes(json.dumps(call).encode() + b"\n")
    _relist_archive_files(bundle, manifest)
    reason = "Invalid run execution provenance" if resumed else "Invalid run call log"
    _assert_archive_and_verify_refuse(source, bundle, runs, reason)


def test_completed_loop_metadata_round_trips_to_the_library(tmp_path: Path) -> None:
    source, bundle, restored = (tmp_path / name for name in ("source", "archive", "restored"))
    digest, _, _ = _completed_run(source, answered=True)
    loop = f"{RUN}/{_LOOP}"
    populate(source, {loop: b'{"config": "copilot-sol"}'})
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})
    assert loop in {entry["path"] for entry in manifest["runs"][0]["files"]}
    assert archive.verify_sealed_archive(bundle) == manifest
    assert archive.restore_sealed_archive(archive_dir=bundle, root=restored) == manifest
    assert (restored / loop).read_bytes() == (source / loop).read_bytes()
    assert not (restored / "_engine/state").exists()
    folder = restored / RUN
    execution = library_index.execution_record(folder)
    assert execution["config"] == "copilot-sol"
    assert library_index.admit_run(folder, folder.parent, method())["execution"] == execution


@pytest.mark.parametrize(
    ("raw", "reason"),
    [(b"{not json", "sealed archive could not be read"), (b"[]", "Expected a JSON object")],
)
def test_archive_and_verify_refuse_invalid_loop_metadata(
    tmp_path: Path, raw: bytes, reason: str
) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, _, _ = _completed_run(source, answered=True)
    runs = {"r1": digest}
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs=runs)
    for root in (source, bundle):
        populate(root, {f"{RUN}/{_LOOP}": raw})
    _relist_archive_files(bundle, manifest)
    _assert_archive_and_verify_refuse(source, bundle, runs, reason)


@pytest.mark.parametrize("fault", ["log-bytes", "log-removed", "row-modified", "section-removed"])
def test_verify_refuses_changed_execution_provenance(tmp_path: Path, fault: str) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest = _resumed_run(source)
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs={"r2": digest})
    calls = bundle / RUN / _CALLS
    if fault == "log-bytes":
        calls.write_bytes(calls.read_bytes() + b"\n")
    elif fault == "log-removed":
        calls.unlink()
    elif fault == "row-modified":
        manifest["execution_provenance"][0]["sha256"] = "0" * 64
    else:
        del manifest["execution_provenance"]
    (bundle / archive.MANIFEST_NAME).write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(archive.SealedArchiveError):
        archive.verify_sealed_archive(bundle)


@pytest.mark.parametrize(
    ("relative", "data", "reason"),
    [
        ("_engine/state/r1.json", None, "Missing ancestor inbox state record"),
        (f"{RUN}/{_CALLS}", b"{not json\n", "Invalid run execution provenance"),
        (
            "_engine/runs/r2/live/calls.jsonl",
            _call_log(synthetic=False),
            "Invalid run execution provenance",
        ),
    ],
    ids=["missing-state", "corrupt-ancestor-log", "mixed-execution"],
)
def test_archive_and_verify_refuse_invalid_resume_chain(
    tmp_path: Path, relative: str, data: bytes | None, reason: str
) -> None:
    source, bundle, rejected = (tmp_path / name for name in ("source", "archive", "rejected"))
    digest = _resumed_run(source)
    runs = {"r2": digest}
    archive.archive_sealed_files(root=source, destination=bundle, runs=runs)

    for root in (source, bundle):
        if data is None:
            (root / relative).unlink()
        else:
            populate(root, {relative: data})
    with pytest.raises(archive.SealedArchiveError, match=reason):
        archive.archive_sealed_files(root=source, destination=rejected, runs=runs)
    assert not rejected.exists()
    with pytest.raises(archive.SealedArchiveError, match=reason):
        archive.verify_sealed_archive(bundle)


def test_restore_rolls_back_when_a_provenance_file_exists(tmp_path: Path) -> None:
    source, bundle, restored = (tmp_path / name for name in ("source", "archive", "restored"))
    digest = _resumed_run(source)
    archive.archive_sealed_files(root=source, destination=bundle, runs={"r2": digest})
    existing = "_engine/state/r1.json"
    populate(restored, {existing: b"existing target record"})

    with pytest.raises(archive.SealedArchiveError, match="Restore file already exists"):
        archive.restore_sealed_archive(archive_dir=bundle, root=restored)

    remaining = {p.relative_to(restored).as_posix() for p in restored.rglob("*") if p.is_file()}
    assert remaining == {existing}
    assert (restored / existing).read_bytes() == b"existing target record"


@pytest.mark.parametrize("path_only", [False, True], ids=["dir-fd", "path-only"])
@pytest.mark.parametrize(
    "collision",
    [
        pytest.param(
            (
                "_engine/state/r1.json",
                b'{"id":"r1","resumed_from":"r0"}',
                "Restore state file already exists",
            ),
            id="foreign-resume",
        ),
        pytest.param(
            ("_engine/state/r1.json", b"{", "Restore state file already exists"), id="bad-json"
        ),
        pytest.param(("_engine/state/r1.json", None, "Links are not accepted"), id="symlink"),
        pytest.param(
            ("_engine/state", b"not a directory", "Invalid restore state directory"),
            id="state-file",
        ),
    ],
)
def test_restore_requires_absent_state_for_a_standalone_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    path_only: bool,
    collision: tuple[str, bytes | None, str],
) -> None:
    relative, raw, reason = collision
    if path_only:
        monkeypatch.setattr(archive, "_DIR_FLAGS", 0)
    source, bundle, restored = (tmp_path / name for name in ("source", "archive", "restored"))
    digest, _, _ = _completed_run(source, answered=True)
    populate(source, {f"{RUN}/{_CALLS}": _call_log(synthetic=True)})
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})
    assert "execution_provenance" not in manifest
    existing = restored / relative
    if raw is None:
        existing.parent.mkdir(parents=True)
        existing.symlink_to("missing.json")
    else:
        populate(restored, {relative: raw})
    before = set(restored.rglob("*"))

    with pytest.raises(archive.SealedArchiveError, match=reason):
        archive.restore_sealed_archive(archive_dir=bundle, root=restored)

    assert set(restored.rglob("*")) == before
    if raw is None:
        assert existing.readlink() == Path("missing.json")
    else:
        assert existing.read_bytes() == raw


def test_restore_rolls_back_when_an_unselected_ancestor_directory_is_dirty(tmp_path: Path) -> None:
    source, bundle, restored = (tmp_path / name for name in ("source", "archive", "restored"))
    digest = _resumed_run(source, ancestor_calls=False)
    _assert_execution(source / "_engine/runs/r2", "live-provider", "Model provider")
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs={"r2": digest})
    assert {entry["path"] for entry in manifest["execution_provenance"]} == {
        "_engine/state/r1.json",
        "_engine/state/r2.json",
        f"{RUN}/workflow.json",
    }
    calls = f"{RUN}/{_CALLS}"
    foreign = _call_log(synthetic=True)
    populate(restored, {calls: foreign})
    before = set(restored.rglob("*"))

    reason = "Restore requires clean target directories"
    with pytest.raises(archive.SealedArchiveError, match=reason):
        archive.restore_sealed_archive(archive_dir=bundle, root=restored)

    assert set(restored.rglob("*")) == before
    assert (restored / calls).read_bytes() == foreign


@pytest.mark.parametrize(
    "changes",
    [{"instructions": "Changed method"}, {"attempt": 2}],
    ids=["instructions", "attempt"],
)
def test_archive_and_verify_refuse_tampered_answered_request(
    tmp_path: Path, changes: dict[str, object]
) -> None:
    source, bundle, rejected = (tmp_path / name for name in ("source", "archive", "rejected"))
    digest, _, _ = _completed_run(source, answered=True)
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})

    for root in (source, bundle):
        (path,) = (root / RUN).glob("requests/CP-1/*/1.request.json")
        request = json.loads(path.read_bytes()) | changes
        path.write_text(json.dumps(request), encoding="utf-8")
    reason = "not the request its folder was named for"
    with pytest.raises(archive.SealedArchiveError, match=reason):
        archive.archive_sealed_files(root=source, destination=rejected, runs={"r1": digest})
    assert not rejected.exists()

    _relist_archive_files(bundle, manifest)
    with pytest.raises(archive.SealedArchiveError, match=reason):
        archive.verify_sealed_archive(bundle)


def _refingerprint_request(
    folder: Path, digest: str, original: str, changes: dict[str, object]
) -> str:
    seal_path = folder / f"delivery-{digest}.json"
    seal = json.loads(seal_path.read_bytes())
    completion = json.loads((folder / original).read_bytes())
    handoff = seal["handoffs"]["CP-1"]
    response = folder / handoff["path"]
    request = response.with_name("1.request.json")
    inputs = json.loads(request.read_bytes()) | changes
    attempt = inputs.pop("attempt")
    fingerprint = sha(json.dumps(inputs, sort_keys=True).encode())
    renamed = request.parent.with_name(fingerprint)
    request.parent.rename(renamed)
    (renamed / request.name).write_text(json.dumps(inputs | {"attempt": attempt}), encoding="utf-8")
    moved_response = renamed / response.name
    relative = moved_response.relative_to(folder).as_posix()
    handoff["path"] = completion["modules"]["CP-1"] = relative
    seal_raw = json.dumps(seal).encode()
    new_digest = sha(seal_raw)
    seal_path.unlink()
    (folder / f"delivery-{new_digest}.json").write_bytes(seal_raw)
    completion["delivery_manifest_sha256"] = new_digest
    delivered = moved_response.read_bytes()
    completion["delivery_sha256"] = _pin_delivery_file(folder, "CP-1.md", delivered)
    completion["module_execution"]["CP-1"] = "host-session"
    _replace_completion(folder, original, completion)
    return new_digest


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        pytest.param({"module_id": "CP-2"}, "not a request answered in this run", id="module"),
        pytest.param(
            {"retained_response_sha256": "0" * 64},
            "not a request answered in this run",
            id="replay",
        ),
        pytest.param({"run": _RUN | {"issuer_id": "other"}}, "names a different run", id="run"),
        pytest.param({"instructions": None}, "records no instructions", id="instructions"),
    ],
)
def test_archive_and_verify_refuse_refingerprinted_host_session_request(
    tmp_path: Path, changes: dict[str, object], reason: str
) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, original, _ = _completed_run(source, answered=True)
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})
    changed = _refingerprint_request(source / RUN, digest, original, changes)
    assert _refingerprint_request(bundle / RUN, digest, original, changes) == changed
    manifest["runs"][0]["delivery_digest"] = changed
    _relist_archive_files(bundle, manifest)
    _assert_archive_and_verify_refuse(source, bundle, {"r1": changed}, reason)
    folder = source / RUN
    with pytest.raises(library_index.Refused, match=reason):
        library_index.admit_run(folder, folder.parent, method())


@pytest.mark.parametrize(
    "mode", ["unknown", None, 123, ""], ids=["unknown", "null", "int", "empty"]
)
def test_archive_and_verify_refuse_invalid_completed_execution_mode(
    tmp_path: Path, mode: object
) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, original, completion = _completed_run(source)
    runs = {"r1": digest}
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs=runs)
    completion["module_execution"] = {"CP-1": mode}
    for root in (source, bundle):
        _replace_completion(root / RUN, original, completion)
    _relist_archive_files(bundle, manifest)
    reason = "Invalid completed module execution mode"
    _assert_archive_and_verify_refuse(source, bundle, runs, reason)


@pytest.mark.parametrize("mode", ["host-session", "synthetic", "retained-response-replay"])
def test_archive_accepts_known_completed_execution_modes(tmp_path: Path, mode: str) -> None:
    source, bundle, restored = (tmp_path / name for name in ("source", "archive", "restored"))
    digest, original, completion = _completed_run(source, answered=mode == "host-session")
    completion["module_execution"] = {"CP-1": mode}
    _replace_completion(source / RUN, original, completion)
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})
    assert archive.verify_sealed_archive(bundle) == manifest
    assert archive.restore_sealed_archive(archive_dir=bundle, root=restored) == manifest
    folder = restored / RUN
    assert library_index.report_completion(folder) == completion
    if mode == "host-session":
        admitted = library_index.admit_run(folder, folder.parent, method())
        assert admitted["modules"][0]["execution"] == "Host session"


@pytest.mark.parametrize("fault", ["missing", "tampered", "manifest", "receipt", "kind"])
def test_refuses_invalid_completion_before_archive_publication(tmp_path: Path, fault: str) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, _, _ = _completed_run(source, fault)
    with pytest.raises(archive.SealedArchiveError):
        archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})
    assert not bundle.exists()


@pytest.mark.parametrize("fault", ["invalid_signal", "invalid_news_signal", "receipt_signal"])
def test_archive_refuses_invalid_run_signal_authority(tmp_path: Path, fault: str) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, _, _ = _completed_run(source, fault)
    with pytest.raises(archive.SealedArchiveError, match="Invalid run signal authority"):
        archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})
    assert not bundle.exists()


@pytest.mark.parametrize("fault", ["invalid_signal", "invalid_news_signal", "receipt_signal"])
def test_verify_refuses_invalid_run_signal_authority(tmp_path: Path, fault: str) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, name, _ = _completed_run(source)
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})
    (bundle / RUN / name).unlink()
    _completed_run(bundle, fault)
    _relist_archive_files(bundle, manifest)
    with pytest.raises(archive.SealedArchiveError, match="Invalid run signal authority"):
        archive.verify_sealed_archive(bundle)


def _archive_file(bundle: Path, path: Path) -> dict[str, object]:
    raw = path.read_bytes()
    return {"path": path.relative_to(bundle).as_posix(), "sha256": sha(raw), "bytes": len(raw)}


def _relist_archive_files(bundle: Path, manifest: dict[str, Any]) -> None:
    for run in manifest["runs"]:
        folder = bundle / "_engine/runs" / run["run_folder"]
        run["files"] = [_archive_file(bundle, path) for path in folder.rglob("*") if path.is_file()]
    for entry in manifest.get("execution_provenance", []):
        entry.update(_archive_file(bundle, bundle / entry["path"]))
    (bundle / archive.MANIFEST_NAME).write_text(json.dumps(manifest), encoding="utf-8")


def _assert_archive_and_verify_refuse(
    source: Path, bundle: Path, runs: Mapping[str, str], reason: str
) -> None:
    rejected = bundle.with_name("rejected")
    with pytest.raises(archive.SealedArchiveError, match=reason):
        archive.archive_sealed_files(root=source, destination=rejected, runs=runs)
    assert not rejected.exists()
    with pytest.raises(archive.SealedArchiveError, match=reason):
        archive.verify_sealed_archive(bundle)


def _omitted_snapshot_signal(attempts: dict[str, bytes]) -> dict[str, bytes]:
    item = {
        "source_id": 1,
        "source_kind": "news",
        "source_url": "https://news.example.test/feed",
        "used_excerpt": True,
        "ai_epoch": 1,
        "excerpt_epoch": 1,
    }
    sidecar = json.dumps(_SIGNAL | {"items": [item]}).encode()
    stem = SELECTED.replace("/CP-1/", "/CP-0/")
    review_path = stem + ".review.json"
    review = json.loads(attempts[review_path]) | {"signal_authority_sha256": sha(sidecar)}
    return {
        stem + ".signal_authority.json": sidecar,
        review_path: json.dumps(review).encode(),
    }


def test_archive_and_verify_refuse_omitted_snapshot_signal_item(tmp_path: Path) -> None:
    source, bundle, rejected = (tmp_path / name for name in ("source", "archive", "rejected"))
    digest, _, attempts = _snapshot_run(source, legacy=False)
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})
    changed = _omitted_snapshot_signal(attempts)

    populate(source, changed)
    with pytest.raises(archive.SealedArchiveError, match="Invalid run signal authority"):
        archive.archive_sealed_files(root=source, destination=rejected, runs={"r1": digest})
    assert not rejected.exists()

    populate(bundle, changed)
    _relist_archive_files(bundle, manifest)
    with pytest.raises(archive.SealedArchiveError, match="Invalid run signal authority"):
        archive.verify_sealed_archive(bundle)


def _omit_run_identity(root: Path, digest: str, completion: dict[str, object]) -> str:
    old_seal = root / RUN / f"delivery-{digest}.json"
    seal = json.loads(old_seal.read_bytes())
    del seal["run"]
    sealed = json.dumps(seal).encode()
    new_digest = sha(sealed)
    old_name, _ = _completion_file(completion)
    name, raw = _completion_file(completion | {"delivery_manifest_sha256": new_digest})
    old_seal.unlink()
    (root / RUN / old_name).unlink()
    populate(root, {f"{RUN}/delivery-{new_digest}.json": sealed, f"{RUN}/{name}": raw})
    return new_digest


@pytest.mark.parametrize("kind", ["report", "snapshot", "snapshot-omitted-signal"])
def test_archive_and_verify_refuse_completed_seal_without_run(tmp_path: Path, kind: str) -> None:
    source, bundle, rejected = (tmp_path / name for name in ("source", "archive", "rejected"))
    changed: dict[str, bytes] = {}
    if kind == "report":
        digest, _, completion = _completed_run(source)
    else:
        digest, completion, attempts = _snapshot_run(source, legacy=False)
        if kind == "snapshot-omitted-signal":
            changed = _omitted_snapshot_signal(attempts)
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})
    populate(source, changed)
    populate(bundle, changed)

    new_digest = _omit_run_identity(source, digest, completion)
    reason = "Completed archive run requires run identity"
    with pytest.raises(archive.SealedArchiveError, match=reason):
        archive.archive_sealed_files(root=source, destination=rejected, runs={"r1": new_digest})
    assert not rejected.exists()

    assert _omit_run_identity(bundle, digest, completion) == new_digest
    manifest["runs"][0]["delivery_digest"] = new_digest
    _relist_archive_files(bundle, manifest)
    with pytest.raises(archive.SealedArchiveError, match=reason):
        archive.verify_sealed_archive(bundle)


@pytest.mark.parametrize(
    ("record", "run", "reason"),
    [
        ("seal", None, "requires run identity"),
        ("seal", "not-a-dict", "requires run identity"),
        ("workflow", None, "requires run identity"),
        ("workflow", "not-a-dict", "requires run identity"),
        ("workflow", _RUN | {"issuer_name": " "}, "does not state the run's issuer_name"),
        ("seal", _RUN | {"issuer_name": ""}, "delivery manifest names a different run"),
        ("seal", _RUN | {"run_id": "other"}, "delivery manifest names a different run"),
        ("view", None, "delivered report does not name its run"),
        ("view", "not-a-dict", "delivered report does not name its run"),
        ("view", _RUN | {"issuer_id": "other"}, "delivered report names a different run"),
        ("seal", _RUN | {"phase_selection": {"CP-1": ["1"]}}, "different analysis scope"),
        ("view", _RUN | {"phase_selection": {"CP-1": ["1"]}}, "different analysis scope"),
        ("workflow", _RUN | {"phase_selection": {"CP-1": ["1"]}}, "different analysis scope"),
    ],
)
def test_archive_and_verify_refuse_invalid_run_identity(
    tmp_path: Path, record: str, run: object, reason: str
) -> None:
    source, bundle, rejected = (tmp_path / name for name in ("source", "archive", "rejected"))
    digest, original, _ = _completed_run(source)
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})

    for root in (source, bundle):
        changed, _, _ = _completed_run(root, identities={record: run})
        (root / RUN / original).unlink()
        if changed != digest:
            (root / RUN / f"delivery-{digest}.json").unlink()

    with pytest.raises(archive.SealedArchiveError, match=reason):
        archive.archive_sealed_files(root=source, destination=rejected, runs={"r1": changed})
    assert not rejected.exists()

    manifest["runs"][0]["delivery_digest"] = changed
    _relist_archive_files(bundle, manifest)
    with pytest.raises(archive.SealedArchiveError, match=reason):
        archive.verify_sealed_archive(bundle)


def _corrupt_report_phase_selection(folder: Path, digest: str, original: str) -> str:
    seal_path = folder / f"delivery-{digest}.json"
    workflow_path = folder / "workflow.json"
    view_path = folder / "deliveries/completed/view.json"
    seal, workflow, view = (
        json.loads(path.read_bytes()) for path in (seal_path, workflow_path, view_path)
    )
    for record in (seal, workflow, view):
        record["run"]["phase_selection"] = "bad"
    seal_raw = json.dumps(seal).encode()
    changed = sha(seal_raw)
    seal_path.unlink()
    (folder / f"delivery-{changed}.json").write_bytes(seal_raw)
    workflow_raw = json.dumps(workflow).encode()
    workflow_path.write_bytes(workflow_raw)
    completion = json.loads((folder / original).read_bytes())
    completion.update(
        delivery_manifest_sha256=changed,
        workflow_sha256=sha(workflow_raw),
        delivery_sha256=_pin_delivery_file(folder, "view.json", json.dumps(view).encode()),
    )
    _replace_completion(folder, original, completion)
    return changed


def test_archive_and_verify_refuse_matching_malformed_phase_selection(tmp_path: Path) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    run = _RUN | {
        "pathway": "custom",
        "case_kind": "public",
        "requested_modules": ["CP-1"],
        "phase_selection": {"CP-1": ["1"]},
    }
    digest, original, _ = _completed_run(
        source, answered=True, identities=dict.fromkeys(("workflow", "seal", "view"), run)
    )
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})
    assert archive.verify_sealed_archive(bundle) == manifest

    changed = _corrupt_report_phase_selection(source / RUN, digest, original)
    assert _corrupt_report_phase_selection(bundle / RUN, digest, original) == changed
    manifest["runs"][0]["delivery_digest"] = changed
    _relist_archive_files(bundle, manifest)
    reason = "Invalid run phase selection"
    _assert_archive_and_verify_refuse(source, bundle, {"r1": changed}, reason)


@pytest.mark.parametrize(
    ("name", "raw", "reason", "library_reason"),
    [
        (".hidden", b"hidden", "Invalid receipt inventory", "not a path inside the run"),
        (
            "forecast_exact.json",
            b"not json",
            r"forecast_exact\.json is not valid JSON",
            r"forecast_exact\.json is not valid JSON",
        ),
    ],
    ids=["hidden-output", "forecast-json"],
)
def test_archive_and_verify_refuse_invalid_pinned_delivery_output(
    tmp_path: Path, name: str, raw: bytes, reason: str, library_reason: str
) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, original, completion = _completed_run(source)
    runs = {"r1": digest}
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs=runs)
    for root in (source, bundle):
        folder = root / RUN
        completion["delivery_sha256"] = _pin_delivery_file(folder, name, raw)
        _replace_completion(folder, original, completion)
    _relist_archive_files(bundle, manifest)
    _assert_archive_and_verify_refuse(source, bundle, runs, reason)
    with pytest.raises(library_index.Refused, match=library_reason):
        library_index.verified_delivery(source / RUN, completion)


def test_archive_and_verify_refuse_nul_in_receipt_path(tmp_path: Path) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, _, _ = _completed_run(source)
    runs = {"r1": digest}
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs=runs)
    receipt = {f"{RUN}/delivery.json": json.dumps({"files": {"bad\x00name": sha(b"")}}).encode()}
    for root in (source, bundle):
        populate(root, receipt)
    _relist_archive_files(bundle, manifest)
    _assert_archive_and_verify_refuse(source, bundle, runs, "Invalid archive path segment")


@pytest.mark.parametrize(
    ("overrides", "archive_reason", "library_reason"),
    [
        pytest.param(
            {"report_sha256": "0" * 64}, "different report", "different report", id="conflicting"
        ),
        pytest.param(
            {"delivery_sha256": "malformed", "report_sha256": sha(_REPORT)},
            "Invalid SHA-256 digest",
            "names no delivery receipt or report",
            id="malformed",
        ),
        pytest.param(
            {"delivery_id": "completed", "delivery_sha256": None, "report_sha256": sha(_REPORT)},
            "Invalid SHA-256 digest",
            "names no delivery receipt or report",
            id="malformed-with-id",
        ),
    ],
)
def test_archive_verify_and_library_refuse_invalid_delivery_pins(
    tmp_path: Path, overrides: dict[str, object], archive_reason: str, library_reason: str
) -> None:
    source, bundle, rejected = (tmp_path / name for name in ("source", "archive", "rejected"))
    digest, original, completion = _completed_run(source)
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})

    name, raw = _completion_file(completion | overrides)
    for root in (source, bundle):
        (root / RUN / original).unlink()
        (root / RUN / name).write_bytes(raw)

    with pytest.raises(archive.SealedArchiveError, match=archive_reason):
        archive.archive_sealed_files(root=source, destination=rejected, runs={"r1": digest})
    assert not rejected.exists()

    _relist_archive_files(bundle, manifest)
    with pytest.raises(archive.SealedArchiveError, match=archive_reason):
        archive.verify_sealed_archive(bundle)

    folder = source / RUN
    with pytest.raises(library_index.Refused, match=library_reason):
        library_index.verified_delivery(folder, library_index.report_completion(folder))


def _change_completion_receipt(
    root: Path, original: str, completion: dict[str, object], fault: str
) -> None:
    delivery = f"{RUN}/deliveries/alternate"
    outputs = {
        "CP-1.md": b"md",
        "view.json": json.dumps(_REPORT_VIEW).encode(),
        "report.html": b"old",
    }
    pins = {name: sha(raw) for name, raw in outputs.items()}
    receipt: dict[str, object] = {"files": pins, **_SIGNAL_SEAL}
    changed = dict(completion)
    if fault == "conflicting-id":
        changed["delivery_id"] = "alternate"
    elif fault == "conflicting-report-pin":
        changed.update(delivery_id="completed", report_sha256=pins["report.html"])
    elif fault == "missing-id":
        changed["delivery_id"] = "not-archived"
    elif fault == "id-only":
        changed["delivery_id"] = "completed"
        changed.pop("delivery_sha256")
    else:
        changed.pop("delivery_sha256")
        changed["report_sha256"] = pins["report.html"]
    if fault == "legacy-signal":
        receipt["signal_authority"] = _SIGNAL | {"signal_store_id": "other"}
    name, raw = _completion_file(changed)
    (root / RUN / original).unlink()
    populate(
        root,
        {f"{delivery}/{name}": raw for name, raw in outputs.items()}
        | {f"{delivery}/delivery.json": json.dumps(receipt).encode(), f"{RUN}/{name}": raw},
    )


@pytest.mark.parametrize(
    ("fault", "reason"),
    [
        ("conflicting-id", "different receipt"),
        ("conflicting-report-pin", "different receipt"),
        ("missing-id", "completion delivery ID"),
        ("id-only", "must name a delivery or report digest"),
        ("legacy-signal", "Invalid run signal authority"),
    ],
)
def test_archive_and_verify_refuse_wrong_selected_receipt(
    tmp_path: Path, fault: str, reason: str
) -> None:
    source, bundle, rejected = (tmp_path / name for name in ("source", "archive", "rejected"))
    digest, name, completion = _completed_run(source)
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})

    _change_completion_receipt(source, name, completion, fault)
    with pytest.raises(archive.SealedArchiveError, match=reason):
        archive.archive_sealed_files(root=source, destination=rejected, runs={"r1": digest})
    assert not rejected.exists()

    _change_completion_receipt(bundle, name, completion, fault)
    _relist_archive_files(bundle, manifest)
    with pytest.raises(archive.SealedArchiveError, match=reason):
        archive.verify_sealed_archive(bundle)


def test_archive_checks_named_delivery_when_report_digest_is_shared(tmp_path: Path) -> None:
    source, bundle, restored = (tmp_path / name for name in ("source", "archive", "restored"))
    digest, original, completion = _completed_run(source)
    report = b"<title>Shared report</title>"
    for delivery_id, handoff in (("alternate", b"other handoff"), ("completed", b"md")):
        delivery = f"{RUN}/deliveries/{delivery_id}"
        outputs = {
            "CP-1.md": handoff,
            "view.json": json.dumps(_REPORT_VIEW).encode(),
            "report.html": report,
        }
        pins = {name: sha(raw) for name, raw in outputs.items()}
        receipt = json.dumps({"files": pins, **_SIGNAL_SEAL}).encode()
        populate(
            source,
            {f"{delivery}/{name}": raw for name, raw in outputs.items()}
            | {f"{delivery}/delivery.json": receipt},
        )
    completion.pop("delivery_sha256")
    completion.update(delivery_id="completed", report_sha256=sha(report))
    name, raw = _completion_file(completion)
    (source / RUN / original).unlink()
    (source / RUN / name).write_bytes(raw)

    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})
    assert archive.verify_sealed_archive(bundle) == manifest
    assert archive.restore_sealed_archive(archive_dir=bundle, root=restored) == manifest
    folder = restored / RUN
    assert (folder / "deliveries/alternate/report.html").read_bytes() == report
    restored_completion = library_index.report_completion(folder)
    assert restored_completion == completion
    delivery = library_index.verified_delivery(folder, restored_completion)
    assert delivery["folder"] == "deliveries/completed"
    assert delivery["files"]["report.html"] == sha(report)
    assert delivery["files"]["CP-1.md"] == sha(b"md")

    receipt = folder / "deliveries/completed/delivery.json"
    both_pins = restored_completion | {"delivery_sha256": sha(receipt.read_bytes())}
    assert library_index.verified_delivery(folder, both_pins)["folder"] == "deliveries/completed"


@pytest.mark.parametrize("delivery_id", [None, 7, "", ".", "..", ".hidden", "a/b", "a\\b"])
def test_verified_delivery_refuses_invalid_delivery_id(tmp_path: Path, delivery_id: object) -> None:
    _, _, completion = _completed_run(tmp_path)
    completion["delivery_id"] = delivery_id
    with pytest.raises(library_index.Refused, match="invalid delivery_id"):
        library_index.verified_delivery(tmp_path / RUN, completion)


@pytest.mark.parametrize(
    ("fault", "reason"),
    [
        ("conflicting-id", "no delivery folder holds"),
        ("missing-id", "no delivery folder holds"),
        ("conflicting-report-pin", "different report"),
    ],
)
def test_verified_delivery_refuses_inconsistent_pins(
    tmp_path: Path, fault: str, reason: str
) -> None:
    _, original, completion = _completed_run(tmp_path)
    _change_completion_receipt(tmp_path, original, completion, fault)
    folder = tmp_path / RUN
    with pytest.raises(library_index.Refused, match=reason):
        library_index.verified_delivery(folder, library_index.report_completion(folder))


def test_archive_reopens_selected_legacy_receipt(tmp_path: Path) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, name, completion = _completed_run(source)
    _change_completion_receipt(source, name, completion, "legacy-valid")
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})
    assert archive.verify_sealed_archive(bundle) == manifest
    folder = bundle / RUN
    delivery = library_index.verified_delivery(folder, library_index.report_completion(folder))
    assert delivery["folder"] == "deliveries/alternate"


def test_restore_refuses_archive_whose_completion_was_removed(tmp_path: Path) -> None:
    source, bundle, restored = (tmp_path / name for name in ("source", "archive", "restored"))
    digest, name, _ = _completed_run(source)
    archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})
    (bundle / RUN / name).unlink()
    with pytest.raises(archive.SealedArchiveError, match="completion record"):
        archive.restore_sealed_archive(archive_dir=bundle, root=restored)
    assert not restored.exists()


def test_archive_refuses_matching_backslash_handoffs(tmp_path: Path) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, _, _ = _completed_run(source, "backslash")
    with pytest.raises(archive.SealedArchiveError, match="Invalid selected handoff path"):
        archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})
    assert not bundle.exists()


def test_restored_legacy_handoff_reopens_with_signal_sealed_handoff(tmp_path: Path) -> None:
    source, bundle, restored = (tmp_path / name for name in ("source", "archive", "restored"))
    digest, _, expected = _completed_run(source, legacy=True)
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})
    assert archive.verify_sealed_archive(bundle) == manifest
    assert archive.restore_sealed_archive(archive_dir=bundle, root=restored) == manifest
    folder = restored / RUN
    completion = library_index.report_completion(folder)
    assert completion == expected
    delivery = library_index.verified_delivery(folder, completion)
    assert delivery["manifest_sha256"] == digest
    assert set(delivery["handoffs"]) == {"CP-0", "CP-1"}
    assert cpos_history.run_signal_authority(folder).to_dict() == _SIGNAL


@pytest.mark.parametrize(
    ("fault", "reason"),
    [
        ("missing_signal", "required regular archive file is missing"),
        ("stray_signal", "must not carry a signal sidecar"),
        ("signal_pin", "Invalid legacy signal origin"),
        ("issues", "Invalid legacy signal origin"),
        ("request_sha256", "differs from its pinned digest"),
        ("response_sha256", "Legacy response pin mismatch"),
        ("response_bytes", "differs from its pinned digest"),
        ("review_sha256", "differs from its pinned digest"),
        ("news", "Invalid legacy signal origin"),
        ("extra_origin", "Invalid legacy signal origins"),
    ],
)
def test_archive_refuses_invalid_legacy_handoffs(tmp_path: Path, fault: str, reason: str) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, _, _ = _completed_run(source, fault, legacy=True)
    with pytest.raises(archive.SealedArchiveError, match=reason):
        archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})
    assert not bundle.exists()
