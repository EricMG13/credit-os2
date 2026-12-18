"""Sweep backend lows: preview staging keeps run-root pinned handoffs."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from test_react_preview import _retained_run  # noqa: E402

from react_frontend.preview import _restore_snapshot_downloads, stage  # noqa: E402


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
