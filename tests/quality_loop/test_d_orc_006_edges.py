"""D-ORC-006 edges: refusal comes before the Sector RV refresh, and only named modules refuse."""

from pathlib import Path
from typing import Any

import pytest

from deploy_workflow.owners import cpos_launch
from tests.test_cpos_launch import issuer_folder
from tests.test_sector_rv_refresh import _context_file, _formula_rv_bytes


def test_a_stray_named_module_refuses_before_the_refresh_and_any_folder(tmp_path: Path) -> None:
    folder = issuer_folder(tmp_path)
    (folder / "sector_rv.xlsx").write_bytes(_formula_rv_bytes())  # SYNTHETIC formula workbook
    asked: list[Any] = []

    class Refresher:
        def refresh(self, request: Any, output_path: Path) -> Any:
            asked.append(request)
            raise AssertionError("the run was refused: nothing may be refreshed")

    out = tmp_path / "out"
    with pytest.raises(cpos_launch.LaunchRefused, match="outside this run: NOT-A-MODULE"):
        cpos_launch.prepare(
            _context_file(tmp_path, "credit_snapshot", case_kind="private"),
            folder,
            out,
            config="sol-medium",
            cap="30",
            named_high=("NOT-A-MODULE",),
            refresh_rv=True,
            rv_refresher=Refresher(),
        )
    assert (asked, out.exists()) == ([], False)


def test_pricing_alone_still_drops_a_module_outside_the_run(tmp_path: Path) -> None:
    # The run start service and --balanced price with the whole balanced map.
    prepared = cpos_launch.prepare(
        _context_file(tmp_path, "credit_snapshot", case_kind="private"),
        issuer_folder(tmp_path),
        tmp_path / "out",
        config="sol-medium",
        cap="30",
        high_modules=("NOT-A-MODULE",),
    )
    assert prepared.manifest.is_file()
