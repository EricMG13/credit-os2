"""Verify restored Phase 7 completion records through the production report readers."""

import json
import os
import shutil
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any, BinaryIO, cast

import pytest
from library_fixtures import method, method_block, model_call
from test_credit_os_catalogue import CONTEXT
from test_iq_70a_sealed_archive import HANDOFF, NEWS, PORTFOLIO, RUN, SELECTED, world
from test_iq_70a_sealed_archive import populate as _populate
from test_iq_70a_sealed_archive import sha as _sha

from deploy_workflow import analysis_projection, credit_snapshot, library_index, update_library
from deploy_workflow.changes import PriorRun, history_snapshot
from deploy_workflow.credit_os import evidence
from deploy_workflow.credit_os_catalogue import context_values, pinned_context
from deploy_workflow.handoff_contract import SignalAuthorityRevoked
from deploy_workflow.inbox import runs as inbox_runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.owners import cpos_history
from deploy_workflow.owners.cpos import HandoffPlan
from tools import sealed_archive as archive

__all__ = ["world"]

populate = cast(Callable[[Path, Mapping[str, bytes]], None], _populate)
sha = cast(Callable[[bytes], str], _sha)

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
_SNAPSHOT_RUN = {
    **_RUN,
    "pathway": "credit_snapshot",
    "case_kind": "public",
    "requested_modules": ["CP-1", "CP-MODEL", "CP-1A", "CP-2"],
}
_SNAPSHOT_VIEW = _REPORT_VIEW | {"run": _SNAPSHOT_RUN}
_CALLS = "live/calls.jsonl"
_LOOP = "live/loop.json"
_PRIOR_HANDOFF = "prior/CP-1.md"
_RV_SNAPSHOT = "inputs/rv_snapshot_current.json"
_WORKFLOW_CONTEXT = b'{"issuer_id":"issuer","as_of":"2026-12-30"}'


def _completion_file(completion: dict[str, object]) -> tuple[str, bytes]:
    raw = json.dumps(completion).encode()
    return f"completed-{sha(raw)}.json", raw


def _replace_completion(folder: Path, original: str, completion: dict[str, object]) -> None:
    name, raw = _completion_file(completion)
    (folder / original).unlink()
    (folder / name).write_bytes(raw)


def _rewrite_run_records(
    folder: Path, digest: str, **edits: dict[str, Any]
) -> tuple[str, dict[str, Any]]:
    seal_path = folder / f"delivery-{digest}.json"
    workflow_path = folder / "workflow.json"
    receipt_path = folder / "deliveries/completed/delivery.json"
    records = {"seal": seal_path, "workflow": workflow_path, "receipt": receipt_path}
    [completion_path] = folder.glob("completed-*.json")
    completion = json.loads(completion_path.read_bytes()) | edits.get("completion", {})
    for name, key in (
        ("seal", "delivery_manifest_sha256"),
        ("workflow", "workflow_sha256"),
        ("receipt", "delivery_sha256"),
    ):
        if name not in edits:
            continue
        path = records[name]
        raw = json.dumps(json.loads(path.read_bytes()) | edits[name]).encode()
        completion[key] = sha(raw)
        if name == "seal":
            digest = sha(raw)
            path.unlink()
            path = path.with_name(f"delivery-{digest}.json")
        path.write_bytes(raw)
    _replace_completion(folder, completion_path.name, completion)
    return digest, completion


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
    root: Path, *, legacy: bool, view_has_run: bool = True, answered: bool = False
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
    if answered:
        files, handoffs["CP-1"], _ = _answered_handoff(_SNAPSHOT_RUN)
        attempts.update(files)
    cp0 = HANDOFF["path"].replace("/CP-1/", "/CP-0/")
    seal: dict[str, object] = {
        "run": _SNAPSHOT_RUN,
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
    view = json.dumps(_SNAPSHOT_VIEW).encode()
    outputs["view.json"] = view if view_has_run else b'{"mode":"candidate"}'
    outputs["report-view.json"] = b'{"blocks":[]}'
    pins = {name: sha(raw) for name, raw in outputs.items()}
    receipt_record = {"files": pins, "kind": "manual_handoff_delivery", **_SIGNAL_SEAL}
    receipt = json.dumps(receipt_record).encode()
    workflow = json.dumps({"run": _SNAPSHOT_RUN, "execution": "retained-response-replay"}).encode()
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
    view = json.dumps(_SNAPSHOT_VIEW).encode() if view_has_run else b'{"mode":"candidate"}'
    assert pins == {
        "CP-1.md": sha(b"md"),
        "CP-1A.md": sha(b"md"),
        "CP-2.md": sha(b"md"),
        "view.json": sha(view),
        "report-view.json": sha(b'{"blocks":[]}'),
    }
    assert {path: (restored / path).read_bytes() for path in attempts} == attempts
    authority = cpos_history.run_signal_authority(folder, manifest_sha=digest)
    assert authority.signal_store_id == "store-1"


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


def test_snapshot_only_legacy_origin_requires_snapshot_completion(tmp_path: Path) -> None:
    digest, _, _ = _snapshot_run(tmp_path, legacy=True)
    folder = tmp_path / RUN
    authority = cpos_history.run_signal_authority(folder, manifest_sha=digest)
    assert authority.signal_store_id == "store-1"
    _rewrite_run_records(folder, digest, completion={"kind": "cpos-markdown-delivery/1"})
    with pytest.raises(SignalAuthorityRevoked, match="signal_authority_legacy_origin_invalid"):
        cpos_history.run_signal_authority(folder, manifest_sha=digest)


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


def _inbox_record(name: str, parent: str) -> dict[str, object]:
    return {
        "id": name,
        "pathway": "full",
        "folder": name,
        "status": "finished" if parent else "interrupted",
        "claimed_at": "2026-12-30T10:00:00+00:00",
        "resumed_from": parent,
    }


def _seal_execution(folder: Path, digest: str, mode: str) -> str:
    return _rewrite_run_records(folder, digest, seal={"module_execution": {"CP-1": mode}})[0]


def _resumed_run(
    root: Path,
    *,
    select_ancestor: bool = False,
    ancestor_calls: bool = True,
    synthetic: bool = True,
) -> str:
    digest, _, _ = _completed_run(root, answered=True)
    mode = "synthetic" if ancestor_calls and synthetic else "live-provider"
    sealed = _seal_execution(root / RUN, digest, mode)
    child = (root / RUN).with_name("r2")
    (root / RUN).rename(child)
    if select_ancestor:
        _completed_run(root, answered=True)
        assert _seal_execution(root / RUN, digest, mode) == sealed
    populate(
        root,
        {
            "_engine/state/r2.json": json.dumps(_inbox_record("r2", "r1")).encode(),
            "_engine/state/r1.json": json.dumps(_inbox_record("r1", "")).encode(),
            f"{RUN}/workflow.json": (child / "workflow.json").read_bytes(),
        },
    )
    if ancestor_calls:
        populate(root, {f"{RUN}/{_CALLS}": _call_log(synthetic=synthetic)})
    return sealed


def _assert_execution(folder: Path, expected: str, label: str) -> None:
    _, workflow, _ = library_index.workflow_run(folder)
    completion = library_index.report_completion(folder)
    assert completion["module_execution"] == {"CP-1": "live-provider"}
    shown = library_index.displayed_execution(folder, workflow, completion["module_execution"])
    assert shown == {"CP-1": expected}
    admitted = library_index.admit_run(folder, folder.parent, method())
    assert [module["execution"] for module in admitted["modules"]] == [label]


@pytest.mark.parametrize(
    "case", ["provider", "provider-no-log", "synthetic", "resumed", "resumed-selected"]
)
def test_answered_run_preserves_library_execution_after_restore(tmp_path: Path, case: str) -> None:
    source, bundle, restored = (tmp_path / name for name in ("source", "archive", "restored"))
    resumed = case.startswith("resumed")
    selected = case == "resumed-selected"
    synthetic = resumed or case == "synthetic"
    has_log = case != "provider-no-log"
    name = "r2" if resumed else "r1"
    folder = f"_engine/runs/{name}"
    if resumed:
        digest = _resumed_run(source, select_ancestor=selected)
    else:
        digest, _, _ = _completed_run(source, answered=True)
        if has_log:
            populate(source, {f"{folder}/{_CALLS}": _call_log(synthetic=synthetic)})
    expected = "synthetic" if synthetic else "live-provider"
    if not resumed:
        digest = _seal_execution(source / folder, digest, expected)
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
    assert (calls in run_paths) is (has_log and (not resumed or selected))
    if has_log:
        assert (restored / calls).read_bytes() == (source / calls).read_bytes()
    else:
        assert not (restored / calls).exists()
    if resumed:
        records, unreadable = inbox_runs.load_readable(Layout(restored))
        assert [(record.id, record.resumed_from) for record in records] == [
            ("r1", ""),
            ("r2", "r1"),
        ]
        assert unreadable == []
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
        digest = _resumed_run(source, synthetic=False)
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


@pytest.mark.parametrize("call_config", ["copilot-sol", "sol"], ids=["exact", "historical-alias"])
def test_completed_loop_metadata_round_trips_to_the_library(
    tmp_path: Path, call_config: str
) -> None:
    source, bundle, restored = (tmp_path / name for name in ("source", "archive", "restored"))
    digest, _, _ = _completed_run(source, answered=True)
    loop = f"{RUN}/{_LOOP}"
    call = model_call(_RUN, "CP-1", config_id=call_config)
    populate(
        source, {loop: b'{"config": "copilot-sol"}', f"{RUN}/{_CALLS}": json.dumps(call).encode()}
    )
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
    [
        (b"{not json", "sealed archive could not be read"),
        (b"[]", "Expected a JSON object"),
        (b'{"config":null}', "Invalid loop configuration"),
        (b'{"config":[]}', "Invalid loop configuration"),
        (b'{"config":"  "}', "Invalid loop configuration"),
        (b'{"config":"copilot-other"}', "configuration differs from the loop"),
    ],
)
def test_archive_and_verify_refuse_invalid_loop_metadata(
    tmp_path: Path, raw: bytes, reason: str
) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, _, _ = _completed_run(source, answered=True)
    runs = {"r1": digest}
    call = model_call(_RUN, "CP-1", config_id="copilot-sol")
    populate(source, {f"{RUN}/{_CALLS}": json.dumps(call).encode()})
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs=runs)
    for root in (source, bundle):
        populate(root, {f"{RUN}/{_LOOP}": raw})
    _relist_archive_files(bundle, manifest)
    _assert_archive_and_verify_refuse(source, bundle, runs, reason)


