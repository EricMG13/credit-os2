"""D-ORC-006 / T-ORC-014-E05: a --high-modules name outside the run writes no run folder."""

from pathlib import Path

import pytest

from deploy_workflow.owners.cpos_launch import main
from tests.test_cpos_launch import context_file, issuer_folder


def test_defect_high_modules_outside_the_run_are_refused_before_writing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # SYNTHETIC custom context (CP-0 and CP-1), prepared offline: no --live.
    out = tmp_path / "out"
    argv = [
        *("--context", str(context_file(tmp_path, "custom"))),
        *("--sources", str(issuer_folder(tmp_path))),
        *("--config", "copilot-sol-medium", "--out", str(out), "--high-modules"),
    ]
    code = main([*argv, "CP-4"])
    said = capsys.readouterr().err
    written = sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file())
    again = main([*argv, "CP-1"])
    retry = capsys.readouterr().err
    seen = (code, "CP-4" in said, written, again)
    assert seen == (2, True, [], 0), (seen, said, retry)
