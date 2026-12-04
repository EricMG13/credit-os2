"""S10.1: E-DL-02 (download file name) and E-DL-06 (delivery CLI, existing output folder)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from react_frontend.deliverables import snapshot_filename


def test_snapshot_filename_uses_issuer_id_and_as_of() -> None:
    assert (
        snapshot_filename("northbridge", "2026-03-31")
        == "credit-snapshot-northbridge-2026-03-31.xlsx"
    )


def test_snapshot_filename_falls_back_when_a_part_is_absent_or_unsafe() -> None:
    assert snapshot_filename("", "2026-03-31") == "credit-snapshot.xlsx"
    assert snapshot_filename("northbridge", "") == "credit-snapshot.xlsx"
    assert snapshot_filename('a"b/../c', "2026-03-31") == "credit-snapshot.xlsx"
    assert snapshot_filename("northbridge", "31 Mar 2026") == "credit-snapshot.xlsx"


def test_cli_reports_an_existing_output_folder_without_a_traceback(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (out / "keep.txt").write_text("x")
    manifest = tmp_path / "m.json"
    manifest.write_text("{}")
    done = subprocess.run(
        [
            sys.executable,
            "-m",
            "deploy_workflow.handoff_delivery",
            "--manifest",
            str(manifest),
            "--output",
            str(out),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 2
    assert done.stderr.strip() == f"delivery_files: the output folder already exists: {out}"
    assert "Traceback" not in done.stderr
    assert [p.name for p in out.iterdir()] == ["keep.txt"]