def test_archive_and_verify_refuse_blank_call_log_records(tmp_path: Path) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, _, _ = _completed_run(source, answered=True)
    log = _call_log(synthetic=False)
    populate(source, {f"{RUN}/{_CALLS}": log})
    runs = {"r1": digest}
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs=runs)
    for root in (source, bundle):
        (root / RUN / _CALLS).write_bytes(log + b"\n" + log)
    _relist_archive_files(bundle, manifest)
    _assert_archive_and_verify_refuse(source, bundle, runs, "Blank line")


@pytest.mark.parametrize("resumed", [False, True], ids=["direct", "ancestor"])
@pytest.mark.parametrize("growth", [False, True], ids=["already-oversize", "grows-after-stat"])
def test_archive_and_verify_bound_call_logs_before_and_during_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, resumed: bool, growth: bool
) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest = _resumed_run(source) if resumed else _completed_run(source, answered=True)[0]
    log = _call_log(synthetic=resumed)
    populate(source, {f"{RUN}/{_CALLS}": log})
    runs = {"r2" if resumed else "r1": digest}
    archive.archive_sealed_files(root=source, destination=bundle, runs=runs)
    cap = 4096
    monkeypatch.setattr(archive, "MAX_FILE_BYTES", cap)
    if growth:
        _grow_call_log_during_copy(monkeypatch, cap)
    else:
        for root in (source, bundle):
            (root / RUN / _CALLS).write_bytes(b" " * (cap + 1))
    _assert_archive_and_verify_refuse(source, bundle, runs, "Archive file exceeds its size limit")


def _grow_call_log_during_copy(monkeypatch: pytest.MonkeyPatch, cap: int) -> None:
    copy = archive._copy

    def grow(reader, writer=None, limit=None):
        if str(reader.name).endswith(_CALLS):
            assert limit == cap
            with Path(reader.name).open("ab") as appended:
                appended.write(b" " * cap)
        return copy(reader, writer, limit)

    monkeypatch.setattr(archive, "_copy", grow)


def test_unparsed_delivery_json_can_exceed_parse_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, _, _ = _completed_run(source)
    large = b'{"data":"' + b"x" * 20_000 + b'"}'
    receipt = _pin_delivery_file(source / RUN, "retained.json", large)
    _rewrite_run_records(source / RUN, digest, completion={"delivery_sha256": receipt})
    monkeypatch.setattr(archive, "_MAX_JSON", 16_384)
    monkeypatch.setattr(archive, "MAX_FILE_BYTES", 32_768)
    runs = {"r1": digest}
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs=runs)
    assert archive.verify_sealed_archive(bundle) == manifest
    target = bundle / RUN / "deliveries/completed/retained.json"
    assert target.read_bytes() == large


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


@pytest.mark.parametrize("path_only", [False, True], ids=["dir-fd", "path-only"])
def test_restore_rolls_back_when_an_unselected_ancestor_directory_is_dirty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, path_only: bool
) -> None:
    if path_only:
        monkeypatch.setattr(archive, "_DIR_FLAGS", 0)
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
    _rewrite_run_records(folder, new_digest, workflow={"execution": "host-session"})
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


@pytest.mark.parametrize(
    ("mode", "reason"),
    [
        ("retained-response-replay", "Completion execution differs from the workflow"),
        (None, "Invalid completion execution mode"),
        ("unknown", "Invalid completion execution mode"),
    ],
)
def test_archive_and_verify_check_run_level_completion_execution(
    tmp_path: Path, mode: object, reason: str
) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, _, _ = _completed_run(source)
    _rewrite_run_records(
        source / RUN,
        digest,
        workflow={"execution": "synthetic"},
        completion={"execution": "synthetic"},
    )
    runs = {"r1": digest}
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs=runs)
    for root in (source, bundle):
        _rewrite_run_records(root / RUN, digest, completion={"execution": mode})
    _relist_archive_files(bundle, manifest)
    _assert_archive_and_verify_refuse(source, bundle, runs, reason)


@pytest.mark.parametrize(
    ("snapshot", "reason"),
    [
        (True, "Invalid snapshot run scope"),
        (False, "Completed module execution differs from the workflow"),
    ],
    ids=["snapshot", "report"],
)
def test_archive_and_verify_use_completion_execution_without_workflow_mode(
    tmp_path: Path, snapshot: bool, reason: str
) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    if snapshot:
        digest, _, _ = _snapshot_run(source, legacy=False)
        workflow = json.dumps({"run": _SNAPSHOT_RUN}).encode()
        (source / RUN / "workflow.json").write_bytes(workflow)
        _rewrite_run_records(source / RUN, digest, completion={"workflow_sha256": sha(workflow)})
    else:
        digest, _, _ = _completed_run(source)
        _rewrite_run_records(
            source / RUN, digest, completion={"module_execution": {"CP-1": "synthetic"}}
        )
    runs = {"r1": digest}
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs=runs)
    for root in (source, bundle):
        _rewrite_run_records(root / RUN, digest, completion={"execution": "live-provider"})
    _relist_archive_files(bundle, manifest)
    _assert_archive_and_verify_refuse(source, bundle, runs, reason)


@pytest.mark.parametrize("mode", ["host-session", "synthetic", "retained-response-replay"])
def test_archive_accepts_known_completed_execution_modes(tmp_path: Path, mode: str) -> None:
    source, bundle, restored = (tmp_path / name for name in ("source", "archive", "restored"))
    digest, _, _ = _completed_run(source, answered=mode == "host-session")
    recorded = {"module_execution": {"CP-1": mode}}
    digest, completion = _rewrite_run_records(
        source / RUN, digest, workflow={"execution": mode}, seal=recorded, completion=recorded
    )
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


def test_restored_instructions_are_usable_by_download_staging(tmp_path: Path) -> None:
    source, bundle, restored = (tmp_path / name for name in ("source", "archive", "restored"))
    digest, _, _ = _completed_run(source, answered=True)
    relative = "instructions/CP-1.md"
    raw = (source / RUN / relative).read_bytes()
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})
    assert {"path": f"{RUN}/{relative}", "sha256": sha(raw), "bytes": len(raw)} in (
        manifest["runs"][0]["files"]
    )
    assert archive.restore_sealed_archive(archive_dir=bundle, root=restored) == manifest
    folder = restored / RUN
    assert update_library.checked_bytes(folder / relative, sha(raw), relative) == raw
    _, workflow, _ = library_index.workflow_run(folder)
    issues: list[str] = []
    rows = evidence.instruction_rows(workflow, folder.name, issues)
    run = {"folder": folder.name, "evidence": {"zip": None, "record": {"instructions": rows}}}
    downloads = tmp_path / "library"
    update_library.handoff_zip(downloads, folder.parents[1], run, {})
    assert not issues
    assert (downloads / "downloads/r1/instructions/CP-1.md").read_bytes() == raw


@pytest.mark.parametrize("path_only", [False, True], ids=["path-and-digest", "path-only-pin"])
@pytest.mark.parametrize(
    ("fault", "reason"),
    [
        ("missing", "required regular archive file is missing"),
        ("changed", "pinned digest"),
        ("traversal", "Invalid archive path segment"),
    ],
)
def test_archive_and_verify_refuse_invalid_workflow_instructions(
    tmp_path: Path, fault: str, reason: str, path_only: bool
) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, _, _ = _completed_run(source, answered=True)
    relative = "instructions/CP-1.md"
    if path_only:
        _rewrite_run_records(source / RUN, digest, workflow={"instructions": {"CP-1": relative}})
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})
    for root in (source, bundle):
        target = root / RUN / relative
        if fault == "missing":
            target.unlink()
        elif fault == "changed":
            target.write_bytes(b"changed")
        else:
            path = "../CP-1.md"
            pin = path if path_only else {"path": path, "sha256": sha(target.read_bytes())}
            _rewrite_run_records(root / RUN, digest, workflow={"instructions": {"CP-1": pin}})
    _relist_archive_files(bundle, manifest)
    _assert_archive_and_verify_refuse(source, bundle, {"r1": digest}, reason)


