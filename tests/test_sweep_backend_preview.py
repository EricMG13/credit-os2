"""Sweep backend lows: preview staging keeps run-root pinned handoffs."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from test_react_preview import _retained_run

from react_frontend.preview import _restore_snapshot_downloads, stage


def test_stage_copies_run_root_pinned_handoff_and_restore_succeeds(tmp_path: Path) -> None:
    engine = tmp_path / "orig"
    (engine / "library").mkdir(parents=True)
    (engine / "library" / "data.js").write_text("x", encoding="utf-8")
    raw = b"Handoff bytes\n"
    run, outputs = _retained_run(engine, "case", "case", "CP-0", raw)
    (engine / "runs/case/inputs").mkdir()
    (engine / "runs/case/deliveries").mkdir()
    snapshot = {
        "preview": {"reason": "r"},
        "workspace": {"runs": {"case": run}, "outputs": outputs},
    }
    snapshot_file = tmp_path / "s.json"
    snapshot_file.write_text(json.dumps(snapshot), encoding="utf-8")
    dest = tmp_path / "prev"
    stage(engine, snapshot_file, "case", dest)
    assert (dest / "_engine/runs/case/CP-0.md").read_bytes() == raw
    _restore_snapshot_downloads(dest, snapshot)


@pytest.mark.parametrize("module", ["../secret", ".hidden", "a/b", "/abs/secret"])
def test_stage_refuses_tampered_root_handoff_pin_without_writing_outside(
    tmp_path: Path, module: str
) -> None:
    engine = tmp_path / "orig"
    (engine / "library").mkdir(parents=True)
    (engine / "library" / "data.js").write_text("x", encoding="utf-8")
    run, outputs = _retained_run(engine, "case", "case", "CP-0", b"ok\n")
    (engine / "runs/case/inputs").mkdir()
    (engine / "runs/case/deliveries").mkdir()
    (engine / "runs" / "secret.md").write_text("SECRET", encoding="utf-8")
    outputs["bad"] = {"id": "case/x.md", "module": module, "source": f"{module}.md"}
    snapshot = {
        "preview": {"reason": "r"},
        "workspace": {"runs": {"case": run}, "outputs": outputs},
    }
    snapshot_file = tmp_path / "s.json"
    snapshot_file.write_text(json.dumps(snapshot), encoding="utf-8")
    dest = tmp_path / "prev"
    with pytest.raises(ValueError, match="retained handoff"):
        stage(engine, snapshot_file, "case", dest)
    assert not list(dest.rglob("secret*"))
    assert not (dest / "_engine/runs/secret.md").exists()


def _staged(tmp_path: Path, module: str, source: str, tamper: bool = False) -> Path:
    engine = tmp_path / "orig"
    (engine / "library").mkdir(parents=True)
    (engine / "library" / "data.js").write_text("x", encoding="utf-8")
    run, outputs = _retained_run(engine, "case", "case", "CP-0", b"ok\n")
    (engine / "runs/case/inputs").mkdir()
    (engine / "runs/case/deliveries").mkdir()
    (engine / "runs" / "secret.md").write_text("SECRET", encoding="utf-8")
    if tamper:
        (engine / "runs/case/CP-0.md").unlink()
        (engine / "runs/case/CP-0.md").symlink_to("../secret.md")
    outputs["bad"] = {"id": "case/x.md", "module": module, "source": source}
    snapshot = {
        "preview": {"reason": "r"},
        "workspace": {"runs": {"case": run}, "outputs": outputs},
    }
    snapshot_file = tmp_path / "s.json"
    snapshot_file.write_text(json.dumps(snapshot), encoding="utf-8")
    dest = tmp_path / "prev"
    stage(engine, snapshot_file, "case", dest)
    return dest


def test_stage_refuses_a_symlinked_pinned_root_handoff(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="link or junction"):
        _staged(tmp_path, "CP-0", "CP-0.md", tamper=True)


def test_stage_refuses_a_valid_module_with_a_source_outside_the_run(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="outside its run or module"):
        _staged(tmp_path, "CP-2", "../secret.md")


def test_stage_copies_an_attempt_numbered_root_handoff(tmp_path: Path) -> None:
    engine = tmp_path / "orig"
    (engine / "library").mkdir(parents=True)
    (engine / "library" / "data.js").write_text("x", encoding="utf-8")
    run, outputs = _retained_run(engine, "case", "case", "CP-0", b"ok\n")
    (engine / "runs/case/inputs").mkdir()
    (engine / "runs/case/deliveries").mkdir()
    (engine / "runs/case/CP-0-attempt-1.md").write_bytes(b"attempt\n")
    outputs["a1"] = {
        "id": "case/CP-0-attempt-1.md",
        "run": "case",
        "module": "CP-0",
        "source": "CP-0-attempt-1.md",
    }
    snapshot = {
        "preview": {"reason": "r"},
        "workspace": {"runs": {"case": run}, "outputs": outputs},
    }
    snapshot_file = tmp_path / "s.json"
    snapshot_file.write_text(json.dumps(snapshot), encoding="utf-8")
    dest = tmp_path / "prev"
    stage(engine, snapshot_file, "case", dest)
    assert (dest / "_engine/runs/case/CP-0-attempt-1.md").read_bytes() == b"attempt\n"
