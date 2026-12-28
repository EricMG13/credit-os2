"""Independent B6 checks for the retired identity integration."""

from __future__ import annotations

import shutil
import subprocess  # nosec B404
import sys
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
RETIRED_PROVIDER = "en" + "tra"
RETIRED_PACKAGE = "ms" + "al"
_ALLOWED_AUDIT_PACKAGE_LINE = f'RETIRED_PACKAGE = "{RETIRED_PACKAGE}"'


def _is_allowed_k6_1_hit(hit: str) -> bool:
    parts = hit.split(":", 2)
    return (
        len(parts) == 3
        and parts[0] == "tests/test_final_audit_tools.py"
        and parts[2] == _ALLOWED_AUDIT_PACKAGE_LINE
    )


@pytest.mark.parametrize(
    ("pattern", "options", "paths"),
    [
        (
            f"{RETIRED_PROVIDER}|{RETIRED_PACKAGE}",
            ("-n", "-w", "-i", "-E"),
            (
                "src",
                "react_frontend",
                "web/src",
                "web/public",
                "web/scripts",
                "tests",
                "tools",
                "proof",
                "pyproject.toml",
                "uv.lock",
                ":(exclude)web/src/front/keys/forbidden-terms.json",
            ),
        ),
        (
            "register" + "_reader|account" + "_by_identity",
            ("-n", "-E"),
            ("src", "react_frontend", "tests", "tools"),
        ),
    ],
    ids=("K6.1", "K6.4"),
)
def test_retired_identity_names_are_absent(
    pattern: str, options: tuple[str, ...], paths: tuple[str, ...]
) -> None:
    git = shutil.which("git")
    assert git is not None, "git is required to check the tracked source"
    result = subprocess.run(  # nosec B603
        [git, "grep", *options, "-e", pattern, "--", *paths],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert result.returncode in (0, 1), result.stderr
    matches = result.stdout.splitlines()
    if pattern.startswith(RETIRED_PROVIDER):
        remaining = [hit for hit in matches if not _is_allowed_k6_1_hit(hit)]
        assert len(matches) - len(remaining) <= 1, matches
    else:
        remaining = matches
    assert remaining == [], "\n".join(remaining)


def test_retired_package_is_absent_from_lock() -> None:
    with (REPO / "uv.lock").open("rb") as lockfile:
        lock = tomllib.load(lockfile)
    assert RETIRED_PACKAGE not in {package["name"] for package in lock["package"]}


def test_fresh_interpreter_imports_without_retired_package() -> None:
    live = subprocess.run(  # nosec B603
        [sys.executable, "-c", "import react_frontend, deploy_workflow.accounts.cli"],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert live.returncode == 0, live.stderr
    retired = subprocess.run(  # nosec B603
        [sys.executable, "-c", f"import {RETIRED_PACKAGE}"],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert retired.returncode != 0
    assert f"No module named '{RETIRED_PACKAGE}'" in retired.stderr
