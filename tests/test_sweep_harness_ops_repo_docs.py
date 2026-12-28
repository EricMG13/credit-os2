"""README and .gitignore claims checked against their oracles (harness-ops sweep, Q-005..Q-007)."""

from __future__ import annotations

import re
import shutil
import subprocess  # nosec B404
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
README = (REPO / "README.md").read_text(encoding="utf-8")
ICS_RULING = "docs/rulings/2026-12-14-interactive-html-credit-snapshot.md"


def test_readme_credit_snapshot_is_not_an_xlsx_workbook() -> None:
    # AGENTS.md and ICS-1: no generated workbook; the Snapshot is interactive HTML.
    offenders = [
        line
        for line in README.splitlines()
        if "Credit Snapshot" in line
        and re.search(r"xlsx|workbook sheet|`Model` sheet", line, re.IGNORECASE)
    ]
    assert offenders == []
    assert ICS_RULING in README


def test_readme_signal_commands_are_real_subcommands(tmp_path: Path) -> None:
    helped = subprocess.run(  # nosec B603
        [sys.executable, "-m", "deploy_workflow.signal", "--root", str(tmp_path), "--help"],
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    assert helped.returncode == 0, helped.stderr
    choices = re.search(r"\{([a-z0-9,-]+)\}", helped.stdout)
    assert choices is not None
    real = set(choices.group(1).split(","))
    listing = re.search(r"administers Signal from the command line[^\n]*?\(([^)]*)\)", README)
    assert listing is not None
    named = set(re.findall(r"`([a-z][a-z0-9-]*)`", listing.group(1)))
    assert named
    assert named <= real, sorted(named - real)


@pytest.mark.parametrize(
    "name",
    [
        "cert.p12",
        "id_rsa",
        "id_rsa.pub",
        "credentials.json",
        "credentials.prod.json",
        "sub/dir/id_rsa",
    ],
)
def test_gitignore_covers_credential_files(name: str) -> None:
    git = shutil.which("git")
    assert git is not None
    checked = subprocess.run(  # nosec B603
        [git, "check-ignore", "-q", "--no-index", name],
        cwd=REPO,
        check=False,
    )
    assert checked.returncode == 0, f"{name} is not ignored"
