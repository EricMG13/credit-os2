"""The workbook guard scans every tracked production module, not only src and apps (TESTS-Q-003)."""

from __future__ import annotations

import shutil
import subprocess  # nosec B404
from pathlib import Path

import pytest
from test_repo_rules import unlisted_workbook_writers

_WRITER = "from openpyxl import Workbook\nWorkbook()\n"


def _repo(tmp_path: Path, files: dict[str, str]) -> Path:
    git = shutil.which("git")
    assert git is not None
    subprocess.run([git, "init", "-q"], cwd=tmp_path, check=True)  # nosec B603
    for name, text in files.items():
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
    subprocess.run([git, "add", "-A"], cwd=tmp_path, check=True)  # nosec B603
    return tmp_path


@pytest.mark.parametrize(
    "path",
    ["src/a.py", "apps/a.py", "react_frontend/a.py", "conftest.py", "proof/x/a.py"],
)
def test_a_tracked_module_anywhere_outside_tests_is_scanned(tmp_path, path):
    root = _repo(tmp_path, {path: _WRITER})
    assert unlisted_workbook_writers(root) == {path: [2]}


def test_tests_synthetic_tools_and_clean_modules_are_not_reported(tmp_path):
    root = _repo(
        tmp_path,
        {
            "tests/t.py": _WRITER,
            "tools/synthetic_x.py": _WRITER,
            "src/ok.py": "x = 1\n",
        },
    )
    assert unlisted_workbook_writers(root) == {}


def test_a_non_synthetic_tools_writer_is_caught(tmp_path):
    root = _repo(tmp_path, {"tools/other.py": _WRITER, "tools/synthetic_x.py": _WRITER})
    assert unlisted_workbook_writers(root) == {"tools/other.py": [2]}


def test_nested_tools_synthetic_subdirectory_writer_is_caught(tmp_path: Path) -> None:
    root = _repo(
        tmp_path,
        {"tools/synthetic_sub/writer.py": _WRITER, "tools/synthetic_x.py": _WRITER},
    )
    assert unlisted_workbook_writers(root) == {"tools/synthetic_sub/writer.py": [2]}