def test_archive_and_verify_bind_digest_bearing_instructions_to_request(tmp_path: Path) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, _, _ = _completed_run(source, answered=True)
    runs = {"r1": digest}
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs=runs)
    relative = "instructions/CP-1.md"
    replacement = b"Different instructions with a matching workflow digest"
    for root in (source, bundle):
        folder = root / RUN
        (folder / relative).write_bytes(replacement)
        pin = {"path": relative, "sha256": sha(replacement)}
        _rewrite_run_records(folder, digest, workflow={"instructions": {"CP-1": pin}})
    _relist_archive_files(bundle, manifest)
    _assert_archive_and_verify_refuse(source, bundle, runs, "instructions differ from the request")


def _history_run(root: Path) -> tuple[str, dict[str, bytes]]:
    run = _RUN | {
        "pathway": "deep_credit_assessment",
        "case_kind": "public",
        "requested_modules": ["CP-1", "CP-8"],
    }
    identities = dict.fromkeys(("workflow", "seal", "view"), run)
    digest, _, _ = _completed_run(root, identities=identities)
    prior = b"Prior CP-1 handoff"
    rv = json.dumps(
        {
            "requestedAsOf": "2026-12-30",
            "selectedSnapshotDate": "2026-12-29",
            "maxQuoteDate": "2026-12-29",
        }
    ).encode()
    workflow = {
        "execution": "retained-response-replay",
        "instructions": {},
        "sources": {_PRIOR_HANDOFF: {"path": _PRIOR_HANDOFF, "sha256": sha(prior)}},
        "prior": {
            "folder": "earlier",
            "run_id": "earlier",
            "as_of": "2026-09-30",
            "pathway": "deep_credit_assessment",
            "earlier_format": False,
            "methods_changed": [],
            "started_at": None,
            "modules": ["CP-1"],
            "handoff_sha256": {"CP-1": sha(prior)},
        },
        "rv_snapshot_pins": [
            {
                "role": "current",
                "folder": "r1",
                "requested_as_of": "2026-12-30",
                "selected_snapshot_date": "2026-12-29",
                "max_quote_date": "2026-12-29",
                "path": _RV_SNAPSHOT,
                "content_sha256": sha(rv),
            },
            {
                "role": "prior",
                "folder": "earlier",
                "requested_as_of": "2026-09-30",
                "gap": "No eligible RV snapshot",
            },
        ],
    }
    _rewrite_run_records(root / RUN, digest, workflow=workflow)
    files = {_PRIOR_HANDOFF: prior, _RV_SNAPSHOT: rv}
    populate(root, {f"{RUN}/{path}": raw for path, raw in files.items()})
    populate(root, {f"{RUN}/inputs/{sha(prior)}": prior})
    return digest, files


def test_restored_history_reopens_pinned_prior_and_rv_snapshots(tmp_path: Path) -> None:
    source, bundle, restored = (tmp_path / name for name in ("source", "archive", "restored"))
    digest, files = _history_run(source)
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})
    assert archive.verify_sealed_archive(bundle) == manifest
    inventory = {entry["path"]: entry["sha256"] for entry in manifest["runs"][0]["files"]}
    for path, raw in files.items():
        assert inventory[f"{RUN}/{path}"] == sha(raw)
    assert archive.restore_sealed_archive(archive_dir=bundle, root=restored) == manifest
    folder = restored / RUN
    plan = HandoffPlan.model_validate_json((folder / "workflow.json").read_bytes())
    inputs = cpos_history.from_plan(folder, plan)
    assert inputs.handoffs == {_PRIOR_HANDOFF: files[_PRIOR_HANDOFF]}
    assert [pin.gap for pin in inputs.rv_snapshot_pins] == [None, "No eligible RV snapshot"]
    assert (folder / _RV_SNAPSHOT).read_bytes() == files[_RV_SNAPSHOT]


@pytest.mark.parametrize(
    ("fault", "reason"),
    [
        ("wrong-cutoff", "expected one current pin matching the run cutoff"),
        ("missing-prior", "prior pins must cover every admitted prior and cutoff"),
    ],
)
def test_archive_and_verify_refuse_rv_pins_that_disagree_with_history(
    tmp_path: Path, fault: str, reason: str
) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, files = _history_run(source)
    runs = {"r1": digest}
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs=runs)
    for root in (source, bundle):
        folder = root / RUN
        pins = json.loads((folder / "workflow.json").read_bytes())["rv_snapshot_pins"]
        if fault == "wrong-cutoff":
            cutoff = "2026-12-31"
            artifact = json.loads(files[_RV_SNAPSHOT]) | {"requestedAsOf": cutoff}
            raw = json.dumps(artifact).encode()
            (folder / _RV_SNAPSHOT).write_bytes(raw)
            pins[0].update(requested_as_of=cutoff, content_sha256=sha(raw))
        else:
            pins.pop()
        _rewrite_run_records(folder, digest, workflow={"rv_snapshot_pins": pins})
    _relist_archive_files(bundle, manifest)
    _assert_archive_and_verify_refuse(source, bundle, runs, reason)


@pytest.mark.parametrize("missing", [True, False], ids=["missing", "unexpected"])
def test_archive_and_verify_refuse_prior_source_names_that_disagree_with_history(
    tmp_path: Path, missing: bool
) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, _ = _history_run(source)
    runs = {"r1": digest}
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs=runs)
    raw = b"Prior CP-2 handoff"
    for root in (source, bundle):
        folder = root / RUN
        workflow = json.loads((folder / "workflow.json").read_bytes())
        if missing:
            workflow["prior"]["modules"].append("CP-2")
            workflow["prior"]["handoff_sha256"]["CP-2"] = sha(raw)
        else:
            path = "prior/CP-2.md"
            workflow["sources"][path] = {"path": path, "sha256": sha(raw)}
            populate(folder, {path: raw, f"inputs/{sha(raw)}": raw})
        _rewrite_run_records(folder, digest, workflow=workflow)
    _relist_archive_files(bundle, manifest)
    reason = "Prior source names differ from the pinned prior run"
    _assert_archive_and_verify_refuse(source, bundle, runs, reason)


def test_archive_and_verify_refuse_prior_sources_without_a_prior(tmp_path: Path) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, _ = _history_run(source)
    runs = {"r1": digest}
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs=runs)
    for root in (source, bundle):
        folder = root / RUN
        workflow = json.loads((folder / "workflow.json").read_bytes())
        workflow["run"]["requested_modules"].remove("CP-8")
        workflow["prior"] = None
        workflow["rv_snapshot_pins"].pop()
        _rewrite_run_records(folder, digest, workflow=workflow)
    _relist_archive_files(bundle, manifest)
    reason = "Prior source names differ from the pinned prior run"
    _assert_archive_and_verify_refuse(source, bundle, runs, reason)


@pytest.mark.parametrize(
    ("fault", "reason"),
    [
        ("immediate-prior", "the frozen history must end with the immediate prior"),
        ("ineligible", "outside the requested comparison scope"),
        ("handoff-digest", "the immediate handoff differs from the frozen history"),
        ("overflow-without-rv", "overflow requires a frozen history"),
    ],
)
def test_archive_and_verify_refuse_inconsistent_frozen_history(
    tmp_path: Path, fault: str, reason: str
) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, _ = _history_run(source)
    runs = {"r1": digest}
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs=runs)
    for root in (source, bundle):
        folder = root / RUN
        workflow = json.loads((folder / "workflow.json").read_bytes())
        prior = workflow["prior"]
        prior.update(
            issuer_id="other-issuer" if fault == "ineligible" else _RUN["issuer_id"],
            case_kind="public",
            workflow_sha256=sha(b"Earlier workflow"),
            manifest_sha256=sha(b"Earlier delivery manifest"),
        )
        summary = {"run": prior["folder"], "as_of": prior["as_of"], "pathway": prior["pathway"]}
        frozen = prior | {"snapshot": {"summary": summary}}
        workflow["prior_runs"] = [frozen]
        if fault == "immediate-prior":
            frozen["run_id"] = "different-run"
        elif fault == "handoff-digest":
            pin = workflow["sources"][_PRIOR_HANDOFF]
            (folder / "inputs" / pin["sha256"]).unlink()
            raw = b"Different prior CP-1 handoff"
            replacement_sha = sha(raw)
            pin["sha256"] = replacement_sha
            populate(folder, {_PRIOR_HANDOFF: raw, f"inputs/{replacement_sha}": raw})
        elif fault == "overflow-without-rv":
            workflow.update(prior_runs=[], overflow_count=1, rv_snapshot_pins=[])
            (folder / _RV_SNAPSHOT).unlink()
        _rewrite_run_records(folder, digest, workflow=workflow)
    _relist_archive_files(bundle, manifest)
    _assert_archive_and_verify_refuse(source, bundle, runs, reason)


