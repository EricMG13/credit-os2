"""S10.1: E-DL-02 (download file name) and E-DL-06 (delivery CLI, existing output folder)."""

from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

import credit_snapshot_case as cs
import pytest
from test_cpos_launch import answer as cpos_answer
from test_cpos_launch import good_task
from test_react_frontend import SNAPSHOT_PATH, _publish_run, hosted, request, root, web

from deploy_workflow import library_index as li
from deploy_workflow.handoff_delivery import DeliveryRequest, HandoffInput
from react_frontend import deliverables
from react_frontend.deliverables import snapshot_filename

__all__ = ["hosted", "root", "web"]  # fixtures hosted in test_react_frontend


def test_snapshot_filename_uses_issuer_id_and_as_of() -> None:
    assert (
        snapshot_filename("northbridge", "2026-03-31")
        == "credit-snapshot-northbridge-2026-03-31.html"
    )


def test_snapshot_filename_falls_back_when_a_part_is_absent_or_unsafe() -> None:
    assert snapshot_filename("", "2026-03-31") == "credit-snapshot.html"
    assert snapshot_filename("northbridge", "") == "credit-snapshot.html"
    assert snapshot_filename('a"b/../c', "2026-03-31") == "credit-snapshot.html"
    assert snapshot_filename("northbridge", "31 Mar 2026") == "credit-snapshot.html"


def _valid_manifest(tmp_path: Path) -> Path:
    """A one-handoff manifest `delivery_files` accepts, built as the delivery tests build one."""
    prepared, _, context = good_task(tmp_path, "CP-1", "credit_snapshot")
    raw = cpos_answer(context, list(prepared.plan.layout.routes))
    (tmp_path / "h.md").write_text(raw)
    handoff = HandoffInput(path="h.md", sha256=hashlib.sha256(raw.encode()).hexdigest())
    routes = tuple(r for r in prepared.layout.routes if r.module_id == "CP-1")
    blocks = tuple(dict.fromkeys(r.block_id for r in routes))
    own = prepared.layout.model_copy(update={"blocks": blocks, "routes": routes, "front": ()})
    request_ = DeliveryRequest(run=prepared.plan.run, handoffs={"CP-1": handoff}, layout=own)
    manifest = tmp_path / "m.json"
    manifest.write_text(request_.model_dump_json())
    return manifest


@pytest.mark.parametrize("failure", [li.Refused("swapped"), OSError("gone")])
def test_a_late_workflow_failure_never_costs_the_download(hosted, root, monkeypatch, failure):
    built = cs.build_case(root / "_engine", cs.CASES["full"])
    folder = built.case.run_id
    _publish_run(root, folder)

    class LateReadFails:
        """`deliverables.library_index` with only its workflow read failing.

        The patch sits on the deliverables module's own reference, so `load_run` (which reads
        the workflow through `credit_snapshot`) still loads the run; only the late read fails.
        """

        def __getattr__(self, name: str) -> object:
            return getattr(li, name)

        def workflow_run(self, path: Path) -> None:
            raise failure

    monkeypatch.setattr(deliverables, "library_index", LateReadFails())
    path = SNAPSHOT_PATH.format(folder)
    status, _, headers = request(hosted, path)
    assert status == 200
    assert headers["Content-Disposition"] == 'inline; filename="credit-snapshot.html"'
    status, _, headers = request(hosted, f"{path}?download=1")
    assert status == 200
    assert headers["Content-Disposition"] == 'attachment; filename="credit-snapshot.html"'


def test_cli_reports_an_existing_output_folder_without_a_traceback(tmp_path: Path) -> None:
    out = tmp_path / "existing"
    out.mkdir()
    (out / "keep.txt").write_text("x")
    source = tmp_path / "source"
    source.mkdir()
    manifest = _valid_manifest(source)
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


def test_snapshot_filename_falls_back_for_non_ascii_digits() -> None:
    assert snapshot_filename("northbridge", "٢٠٢٦-٠٣-٣١") == "credit-snapshot.html"
