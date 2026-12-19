"""Sweep backend lows: proof server exits cleanly on a refused start."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from proof import serve as proof_serve


def test_main_reports_refused_start_without_traceback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(os, "environ", os.environ.copy())
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<html></html>", encoding="utf-8")
    with pytest.raises(SystemExit) as exit_info:
        proof_serve.main(["--root", str(tmp_path / "root"), "--web", str(web)])
    assert exit_info.value.code == 2
    err = capsys.readouterr().err
    assert "Traceback" not in err
    assert len(err.strip().splitlines()) <= 2