def test_archive_and_verify_refuse_rv_snapshot_with_inconsistent_pin_date(tmp_path: Path) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, _ = _history_run(source)
    runs = {"r1": digest}
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs=runs)
    for root in (source, bundle):
        folder = root / RUN
        pins = json.loads((folder / "workflow.json").read_bytes())["rv_snapshot_pins"]
        pins[0]["selected_snapshot_date"] = "2026-12-28"
        _rewrite_run_records(folder, digest, workflow={"rv_snapshot_pins": pins})
    _relist_archive_files(bundle, manifest)
    reason = "manifest metadata mismatches artifact"
    _assert_archive_and_verify_refuse(source, bundle, runs, reason)


@pytest.mark.parametrize("relative", [_PRIOR_HANDOFF, _RV_SNAPSHOT], ids=["prior-handoff", "rv"])
@pytest.mark.parametrize("changed", [False, True], ids=["missing", "changed"])
def test_archive_and_verify_refuse_missing_or_changed_history_evidence(
    tmp_path: Path, relative: str, changed: bool
) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, _ = _history_run(source)
    runs = {"r1": digest}
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs=runs)
    for root in (source, bundle):
        path = root / RUN / relative
        if changed:
            path.write_bytes(b"changed")
        else:
            path.unlink(missing_ok=True)
    _relist_archive_files(bundle, manifest)
    reason = "pinned digest" if changed else "required regular archive file is missing"
    _assert_archive_and_verify_refuse(source, bundle, runs, reason)


@pytest.mark.parametrize(
    ("field", "reason"),
    [("sources", "Invalid archive path segment"), ("rv_snapshot_pins", "Invalid RV snapshot pin")],
)
def test_archive_and_verify_refuse_history_pin_traversal(
    tmp_path: Path, field: str, reason: str
) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, files = _history_run(source)
    runs = {"r1": digest}
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs=runs)
    for root in (source, bundle):
        folder = root / RUN
        record = json.loads((folder / "workflow.json").read_bytes())
        if field == "sources":
            path = "prior/../CP-1.md"
            record[field] = {path: {"path": path, "sha256": sha(files[_PRIOR_HANDOFF])}}
        else:
            record[field][0]["path"] = "inputs/../rv_snapshot_current.json"
        _rewrite_run_records(folder, digest, workflow={field: record[field]})
    _relist_archive_files(bundle, manifest)
    _assert_archive_and_verify_refuse(source, bundle, runs, reason)


def _replace_workflow(folder: Path, workflow: Mapping[str, object]) -> bytes:
    raw = json.dumps(dict(workflow), indent=2).encode()
    (folder / "workflow.json").write_bytes(raw)
    [completion_path] = folder.glob("completed-*.json")
    completion = json.loads(completion_path.read_bytes()) | {"workflow_sha256": sha(raw)}
    _replace_completion(folder, completion_path.name, completion)
    return raw


def _canonical_plan_run(root: Path, *, answered: bool = False) -> tuple[str, dict[str, Any]]:
    run = _RUN | {
        "pathway": "lite_credit_assessment",
        "case_kind": "public",
        "requested_modules": ["CP-1"],
    }
    identities = dict.fromkeys(("workflow", "seal", "view"), run)
    digest, _, _ = _completed_run(root, identities=identities, answered=answered)
    folder = root / RUN
    workflow: dict[str, Any] = json.loads((folder / "workflow.json").read_bytes())
    source_sha = sha(_WORKFLOW_CONTEXT)
    populate(folder, {f"inputs/{source_sha}": _WORKFLOW_CONTEXT})
    workflow["sources"] = {"context": {"path": "context.json", "sha256": source_sha}}
    if answered:
        workflow.update(max_attempts=1, provider_cap_usd="75")
    else:
        workflow.update(instructions={}, execution="retained-response-replay")
    _replace_workflow(folder, workflow)
    return digest, workflow


def _write_rv_snapshot(
    folder: Path, role: str, run_folder: str, as_of: str, snapshot_date: str
) -> dict[str, str]:
    raw = json.dumps(
        {
            "requestedAsOf": as_of,
            "selectedSnapshotDate": snapshot_date,
            "maxQuoteDate": snapshot_date,
        }
    ).encode()
    path = _RV_SNAPSHOT if role == "current" else f"inputs/rv_snapshot_prior_{run_folder}.json"
    populate(folder, {path: raw})
    return {
        "role": role,
        "folder": run_folder,
        "requested_as_of": as_of,
        "selected_snapshot_date": snapshot_date,
        "max_quote_date": snapshot_date,
        "path": path,
        "content_sha256": sha(raw),
    }


def _current_rv_plan_run(root: Path) -> tuple[str, dict[str, Any]]:
    digest, workflow = _canonical_plan_run(root)
    folder = root / RUN
    workflow["rv_snapshot_pins"] = [
        _write_rv_snapshot(folder, "current", "r1", "2026-12-30", "2026-12-29")
    ]
    _replace_workflow(folder, workflow)
    return digest, workflow


def _round_trip_plan(
    tmp_path: Path, digest: str
) -> tuple[Path, HandoffPlan, cpos_history.EarlierInputs]:
    source, bundle, restored = (tmp_path / name for name in ("source", "archive", "restored"))
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})
    assert archive.verify_sealed_archive(bundle) == manifest
    assert archive.restore_sealed_archive(archive_dir=bundle, root=restored) == manifest
    folder = restored / RUN
    raw = (folder / "workflow.json").read_bytes()
    assert (source / RUN / "workflow.json").read_bytes() == raw
    assert (bundle / RUN / "workflow.json").read_bytes() == raw
    plan = HandoffPlan.validate_historical_json(raw)
    return folder, plan, cpos_history.from_plan(folder, plan)


@pytest.mark.parametrize(
    ("fields", "minimal"),
    [
        pytest.param({"rv_snapshot_pins": []}, False, id="empty-rv-no-prior"),
        pytest.param({"rv_snapshot_pins": [], "prior": None}, False, id="empty-rv-null-prior"),
        pytest.param({}, False, id="no-rv-full-workflow"),
        pytest.param({}, True, id="no-rv-minimal-workflow"),
    ],
)
def test_archive_and_verify_refuse_cp8_without_prior(
    tmp_path: Path, fields: dict[str, object], minimal: bool
) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, workflow = _canonical_plan_run(source)
    runs = {"r1": digest}
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs=runs)
    workflow.update(fields)
    workflow["run"]["requested_modules"].append("CP-8")
    reason = "CP-8 and the prior/ sources go together with the prior run"
    if minimal:
        del workflow["execution"]
        reason = r"execution\n  Field required"
    for root in (source, bundle):
        _replace_workflow(root / RUN, workflow)
    _relist_archive_files(bundle, manifest)
    _assert_archive_and_verify_refuse(source, bundle, runs, reason)


@pytest.mark.parametrize(
    ("omit", "reason"),
    [
        pytest.param(True, "Field required", id="missing"),
        pytest.param(False, "Dictionary should have at least 1 item", id="empty"),
    ],
)
def test_archive_and_verify_require_sources_for_current_rv(
    tmp_path: Path, omit: bool, reason: str
) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, workflow = _current_rv_plan_run(source)
    runs = {"r1": digest}
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs=runs)
    source_sha = workflow["sources"]["context"]["sha256"]
    if omit:
        del workflow["sources"]
    else:
        workflow["sources"] = {}
    for root in (source, bundle):
        _replace_workflow(root / RUN, workflow)
        (root / RUN / "inputs" / source_sha).unlink()
    _relist_archive_files(bundle, manifest)
    _assert_archive_and_verify_refuse(source, bundle, runs, rf"sources\n  {reason}")


def test_restored_current_rv_plan_reopens_with_recorded_source(tmp_path: Path) -> None:
    digest, workflow = _current_rv_plan_run(tmp_path / "source")
    folder, plan, inputs = _round_trip_plan(tmp_path, digest)
    assert inputs.prior is None
    assert inputs.runs == ()
    pins = [pin.model_dump(exclude_none=True) for pin in inputs.rv_snapshot_pins]
    assert pins == workflow["rv_snapshot_pins"]
    context = plan.sources["context"]
    assert context.path == "context.json"
    assert context.sha256 == sha(_WORKFLOW_CONTEXT)
    assert (folder / "inputs" / context.sha256).read_bytes() == _WORKFLOW_CONTEXT


