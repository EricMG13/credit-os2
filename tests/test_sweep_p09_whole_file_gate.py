"""Whole-file lint gate over two delivery modules (sweep P09 row R07)."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_delivery_modules_pass_whole_file_gate() -> None:
    files = [
        "src/deploy_workflow/model_handoff_delivery.py",
        "src/deploy_workflow/markdown_delivery.py",
    ]
    done = subprocess.run(
        [sys.executable, "-m", "ruff", "check", "--config", "tools/ruff-gate.toml", *files],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stdout
