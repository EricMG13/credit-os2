"""Structural guards for the P15 refactoring batch (R-001, R-006, R-007, R-008)."""

from __future__ import annotations

import ast
import subprocess
from pathlib import Path

from deploy_workflow.signal import ai_pass, ai_tries, filings

SIGNAL = Path(__file__).resolve().parents[1] / "src" / "deploy_workflow" / "signal"


def _tree(name: str) -> ast.Module:
    return ast.parse((SIGNAL / name).read_text())


def test_r001_batch_has_one_source() -> None:
    assert ai_pass.BATCH == ai_tries.FULL_BATCH == 20
    for node in _tree("ai_pass.py").body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "BATCH" for t in node.targets
        ):
            assert isinstance(node.value, ast.Attribute)
            return
    raise AssertionError("BATCH assignment not found")


def test_r006_printable_uses_max_contact() -> None:
    assert filings._PRINTABLE.pattern == r"[\x20-\x7e]{1,200}"
    assert filings._PRINTABLE.fullmatch("a" * filings.MAX_CONTACT)
    assert not filings._PRINTABLE.fullmatch("a" * (filings.MAX_CONTACT + 1))
    src = (SIGNAL / "filings.py").read_text()
    assert "MAX_CONTACT" in next(line for line in src.splitlines() if line.startswith("_PRINTABLE"))


def test_r008_import_order_clean() -> None:
    root = SIGNAL.parents[2]
    done = subprocess.run(
        [
            "uv",
            "run",
            "ruff",
            "check",
            "--config",
            "tools/ruff-gate.toml",
            "--select",
            "I001",
            "src/deploy_workflow/signal/ai_run.py",
            "src/deploy_workflow/signal/cli.py",
        ],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stdout