def test_restored_frozen_history_reopens_with_current_and_prior_rv(tmp_path: Path) -> None:
    source = tmp_path / "source"
    digest, files = _history_run(source)
    folder = source / RUN
    workflow = json.loads((folder / "workflow.json").read_bytes())
    prior = workflow["prior"]
    prior.update(
        issuer_id=_RUN["issuer_id"],
        case_kind="public",
        workflow_sha256=sha(b"Earlier workflow"),
        manifest_sha256=sha(b"Earlier delivery manifest"),
    )
    prior_run = PriorRun.model_validate_json(json.dumps(prior))
    snapshot = history_snapshot(prior_run, {"CP-1": files[_PRIOR_HANDOFF]})
    workflow["prior_runs"] = [prior | {"snapshot": snapshot}]
    prior_pin = _write_rv_snapshot(folder, "prior", "earlier", "2026-09-30", "2026-09-29")
    workflow["rv_snapshot_pins"][1] = prior_pin
    _replace_workflow(folder, workflow)

    restored, _, inputs = _round_trip_plan(tmp_path, digest)
    assert inputs.prior == prior_run
    assert [run.snapshot for run in inputs.runs] == [snapshot]
    assert inputs.handoffs == {_PRIOR_HANDOFF: files[_PRIOR_HANDOFF]}
    pins = [pin.model_dump(exclude_none=True) for pin in inputs.rv_snapshot_pins]
    assert pins == workflow["rv_snapshot_pins"]
    assert (restored / _RV_SNAPSHOT).read_bytes() == files[_RV_SNAPSHOT]
    assert (restored / prior_pin["path"]).read_bytes() == (folder / prior_pin["path"]).read_bytes()


@pytest.mark.parametrize(
    ("fields", "reason"),
    [
        pytest.param(
            {"execution": "live-provider", "provider_cap_usd": "0", "max_attempts": 1},
            "Live mode needs a positive cap and one outer attempt",
            id="live-zero-cap",
        ),
        pytest.param({"provider_cap_usd": "5"}, "Non-live modes require a zero", id="non-live-cap"),
        pytest.param(
            {"cp5_hybrid": False, "cp5_hybrid_mode": "per_module"},
            "cp5_hybrid_mode requires cp5_hybrid",
            id="hybrid-mode-without-flag",
        ),
        pytest.param({"unexpected_field": 1}, "Extra inputs are not permitted", id="extra-field"),
    ],
)
def test_archive_and_verify_enforce_canonical_plan_validators(
    tmp_path: Path, fields: dict[str, object], reason: str
) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, workflow = _canonical_plan_run(source)
    runs = {"r1": digest}
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs=runs)
    workflow.update(fields)
    raw = _replace_workflow(source / RUN, workflow)
    with pytest.raises(ValueError, match=reason):
        HandoffPlan.validate_historical_json(raw)
    _replace_workflow(bundle / RUN, workflow)
    _relist_archive_files(bundle, manifest)
    _assert_archive_and_verify_refuse(source, bundle, runs, reason)


def test_restored_live_plan_accepts_historical_cap_above_current_ceiling(tmp_path: Path) -> None:
    digest, _ = _canonical_plan_run(tmp_path / "source", answered=True)
    folder, plan, inputs = _round_trip_plan(tmp_path, digest)
    assert plan.execution == "live-provider"
    assert plan.provider_cap_usd == 75
    assert plan.max_attempts == 1
    assert inputs.prior is None
    pin = plan.instructions["CP-1"]
    assert sha((folder / pin.path).read_bytes()) == pin.sha256
    assert (folder / "inputs" / plan.sources["context"].sha256).read_bytes() == _WORKFLOW_CONTEXT
    with pytest.raises(ValueError, match="has a ceiling of USD"):
        HandoffPlan.model_validate_json((folder / "workflow.json").read_bytes())


def test_archive_and_verify_refuse_shared_market_and_source_digest(tmp_path: Path) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, _, _ = _completed_run(source)
    source_sha = sha(_WORKFLOW_CONTEXT)
    populate(source / RUN, {f"inputs/{source_sha}": _WORKFLOW_CONTEXT})
    sources = {"context": {"path": "context.json", "sha256": source_sha}}
    _rewrite_run_records(source / RUN, digest, workflow={"sources": sources})
    runs = {"r1": digest}
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs=runs)
    market = {"path": f"inputs/{source_sha}", "sha256": source_sha}
    for root in (source, bundle):
        _rewrite_run_records(root / RUN, digest, workflow={"valuation_market": market})
    _relist_archive_files(bundle, manifest)
    _assert_archive_and_verify_refuse(source, bundle, runs, "Valuation market pin must be separate")


@pytest.mark.parametrize(
    "fields",
    [
        pytest.param({"instructions": None}, id="null-instructions"),
        pytest.param({"instructions": []}, id="list-instructions"),
        pytest.param({"sources": None}, id="null-sources"),
    ],
)
def test_archive_and_verify_refuse_non_object_minimal_workflow_inputs(
    tmp_path: Path, fields: dict[str, object]
) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, _, _ = _completed_run(source)
    runs = {"r1": digest}
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs=runs)
    for root in (source, bundle):
        _rewrite_run_records(root / RUN, digest, workflow=fields)
    _relist_archive_files(bundle, manifest)
    _assert_archive_and_verify_refuse(source, bundle, runs, "Expected a JSON object")


def test_pinned_workflow_inputs_reopen_in_the_production_readers(tmp_path: Path) -> None:
    source, bundle, restored = (tmp_path / name for name in ("source", "archive", "restored"))
    digest, _, _ = _completed_run(source)
    context = CONTEXT | {
        "run": CONTEXT["run"] | {"as_of": _RUN["as_of"], "pathway": _RUN["pathway"]},
        "identity": CONTEXT["identity"]
        | {"issuer_name": _RUN["issuer_name"], "issuer_id": _RUN["issuer_id"]},
    }
    raw = json.dumps(context).encode()
    market = b'{"quotes":[]}'
    text = b'{"pages":[{"page":1,"text":"Issuer context"}]}'
    issuer = b"%PDF-retained-input"
    pins = {"path": f"inputs/{sha(market)}", "sha256": sha(market)}
    source_text = {"path": "source-text/issuer.pdf", "sha256": sha(text)}
    _rewrite_run_records(
        source / RUN,
        digest,
        workflow={
            "sources": {
                "context": {"path": "context.json", "sha256": sha(raw)},
                "issuer.pdf": {"path": "../../issuer.pdf", "sha256": sha(issuer)},
            },
            "valuation_market": pins,
            "source_text_pins": {"issuer.pdf": source_text},
        },
    )
    populate(
        source,
        {
            f"{RUN}/inputs/{sha(raw)}": raw,
            f"{RUN}/inputs/{sha(issuer)}": issuer,
            f"{RUN}/{pins['path']}": market,
            f"{RUN}/{source_text['path']}": text,
        },
    )
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})
    assert archive.verify_sealed_archive(bundle) == manifest
    assert archive.restore_sealed_archive(archive_dir=bundle, root=restored) == manifest
    _assert_restored_input_readers(source / RUN, restored / RUN, pins, market)


def _assert_restored_input_readers(
    source: Path, restored: Path, market_pin: dict[str, str], market: bytes
) -> None:
    for folder in (source, restored):
        issues: list[str] = []
        assert credit_snapshot.run_basis(folder) == {"run_type": "research", "case_kind": "public"}
        assert context_values(pinned_context(folder, issues))["ticker"] == "NBG"
        assert not issues
        assert analysis_projection._read_pin(folder, market_pin) == market
        assert (folder / "source-text/issuer.pdf").read_bytes() == (
            source / "source-text/issuer.pdf"
        ).read_bytes()


@pytest.mark.parametrize("changed", [False, True], ids=["missing", "changed"])
def test_archive_and_verify_refuse_bad_content_addressed_input(
    tmp_path: Path, changed: bool
) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, _, _ = _completed_run(source)
    raw = b"market"
    relative = f"inputs/{sha(raw)}"
    _rewrite_run_records(
        source / RUN, digest, workflow={"valuation_market": {"path": relative, "sha256": sha(raw)}}
    )
    populate(source, {f"{RUN}/{relative}": raw})
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})
    for root in (source, bundle):
        target = root / RUN / relative
        if changed:
            target.write_bytes(b"changed")
        else:
            target.unlink()
    _relist_archive_files(bundle, manifest)
    reason = "pinned digest" if changed else "required regular archive file is missing"
    _assert_archive_and_verify_refuse(source, bundle, {"r1": digest}, reason)


