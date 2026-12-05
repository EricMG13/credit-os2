"""D-ORC-007 / T-ORC-029-E07: the offline hint to add --live names a folder that live accepts."""

from pathlib import Path
from typing import Any

import pytest

from deploy_workflow.owners import cpos_launch
from tests.test_cpos_launch import RULING, issuer_folder
from tests.test_sector_rv_refresh import _context_file, _formula_rv_bytes


def test_defect_the_offline_hint_is_one_live_accepts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = issuer_folder(tmp_path)
    (folder / "sector_rv.xlsx").write_bytes(_formula_rv_bytes())  # SYNTHETIC formula workbook
    argv = [
        *("--context", str(_context_file(tmp_path, "credit_snapshot", case_kind="private"))),
        *("--sources", str(folder), "--config", "sol-medium", "--cap", "30"),
        *("--out", str(tmp_path / "out")),
    ]
    assert cpos_launch.main(argv) == 0
    offline = capsys.readouterr().out

    reached: list[Any] = []

    def no_provider(manifest: Path, *_args: Any, **_kwargs: Any) -> None:
        reached.append(manifest)
        raise RuntimeError("stand-in: the live relaunch was accepted; no provider is called")

    # The route check (ruling and login, as tests/test_sector_rv_refresh.py sets it aside) and the
    # paid loop are replaced; preparing the folder again is the launcher's own.
    monkeypatch.setattr(cpos_launch, "_check_cli_route", lambda *_args: None)
    monkeypatch.setattr(cpos_launch, "run_live_handoffs", no_provider)
    code = cpos_launch.main([*argv, "--live", "--ruling", str(RULING)])
    refusal = capsys.readouterr().err
    told_to_add_live = "Add --live" in offline
    assert reached or (not told_to_add_live and "new --out" in offline), (code, offline, refusal)
