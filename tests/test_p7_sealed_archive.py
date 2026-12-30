"""Verify restored Phase 7 completion records through the production report readers."""

import json
from pathlib import Path

import pytest
from test_iq_70a_sealed_archive import FILES, HANDOFF, RUN, populate, sha

from deploy_workflow import library_index
from tools import sealed_archive as archive


def _completed_run(root: Path, fault: str = "") -> tuple[str, str, dict[str, object]]:
    seal = json.dumps(
        {"run": {"issuer_id": "issuer"}, "layout": {}, "handoffs": {"CP-1": HANDOFF}}
    ).encode()
    digest = sha(seal)
    delivery = f"{RUN}/deliveries/completed"
    view = b'{"mode": "analysis"}'
    receipt = json.dumps({"files": {"CP-1.md": sha(b"md"), "view.json": sha(view)}}).encode()
    workflow = b'{"run": {"issuer_id": "issuer"}}'
    completion = {
        "kind": "cpos-handoff-snapshot/1" if fault == "kind" else "cpos-markdown-delivery/1",
        "delivery_manifest_sha256": "0" * 64 if fault == "manifest" else digest,
        "delivery_sha256": "1" * 64 if fault == "receipt" else sha(receipt),
        "workflow_sha256": sha(workflow),
        "modules": {"CP-1": HANDOFF["path"]},
        "module_execution": {"CP-1": "retained-response-replay"},
    }
    raw = json.dumps(completion).encode()
    name = f"completed-{sha(raw)}.json"
    files = FILES | {
        f"{RUN}/delivery-{digest}.json": seal,
        f"{RUN}/workflow.json": workflow,
        f"{delivery}/delivery.json": receipt,
        f"{delivery}/CP-1.md": b"md",
        f"{delivery}/view.json": view,
    }
    if fault != "missing":
        files[f"{RUN}/{name}"] = raw + b" " if fault == "tampered" else raw
    populate(root, files)
    return digest, name, completion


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
    assert delivery["view"] == {"mode": "analysis"}
    assert delivery["files"]["CP-1.md"] == sha(b"md")
    assert (folder / "workflow.json").read_bytes() == (source / RUN / "workflow.json").read_bytes()


@pytest.mark.parametrize("fault", ["missing", "tampered", "manifest", "receipt", "kind"])
def test_refuses_invalid_completion_before_archive_publication(tmp_path: Path, fault: str) -> None:
    source, bundle = tmp_path / "source", tmp_path / "archive"
    digest, _, _ = _completed_run(source, fault)
    with pytest.raises(archive.SealedArchiveError):
        archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})
    assert not bundle.exists()


def test_restore_refuses_archive_whose_completion_was_removed(tmp_path: Path) -> None:
    source, bundle, restored = (tmp_path / name for name in ("source", "archive", "restored"))
    digest, name, _ = _completed_run(source)
    archive.archive_sealed_files(root=source, destination=bundle, runs={"r1": digest})
    (bundle / RUN / name).unlink()
    with pytest.raises(archive.SealedArchiveError, match="completion record"):
        archive.restore_sealed_archive(archive_dir=bundle, root=restored)
    assert not restored.exists()