@pytest.mark.parametrize(
    "fault", ["matching", "missing", "different", "unsealed", "missing-input", "digest-only"]
)
def test_archive_reconciles_comparison_pack_with_seal(tmp_path: Path, fault: str) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, _, _ = _completed_run(source)
    pack = {"schema": "cpos-changes/3", "measures": []}
    raw = json.dumps(pack).encode()
    relative = f"inputs/{sha(raw)}"
    populate(source, {f"{RUN}/{relative}": raw})
    receipt = _pin_delivery_file(source / RUN, "changes.json", raw)
    digest, _ = _rewrite_run_records(
        source / RUN,
        digest,
        seal={"changes": {"path": relative, "sha256": sha(raw)}},
        completion={"delivery_sha256": receipt},
    )
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})
    assert archive.verify_sealed_archive(bundle) == manifest
    if fault == "matching":
        assert (bundle / RUN / relative).read_bytes() == raw
        folder = bundle / RUN
        completion = library_index.report_completion(folder)
        delivered = library_index.verified_delivery(folder, completion)
        run = {"id": "r1", "changes": library_index.changes_record(delivered, completion)}
        assert update_library.pack_of(folder.parents[1], run, delivered) == (pack, None)
        return
    changed = digest
    reason = "changes pack differs"
    for root in (source, bundle):
        folder = root / RUN
        if fault == "unsealed":
            changed, _ = _rewrite_run_records(folder, digest, seal={"changes": None})
        elif fault == "digest-only":
            changed, _ = _rewrite_run_records(
                folder, digest, seal={"changes": {"sha256": sha(raw)}}
            )
            (folder / relative).unlink()
            reason = "Invalid archive relative path"
        elif fault == "missing-input":
            (folder / relative).unlink()
            reason = "required regular archive file is missing"
        else:
            _change_pinned_receipt_file(folder, digest, "changes.json", fault)
    manifest["runs"][0]["delivery_digest"] = changed
    _relist_archive_files(bundle, manifest)
    _assert_archive_and_verify_refuse(source, bundle, {"r1": changed}, reason)


def _change_pinned_receipt_file(folder: Path, digest: str, name: str, fault: str) -> None:
    delivery = folder / "deliveries/completed"
    pins = json.loads((delivery / "delivery.json").read_bytes())["files"]
    if fault == "missing":
        (delivery / name).unlink()
        del pins[name]
    else:
        raw = b'{"schema":"cpos-changes/3","measures":[],"different":true}'
        (delivery / name).write_bytes(raw)
        pins[name] = sha(raw)
    _rewrite_run_records(folder, digest, receipt={"files": pins})


@pytest.mark.parametrize(
    ("fault", "reason"),
    [
        ("pathway", "Invalid snapshot run scope"),
        ("case-kind", "Invalid snapshot run scope"),
        ("live", "Invalid snapshot run scope"),
        ("modules", "Invalid snapshot delivered handoffs"),
        ("report-view", "Invalid snapshot delivery receipt"),
        ("receipt-kind", "Invalid snapshot delivery receipt"),
    ],
)
def test_archive_and_verify_refuse_invalid_snapshot_scope(
    tmp_path: Path, fault: str, reason: str
) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, _, _ = _snapshot_run(source, legacy=False, view_has_run=False)
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})
    changed = _snapshot_scope_fault(source / RUN, digest, fault)
    assert _snapshot_scope_fault(bundle / RUN, digest, fault) == changed
    manifest["runs"][0]["delivery_digest"] = changed
    _relist_archive_files(bundle, manifest)
    _assert_archive_and_verify_refuse(source, bundle, {"r1": changed}, reason)


def test_archive_and_verify_refuse_live_snapshot_module_without_run_execution(
    tmp_path: Path,
) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, expected, _ = _snapshot_run(source, legacy=False, answered=True)
    runs = {"r1": digest}
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs=runs)
    execution = cast(dict[str, str], expected["module_execution"]) | {"CP-1": "live-provider"}
    workflow = json.dumps({"run": _SNAPSHOT_RUN}).encode()
    for root in (source, bundle):
        folder = root / RUN
        (folder / "workflow.json").write_bytes(workflow)
        _rewrite_run_records(
            folder,
            digest,
            completion={"workflow_sha256": sha(workflow), "module_execution": execution},
        )
    _relist_archive_files(bundle, manifest)
    _assert_archive_and_verify_refuse(source, bundle, runs, "Invalid snapshot run scope")


@pytest.mark.parametrize("record", ["workflow", "seal"])
@pytest.mark.parametrize("omit", [True, False], ids=["omitted", "wrong"])
def test_archive_and_verify_require_explicit_snapshot_modules(
    tmp_path: Path, record: str, omit: bool
) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, _, _ = _snapshot_run(source, legacy=False)
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})
    run = dict(_SNAPSHOT_RUN)
    if omit:
        del run["requested_modules"]
    else:
        run["requested_modules"] = ["CP-1"]
    for root in (source, bundle):
        changed, _ = _rewrite_run_records(root / RUN, digest, **{record: {"run": run}})
    manifest["runs"][0]["delivery_digest"] = changed
    _relist_archive_files(bundle, manifest)
    _assert_archive_and_verify_refuse(source, bundle, {"r1": changed}, "Invalid snapshot run scope")


def _snapshot_scope_fault(folder: Path, digest: str, fault: str) -> str:
    if fault in {"pathway", "case-kind"}:
        change = {"pathway": "full"} if fault == "pathway" else {"case_kind": "private"}
        run = {"run": _SNAPSHOT_RUN | change}
        return _rewrite_run_records(folder, digest, workflow=run, seal=run)[0]
    if fault == "live":
        _rewrite_run_records(folder, digest, workflow={"execution": "live-provider"})
    elif fault == "modules":
        seal = json.loads((folder / f"delivery-{digest}.json").read_bytes())
        handoffs = seal["handoffs"]
        del handoffs["CP-1A"]
        return _rewrite_run_records(folder, digest, seal={"handoffs": handoffs})[0]
    elif fault == "report-view":
        _change_pinned_receipt_file(folder, digest, "report-view.json", "missing")
    else:
        _rewrite_run_records(folder, digest, receipt={"kind": "other"})
    return digest


@pytest.mark.parametrize("drop", ["direct-log", "ancestor-log", "state-and-provenance"])
def test_archive_and_verify_reconcile_execution_after_provenance_removed(
    tmp_path: Path, drop: str
) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    if drop == "direct-log":
        digest, _, _ = _completed_run(source, answered=True)
        digest = _seal_execution(source / RUN, digest, "synthetic")
        populate(source, {f"{RUN}/{_CALLS}": _call_log(synthetic=True)})
        runs = {"r1": digest}
    else:
        runs = {"r2": _resumed_run(source)}
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs=runs)
    assert archive.verify_sealed_archive(bundle) == manifest

    for root in (source, bundle):
        if drop == "state-and-provenance":
            shutil.rmtree(root / "_engine/state")
            shutil.rmtree(root / RUN)
        else:
            (root / RUN / _CALLS).unlink()
    if drop == "state-and-provenance":
        del manifest["execution_provenance"]
    elif drop == "ancestor-log":
        removed = f"{RUN}/{_CALLS}"
        manifest["execution_provenance"] = [
            entry for entry in manifest["execution_provenance"] if entry["path"] != removed
        ]
        (bundle / RUN / "live").rmdir()
    elif drop == "direct-log":
        (bundle / RUN / "live").rmdir()
    _relist_archive_files(bundle, manifest)
    reason = "module execution differs from the seal"
    _assert_archive_and_verify_refuse(source, bundle, runs, reason)


@pytest.mark.parametrize("sealed", [True, False], ids=["with-seal-map", "historical"])
@pytest.mark.parametrize("mode", ["host-session", "synthetic"])
def test_archive_and_verify_refuse_workflow_completion_execution_disagreement(
    tmp_path: Path, sealed: bool, mode: str
) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, _, _ = _completed_run(source, answered=True)
    if sealed:
        digest = _seal_execution(source / RUN, digest, "live-provider")
    runs = {"r1": digest}
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs=runs)
    for root in (source, bundle):
        _rewrite_run_records(root / RUN, digest, workflow={"execution": mode})
    _relist_archive_files(bundle, manifest)
    _assert_archive_and_verify_refuse(source, bundle, runs, "execution differs from the workflow")


@pytest.mark.parametrize(
    ("run_change", "reason"),
    [
        ({"phase_selection": {"CP-1": ["2"]}}, "request names a different analysis scope"),
        ({"case_kind": "private"}, "request names a different case kind"),
        (None, "request does not declare a case kind"),
    ],
)
def test_archive_and_verify_refuse_answered_request_with_different_scope(
    tmp_path: Path, run_change: dict[str, Any] | None, reason: str
) -> None:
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
    request_run = run | (run_change or {})
    if run_change is None:
        del request_run["case_kind"]
    changes = {"run": request_run}
    changed = _refingerprint_request(source / RUN, digest, original, changes)
    assert _refingerprint_request(bundle / RUN, digest, original, changes) == changed
    manifest["runs"][0]["delivery_digest"] = changed
    _relist_archive_files(bundle, manifest)
    _assert_archive_and_verify_refuse(source, bundle, {"r1": changed}, reason)


@pytest.mark.parametrize("record", ["seal", "view"])
@pytest.mark.parametrize(
    ("workflow_declares", "case_kind"),
    [(True, "private"), (False, "private"), (True, None)],
)
def test_archive_and_verify_refuse_different_publication_case_kind(
    tmp_path: Path, record: str, workflow_declares: bool, case_kind: str | None
) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    run = _RUN | {"case_kind": "public"}
    identities = dict.fromkeys(("workflow", "seal", "view"), run)
    if not workflow_declares:
        identities["workflow"] = _RUN
    digest, _, _ = _completed_run(source, identities=identities)
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})
    differing = _RUN if case_kind is None else run | {"case_kind": case_kind}
    for root in (source, bundle):
        if record == "seal":
            changed, _ = _rewrite_run_records(root / RUN, digest, seal={"run": differing})
        else:
            view = json.dumps(_REPORT_VIEW | {"run": differing}).encode()
            receipt = _pin_delivery_file(root / RUN, "view.json", view)
            changed, _ = _rewrite_run_records(
                root / RUN, digest, completion={"delivery_sha256": receipt}
            )
    manifest["runs"][0]["delivery_digest"] = changed
    _relist_archive_files(bundle, manifest)
    reason = "does not declare a case kind" if case_kind is None else "different case kind"
    _assert_archive_and_verify_refuse(source, bundle, {"r1": changed}, reason)


