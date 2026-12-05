"""D-ORC-007 edges: a folder that live accepts keeps the hint to add --live."""

from pathlib import Path

import pytest

from deploy_workflow.owners import cpos_launch
from tests.test_cpos_launch import issuer_folder
from tests.test_sector_rv_refresh import _context_file, _formula_rv_bytes, _refreshed_rv_bytes


@pytest.mark.parametrize(
    ("case_kind", "workbook"),
    [
        ("synthetic", _formula_rv_bytes()),  # --live does not refresh a synthetic case
        ("private", _refreshed_rv_bytes()),  # no formulas: nothing to refresh
        ("private", None),
    ],
)
def test_the_offline_hint_still_says_add_live(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], case_kind: str, workbook: bytes | None
) -> None:
    folder = issuer_folder(tmp_path)
    if workbook is not None:
        (folder / "sector_rv.xlsx").write_bytes(workbook)  # SYNTHETIC workbook
    context = _context_file(tmp_path, "credit_snapshot", case_kind=case_kind)
    argv = [
        *("--context", str(context), "--sources", str(folder)),
        *("--config", "sol-medium", "--cap", "30", "--out", str(tmp_path / "out")),
    ]
    assert cpos_launch.main(argv) == 0
    assert "Add --live --ruling <file> to start the paid run." in capsys.readouterr().out