@pytest.mark.parametrize("mode", ["synthetic", "retained-response-replay"])
@pytest.mark.parametrize(
    ("request_run", "reason"),
    [
        ({"issuer_id": "other"}, "request names a different run"),
        ({"phase_selection": {"CP-1": ["2"]}}, "request names a different analysis scope"),
        ({"case_kind": "private"}, "request names a different case kind"),
        (None, "request does not name its run"),
        ("bad", "request does not name its run"),
        ([], "request does not name its run"),
    ],
)
def test_archive_and_verify_check_synthetic_and_replay_request_scope(
    tmp_path: Path, mode: str, request_run: object, reason: str
) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    run = _RUN | {"case_kind": "public"}
    digest, _, _ = _completed_run(source, identities={"seal": run})
    _rewrite_run_records(
        source / RUN,
        digest,
        workflow={"execution": mode},
        completion={"module_execution": {"CP-1": mode}},
    )
    request = SELECTED + ".request.json"
    populate(source, {request: json.dumps({"run": run}).encode()})
    runs = {"r1": digest}
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs=runs)
    if isinstance(request_run, dict):
        request_run = run | request_run
    for root in (source, bundle):
        (root / request).write_text(json.dumps({"run": request_run}), encoding="utf-8")
    _relist_archive_files(bundle, manifest)
    _assert_archive_and_verify_refuse(source, bundle, runs, reason)


@pytest.mark.parametrize("mode", [[], {}, None, "unknown"], ids=["list", "object", "null", "name"])
def test_archive_and_verify_refuse_invalid_ancestor_execution(tmp_path: Path, mode: object) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest = _resumed_run(source)
    runs = {"r2": digest}
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs=runs)
    for root in (source, bundle):
        path = root / RUN / "workflow.json"
        path.write_text(json.dumps(json.loads(path.read_bytes()) | {"execution": mode}))
    _relist_archive_files(bundle, manifest)
    _assert_archive_and_verify_refuse(source, bundle, runs, "Invalid run execution provenance")


@pytest.mark.parametrize(
    ("field", "value"),
    [("status", "unknown"), ("claimed_at", None), ("folder", 7), ("pathway", False)],
)
def test_archive_and_verify_refuse_unreadable_inbox_state(
    tmp_path: Path, field: str, value: object
) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    runs = {"r2": _resumed_run(source)}
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs=runs)
    for root in (source, bundle):
        record = _inbox_record("r1", "")
        if value is None:
            del record[field]
        else:
            record[field] = value
        (root / "_engine/state/r1.json").write_text(json.dumps(record), encoding="utf-8")
    _relist_archive_files(bundle, manifest)
    _assert_archive_and_verify_refuse(source, bundle, runs, "Invalid run inbox state record")


@pytest.mark.parametrize("fault", ["missing-response", "missing-pin", "authority-only"])
def test_archive_and_verify_pair_unselected_news_response_and_pin(
    tmp_path: Path, fault: str
) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, _, _ = _completed_run(source)
    response = b"unselected"
    signal = json.dumps(_SIGNAL).encode()
    review = {"signal_authority_sha256": sha(signal), "issues": ["unresolved"]}
    populate(source, {NEWS + ".signal_authority.json": signal})
    if fault != "authority-only":
        review["response_sha256"] = sha(response)
        populate(source, {NEWS + ".response.md": response})
    populate(source, {NEWS + ".review.json": json.dumps(review).encode()})
    runs = {"r1": digest}
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs=runs)
    assert archive.verify_sealed_archive(bundle) == manifest
    if fault == "authority-only":
        assert not (bundle / (NEWS + ".response.md")).exists()
        return
    for root in (source, bundle):
        if fault == "missing-response":
            (root / (NEWS + ".response.md")).unlink()
        else:
            del_pin = {"signal_authority_sha256": sha(signal), "issues": ["unresolved"]}
            populate(root, {NEWS + ".review.json": json.dumps(del_pin).encode()})
    _relist_archive_files(bundle, manifest)
    _assert_archive_and_verify_refuse(source, bundle, runs, "response and pin must occur together")


@pytest.mark.parametrize("snapshot", [False, True], ids=["report", "snapshot"])
@pytest.mark.parametrize(
    ("aggregate_id", "attempt_id", "allowed"),
    [
        pytest.param(None, "store-1", False, id="named-against-unnamed"),
        pytest.param("store-1", "store-1", True, id="match"),
        pytest.param("store-1", "other", False, id="mismatch"),
        pytest.param(None, None, True, id="both-unnamed"),
        pytest.param("store-1", None, True, id="unnamed-attempt"),
    ],
)
def test_selected_signal_attempt_store_must_agree_with_aggregate(
    tmp_path: Path, snapshot: bool, aggregate_id: str | None, attempt_id: str | None, allowed: bool
) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest = _snapshot_run(source, legacy=False)[0] if snapshot else _completed_run(source)[0]
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})
    ids = aggregate_id, attempt_id
    changed = _change_selected_attempt_stores(source / RUN, digest, snapshot, ids)
    assert _change_selected_attempt_stores(bundle / RUN, digest, snapshot, ids) == changed
    manifest["runs"][0]["delivery_digest"] = changed
    _relist_archive_files(bundle, manifest)
    runs = {"r1": changed}
    if allowed:
        assert archive.verify_sealed_archive(bundle) == manifest
        archive.archive_sealed_files(root=source, destination=tmp_path / "allowed", runs=runs)
    else:
        _assert_archive_and_verify_refuse(source, bundle, runs, "Invalid run signal authority")


def _change_selected_attempt_stores(
    folder: Path, digest: str, snapshot: bool, ids: tuple[str | None, str | None]
) -> str:
    aggregate_id, attempt_id = ids
    aggregate = {"signal_authority": _SIGNAL | {"signal_store_id": aggregate_id}}
    changed, _ = _rewrite_run_records(folder, digest, seal=aggregate, receipt=aggregate)
    for sidecar in (folder / "requests").glob("*/*/*.signal_authority.json"):
        snapshot_only = sidecar.relative_to(folder).parts[1] == "CP-0"
        sid = attempt_id if not snapshot or snapshot_only else aggregate_id
        signal = json.dumps(_SIGNAL | {"signal_store_id": sid}).encode()
        sidecar.write_bytes(signal)
        review = sidecar.with_name("1.review.json")
        raw = json.loads(review.read_bytes()) | {"signal_authority_sha256": sha(signal)}
        review.write_text(json.dumps(raw), encoding="utf-8")
    return changed


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("Holdings/a.csv", "holdings/b.csv"),
        ("Holdings", "holdings/b.csv"),
        ("holdings/Café.md", "holdings/Cafe\u0301.md"),
    ],
    ids=["parent-case", "file-directory", "unicode-equivalence"],
)
def test_archive_and_verify_refuse_canonical_component_collisions(
    tmp_path: Path, first: str, second: str
) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, _, _ = _completed_run(source)
    raw = b"first"
    populate(source, {f"{RUN}/{first}": raw})
    pins = {"CP-1": {"path": first, "sha256": sha(raw)}}
    _rewrite_run_records(source / RUN, digest, workflow={"instructions": pins})
    runs = {"r1": digest}
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs=runs)
    # Register the conflicting component before resolving it, including on folding file systems.
    pins["CP-2"] = {"path": second, "sha256": sha(b"second")}
    for root in (source, bundle):
        _rewrite_run_records(root / RUN, digest, workflow={"instructions": pins})
    _relist_archive_files(bundle, manifest)
    _assert_archive_and_verify_refuse(source, bundle, runs, "Archive path component collision")


def test_method_checks_and_pinned_news_pack_reopen_as_evidence(tmp_path: Path) -> None:
    source, bundle, restored = (tmp_path / name for name in ("source", "archive", "restored"))
    digest, _, _ = _completed_run(source)
    pack = b'{"schema":"news_pack/1","window_label":"Prior month","selected_items":[]}'
    pin = {"path": "news_pack_sealed.json", "sha256": sha(pack)}
    _rewrite_run_records(source / RUN, digest, workflow={"sources": {"news_pack_sealed.json": pin}})
    checked = {"response_sha256": sha(b"md"), "checks": [{"status": "agreed"}]}
    recheck = json.dumps(checked | {"checks": [{"status": "not checked"}]}).encode()
    sidecars = {
        SELECTED + ".method-checks.json": json.dumps(checked).encode(),
        SELECTED + f".method-checks-{sha(recheck)}.json": recheck,
    }
    populate(
        source,
        sidecars | {f"{RUN}/inputs/news_pack_sealed.json": pack, f"{RUN}/inputs/{sha(pack)}": pack},
    )
    manifest = archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})
    assert archive.restore_sealed_archive(archive_dir=bundle, root=restored) == manifest
    for path, raw in sidecars.items():
        assert (restored / path).read_bytes() == raw
    assert _method_and_news_evidence(restored / RUN) == _method_and_news_evidence(source / RUN)


def _method_and_news_evidence(folder: Path) -> tuple[list[str], dict[str, Any]]:
    issues: list[str] = []
    run = {"folder": folder.name, "modules": {"CP-1": {"outputs": ["CP-1.md"]}}}
    outputs = {"CP-1.md": {"sha256": sha(b"md")}}
    assert evidence.run_script_checks(folder, run, outputs, issues) == []
    assert any("rechecked" in issue for issue in issues)
    news_issues: list[str] = []
    news = evidence.news_pack_evidence(folder, news_issues)
    assert news is not None and news["windowLabel"] == "Prior month"
    assert not news_issues
    return issues, news


@pytest.mark.parametrize("target", [RUN, PORTFOLIO, "editions"])
def test_restore_refuses_nonempty_selected_targets(world: SimpleNamespace, target: str) -> None:
    world.build()
    name = f"{target}/keep"
    populate(world.out, {name: b"existing"})
    before = set(world.out.rglob("*"))

    with pytest.raises(archive.SealedArchiveError, match="clean target directories"):
        world.restore()

    assert set(world.out.rglob("*")) == before
    assert (world.out / name).read_bytes() == b"existing"


@pytest.mark.parametrize("fault", ["existing-destination", "duplicate-run-id"])
def test_archive_refuses_invalid_selection(world: SimpleNamespace, fault: str) -> None:
    if fault == "existing-destination":
        world.path.mkdir()
        with pytest.raises(archive.SealedArchiveError, match="destination"):
            world.build()
        assert not list(world.path.iterdir())
    else:
        with pytest.raises(archive.SealedArchiveError, match="Duplicate archive run identifier"):
            world.build(reference_portfolio_runs=("rp1", "RP1"))
        assert not world.path.exists()


def test_restore_refuses_missing_editions_directory(world: SimpleNamespace) -> None:
    world.build()
    with pytest.raises(archive.SealedArchiveError, match="Missing restore editions directory"):
        world.restore(editions_dir=None)
    assert not world.out.exists()


def test_archive_publication_preserves_competing_empty_destination(
    world: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    publish = archive._publish_stage
    created: list[os.stat_result] = []

    def competing_mkdir(stage: Path, destination: Path) -> None:
        destination.mkdir()
        created.append(destination.stat())
        publish(stage, destination)

    monkeypatch.setattr(archive, "_publish_stage", competing_mkdir)
    with pytest.raises(archive.SealedArchiveError, match="destination already exists"):
        world.build()
    assert os.path.samestat(world.path.stat(), created[0])
    assert not list(world.path.iterdir())


@pytest.mark.parametrize("path_only", [False, True], ids=["dir-fd", "path-only"])
@pytest.mark.parametrize("overlap", ["delivery", "portfolio", "archive"])
def test_restore_refuses_overlapping_edition_targets(
    world: SimpleNamespace, monkeypatch: pytest.MonkeyPatch, path_only: bool, overlap: str
) -> None:
    if path_only:
        monkeypatch.setattr(archive, "_DIR_FLAGS", 0)
    world.build()
    before = set(world.path.rglob("*"))
    editions = {
        "delivery": world.out / RUN / "deliveries/release-1/extra",
        "portfolio": world.out / PORTFOLIO / "extra",
        "archive": world.path,
    }

    with pytest.raises(archive.SealedArchiveError, match="overlaps"):
        world.restore(editions_dir=editions[overlap])

    assert not world.out.exists()
    assert set(world.path.rglob("*")) == before


@pytest.mark.parametrize("path_only", [False, True], ids=["dir-fd", "path-only"])
def test_restore_removes_file_if_writer_identity_lookup_fails(
    world: SimpleNamespace, monkeypatch: pytest.MonkeyPatch, path_only: bool
) -> None:
    if path_only:
        monkeypatch.setattr(archive, "_DIR_FLAGS", 0)
    world.build()
    original_writer, original_fstat = archive._writer, archive.os.fstat
    writer_fd: int | None = None

    @contextmanager
    def remember_writer(path: Path, parent: int | None = None) -> Iterator[BinaryIO]:
        nonlocal writer_fd
        with original_writer(path, parent) as writer:
            writer_fd = writer.fileno()
            try:
                yield writer
            finally:
                writer_fd = None

    def fail_writer_fstat(fd: int) -> os.stat_result:
        if fd == writer_fd:
            raise OSError("Injected identity lookup failure")
        return original_fstat(fd)

    monkeypatch.setattr(archive, "_writer", remember_writer)
    monkeypatch.setattr(archive.os, "fstat", fail_writer_fstat)
    with pytest.raises(archive.SealedArchiveError) as caught:
        world.restore()
    assert str(caught.value.__cause__) == "Injected identity lookup failure"
    assert not world.out.exists()


@pytest.mark.parametrize("path_only", [False, True], ids=["dir-fd", "path-only"])
def test_restore_checks_exact_group_inventory_before_commit(
    world: SimpleNamespace, monkeypatch: pytest.MonkeyPatch, path_only: bool
) -> None:
    if path_only:
        monkeypatch.setattr(archive, "_DIR_FLAGS", 0)
    world.build()
    run = world.out / RUN
    run.mkdir(parents=True)
    foreign = run / "foreign.txt"
    group = archive._Restore.group

    def add_unexpected(
        self: archive._Restore,
        source: Path,
        target: Path,
        prefix: str,
        entries: list[dict[str, Any]],
    ) -> None:
        group(self, source, target, prefix, entries)
        if prefix == "editions":
            foreign.write_bytes(b"outside the restore")

    monkeypatch.setattr(archive._Restore, "group", add_unexpected)
    with pytest.raises(archive.SealedArchiveError, match="directory contents changed"):
        world.restore()
    assert list(run.iterdir()) == [foreign]
    assert foreign.read_bytes() == b"outside the restore"
    assert not (world.out / PORTFOLIO).exists()
    assert not (world.out / "editions").exists()


@pytest.mark.parametrize("path_only", [False, True], ids=["dir-fd", "path-only"])
@pytest.mark.parametrize("earlier", ["run", "portfolio", "provenance"])
def test_restore_final_revalidation_rolls_back_later_group_mutation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, path_only: bool, earlier: str
) -> None:
    if path_only:
        monkeypatch.setattr(archive, "_DIR_FLAGS", 0)
    source, bundle, restored = (tmp_path / name for name in ("source", "archive", "restored"))
    digest = _resumed_run(source)
    portfolio = f"{PORTFOLIO}/holdings.csv"
    kept = "_engine/state/unrelated.txt"
    populate(source, {portfolio: b"original", "editions/report.html": b"edition"})
    populate(restored, {kept: b"untouched"})
    archive.archive_sealed_files(
        root=source,
        destination=bundle,
        runs={"r2": digest},
        reference_portfolio_runs=("rp1",),
        editions_dir=source / "editions",
    )
    before = set(restored.rglob("*"))
    targets = {
        "run": "_engine/runs/r2/deliveries/completed/CP-1.md",
        "portfolio": portfolio,
        "provenance": "_engine/state/r1.json",
    }
    _mutate_earlier_copy(monkeypatch, restored / targets[earlier])
    with pytest.raises(archive.SealedArchiveError, match="Restore digest mismatch"):
        archive.restore_sealed_archive(
            archive_dir=bundle, root=restored, editions_dir=restored / "editions"
        )
    assert set(restored.rglob("*")) == before
    assert (restored / kept).read_bytes() == b"untouched"


def _mutate_earlier_copy(monkeypatch: pytest.MonkeyPatch, earlier: Path) -> None:
    original = archive._Restore.group

    def mutate(self, source, target, prefix, entries):
        original(self, source, target, prefix, entries)
        if prefix == "editions":
            raw = earlier.read_bytes()
            earlier.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])

    monkeypatch.setattr(archive._Restore, "group", mutate)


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


@pytest.mark.parametrize("mode", ["live-provider", "synthetic", "retained-response-replay"])
def test_archive_and_verify_refuse_matching_malformed_phase_selection(
    tmp_path: Path, mode: str
) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    run = _RUN | {
        "pathway": "custom",
        "case_kind": "public",
        "requested_modules": ["CP-1"],
        "phase_selection": {"CP-1": ["1"]},
    }
    digest, original, completion = _completed_run(
        source,
        answered=mode == "live-provider",
        identities=dict.fromkeys(("workflow", "seal", "view"), run),
    )
    if mode == "synthetic":
        completion["module_execution"] = {"CP-1": mode}
        _replace_completion(source / RUN, original, completion)
        original, _ = _completion_file(completion)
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
